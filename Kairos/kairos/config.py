"""Chemins, réglages par défaut et sauvegarde des préférences."""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("KAIROS_DATA", ROOT / "data"))
PROJECTS = DATA / "projets"
MODELS = ROOT / "models"
WHISPER_MODELS = MODELS / "whisper"
FONTS = ROOT / "assets" / "fonts"
BIN = ROOT / "bin"
WEB = ROOT / "web"
SETTINGS_FILE = DATA / "reglages.json"
MEDIAS = DATA / "medias"  # ta musique de fond et ton logo

IS_WINDOWS = sys.platform.startswith("win")
DEFAULT_PORT = int(os.environ.get("KAIROS_PORT", "8765"))

OUT_W, OUT_H = 1080, 1920

# Options d'un projet. Le frontend envoie ces clés, toutes optionnelles.
DEFAULT_OPTIONS: dict = {
    "nb_clips": 7,            # 7 à 30
    "duree": 45,              # durée visée en secondes (15 à 90)
    "recadrage": "visage",    # visage | flou | split | centre
    "facecam": "auto",        # auto | haut-gauche | haut-droite | bas-gauche | bas-droite
    "split_ratio": 0.6,       # part de l'écran pour le contenu (mode split)
    "style": "impact",        # style des sous-titres
    "couleur": "",            # couleur du mot actif (vide = couleur du style)
    "taille": "m",            # s | m | l
    "position": "auto",       # auto | haut | milieu | bas
    "mots_par_ligne": 3,      # 1 à 4
    "majuscules": True,
    "emojis": True,
    "hook_ecran": True,       # titre d'accroche affiché au début du clip
    "barre_progression": False,
    "modele": "equilibre",    # rapide | equilibre | precis
    "langue": "auto",
    "qualite": "1080",        # 720 | 1080 | 1440 | max
    "fps": 30,                # 30 | 60
    "debut": "",              # plage à analyser (optionnel) "hh:mm:ss"
    "fin": "",
    "gemini": True,           # utilisé seulement si une clé est enregistrée
    "coupes": True,           # couper les blancs et les « euh »
    "zooms": True,            # zooms dynamiques sur les mots forts et aux coupes
    "sons": True,             # effets sonores (whoosh, pop)
    "musique": True,          # musique de fond (si un fichier est ajouté dans Réglages)
    "logo": True,             # logo en filigrane (si un logo est ajouté dans Réglages)
    "logo_position": "haut-droite",
    "seulement_video": False,  # télécharger la vidéo sans faire les clips
}

DEFAULT_SETTINGS: dict = {
    "gemini_key": "",
    "gemini_model": "",
    "cookies_navigateur": "",  # "" | firefox | edge | chrome | brave | opera
    "pexels_key": "",          # optionnel : vidéos d'illustration gratuites (pexels.com/api)
    "options": dict(DEFAULT_OPTIONS),
    "token": "",
}

_lock = threading.Lock()


def ensure_dirs() -> None:
    for d in (DATA, PROJECTS, MODELS, WHISPER_MODELS, BIN, MEDIAS):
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
        settings = {**DEFAULT_SETTINGS, **data}
        settings["options"] = {**DEFAULT_OPTIONS, **(data.get("options") or {})}
        if not settings.get("token"):
            settings["token"] = secrets.token_urlsafe(12)
            _write(settings)
        return settings


def save_settings(patch: dict) -> dict:
    current = load_settings()
    with _lock:
        for key, value in patch.items():
            if key == "options" and isinstance(value, dict):
                current["options"] = clean_options({**current["options"], **value})
            elif key in DEFAULT_SETTINGS and key != "token":
                current[key] = value
        _write(current)
        return current


def _write(settings: dict) -> None:
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def _as_int(value, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(float(value))))
    except (TypeError, ValueError):
        return default


def clean_options(raw: dict | None) -> dict:
    """Valide les options envoyées par l'interface (valeurs hors limites corrigées)."""
    o = {**DEFAULT_OPTIONS, **(raw or {})}
    o["nb_clips"] = _as_int(o["nb_clips"], 7, 7, 30)
    o["duree"] = _as_int(o["duree"], 45, 15, 90)
    o["mots_par_ligne"] = _as_int(o["mots_par_ligne"], 3, 1, 4)
    o["fps"] = 60 if str(o.get("fps")) == "60" else 30
    if o["recadrage"] not in ("visage", "flou", "split", "centre"):
        o["recadrage"] = "visage"
    if o["facecam"] not in ("auto", "haut-gauche", "haut-droite", "bas-gauche", "bas-droite"):
        o["facecam"] = "auto"
    try:
        o["split_ratio"] = max(0.4, min(0.7, float(o["split_ratio"])))
    except (TypeError, ValueError):
        o["split_ratio"] = 0.6
    if o["taille"] not in ("s", "m", "l"):
        o["taille"] = "m"
    if o["position"] not in ("auto", "haut", "milieu", "bas"):
        o["position"] = "auto"
    if o["modele"] not in ("rapide", "equilibre", "precis"):
        o["modele"] = "equilibre"
    if str(o["qualite"]) not in ("720", "1080", "1440", "max"):
        o["qualite"] = "1080"
    o["qualite"] = str(o["qualite"])
    for key in ("majuscules", "emojis", "hook_ecran", "barre_progression", "gemini", "coupes", "zooms", "sons",
                "musique", "logo", "seulement_video"):
        o[key] = bool(o[key])
    if o["logo_position"] not in ("haut-gauche", "haut-droite", "bas-gauche", "bas-droite"):
        o["logo_position"] = "haut-droite"
    couleur = str(o.get("couleur") or "").strip()
    o["couleur"] = couleur if (len(couleur) == 7 and couleur.startswith("#")) else ""
    o["langue"] = str(o.get("langue") or "auto").strip().lower()[:5] or "auto"
    o["debut"] = str(o.get("debut") or "").strip()[:12]
    o["fin"] = str(o.get("fin") or "").strip()[:12]
    from .captions import STYLES  # import tardif : évite une boucle d'import
    if o["style"] not in STYLES:
        o["style"] = "impact"
    return o


MUSIC_EXT = (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac")


def music_file() -> Path | None:
    for ext in MUSIC_EXT:
        p = MEDIAS / f"musique{ext}"
        if p.exists():
            return p
    return None


def logo_file() -> Path | None:
    p = MEDIAS / "logo.png"
    return p if p.exists() else None


def parse_timecode(text: str) -> float | None:
    """'1:02:03', '62:03', '3723' ou '45s' -> secondes."""
    text = (text or "").strip().lower().replace("s", "")
    if not text:
        return None
    try:
        parts = [float(p) for p in text.replace("h", ":").replace("m", ":").split(":") if p != ""]
    except ValueError:
        return None
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total if total >= 0 else None
