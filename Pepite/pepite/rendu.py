"""Rendu d'un clip : décodage FFmpeg -> recadrage + zoom (numpy) -> sous-titres .ass + encodage FFmpeg."""
from __future__ import annotations

import queue
import secrets
import subprocess
import threading
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import config, hardware, media, montage, soustitres
from .recadrage import Framer, decode_size, gameplay_size

PREVIEW_W, PREVIEW_H = 540, 960
PREVIEW_SECONDS = 5.0


def render_clip(src: str, start: float, end: float, out_path: Path, plan: dict, info: media.MediaInfo,
                words: list[dict], opts: dict, progress: Callable[[float], None], cancel: threading.Event,
                hook: str = "", credit: str = "", preview: bool = False, thumb_path: Path | None = None) -> dict:
    """Crée le clip (ou un aperçu de 5 s en basse qualité). Renvoie la durée finale et les mots recalés."""
    duration = max(0.5, end - start)
    fps = config.FPS
    # 1. Jump cuts : passages gardés (sans blancs de plus de 0,6 s ni « euh »)
    if opts.get("jump_cuts", True):
        keep = montage.plan_cuts(words, duration, fps, gap_max=0.6)
        words_out, out_dur = montage.remap_words(words, keep)
    else:
        keep = [(0.0, round(duration * fps) / fps)]
        words_out, out_dur = [w for w in words if not montage.is_filler(w["w"])], keep[0][1]
    zooms = montage.plan_zooms(words_out, keep, out_dur) if opts.get("zoom_punch", True) and \
        plan["mode"] not in ("split",) else None
    if zooms is not None:
        zooms.base_in = 1.0
    render_dur = min(out_dur, PREVIEW_SECONDS) if preview else out_dur
    # 2. Texte du clip (.ass) : sous-titres, accroche, crédit, barre de progression
    ass_text = soustitres.build_ass(words_out, opts, out_dur, hook=hook if opts.get("accroche", True) else "",
                                    credit=credit if opts.get("credit_afficher") else "",
                                    progress_bar=bool(opts.get("barre_progression")))
    config.TMP.mkdir(parents=True, exist_ok=True)
    ass_name = f"{secrets.token_hex(6)}.ass"
    ass_path = config.TMP / ass_name
    ass_path.write_text(ass_text, encoding="utf-8")
    music = None
    if opts.get("musique") and info.has_audio:
        m = config.MUSIQUE / opts["musique"]
        music = m if m.is_file() else None
    out_w, out_h = (PREVIEW_W, PREVIEW_H) if preview else (config.OUT_W, config.OUT_H)
    dec_w, dec_h = decode_size(plan, info)
    if preview:  # inutile de décoder en grand pour un aperçu
        dec_w, dec_h = media.even(dec_w / 2), media.even(dec_h / 2)
    job = dict(src=src, start=start, duration=duration, fps=fps, dec_w=dec_w, dec_h=dec_h,
               framer=Framer(plan, dec_w, dec_h, out_w, out_h), keep=keep, out_dur=out_dur,
               render_dur=render_dur, zooms=zooms, zoom_cy=0.42, info=info, music=music,
               music_volume=float(opts.get("musique_volume", 12)) / 100.0, ass=f"tmp/{ass_name}",
               out_w=out_w, out_h=out_h, plan=plan, preview=preview, thumb_path=thumb_path)
    if plan["mode"] == "split":
        job["gp_size"] = gameplay_size(plan, out_w, out_h)
    encoder = "preview" if preview else hardware.video_encoder()
    try:
        try:
            _encode(job, out_path, encoder, progress, cancel)
        except media.Cancelled:
            raise
        except Exception:
            if encoder in ("libx264", "preview"):
                raise
            # La carte graphique a refusé : on recommence sur le processeur.
            hardware.fallback_to_cpu_encoder()
            _encode(job, out_path, "libx264", progress, cancel)
    finally:
        ass_path.unlink(missing_ok=True)
    return {"duree": round(out_dur, 2), "mots": words_out, "coupes": len(keep) - 1}


def _encode(job: dict, out_path: Path, encoder: str, progress, cancel) -> None:
    ff = media.ffmpeg_exe()
    W, H = job["out_w"], job["out_h"]
    src, start, duration, fps = job["src"], job["start"], job["duration"], job["fps"]
    keep, render_dur, zooms, info = job["keep"], job["render_dur"], job["zooms"], job["info"]
    tmp = out_path.with_name(out_path.stem + ".tmp.mp4")
    args = [ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    # sous-titres : chemins relatifs au dossier de Pépite (aucun souci d'espaces, d'accents ou de « : »)
    graph = [f"[0:v]subtitles={job['ass']}:fontsdir=fonts,format=yuv420p[vout]"]
    maps = ["-map", "[vout]"]
    if info.has_audio:
        args += ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(src)]
        music_idx = -1
        if job["music"]:
            args += ["-stream_loop", "-1", "-i", str(job["music"])]
            music_idx = 2
        graph.append(montage.audio_graph(keep, False, music_idx >= 0, -1, music_idx, job["music_volume"]))
        maps += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    args += ["-filter_complex", ";".join(graph)] + maps
    args += hardware.preview_args() if encoder == "preview" else hardware.encoder_args(encoder)
    args += ["-r", str(fps), "-t", f"{render_dur:.3f}", "-movflags", "+faststart", str(tmp)]
    writer = media.popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         cwd=str(config.ROOT))
    err_chunks: list[bytes] = []

    def drain():
        assert writer.stderr is not None
        for line in writer.stderr:
            err_chunks.append(line)

    threading.Thread(target=drain, daemon=True).start()

    frames: queue.Queue = queue.Queue(maxsize=8)
    stop = threading.Event()
    src_dur = duration if not job["preview"] else min(duration, _source_span(keep, render_dur) + 0.5)

    def reader():
        gen = media.read_frames(src, start, src_dur, fps, job["dec_w"], job["dec_h"])
        try:
            for fr in gen:
                while not stop.is_set():
                    try:
                        frames.put(fr, timeout=0.5)
                        break
                    except queue.Full:
                        continue
                if stop.is_set() or cancel.is_set():
                    break
        finally:
            gen.close()
            try:
                frames.put(None, timeout=2)
            except queue.Full:
                pass

    rt = threading.Thread(target=reader, daemon=True)
    rt.start()
    gp_gen = None
    if job["plan"]["mode"] == "split":  # gameplay : en boucle, sans son, au rythme de la vidéo finale
        gw, gh = job["gp_size"]
        gp_gen = media.read_frames(job["plan"]["gameplay"], job["plan"]["gp_start"], render_dur + 2, fps, gw, gh,
                                   extra_args=["-stream_loop", "-1"])
    total_src = int(round(duration * fps))
    mask = montage.frame_keep_mask(keep, fps, total_src)
    total = int(round(render_dur * fps))
    thumb_at = int(min(total - 1, max(0, fps * 1.0)))
    last = None
    gp_last = None
    n_src = n = 0
    try:
        assert writer.stdin is not None
        while True:
            if cancel.is_set():
                raise media.Cancelled()
            try:
                fr = frames.get(timeout=1.0)
            except queue.Empty:
                if not rt.is_alive():
                    break
                continue
            if fr is None:
                break
            i = n_src
            n_src += 1
            if i < mask.size and not mask[i]:
                continue  # passage coupé (blanc ou « euh »)
            if n >= total:
                break
            t = n / fps
            gp = None
            if gp_gen is not None:
                gp = next(gp_gen, None)
                gp = gp if gp is not None else gp_last
                gp_last = gp
            out = job["framer"].compose(fr, i / fps, gp)
            if zooms is not None:
                out = montage.zoom_frame(out, zooms.at(t), job["zoom_cy"])
            if not out.flags.c_contiguous:
                out = np.ascontiguousarray(out)
            if job["thumb_path"] is not None and n == thumb_at:
                cv2.imwrite(str(job["thumb_path"]), cv2.resize(out, (360, 640), interpolation=cv2.INTER_AREA),
                            [cv2.IMWRITE_JPEG_QUALITY, 85])
            writer.stdin.write(out.tobytes())
            last = out
            n += 1
            if n % 10 == 0:
                progress(min(0.99, n / max(1, total)))
        while last is not None and n < total:  # le décodeur a rendu quelques images de moins
            writer.stdin.write(last.tobytes())
            n += 1
        writer.stdin.close()
        writer.wait()
    except (media.Cancelled, BrokenPipeError, OSError) as exc:
        try:
            writer.kill()
        except Exception:
            pass
        writer.wait()
        tmp.unlink(missing_ok=True)
        if isinstance(exc, media.Cancelled) or cancel.is_set():
            raise media.Cancelled() from None
        raise RuntimeError("L'encodage vidéo s'est arrêté : " +
                           b"".join(err_chunks).decode("utf-8", "replace")[-300:]) from exc
    finally:
        stop.set()
        if gp_gen is not None:
            gp_gen.close()
        try:
            while True:
                frames.get_nowait()
        except queue.Empty:
            pass
    if writer.returncode != 0 or n == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Échec de l'encodage (" + encoder + ") : " +
                           b"".join(err_chunks).decode("utf-8", "replace")[-300:])
    tmp.replace(out_path)
    progress(1.0)


def _source_span(keep: list[tuple[float, float]], out_seconds: float) -> float:
    """Durée de source nécessaire pour obtenir out_seconds de vidéo finale (après les coupes)."""
    acc = 0.0
    for a, b in keep:
        if acc + (b - a) >= out_seconds:
            return a + (out_seconds - acc)
        acc += b - a
    return keep[-1][1] if keep else out_seconds
