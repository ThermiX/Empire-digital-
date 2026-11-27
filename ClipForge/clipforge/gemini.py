"""Option : Gemini (offre gratuite) pour affiner le classement et écrire titres/descriptions.

L'application fonctionne entièrement sans clé. En cas d'erreur, on continue en mode local.
"""
from __future__ import annotations

import json
import re

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
FALLBACK_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash"]


def _models(preferred: str) -> list[str]:
    out = [preferred] if preferred else []
    return out + [m for m in FALLBACK_MODELS if m not in out]


def _call(key: str, model: str, prompt: str, timeout: float = 90) -> str:
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.6, "responseMimeType": "application/json"},
    }
    r = requests.post(API.format(model=model), params={"key": key}, json=body, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:200]}")
    data = r.json()
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _parse_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(json)?|```$", "", text, flags=re.MULTILINE).strip()
    return json.loads(text)


def test_key(key: str, model: str = "") -> tuple[bool, str]:
    for m in _models(model):
        try:
            _call(key, m, 'Réponds en JSON : {"ok": true}', timeout=30)
            return True, m
        except Exception as exc:  # noqa: BLE001
            err = str(exc)
            if "API_KEY_INVALID" in err or "API key not valid" in err:
                return False, "Clé API invalide."
            continue
    return False, "Gemini ne répond pas (clé invalide, quota atteint ou pas d'Internet)."


def rank_clips(key: str, model: str, items: list[dict], lang: str, video_title: str) -> dict[int, dict]:
    """items : [{'id', 'texte', 'duree'}]. Renvoie {id: {score, titre, hook, description, hashtags}}."""
    langue = "français" if lang.startswith("fr") else ("anglais" if lang.startswith("en") else lang)
    lines = []
    for it in items:
        txt = it["texte"]
        if len(txt) > 900:
            txt = txt[:900] + "…"
        lines.append(f'[{it["id"]}] ({it["duree"]:.0f} s) {txt}')
    prompt = f"""Tu es un expert des vidéos courtes virales (TikTok, Reels, Shorts).
Vidéo source : « {video_title} ».
Voici des extraits candidats (transcription). Pour CHAQUE extrait, donne :
- "score" : potentiel viral de 0 à 100 (accroche des 3 premières secondes, émotion, intérêt autonome sans contexte, chute) ;
- "titre" : titre court et accrocheur (max 70 caractères), en {langue} ;
- "hook" : phrase d'accroche à afficher à l'écran au début (max 8 mots), en {langue} ;
- "description" : 1 à 2 phrases pour la publication, avec 1 emoji, en {langue} ;
- "hashtags" : 5 à 7 hashtags pertinents (avec #).
Réponds UNIQUEMENT avec un tableau JSON : [{{"id": 0, "score": 80, "titre": "...", "hook": "...", "description": "...", "hashtags": ["#..."]}}]

Extraits :
""" + "\n\n".join(lines)
    last_err = None
    for m in _models(model):
        try:
            data = _parse_json(_call(key, m, prompt))
            if isinstance(data, dict):
                data = data.get("clips") or data.get("extraits") or list(data.values())[0]
            out: dict[int, dict] = {}
            for row in data:
                try:
                    out[int(row["id"])] = row
                except (KeyError, TypeError, ValueError):
                    continue
            if out:
                return out
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            continue
    raise RuntimeError(str(last_err) if last_err else "Réponse Gemini vide")
