"""Chemins, réglages par défaut et sauvegarde des préférences (settings.json)."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # dossier Pépite
DATA = Path(os.environ.get("PEPITE_DATA", ROOT / "data"))
PROJECTS = DATA / "projets"
CACHE = DATA / "cache"                                  # transcriptions déjà faites
TMP = ROOT / "tmp"                                      # fichiers .ass (chemin court, sans accents)
MODELS = ROOT / "models"
WHISPER_MODELS = MODELS / "whisper"
FONTS = ROOT / "fonts"
GAMEPLAY = ROOT / "gameplay"
MUSIQUE = ROOT / "musique"
SORTIES = Path(os.environ.get("PEPITE_SORTIES", ROOT / "sorties"))
LOGS = ROOT / "logs"
BIN = ROOT / "bin"
WEB = ROOT / "web"
SETTINGS_FILE = ROOT / "settings.json"

IS_WINDOWS = sys.platform.startswith("win")
DEFAULT_PORT = int(os.environ.get("PEPITE_PORT", "8765"))
OUT_W, OUT_H = 1080, 1920
FPS = 30
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")
MUSIC_EXT = (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac")

# Réglages d'un clip (chaque clip garde les siens ; les derniers utilisés deviennent ceux par défaut)
DEFAULT_CLIP: dict = {
    # Format
    "format": "visage",          # visage | split | flou
    "split_ratio": "60/40",      # 50/50 | 60/40 (personne en haut / gameplay en bas)
    "split_ligne": True,         # fine ligne de séparation
    "flou_zoom": 100,            # 100 à 130 % (vidéo de devant, mode fond flou)
    # Sous-titres
    "style": "karaoke",
    "police": "montserrat",
    "taille": 78,
    "couleur_texte": "#FFFFFF",
    "couleur_active": "#FFD400",
    "contour": 6,
    "position": "bas",
    "mots_karaoke": 4,
    # Bonus
    "accroche": True,            # titre en haut pendant 3 s
    "jump_cuts": True,           # supprime les blancs de plus de 0,6 s
    "zoom_punch": True,          # 100 % -> 108 % sur les mots forts
    "barre_progression": False,
    "credit_afficher": False,
    "musique": "",               # nom d'un fichier du dossier musique/ ("" = pas de musique)
    "musique_volume": 12,        # % (la musique baisse toute seule quand la personne parle)
}

# Réglages d'analyse (pour toute la vidéo)
DEFAULT_ANALYSE: dict = {
    "modele": "small",           # small (rapide) | medium (précis)
    "langue": "auto",            # auto | fr
    "duree_min": 25,             # secondes
    "duree_max": 60,
    "nb_clips": 10,
}

DEFAULT_SETTINGS: dict = {
    "clip": dict(DEFAULT_CLIP),
    "analyse": dict(DEFAULT_ANALYSE),
    "favori": None,              # « style favori » enregistré (réglages de sous-titres)
    "credit": "",                # dernier crédit créateur utilisé
    "cookies_navigateur": "",    # "" | firefox | edge | chrome : si YouTube demande une connexion
    "gemini_key": "",            # facultatif : clé gratuite Google (une idée courte devient un texte)
    "gemini_model": "",
    "pexels_key": "",            # facultatif : clé gratuite Pexels (vidéos d'illustration)
    "token": "",                 # clé d'accès du téléphone (dans le QR code)
}

SUB_KEYS = ("style", "police", "taille", "couleur_texte", "couleur_active", "contour", "position", "mots_karaoke")

_lock = threading.Lock()


def ensure_dirs() -> None:
    for d in (DATA, PROJECTS, CACHE, TMP, MODELS, WHISPER_MODELS, GAMEPLAY, MUSIQUE, SORTIES, LOGS, BIN):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict:
    ensure_dirs()
    with _lock:
        data: dict = {}
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        s = {**DEFAULT_SETTINGS, **data}
        s["clip"] = clean_clip({**DEFAULT_CLIP, **(data.get("clip") or {})})
        s["analyse"] = clean_analyse({**DEFAULT_ANALYSE, **(data.get("analyse") or {})})
        if not s.get("token"):
            import secrets

            s["token"] = secrets.token_urlsafe(12)
            _write(s)
        return s


def _write(settings: dict) -> None:
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def save_settings(patch: dict) -> dict:
    current = load_settings()
    with _lock:
        if isinstance(patch.get("clip"), dict):
            current["clip"] = clean_clip({**current["clip"], **patch["clip"]})
        if isinstance(patch.get("analyse"), dict):
            current["analyse"] = clean_analyse({**current["analyse"], **patch["analyse"]})
        if "favori" in patch:
            fav = patch["favori"]
            current["favori"] = ({k: v for k, v in clean_clip({**DEFAULT_CLIP, **fav}).items() if k in SUB_KEYS}
                                 if isinstance(fav, dict) else None)
        if isinstance(patch.get("credit"), str):
            current["credit"] = clean_credit(patch["credit"])
        for k in ("gemini_key", "gemini_model", "pexels_key"):
            if isinstance(patch.get(k), str):
                current[k] = patch[k].strip()[:200]
        if patch.get("cookies_navigateur") in ("", "firefox", "edge", "chrome", "brave", "opera"):
            current["cookies_navigateur"] = patch["cookies_navigateur"]
        _write(current)
        return current


def _num(value, default, lo, hi, cast=int):
    try:
        return max(lo, min(hi, cast(float(value))))
    except (TypeError, ValueError):
        return default


def clean_clip(raw: dict | None) -> dict:
    from . import soustitres  # import tardif : évite une boucle

    o = {**DEFAULT_CLIP, **{k: v for k, v in (raw or {}).items() if k in DEFAULT_CLIP}}
    if o["format"] not in ("visage", "split", "flou"):
        o["format"] = "visage"
    if o["split_ratio"] not in ("50/50", "60/40"):
        o["split_ratio"] = "60/40"
    o["flou_zoom"] = _num(o["flou_zoom"], 100, 100, 130)
    o.update(soustitres.options(o))
    for k in ("split_ligne", "accroche", "jump_cuts", "zoom_punch", "barre_progression", "credit_afficher"):
        o[k] = bool(o[k])
    o["musique_volume"] = _num(o["musique_volume"], 12, 0, 60)
    name = str(o.get("musique") or "")
    o["musique"] = name if name and (MUSIQUE / name).is_file() else ""
    return o


def clean_analyse(raw: dict | None) -> dict:
    o = {**DEFAULT_ANALYSE, **{k: v for k, v in (raw or {}).items() if k in DEFAULT_ANALYSE}}
    if o["modele"] not in ("small", "medium"):
        o["modele"] = "small"
    o["langue"] = "fr" if o["langue"] == "fr" else "auto"
    o["duree_min"] = _num(o["duree_min"], 25, 10, 120)
    o["duree_max"] = _num(o["duree_max"], 60, 15, 180)
    if o["duree_max"] < o["duree_min"] + 5:
        o["duree_max"] = o["duree_min"] + 5
    o["nb_clips"] = _num(o["nb_clips"], 10, 3, 20)
    return o


def clean_credit(text: str) -> str:
    text = " ".join(str(text or "").split())[:40]
    if text and not text.startswith("@"):
        text = "@" + text.lstrip("@")
    return text


def music_files() -> list[str]:
    if not MUSIQUE.exists():
        return []
    return sorted(p.name for p in MUSIQUE.iterdir() if p.suffix.lower() in MUSIC_EXT)


def gameplay_files() -> list[Path]:
    if not GAMEPLAY.exists():
        return []
    return sorted(p for p in GAMEPLAY.iterdir() if p.suffix.lower() in VIDEO_EXT)
