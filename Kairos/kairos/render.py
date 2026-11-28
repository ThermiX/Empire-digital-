"""Rendu d'un clip : décodage FFmpeg -> recadrage + sous-titres (numpy) -> encodage FFmpeg (GPU si possible)."""
from __future__ import annotations

import queue
import subprocess
import threading
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import config, hardware, media, montage
from .captions import CaptionRenderer, render_cover, render_hook
from .reframe import Framer, decode_size


def _blend(dst: np.ndarray, rgba: np.ndarray, cx: float, cy: float, scale: float = 1.0, alpha: float = 1.0) -> None:
    """Colle une image RGBA centrée sur (cx, cy) dans une image BGR (en place)."""
    if scale != 1.0:
        h, w = rgba.shape[:2]
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        rgba = cv2.resize(rgba, (nw, nh), interpolation=cv2.INTER_LINEAR)
    h, w = rgba.shape[:2]
    H, W = dst.shape[:2]
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(W, x0 + w), min(H, y0 + h)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    src = rgba[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
    a = src[..., 3:4].astype(np.uint16)
    if alpha < 1.0:
        a = (a * alpha).astype(np.uint16)
    roi = dst[dy0:dy1, dx0:dx1]
    rgb = src[..., 2::-1].astype(np.uint16)  # RGB -> BGR
    roi[:] = ((roi.astype(np.uint16) * (255 - a) + rgb * a + 127) // 255).astype(np.uint8)


class Overlay:
    """Sous-titres + titre d'accroche + logo + barre de progression."""

    def __init__(self, words: list[dict], opts: dict, hook: str, duration: float, caption_y: float):
        self.captions = CaptionRenderer(words, opts) if words else None
        self.duration = duration
        pos = opts.get("position", "auto")
        self.cy = {"haut": config.OUT_H * 0.24, "milieu": config.OUT_H * 0.5,
                   "bas": config.OUT_H * 0.78}.get(pos, caption_y)
        self.hook_img = render_hook(hook) if (hook and opts.get("hook_ecran", True)) else None
        self.hook_until = min(3.2, max(2.0, duration * 0.15))
        self.progress = bool(opts.get("barre_progression"))
        self.bar_color = self._bar_color(opts)
        self.logo, self.logo_xy = self._load_logo(opts)

    @staticmethod
    def _bar_color(opts: dict) -> tuple[int, int, int]:
        from .captions import STYLES, hex_rgba

        st = STYLES.get(opts.get("style", "impact"))
        r, g, b, _ = hex_rgba(opts.get("couleur") or (st.active if st else "#FFE81F"))
        return (b, g, r)

    @staticmethod
    def _load_logo(opts: dict):
        path = config.logo_file()
        if not opts.get("logo", True) or path is None:
            return None, (0, 0)
        try:
            from PIL import Image

            img = Image.open(path).convert("RGBA")
            w = 132
            img = img.resize((w, max(1, int(img.height * w / img.width))), Image.LANCZOS)
            arr = np.asarray(img).copy()
            arr[..., 3] = (arr[..., 3].astype(np.float32) * 0.9).astype(np.uint8)
        except Exception:
            return None, (0, 0)
        h = arr.shape[0]
        pos = opts.get("logo_position", "haut-droite")
        x = 48 + w / 2 if pos.endswith("gauche") else config.OUT_W - 48 - w / 2
        y = 96 + h / 2 if pos.startswith("haut") else config.OUT_H - 250 - h / 2
        return arr, (x, y)

    def apply(self, frame: np.ndarray, t: float) -> None:
        if self.hook_img is not None and t < self.hook_until:
            age = t
            scale = 0.85 + 0.15 * min(1.0, age / 0.18)
            alpha = min(1.0, (self.hook_until - t) / 0.25)
            _blend(frame, self.hook_img, config.OUT_W / 2, config.OUT_H * 0.155, scale, alpha)
        if self.captions is not None:
            res = self.captions.frame(t)
            if res is not None:
                img, pop = res
                cy = self.cy
                if self.hook_img is not None and t < self.hook_until and cy < config.OUT_H * 0.3:
                    cy = config.OUT_H * 0.3 + img.shape[0] / 2
                _blend(frame, img, config.OUT_W / 2, cy, pop)
        if self.logo is not None:
            _blend(frame, self.logo, *self.logo_xy)
        if self.progress and self.duration > 0:
            w = int(config.OUT_W * min(1.0, t / self.duration))
            frame[-14:, :w] = self.bar_color
            frame[-14:, w:] = (frame[-14:, w:] * 0.6).astype(np.uint8)

    def emoji_times(self) -> list[float]:
        return [p.start for p in self.captions.pages if p.emoji] if self.captions else []


def render_clip(src: str, start: float, end: float, out_path: Path, plan: dict, info: media.MediaInfo,
                words: list[dict], hook: str, opts: dict, progress: Callable[[float], None],
                cancel: threading.Event, thumb_path: Path | None = None,
                cover_path: Path | None = None) -> dict:
    """Crée le clip. Renvoie la durée finale et les mots recalés (après coupe des blancs)."""
    duration = max(0.5, end - start)
    fps = int(opts.get("fps", 30))
    if info.fps and info.fps < fps - 1:
        fps = 30 if info.fps >= 29 else max(24, int(round(info.fps)))
    # 1. Montage : passages gardés (sans blancs ni « euh »), mots recalés
    if opts.get("coupes", True):
        keep = montage.plan_cuts(words, duration, fps)
        words_out, out_dur = montage.remap_words(words, keep)
    else:
        keep = [(0.0, round(duration * fps) / fps)]
        words_out, out_dur = list(words), keep[0][1]
    dec_w, dec_h = decode_size(plan, info)
    framer = Framer(plan, dec_w, dec_h)
    zooms = montage.plan_zooms(words_out, keep, out_dur) if opts.get("zooms", True) and plan["mode"] != "split" else None
    zoom_cy = 0.5 if plan["mode"] == "flou" else 0.42
    # 2. Effets sonores et musique
    sfx_path = out_path.with_suffix(".sfx.wav")
    music = config.music_file() if opts.get("musique", True) else None

    def make_overlay():
        return Overlay(words_out, opts, hook, out_dur, framer.caption_y)

    overlay = make_overlay()
    has_sfx = False
    if opts.get("sons", True) and info.has_audio:
        events = montage.sfx_events(words_out, zooms, overlay.emoji_times(),
                                    bool(hook and opts.get("hook_ecran", True)), out_dur)
        has_sfx = montage.write_sfx(events, out_dur, sfx_path)
    job = dict(src=src, start=start, duration=duration, fps=fps, dec_w=dec_w, dec_h=dec_h, framer=framer,
               keep=keep, out_dur=out_dur, zooms=zooms, zoom_cy=zoom_cy, info=info, sfx=sfx_path if has_sfx else None,
               music=music if info.has_audio else None, thumb_path=thumb_path, cover_path=cover_path, hook=hook)
    encoder = hardware.video_encoder()
    try:
        try:
            _encode(job, overlay, out_path, encoder, progress, cancel)
        except media.Cancelled:
            raise
        except Exception:
            if encoder == "libx264":
                raise
            # L'encodeur de la carte graphique a échoué : on recommence sur le processeur.
            hardware.fallback_to_cpu_encoder()
            _encode(job, make_overlay(), out_path, "libx264", progress, cancel)
    finally:
        sfx_path.unlink(missing_ok=True)
    return {"duree": round(out_dur, 2), "mots": words_out, "coupes": len(keep) - 1}


def _encode(job: dict, overlay: Overlay, out_path: Path, encoder: str, progress, cancel) -> None:
    ff = media.ffmpeg_exe()
    W, H = config.OUT_W, config.OUT_H
    src, start, duration, fps = job["src"], job["start"], job["duration"], job["fps"]
    keep, out_dur, zooms, info = job["keep"], job["out_dur"], job["zooms"], job["info"]
    tmp = out_path.with_suffix(".tmp.mp4")
    args = [ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-"]
    if info.has_audio:
        args += ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(src)]
        idx = 2
        sfx_idx = music_idx = -1
        if job["sfx"]:
            args += ["-i", str(job["sfx"])]
            sfx_idx, idx = idx, idx + 1
        if job["music"]:
            args += ["-stream_loop", "-1", "-i", str(job["music"])]
            music_idx, idx = idx, idx + 1
        graph = montage.audio_graph(keep, sfx_idx >= 0, music_idx >= 0, sfx_idx, music_idx)
        args += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    else:
        args += ["-map", "0:v:0"]
    args += hardware.encoder_args(encoder)
    args += ["-pix_fmt", "yuv420p", "-r", str(fps), "-t", f"{out_dur:.3f}", "-movflags", "+faststart", str(tmp)]
    writer = media.popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err_chunks: list[bytes] = []

    def drain():
        assert writer.stderr is not None
        for line in writer.stderr:
            err_chunks.append(line)

    threading.Thread(target=drain, daemon=True).start()

    frames: queue.Queue = queue.Queue(maxsize=8)
    stop = threading.Event()

    def reader():
        gen = media.read_frames(src, start, duration, fps, job["dec_w"], job["dec_h"])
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
    total_src = int(round(duration * fps))
    mask = montage.frame_keep_mask(keep, fps, total_src)
    total = int(round(out_dur * fps))
    last = None
    n_src = n = 0
    thumb_at = int(min(total - 1, max(0, fps * 1.2)))
    cover_at = int(montage.cover_time(out_dur) * fps)
    cover_frame = None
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
                continue
            t = n / fps
            out = job["framer"].compose(fr, i / fps)
            if zooms is not None:
                out = montage.zoom_frame(out, zooms.at(t), job["zoom_cy"])
            if not out.flags.writeable or not out.flags.c_contiguous:
                out = np.ascontiguousarray(out).copy()
            if n == cover_at:
                cover_frame = out.copy()
            overlay.apply(out, t)
            if job["thumb_path"] is not None and n == thumb_at:
                cv2.imwrite(str(job["thumb_path"]), cv2.resize(out, (360, 640), interpolation=cv2.INTER_AREA),
                            [cv2.IMWRITE_JPEG_QUALITY, 85])
            writer.stdin.write(out.tobytes())
            last = out
            n += 1
            if n % 10 == 0:
                progress(min(0.99, n / max(1, total)))
        # Complète si le décodeur a rendu quelques images de moins que prévu
        while last is not None and n < total:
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
    thumb_path, cover_path = job["thumb_path"], job["cover_path"]
    if thumb_path is not None and not thumb_path.exists() and last is not None:
        cv2.imwrite(str(thumb_path), cv2.resize(last, (360, 640), interpolation=cv2.INTER_AREA))
    if cover_path is not None:
        base = cover_frame if cover_frame is not None else last
        if base is not None:
            try:
                cv2.imwrite(str(cover_path), render_cover(base, job["hook"]), [cv2.IMWRITE_JPEG_QUALITY, 90])
            except Exception:
                pass
    progress(1.0)
