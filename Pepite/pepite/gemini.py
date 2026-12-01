"""Facultatif : Gemini (clé gratuite de Google) écrit le texte d'une vidéo à partir d'une simple idée.

Sans clé, Pépite marche quand même : tu écris ton texte toi-même (40 mots ou plus).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash"]


def _models(preferred: str) -> list[str]:
    out = [preferred] if preferred else []
    return out + [m for m in MODELS if m not in out]


def _call(key: str, model: str, prompt: str, timeout: float = 90) -> str:
    body = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }).encode("utf-8")
    url = API.format(model=model) + "?" + urllib.parse.urlencode({"key": key})
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Gemini {exc.code} : {exc.read().decode('utf-8', 'replace')[:200]}") from exc
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _parse_json(text: str):
    text = re.sub(r"^```(json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    return json.loads(text)


def test_key(key: str, model: str = "") -> tuple[bool, str]:
    """(True, modèle qui répond) ou (False, explication en français)."""
    last = ""
    for m in _models(model):
        try:
            _call(key, m, 'Réponds en JSON : {"ok": true}', timeout=30)
            return True, m
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            if "API_KEY_INVALID" in last or "API key not valid" in last:
                return False, "Cette clé n'est pas valide. Copie-la de nouveau depuis Google AI Studio."
    if "urlopen error" in last or "timed out" in last.lower():
        return False, "Gemini ne répond pas : vérifie ta connexion Internet."
    return False, "Gemini ne répond pas (clé refusée ou quota gratuit atteint pour aujourd'hui)."


def write_script(key: str, model: str, idea: str, seconds: int) -> dict:
    """Texte de voix off découpé en scènes, avec un titre d'accroche, une description et des hashtags."""
    words = int(seconds * 2.5)
    prompt = f"""Tu écris des vidéos courtes pour TikTok, Reels et Shorts.
Idée de la vidéo : « {idea} »
Écris le texte de la voix off en français, environ {words} mots ({seconds} secondes), en tutoyant.
Règles : la première phrase accroche très fort (question, chiffre ou affirmation surprenante) ; des phrases courtes ;
du concret ; un rythme rapide ; la dernière phrase invite à s'abonner ou à commenter.
Pas d'emoji, pas de hashtag dans le texte de la voix.
Découpe le texte en scènes (une ou deux phrases par scène). Pour chaque scène :
- "texte" : les phrases exactes de la scène ;
- "recherche" : 2 ou 3 mots-clés EN ANGLAIS pour trouver une vidéo d'illustration (exemple : "money wallet cash").
Réponds UNIQUEMENT en JSON :
{{"titre": "accroche de 8 mots maximum", "scenes": [{{"texte": "...", "recherche": "..."}}],
"description": "une phrase courte, sans emoji", "hashtags": ["#...", "#...", "#...", "#...", "#..."]}}"""
    last = None
    for m in _models(model):
        try:
            data = _parse_json(_call(key, m, prompt, timeout=120))
            scenes = [s for s in data.get("scenes", []) if isinstance(s, dict) and str(s.get("texte", "")).strip()]
            if scenes:
                data["scenes"] = scenes
                return data
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError("Gemini n'a pas pu écrire le texte" + (f" ({str(last)[:120]})" if last else "") +
                       ". Vérifie ta clé Gemini, ou écris directement ton texte (40 mots ou plus).")
