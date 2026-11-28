"""Vidéo depuis une idée : script -> voix off -> fond (animé ou vidéos Pexels) -> sous-titres, sons, musique.

Tout est gratuit :
- le script est écrit par Gemini (clé gratuite) à partir d'une idée, ou c'est ton propre texte ;
- la voix off vient des voix Microsoft gratuites (edge-tts, avec Internet), sinon des voix de Windows ;
- le fond est un dégradé animé généré par Kairos, ou des vidéos libres de droits Pexels (clé gratuite).
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np
import requests

from . import analysis, captions, config, gemini, media, metadata
from .captions import strip_emoji

FPS = 30
W, H = config.OUT_W, config.OUT_H
VOICES = {
    "henri": "fr-FR-HenriNeural",
    "denise": "fr-FR-DeniseNeural",
    "remy": "fr-FR-RemyMultilingualNeural",
    "vivienne": "fr-FR-VivienneMultilingualNeural",
}
DEFAULT_EMOJIS = ["🔥", "💡", "🚀", "💰", "🎯", "✨", "🤯", "👀", "⚡", "🏆"]
PALETTES = [
    ((124, 92, 255), (255, 122, 69)), ((255, 77, 141), (124, 92, 255)), ((34, 211, 238), (124, 92, 255)),
    ((255, 184, 0), (255, 77, 141)), ((16, 185, 129), (59, 130, 246)), ((168, 85, 247), (236, 72, 153)),
]


# --------------------------------------------------------------------------------------------
# 1. Script
# --------------------------------------------------------------------------------------------
def clean_text(text: str) -> str:
    text = strip_emoji(text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"#\w+", "", text)
    text = re.sub(r"[*_`>|~]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def make_script(idea: str, seconds: int) -> dict:
    """Ton propre texte (40 mots ou plus) est lu tel quel ; une idée courte est écrite par Gemini."""
    text = clean_text(idea)
    if len(text.split()) >= 40:
        return {"script": text, "scenes": None, "ia": False}
    s = config.load_settings()
    if not s.get("gemini_key"):
        raise RuntimeError("Pour transformer une idée courte en script, ajoute ta clé Gemini gratuite dans Réglages. "
                           "Sinon, écris directement le texte de ta voix off (au moins 40 mots).")
    data = gemini.write_script(s["gemini_key"], s.get("gemini_model", ""), text, seconds)
    scenes = [{"texte": clean_text(str(sc.get("texte", ""))), "recherche": str(sc.get("recherche", "")),
               "emoji": str(sc.get("emoji", "")).strip()[:4]} for sc in data["scenes"]]
    scenes = [sc for sc in scenes if sc["texte"]]
    return {"script": " ".join(sc["texte"] for sc in scenes), "scenes": scenes, "ia": True,
            "titre": data.get("titre"), "hook": data.get("hook"), "description": data.get("description"),
            "hashtags": data.get("hashtags")}


# --------------------------------------------------------------------------------------------
# 2. Voix off
# --------------------------------------------------------------------------------------------
def _attach_punctuation(script: str, boundaries: list[tuple[float, float, str]]) -> list[dict]:
    """Les repères de la voix Microsoft n'ont pas la ponctuation : on la reprend dans le texte."""
    flat = script.replace("’", "'")
    low = flat.lower()
    cur, words = 0, []
    for s, e, t in boundaries:
        t = t.replace("’", "'")
        i = low.find(t.lower(), cur)
        word = t
        if 0 <= i - cur <= 60:
            j = i + len(t)
            while j < len(flat) and not flat[j].isspace():
                j += 1
            k = j
            while k < len(flat) and flat[k] == " ":
                k += 1
            if k < len(flat) and flat[k] in "!?:;»":  # ponctuation française séparée par une espace
                j = k + 1
            word = script[i:j].strip()
            cur = j
        words.append({"w": word, "s": round(s, 3), "e": round(max(e, s + 0.05), 3)})
    return words


def _tts_edge(text: str, voice: str, out: Path) -> list[dict]:
    import asyncio

    import edge_tts

    marks: list[tuple[float, float, str]] = []

    async def run() -> None:
        comm = edge_tts.Communicate(text, VOICES.get(voice, VOICES["henri"]), rate="+6%", boundary="WordBoundary",
                                    connect_timeout=10, receive_timeout=60)
        with open(out, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 1e7
                    marks.append((s, s + chunk["duration"] / 1e7, chunk["text"]))

    # pas de stream_sync() : il se bloque pour toujours si la connexion échoue
    asyncio.run(asyncio.wait_for(run(), timeout=150))
    if out.stat().st_size < 2000 or not marks:
        raise RuntimeError("voix vide")
    return _attach_punctuation(text, marks)


def _tts_windows(text: str, voice: str, out: Path) -> None:
    import pyttsx3  # voix intégrées à Windows (hors ligne)

    eng = pyttsx3.init()
    want_male = voice in ("henri", "remy")
    voices = eng.getProperty("voices") or []
    fr = [v for v in voices if "fr" in (str(getattr(v, "languages", "")) + v.id + v.name).lower()]
    pick = None
    for v in fr:
        name = (v.name or "").lower()
        if want_male and ("paul" in name or "male" in name or "homme" in name):
            pick = v
        if not want_male and ("hortense" in name or "julie" in name or "female" in name):
            pick = v
    if pick or fr:
        eng.setProperty("voice", (pick or fr[0]).id)
    eng.setProperty("rate", 185)
    eng.save_to_file(text, str(out))
    eng.runAndWait()
    if not out.exists() or out.stat().st_size < 2000:
        raise RuntimeError("voix Windows vide")


def _tts_espeak(text: str, voice: str, out: Path) -> None:
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise RuntimeError("espeak absent")
    variant = "fr+m3" if voice in ("henri", "remy") else "fr+f3"
    res = media.run([exe, "-v", variant, "-s", "170", "-w", str(out), text], timeout=120)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError("espeak a échoué")


def estimate_words(script: str, total: float) -> list[dict]:
    """Minutage approximatif des mots (quand la voix ne donne pas de repères et que Whisper est absent)."""
    toks = script.split()
    weights = []
    for t in toks:
        w = len(t) + 2
        if t.endswith((".", "!", "?", "…")):
            w += 6
        elif t.endswith((",", ";", ":")):
            w += 3
        weights.append(w)
    scale = max(0.5, total - 0.2) / max(1, sum(weights))
    t, out = 0.08, []
    for tok, w in zip(toks, weights):
        speak = (len(tok) + 2) * scale
        out.append({"w": tok, "s": round(t, 3), "e": round(t + speak * 0.95, 3)})
        t += w * scale
    return out


def synthesize(script: str, voice: str, d: Path, progress, cancel) -> tuple[Path, list[dict], str]:
    """Renvoie (fichier audio, mots minutés, moteur utilisé)."""
    errors = []
    mp3 = d / "voix.mp3"
    try:
        progress(0.1, "Voix off (voix Microsoft gratuite)…")
        words = _tts_edge(script, voice, mp3)
        return mp3, words, "Microsoft"
    except Exception as exc:  # noqa: BLE001
        errors.append(f"voix Microsoft : {str(exc)[:80]}")
    wav = d / "voix.wav"
    for name, fn in (("Windows", _tts_windows), ("espeak", _tts_espeak)):
        if cancel.is_set():
            raise media.Cancelled()
        try:
            progress(0.2, f"Voix off ({name})…")
            fn(script, voice, wav)
            break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name} : {str(exc)[:60]}")
    else:
        raise RuntimeError("Impossible de créer la voix off. La voix gratuite de Microsoft a besoin d'Internet : "
                           "vérifie ta connexion et réessaie. (" + " ; ".join(errors) + ")")
    # repères des mots : Whisper si possible, sinon estimation
    progress(0.6, "Synchronisation des sous-titres…")
    total = media.probe(wav).duration
    try:
        from . import transcribe

        model = transcribe.local_model()
        if model is None:
            raise RuntimeError("aucun modèle de transcription téléchargé")
        a16 = d / "voix16.wav"
        media.extract_audio(wav, a16, cancel=cancel)
        tr = transcribe.transcribe(str(a16), model, "fr", lambda f, m: None, cancel)
        heard = tr["words"]
        n_script = len(script.split())
        last_end = heard[-1]["e"] if heard else 0
        if len(heard) >= 3 and 0.6 <= len(heard) / max(1, n_script) <= 1.6 and last_end <= total + 1:
            from .pipeline import realign

            words = realign(heard, script)  # ton texte exact, avec le minutage entendu
        else:
            words = estimate_words(script, total)
    except media.Cancelled:
        raise
    except Exception:  # noqa: BLE001
        words = estimate_words(script, total)
    return wav, words, name


# --------------------------------------------------------------------------------------------
# 3. Fond : dégradé animé (toujours disponible) ou vidéos Pexels
# --------------------------------------------------------------------------------------------
def _ffmpeg_writer(path: Path) -> subprocess.Popen:
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-r", str(FPS), str(path)]
    return media.popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def gradient_segment(path: Path, seconds: float, palette, emoji: str, seed: int, cancel) -> None:
    import cv2

    from .render import _blend

    w, h = 270, 480
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    xs /= w
    ys /= h
    c1 = np.array(palette[0][::-1], dtype=np.float32)  # BGR
    c2 = np.array(palette[1][::-1], dtype=np.float32)
    base = np.array([30, 10, 12], dtype=np.float32)  # nuit violette (BGR)
    em = captions.render_emoji(emoji, 380) if emoji else None
    em_arr = np.asarray(em) if em is not None else None
    n = max(1, int(round(seconds * FPS)))
    proc = _ffmpeg_writer(path)
    try:
        assert proc.stdin is not None
        for k in range(n):
            if cancel.is_set():
                raise media.Cancelled()
            t = k / FPS
            ax, ay = 0.28 + 0.16 * math.sin(t * 0.55 + seed), 0.28 + 0.1 * math.cos(t * 0.45 + seed)
            bx, by = 0.76 + 0.12 * math.cos(t * 0.5 + seed * 2), 0.74 + 0.1 * math.sin(t * 0.62 + seed)
            d1 = (xs - ax) ** 2 + ((ys - ay) * 1.6) ** 2
            d2 = (xs - bx) ** 2 + ((ys - by) * 1.6) ** 2
            img = base[None, None, :] + c1 * np.exp(-d1 / 0.09)[..., None] * 0.95 + c2 * np.exp(-d2 / 0.11)[..., None] * 0.9
            sweep = 0.06 * np.clip(1 - np.abs((xs + ys * 0.6) - ((t * 0.18 + seed) % 2.2 - 0.3)) * 3, 0, 1)
            img = img * (1 + sweep[..., None])
            frame = cv2.resize(np.clip(img, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
            if em_arr is not None:
                age = t
                pop = 0.3 + 0.8 * min(1.0, age / 0.25) if age < 0.25 else 1.1 - 0.1 * min(1.0, (age - 0.25) / 0.15)
                y = H * 0.32 + 14 * math.sin(2 * math.pi * t / 2.6)
                _blend(frame, em_arr, W / 2, y, pop)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        proc.wait()
    except BaseException:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
        proc.wait()
        raise
    if proc.returncode != 0:
        raise RuntimeError("Le fond animé n'a pas pu être créé.")


def pexels_video(query: str, key: str, used: set) -> Path | None:
    """Télécharge une vidéo verticale libre de droits (Pexels) pour cette scène."""
    if not query.strip():
        return None
    r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                     params={"query": query, "orientation": "portrait", "size": "medium", "per_page": 8}, timeout=20)
    if r.status_code != 200:
        return None
    for vid in r.json().get("videos", []):
        if vid.get("id") in used:
            continue
        files = [f for f in vid.get("video_files", []) if (f.get("height") or 0) >= 1280 and
                 (f.get("width") or 0) < (f.get("height") or 0) and f.get("link")]
        if not files:
            continue
        best = min(files, key=lambda f: f.get("height") or 99999)
        cache = config.DATA / "stock"
        cache.mkdir(parents=True, exist_ok=True)
        dst = cache / f"{vid['id']}_{best.get('id', 0)}.mp4"
        if not dst.exists():
            with requests.get(best["link"], stream=True, timeout=60) as dl:
                dl.raise_for_status()
                tmp = dst.with_suffix(".part")
                with open(tmp, "wb") as f:
                    for chunk in dl.iter_content(1 << 16):
                        f.write(chunk)
                tmp.replace(dst)
        used.add(vid.get("id"))
        return dst
    return None


def stock_segment(src: Path, path: Path, seconds: float, cancel) -> None:
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
          "eq=brightness=-0.05:saturation=1.08")
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-stream_loop", "-1", "-i", str(src),
            "-t", f"{seconds:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(FPS), str(path)]
    proc = media.popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    media._wait(proc, cancel)
    if proc.returncode != 0:
        raise RuntimeError("vidéo d'illustration illisible")


def plan_scenes(words: list[dict], ai_scenes: list[dict] | None, total: float) -> list[dict]:
    """Une scène par phrase (ou par scène du script IA), avec son début, sa fin, son emoji et ses mots-clés."""
    sentences = analysis.build_sentences(words)
    if not sentences:
        return [{"start": 0.0, "end": total, "emoji": "🔥", "recherche": ""}]
    # on regroupe les phrases très courtes pour éviter les fonds qui changent trop vite
    groups: list[list] = []
    for s in sentences:
        if groups and (s.end - groups[-1][0].start) < 2.2:
            groups[-1].append(s)
        else:
            groups.append([s])
    scenes = []
    for i, g in enumerate(groups):
        start = 0.0 if i == 0 else g[0].start
        text = " ".join(s.text for s in g)
        sc = {"start": start, "texte": text, "emoji": "", "recherche": ""}
        if ai_scenes:
            src = ai_scenes[min(len(ai_scenes) - 1, int(i * len(ai_scenes) / len(groups)))]
            sc["emoji"], sc["recherche"] = src.get("emoji", ""), src.get("recherche", "")
        if not sc["emoji"]:
            sc["emoji"] = next((e for e in (metadata.emoji_for(w) for w in text.split()) if e),
                               DEFAULT_EMOJIS[i % len(DEFAULT_EMOJIS)])
        if not sc["recherche"]:
            kws = metadata.keywords(text, metadata.full_counts(words), len(words), "fr", 2)
            sc["recherche"] = " ".join(kws)
        scenes.append(sc)
    for i, sc in enumerate(scenes):
        sc["end"] = scenes[i + 1]["start"] if i + 1 < len(scenes) else total
    return scenes


def build_background(scenes: list[dict], mode: str, d: Path, progress, cancel) -> tuple[Path, int]:
    key = config.load_settings().get("pexels_key", "") if mode == "stock" else ""
    segs, used, stock_ok = [], set(), 0
    for i, sc in enumerate(scenes):
        if cancel.is_set():
            raise media.Cancelled()
        dur = max(0.4, round((sc["end"] - sc["start"]) * FPS) / FPS)
        seg = d / f"fond_{i:02d}.mp4"
        done = False
        if key:
            try:
                progress(i / len(scenes), f"Vidéo d'illustration {i + 1} / {len(scenes)} : « {sc['recherche']} »")
                src = pexels_video(sc["recherche"], key, used)
                if src is not None:
                    stock_segment(src, seg, dur, cancel)
                    done = True
                    stock_ok += 1
            except media.Cancelled:
                raise
            except Exception:  # noqa: BLE001
                done = False
        if not done:
            progress(i / len(scenes), f"Fond animé {i + 1} / {len(scenes)}")
            gradient_segment(seg, dur, PALETTES[i % len(PALETTES)], sc["emoji"], i, cancel)
        segs.append(seg)
    lst = d / "fonds.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in segs), encoding="utf-8")
    out = d / "fond.mp4"
    res = media.run([media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                     "-i", str(lst), "-c", "copy", str(out)], timeout=600)
    if res.returncode != 0:
        raise RuntimeError("Assemblage du fond impossible : " + res.stderr.decode("utf-8", "replace")[-200:])
    for p in segs:
        p.unlink(missing_ok=True)
    lst.unlink(missing_ok=True)
    return out, stock_ok


# --------------------------------------------------------------------------------------------
# 4. Tout assembler
# --------------------------------------------------------------------------------------------
def process(jm, jid: str, job: dict, d: Path, opts: dict, rep, cancel: threading.Event) -> None:
    from . import pipeline

    src = job["source"]
    seconds = int(src.get("duree_visee") or 45)
    # 1. script
    rep.step("telechargement", 0.2, "Écriture du script…", force=True)
    sc = make_script(src.get("texte", ""), seconds)
    if sc.get("titre"):
        jm.update(jid, titre=str(sc["titre"])[:90])
    rep.step("telechargement", 1.0, "Script prêt" + (" (écrit par Gemini)" if sc["ia"] else ""), force=True)
    # 2. voix off
    audio, words, engine = synthesize(sc["script"], src.get("voix", "henri"), d,
                                      lambda f, m: rep.step("transcription", f, m), cancel)
    total = media.probe(audio).duration + 0.45
    rep.step("transcription", 1.0, f"Voix off prête ({engine})", force=True)
    if engine != "Microsoft":
        rep.note("La voix Microsoft (gratuite, plus naturelle) n'était pas disponible : une autre voix a été "
                 "utilisée. Vérifie ta connexion Internet pour retrouver la voix Microsoft.")
    # 3. fond
    scenes = plan_scenes(words, sc.get("scenes"), total)
    rep.step("analyse", 0.0, "Création du fond…", force=True)
    background, stock_ok = build_background(scenes, src.get("fond", "degrade"), d,
                                            lambda f, m: rep.step("analyse", f, m), cancel)
    if src.get("fond") == "stock" and stock_ok == 0:
        rep.note("Aucune vidéo d'illustration Pexels n'a pu être utilisée (clé absente ou pas d'Internet) : "
                 "le fond animé a été utilisé à la place. Ajoute ta clé Pexels gratuite dans Réglages.")
    source = d / "source.mp4"
    res = media.run([media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(background),
                     "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                     "-shortest", str(source)], timeout=600)
    background.unlink(missing_ok=True)
    if res.returncode != 0:
        raise RuntimeError("Assemblage voix + fond impossible : " + res.stderr.decode("utf-8", "replace")[-200:])
    with jm.lock:
        src["chemin"] = str(source)
    rep.step("analyse", 1.0, "Fond prêt", force=True)
    # 4. titre, description, hashtags + le clip unique
    sentences = analysis.build_sentences(words)
    text = " ".join(w["w"] for w in words)
    meta = metadata.build(sentences, 0, len(sentences) - 1, text, metadata.full_counts(words), len(words), "fr",
                          "", seed=3)
    if sc["ia"]:
        meta = pipeline._merge_ai(meta, {k: sc.get(k) for k in ("titre", "hook", "description", "hashtags")})
        meta["titres"] = [meta["titre"]] + [t for t in meta.get("titres", []) if t != meta["titre"]][:2]
    elif sentences:  # ton texte : la première phrase est l'accroche
        first = metadata.shorten(sentences[0].text, 11, 72)
        meta["titre"] = first
        meta["hook"] = metadata.shorten(sentences[0].text, 9, 60)
        meta["titres"] = [first] + [t for t in meta.get("titres", []) if t.lower() != first.lower()][:2]
    info = media.probe(source)
    clip = {
        "n": 1, "debut": 0.0, "fin": round(info.duration, 3), "duree": round(info.duration, 1), "debut_source": 0.0,
        "score": None, "details": {}, **meta, "texte": text, "mots": words, "etat": "attente", "progression": 0.0,
        "fichier": "clip_01.mp4", "miniature": "clip_01.jpg", "srt": "clip_01.srt", "couverture": "clip_01_couverture.jpg",
        "options": {"coupes": False, "emojis": False}, "note": "", "version": 1,
    }
    with jm.lock:
        job["clips"] = [clip]
        job["duree"] = round(info.duration, 1)
        job["langue"] = "fr"
    jm.save(job)
    # 5. montage : sous-titres, accroche, zooms, sons, musique, logo, couverture
    rep.step("rendu", 0.0, "Montage de la vidéo…", force=True)

    def prog(frac):
        clip["progression"] = round(frac, 3)
        rep.step("rendu", frac, f"Montage · {int(frac * 100)} %")

    pipeline.render_one(jm, jid, clip, str(source), info, 0.0, opts, None, {}, prog, cancel)
    if clip["etat"] != "pret":
        raise RuntimeError(clip.get("note") or "Le montage a échoué.")
