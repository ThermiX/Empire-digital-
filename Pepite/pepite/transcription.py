"""Transcription mot par mot avec faster-whisper (CPU ou carte NVIDIA), avec cache sur le disque."""
from __future__ import annotations

import gc
import re
import threading
import time
from pathlib import Path
from typing import Callable

from . import config, hardware, media

MODELS = {"small": "small", "medium": "medium"}
MODEL_LABELS = {"small": "Rapide (small)", "medium": "Précis (medium)"}

_model_lock = threading.Lock()
_loaded: dict = {"key": None, "model": None}


def local_model() -> str | None:
    """Un modèle déjà téléchargé (pour ne jamais attendre un téléchargement au milieu d'un travail)."""
    folder = config.WHISPER_MODELS
    if not folder.exists():
        return None
    names = [p.name for p in folder.iterdir() if (p / "snapshots").exists()]
    for key in ("small", "medium"):
        if any(n.endswith("-" + key) for n in names):
            return key
    return None


def _load(name: str, progress: Callable[[float, str], None]):
    from faster_whisper import WhisperModel

    with _model_lock:
        use_cuda = hardware.cuda_for_whisper()
        key = (name, use_cuda)
        if _loaded["key"] == key:
            return _loaded["model"], use_cuda
        _loaded["model"] = None
        gc.collect()
        progress(0.0, "Chargement du modèle de transcription (téléchargé une seule fois)…")
        model = None
        if use_cuda:
            try:
                model = WhisperModel(name, device="cuda", compute_type="float16",
                                     download_root=str(config.WHISPER_MODELS))
            except Exception:
                hardware.disable_cuda()
                use_cuda = False
        if model is None:
            try:
                model = WhisperModel(name, device="cpu", compute_type="int8",
                                     cpu_threads=0, download_root=str(config.WHISPER_MODELS))
            except Exception as exc:
                raise RuntimeError(
                    "Impossible de charger le modèle de transcription. Au premier lancement il faut Internet "
                    "pour le télécharger (environ 150 Mo à 1,6 Go). Détail : " + str(exc)[:200]) from exc
        _loaded.update(key=(name, use_cuda), model=model)
        return model, use_cuda


def transcribe(audio_path: str, model_key: str, language: str, progress: Callable[[float, str], None],
               cancel: threading.Event) -> dict:
    name = MODELS.get(model_key, "small")
    duration = media.wav_duration(audio_path)
    lang = None if language in ("", "auto") else language
    model, use_cuda = _load(name, progress)
    try:
        return _run(model, audio_path, duration, lang, model_key, use_cuda, progress, cancel)
    except media.Cancelled:
        raise
    except Exception as exc:
        # Les DLL CUDA manquantes n'apparaissent souvent qu'ici : on repasse sur le processeur.
        if use_cuda and _looks_like_cuda_error(exc):
            hardware.disable_cuda()
            model, use_cuda = _load(name, progress)
            return _run(model, audio_path, duration, lang, model_key, use_cuda, progress, cancel)
        raise


def _looks_like_cuda_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(k in text for k in ("cuda", "cublas", "cudnn", "dll", "gpu", "out of memory"))


def _run(model, audio_path, duration, lang, model_key, use_cuda, progress, cancel) -> dict:
    where = "carte graphique" if use_cuda else "processeur"
    progress(0.01, f"Transcription en cours ({where})…")
    segments, info = model.transcribe(
        audio_path,
        language=lang,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        beam_size=5 if model_key == "medium" else 2,
        condition_on_previous_text=False,
        temperature=[0.0, 0.2, 0.4, 0.6],
    )
    words: list[dict] = []
    t_start = time.time()
    for seg in segments:
        if cancel.is_set():
            raise media.Cancelled()
        for w in seg.words or []:
            text = (w.word or "").strip()
            if not text:
                continue
            start, end = float(w.start), float(w.end)
            if end <= start:
                end = start + 0.08
            words.append({"w": text, "s": round(start, 3), "e": round(end, 3),
                          "p": round(float(w.probability or 0), 3)})
        if duration > 0:
            pct = min(0.99, seg.end / duration)
            spent = time.time() - t_start
            left = spent / pct * (1 - pct) if pct > 0.02 else None
            eta = f" · encore {media.fmt_time(left)}" if left is not None else ""
            progress(pct, f"Transcription ({where}) · {int(pct * 100)} %{eta}")
    words = clean_words(words)
    from .soustitres import merge_punctuation
    words = merge_punctuation(words)
    progress(1.0, "Transcription terminée")
    return {
        "language": info.language,
        "language_probability": round(float(info.language_probability or 0), 3),
        "duration": duration,
        "words": words,
        "model": model_key,
    }


_REPEAT_RE = re.compile(r"[^\w']+", re.UNICODE)


def clean_words(words: list[dict]) -> list[dict]:
    """Supprime les hallucinations classiques (mot répété en boucle) et garde l'ordre chronologique."""
    words.sort(key=lambda w: w["s"])
    out: list[dict] = []
    run_word, run_len = None, 0
    for w in words:
        key = _REPEAT_RE.sub("", w["w"].lower())
        if key and key == run_word:
            run_len += 1
        else:
            run_word, run_len = key, 1
        if run_len > 4:  # « merci merci merci merci merci… » : hallucination
            continue
        if out and w["s"] < out[-1]["s"]:
            w["s"] = out[-1]["s"]
        out.append(w)
    return out


# --------------------------------------------------------------------------------------------
# Cache : une vidéo n'est jamais transcrite deux fois
# --------------------------------------------------------------------------------------------
def fingerprint(path: str | Path) -> str:
    """Empreinte rapide d'un fichier : taille + début + milieu + fin (pas besoin de tout lire)."""
    import hashlib

    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha1(str(size).encode())
    with open(p, "rb") as f:
        for pos in (0, size // 2, max(0, size - 1_048_576)):
            f.seek(pos)
            h.update(f.read(1_048_576))
    return h.hexdigest()[:20]


def _cache_name(model_key: str, language: str) -> str:
    return f"{MODELS.get(model_key, 'small')}_{language or 'auto'}"


def side_file(video: str | Path) -> Path:
    v = Path(video)
    return v.with_name(v.stem + ".pepite.json")


def load_cached(video: str | Path, fp: str, model_key: str, language: str) -> dict | None:
    import json

    key = _cache_name(model_key, language)
    for f in (side_file(video), config.CACHE / f"{fp}.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("empreinte") == fp and key in data.get("transcriptions", {}):
            return data["transcriptions"][key]
    return None


def save_cached(video: str | Path, fp: str, model_key: str, language: str, result: dict) -> None:
    """Enregistre la transcription en .json à côté de la vidéo (et dans le cache de Pépite)."""
    import json

    key = _cache_name(model_key, language)
    for f in (side_file(video), config.CACHE / f"{fp}.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            if data.get("empreinte") != fp:
                data = {"empreinte": fp, "video": Path(video).name, "transcriptions": {}}
            data["transcriptions"][key] = result
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(f)
        except OSError:
            continue  # dossier en lecture seule : le cache de Pépite suffit
