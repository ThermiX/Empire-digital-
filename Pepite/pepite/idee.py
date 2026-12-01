"""Vidéo d'une idée : texte -> voix off -> fond animé avec transitions -> sous-titres et montage de Pépite.

Tout est gratuit :
- le texte : le tien (40 mots ou plus), ou écrit par Gemini à partir d'une simple idée (clé Google gratuite) ;
- la voix : les voix Microsoft gratuites (avec Internet), sinon les voix de Windows ;
- le fond : des fonds animés créés par Pépite, ou des vidéos libres de droits Pexels (clé gratuite),
  avec un mouvement de caméra doux et une transition à chaque changement de scène.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import threading
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

from . import config, gemini, media, metadata, scoring

FPS = config.FPS
W, H = config.OUT_W, config.OUT_H
VOICES = {  # id -> (voix Microsoft, nom affiché, type)
    "henri": ("fr-FR-HenriNeural", "Henri", "homme"),
    "denise": ("fr-FR-DeniseNeural", "Denise", "femme"),
    "remy": ("fr-FR-RemyMultilingualNeural", "Rémy", "homme"),
    "vivienne": ("fr-FR-VivienneMultilingualNeural", "Vivienne", "femme"),
}
DUREES = (30, 45, 60)
FONDS = {"anime": "Fonds animés", "stock": "Vidéos d'illustration"}
# palettes chaudes et quelques froides pour varier les scènes (RGB) ; jamais de violet
PALETTES = [((245, 185, 33), (196, 84, 36)), ((60, 150, 140), (18, 52, 50)), ((236, 128, 64), (122, 44, 30)),
            ((242, 206, 128), (150, 82, 30)), ((80, 140, 200), (24, 40, 72)), ((214, 84, 64), (70, 24, 26))]
TRANSITIONS = ["fade", "smoothleft", "zoomin", "smoothup", "circleopen", "dissolve"]
XFADE = 0.4  # durée d'une transition (s)
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⌀-⏿⬀-⯿️‍⃣]+")


# --------------------------------------------------------------------------------------------
# 1. Le texte
# --------------------------------------------------------------------------------------------
def clean_text(text: str) -> str:
    text = EMOJI_RE.sub("", text or "")
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"#\w+", "", text)
    text = re.sub(r"[*_`>|~]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def needs_ai(text: str) -> bool:
    """Une idée courte doit être écrite par Gemini ; un texte de 40 mots ou plus est lu tel quel."""
    return len(clean_text(text).split()) < 40


def make_script(idea: str, seconds: int) -> dict:
    text = clean_text(idea)
    if not needs_ai(text):
        return {"script": text, "scenes": None, "ia": False}
    s = config.load_settings()
    if not s.get("gemini_key"):
        raise RuntimeError("Pour transformer une idée courte en vidéo, ajoute ta clé Gemini gratuite (bouton « Clé "
                           "Gemini » sous la zone de texte). Sinon, écris directement ton texte : 40 mots ou plus.")
    data = gemini.write_script(s["gemini_key"], s.get("gemini_model", ""), text, seconds)
    scenes = [{"texte": clean_text(str(sc.get("texte", ""))), "recherche": str(sc.get("recherche", ""))[:60]}
              for sc in data["scenes"]]
    scenes = [sc for sc in scenes if sc["texte"]]
    tags = [t if str(t).startswith("#") else "#" + str(t) for t in (data.get("hashtags") or []) if str(t).strip("#")]
    return {"script": " ".join(sc["texte"] for sc in scenes), "scenes": scenes, "ia": True,
            "titre": clean_text(str(data.get("titre") or "")), "description": clean_text(str(data.get("description") or "")),
            "hashtags": [t.replace(" ", "") for t in tags][:5]}


# --------------------------------------------------------------------------------------------
# 2. La voix off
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
        comm = edge_tts.Communicate(text, VOICES.get(voice, VOICES["henri"])[0], rate="+6%",
                                    boundary="WordBoundary", connect_timeout=10, receive_timeout=60)
        with open(out, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 1e7
                    marks.append((s, s + chunk["duration"] / 1e7, chunk["text"]))

    # pas de stream_sync() : il peut rester bloqué pour toujours si la connexion échoue
    asyncio.run(asyncio.wait_for(run(), timeout=150))
    if out.stat().st_size < 2000 or not marks:
        raise RuntimeError("voix vide")
    return _attach_punctuation(text, marks)


def _tts_windows(text: str, voice: str, out: Path) -> None:
    import pyttsx3  # voix intégrées à Windows, sans Internet

    eng = pyttsx3.init()
    male = VOICES.get(voice, VOICES["henri"])[2] == "homme"
    voices = eng.getProperty("voices") or []
    fr = [v for v in voices if "fr" in (str(getattr(v, "languages", "")) + v.id + v.name).lower()]
    pick = None
    for v in fr:
        name = (v.name or "").lower()
        if male and ("paul" in name or "male" in name):
            pick = v
        if not male and ("hortense" in name or "julie" in name or "female" in name):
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
    variant = "fr+m3" if VOICES.get(voice, VOICES["henri"])[2] == "homme" else "fr+f3"
    res = media.run([exe, "-v", variant, "-s", "170", "-w", str(out), text], timeout=180)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError("espeak a échoué")


def estimate_words(script: str, total: float) -> list[dict]:
    """Minutage approximatif des mots, quand la voix ne donne pas ses repères."""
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
    """Renvoie (fichier audio, mots minutés, voix utilisée)."""
    errors = []
    mp3 = d / "voix.mp3"
    try:
        progress(0.1, f"Voix off ({VOICES.get(voice, VOICES['henri'])[1]})…")
        return mp3, _tts_edge(script, voice, mp3), "Microsoft"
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
    progress(0.6, "Synchronisation des sous-titres…")
    total = media.probe(wav).duration
    words = estimate_words(script, total)
    try:  # Whisper (s'il est déjà téléchargé) donne le minutage exact de chaque mot
        from . import transcription as tr
        from .pipeline import realign

        model = tr.local_model()
        if model:
            a16 = d / "voix16.wav"
            media.extract_audio(wav, a16, cancel=cancel)
            heard = tr.transcribe(str(a16), model, "fr", lambda f, m: None, cancel)["words"]
            if len(heard) >= 3 and 0.6 <= len(heard) / max(1, len(script.split())) <= 1.6:
                words = realign(heard, script)
    except media.Cancelled:
        raise
    except Exception:  # noqa: BLE001
        pass
    return wav, words, name


# --------------------------------------------------------------------------------------------
# 3. Le fond : une scène par phrase, avec mouvement de caméra et transitions
# --------------------------------------------------------------------------------------------
def _writer(path: Path) -> subprocess.Popen:
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-r", str(FPS), str(path)]
    return media.popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def animated_segment(path: Path, seconds: float, palette, seed: int, cancel) -> None:
    """Fond animé : deux lumières qui dérivent, un léger balayage et un zoom lent (caméra)."""
    import cv2

    w, h = 270, 480
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    xs /= w
    ys /= h
    c1 = np.array(palette[0][::-1], dtype=np.float32)  # RGB -> BGR
    c2 = np.array(palette[1][::-1], dtype=np.float32)
    base = np.array([11, 13, 14], dtype=np.float32)    # noir chaud
    n = max(1, int(round(seconds * FPS)))
    rng = np.random.default_rng(seed)
    grain = rng.normal(0, 2.2, (h, w, 1)).astype(np.float32)
    proc = _writer(path)
    try:
        assert proc.stdin is not None
        for k in range(n):
            if cancel.is_set():
                raise media.Cancelled()
            t = k / FPS
            ax, ay = 0.3 + 0.18 * math.sin(t * 0.5 + seed), 0.3 + 0.1 * math.cos(t * 0.42 + seed)
            bx, by = 0.72 + 0.14 * math.cos(t * 0.46 + seed * 2), 0.72 + 0.1 * math.sin(t * 0.58 + seed)
            d1 = (xs - ax) ** 2 + ((ys - ay) * 1.6) ** 2
            d2 = (xs - bx) ** 2 + ((ys - by) * 1.6) ** 2
            img = base + c1 * np.exp(-d1 / 0.08)[..., None] * 0.85 + c2 * np.exp(-d2 / 0.12)[..., None] * 0.8
            sweep = 0.07 * np.clip(1 - np.abs((xs + ys * 0.6) - ((t * 0.16 + seed * 0.37) % 2.4 - 0.3)) * 3, 0, 1)
            img = img * (1 + sweep[..., None]) + grain
            frame = cv2.resize(np.clip(img, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC)
            z = 1.0 + 0.06 * (k / max(1, n - 1))  # zoom de caméra lent
            if z > 1.001:
                cw, ch = int(W / z), int(H / z)
                x0, y0 = (W - cw) // 2, (H - ch) // 2
                frame = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)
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
    """Une vidéo verticale libre de droits (Pexels) pour cette scène."""
    if not query.strip():
        return None
    url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "size": "medium", "per_page": 8})
    req = urllib.request.Request(url, headers={"Authorization": key})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))
    for vid in data.get("videos", []):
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
            tmp = dst.with_suffix(".part")
            with urllib.request.urlopen(best["link"], timeout=60) as dl, open(tmp, "wb") as f:
                shutil.copyfileobj(dl, f, 1 << 16)
            tmp.replace(dst)
        used.add(vid.get("id"))
        return dst
    return None


def stock_segment(src: Path, path: Path, seconds: float, cancel) -> None:
    """Vidéo d'illustration recadrée en 9:16, avec un zoom lent (effet de caméra)."""
    zoom = f"scale=w='trunc({W}*(1+0.08*t/{max(0.5, seconds):.3f})/2)*2':h=-2:eval=frame"
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{zoom},crop={W}:{H},fps={FPS},"
          "eq=brightness=-0.06:saturation=1.05,format=yuv420p")
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-stream_loop", "-1", "-i", str(src),
            "-t", f"{seconds:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-r", str(FPS), str(path)]
    proc = media.popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    media._wait(proc, cancel)
    if proc.returncode != 0:
        raise RuntimeError("vidéo d'illustration illisible")


def plan_scenes(words: list[dict], ai_scenes: list[dict] | None, total: float) -> list[dict]:
    """Une scène par phrase (au moins 2,2 s), avec ses mots-clés pour les vidéos d'illustration."""
    sentences = scoring.build_sentences(words)
    if not sentences:
        return [{"start": 0.0, "end": total, "recherche": ""}]
    groups: list[list] = []
    for s in sentences:
        if groups and (s.end - groups[-1][0].start) < 2.2:
            groups[-1].append(s)
        else:
            groups.append([s])
    counts = metadata.full_counts(words)
    scenes = []
    for i, g in enumerate(groups):
        text = " ".join(s.text for s in g)
        sc = {"start": 0.0 if i == 0 else g[0].start, "texte": text, "recherche": ""}
        if ai_scenes:
            sc["recherche"] = ai_scenes[min(len(ai_scenes) - 1, int(i * len(ai_scenes) / len(groups)))].get("recherche", "")
        if not sc["recherche"]:
            sc["recherche"] = " ".join(metadata.keywords(text, counts, len(words), "fr", 2))
        scenes.append(sc)
    for i, sc in enumerate(scenes):
        sc["end"] = scenes[i + 1]["start"] if i + 1 < len(scenes) else total
    return scenes


def build_background(scenes: list[dict], mode: str, d: Path, total: float, progress, cancel) -> tuple[Path, int]:
    """Assemble les scènes avec une transition à chaque changement (fondu, glissé, zoom…)."""
    key = config.load_settings().get("pexels_key", "") if mode == "stock" else ""
    segs, used, stock_ok = [], set(), 0
    n = len(scenes)
    for i, sc in enumerate(scenes):
        if cancel.is_set():
            raise media.Cancelled()
        # chaque morceau déborde un peu pour que la transition ait de l'image des deux côtés
        dur = max(0.6, sc["end"] - sc["start"]) + (XFADE if i < n - 1 else 0.3)
        seg = d / f"fond_{i:02d}.mp4"
        done = False
        if key:
            try:
                progress(i / n, f"Vidéo d'illustration {i + 1} / {n} : « {sc['recherche']} »")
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
            progress(i / n, f"Fond animé {i + 1} / {n}")
            animated_segment(seg, dur, PALETTES[i % len(PALETTES)], i, cancel)
        segs.append(seg)
    out = d / "fond.mp4"
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y"]
    for p in segs:
        args += ["-i", str(p)]
    # même base de temps pour tous les morceaux (sinon xfade refuse de les mélanger)
    parts = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={FPS},format=yuv420p[s{i}]" for i in range(n)]
    if n == 1:
        graph, last = parts[0], "[s0]"
    else:
        prev = "[s0]"
        for i in range(1, n):
            offset = max(0.05, scenes[i]["start"] - XFADE / 2)
            tr = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
            label = f"[x{i}]"
            parts.append(f"{prev}[s{i}]xfade=transition={tr}:duration={XFADE}:offset={offset:.3f}{label}")
            prev = label
        graph, last = ";".join(parts), prev
    args += ["-filter_complex", graph, "-map", last, "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)]
    proc = media.popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = media._wait(proc, cancel)
    for p in segs:
        p.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError("Assemblage du fond impossible : " + err[-200:])
    return out, stock_ok


# --------------------------------------------------------------------------------------------
# 4. Tout assembler
# --------------------------------------------------------------------------------------------
def process(jm, jid: str, job: dict, d: Path, rep, cancel: threading.Event) -> None:
    src = job["source"]
    seconds = int(src.get("duree_visee") or 45)
    rep.step("telechargement", 0.2, "Écriture du texte…", force=True)
    sc = make_script(src.get("texte", ""), seconds)
    if sc.get("titre"):
        jm.update(jid, titre=sc["titre"][:90])
    rep.step("telechargement", 1.0, "Texte prêt" + (" (écrit par Gemini)" if sc["ia"] else ""), force=True)

    audio, words, engine = synthesize(sc["script"], src.get("voix", "henri"), d,
                                      lambda f, m: rep.step("transcription", f, m), cancel)
    total = round(media.probe(audio).duration + 0.5, 2)
    rep.step("transcription", 1.0, f"Voix off prête ({engine})", force=True)
    if engine != "Microsoft":
        rep.note("La voix Microsoft (gratuite, plus naturelle) n'était pas disponible : une autre voix a été utilisée. "
                 "Vérifie ta connexion Internet pour la retrouver.")

    scenes = plan_scenes(words, sc.get("scenes"), total)
    rep.step("analyse", 0.0, "Création du fond et des transitions…", force=True)
    background, stock_ok = build_background(scenes, src.get("fond", "anime"), d, total,
                                            lambda f, m: rep.step("analyse", f * 0.9, m), cancel)
    if src.get("fond") == "stock" and stock_ok == 0:
        rep.note("Aucune vidéo d'illustration n'a pu être utilisée (clé Pexels absente ou pas d'Internet) : "
                 "les fonds animés ont été utilisés à la place.")
    source = d / "source.mp4"
    res = media.run([media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(background),
                     "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", "apad",
                     "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", str(source)], timeout=600)
    background.unlink(missing_ok=True)
    if res.returncode != 0:
        raise RuntimeError("Assemblage voix + fond impossible : " + res.stderr.decode("utf-8", "replace")[-200:])
    info = media.probe(source)
    media.thumbnail(source, min(1.5, info.duration / 2), d / "miniature.jpg", 480)
    media.thumbnail(source, min(1.5, info.duration / 2), d / "clip_01.jpg", 180)

    # une seule vidéo : titre d'accroche, description, hashtags
    sentences = scoring.build_sentences(words)
    text = " ".join(w["w"] for w in words)
    meta = metadata.clip_meta(sentences, 0, max(0, len(sentences) - 1), text, metadata.full_counts(words),
                              len(words), "fr", "")
    if sc["ia"]:
        if sc.get("titre"):
            meta["accroche"] = " ".join(sc["titre"].split()[:8])
        if sc.get("description"):
            meta["description"] = sc["description"]
        if sc.get("hashtags"):
            meta["hashtags"] = sc["hashtags"]
    base = job.get("options") or config.load_settings()["clip"]
    # sans visage à l'image : sous-titres au milieu et plus gros, comme les vidéos « faceless »
    opts = config.clean_clip({**base, "format": "visage", "jump_cuts": False, "position": "milieu",
                              "taille": max(int(base.get("taille", 78)), 92)})
    clip = {
        "n": 1, "nom": "Ma vidéo", "coche": True, "debut": 0.0, "fin": round(info.duration, 3), "score": None,
        "details": {}, "raisons": ["vidéo d'une idée"], "premiere_phrase": metadata.shorten(text, 22, 140),
        "texte": text, "mots": words, "accroche": meta["accroche"], "description": meta["description"],
        "hashtags": meta["hashtags"], "options": opts, "miniature": "clip_01.jpg", "visage_x": 0.5,
        "export": {"etat": "", "progression": 0.0, "fichier": "", "erreur": ""},
        "apercu": {"etat": "", "fichier": "", "version": 0},
    }
    (d / "transcription.json").write_text(json.dumps({"language": "fr", "words": words}, ensure_ascii=False),
                                          encoding="utf-8")
    with jm.lock:
        src["chemin"] = str(source)
        job["clips"] = [clip]
        job["energie"] = []
    jm.update(jid, force=True, duree=round(info.duration, 1), largeur=info.width, hauteur=info.height, langue="fr",
              etat="termine", etape="", progression=1.0, message="Vidéo prête : montage en cours")
    jm.export(jid, [1])
