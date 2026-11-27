"""Analyse de la vidéo : énergie audio, rires, cris, phrases fortes, débit, changements de scène."""
from __future__ import annotations

import math
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import media

BIN = 0.5  # résolution de la timeline, en secondes


# --------------------------------------------------------------------------------------------
# Lexiques (français + anglais). Tout est comparé sans accents et en minuscules.
# --------------------------------------------------------------------------------------------
def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def norm(text: str) -> str:
    return strip_accents(text.lower()).replace("’", "'")


HOOK_PHRASES = [
    # français
    "le secret", "personne ne", "personne n'", "la verite", "voici", "voila pourquoi", "arrete", "arretez",
    "si tu", "si vous", "imagine", "tu savais", "vous saviez", "la raison", "le probleme", "le pire",
    "le meilleur", "la meilleure", "jamais", "la plupart des gens", "tout le monde", "erreur", "attention",
    "je vais te", "je vais vous", "laisse-moi", "ecoute", "ecoutez", "regarde", "regardez", "c'est fou",
    "c'est dingue", "j'ai decouvert", "j'ai appris", "on m'a", "honnetement", "franchement", "sans mentir",
    "le truc", "ce que personne", "ca a change", "change ta vie", "comment j'ai", "pourquoi", "comment",
    "c'est la premiere fois", "je n'ai jamais", "j'ai jamais", "devinez", "devine", "le plus", "incroyable",
    # anglais
    "the secret", "nobody", "no one", "the truth", "here's", "here is why", "stop", "if you", "imagine",
    "did you know", "the reason", "the problem", "the worst", "the best", "never", "most people", "everyone",
    "mistake", "listen", "look at", "this is crazy", "i discovered", "i learned", "honestly", "the thing is",
    "what nobody", "changed my life", "how i", "why", "how to", "first time", "i've never", "guess what",
    "the most",
]
PUNCH_WORDS = {
    # français
    "incroyable", "dingue", "fou", "folle", "ouf", "enorme", "choque", "choquant", "choquee", "scandale",
    "revelation", "verite", "secret", "jamais", "toujours", "personne", "millions", "milliard", "milliards",
    "gratuit", "riche", "pauvre", "argent", "fric", "thune", "mort", "danger", "dangereux", "interdit",
    "illegal", "trahi", "trahison", "mensonge", "menti", "arnaque", "viral", "record", "impossible",
    "parfait", "pire", "meilleur", "catastrophe", "drame", "clash", "honte", "fierte", "peur", "terrifiant",
    "hallucinant", "abuse", "abuser", "masterclass", "legendaire", "historique", "exclusif", "urgent",
    "putain", "wesh", "wow", "waouh", "serieux", "mdr", "ptdr", "lol",
    # anglais
    "insane", "crazy", "unbelievable", "incredible", "shocking", "secret", "truth", "never", "always",
    "nobody", "million", "millions", "billion", "free", "rich", "broke", "money", "dead", "danger",
    "illegal", "lie", "lied", "scam", "viral", "record", "impossible", "perfect", "worst", "best",
    "disaster", "drama", "shame", "fear", "terrifying", "legendary", "historic", "exclusive", "urgent",
    "wtf", "omg", "bro", "dude", "seriously",
}
YOU_WORDS = {"tu", "toi", "te", "t'", "ton", "ta", "tes", "vous", "votre", "vos", "you", "your", "you're",
             "yourself"}
QUESTION_STARTS = ("pourquoi", "comment", "est-ce", "qu'est", "quoi", "quel", "quelle", "quels", "quelles",
                   "combien", "tu sais", "vous savez", "why", "how", "what", "who", "where",
                   "when", "which", "do you", "did you", "have you", "are you", "is it", "can you")
CONNECTOR_STARTS = ("et ", "et,", "donc", "alors", "du coup", "parce que", "parce qu", "puis", "ensuite",
                    "enfin", "bref", "sinon", "and ", "so ", "because", "then ", "also ", "or ", "but then",
                    "euh", "heu", "hum", "bah", "ben ", "um", "uh", "like ")
CONTEXT_STARTS = ("ca ", "ca,", "il ", "elle ", "ils ", "elles ", "c'est pour ca", "cela", "celui", "celle",
                  "it ", "that ", "this one", "they ", "he ", "she ")
FILLERS = {"euh", "heu", "hum", "bah", "ben", "genre", "um", "uh", "uhm", "hmm", "erm"}
NUMBER_WORDS = {"un million", "mille", "cent", "million", "millions", "milliard", "milliards", "pourcent",
                "pour cent", "euros", "euro", "dollars", "dollar", "k", "thousand", "hundred", "percent"}
LAUGH_RE = re.compile(r"(\b(ha){2,}\b|\bhaha|\bhihi|\bmdr\b|\bptdr\b|\blol\b|\bxd\b|rires?|\blaugh|\blmao\b)")
NUMBER_RE = re.compile(r"\d")


# --------------------------------------------------------------------------------------------
# Phrases
# --------------------------------------------------------------------------------------------
@dataclass
class Sentence:
    i0: int
    i1: int  # inclus
    start: float
    end: float
    text: str
    hook: float = 0.0
    strength: float = 0.0
    laugh: float = 0.0
    weak_start: bool = False
    complete: bool = True


def build_sentences(words: list[dict]) -> list[Sentence]:
    """Découpe la transcription en phrases (ponctuation, pauses, longueur maximale)."""
    sentences: list[Sentence] = []
    if not words:
        return sentences
    i0 = 0
    for i, w in enumerate(words):
        last = i == len(words) - 1
        txt = w["w"]
        gap = (words[i + 1]["s"] - w["e"]) if not last else 0
        n = i - i0 + 1
        ends = txt.endswith((".", "?", "!", "…")) and not re.fullmatch(r"\d+\.", txt)
        long_pause = gap >= 1.2
        too_long = n >= 32 or (n >= 18 and (txt.endswith((",", ";", ":")) or gap >= 0.45))
        if last or ends or long_pause or too_long:
            ws = words[i0:i + 1]
            text = " ".join(x["w"] for x in ws)
            sentences.append(Sentence(i0, i, ws[0]["s"], ws[-1]["e"], text, complete=ends or long_pause or last))
            i0 = i + 1
    for s in sentences:
        score_sentence(s)
    return sentences


def score_sentence(s: Sentence) -> None:
    t = norm(s.text)
    tokens = re.findall(r"[\w']+", t)
    n = max(1, len(tokens))
    question = 1.0 if s.text.rstrip().endswith("?") or t.startswith(QUESTION_STARTS) else 0.0
    hook_hits = sum(1 for p in HOOK_PHRASES if p in t)
    punch_hits = sum(1 for tok in tokens if tok in PUNCH_WORDS)
    you = 1.0 if any(tok in YOU_WORDS or tok.startswith("t'") for tok in tokens) else 0.0
    number = 1.0 if NUMBER_RE.search(t) or any(nw in t for nw in NUMBER_WORDS) else 0.0
    exclaim = 1.0 if "!" in s.text else 0.0
    fillers = sum(1 for tok in tokens if tok in FILLERS) / n
    laugh = 1.0 if LAUGH_RE.search(t) else 0.0
    if 5 <= n <= 20:
        length = 1.0
    elif n < 5:
        length = 0.45 if (exclaim or question) else 0.25
    else:
        length = max(0.2, 1.0 - (n - 20) / 25)
    connector = t.startswith(CONNECTOR_STARTS)
    context = t.startswith(CONTEXT_STARTS)

    s.hook = (0.24 * question + 0.20 * min(1.0, hook_hits / 1.5) + 0.12 * number + 0.12 * you
              + 0.14 * min(1.0, punch_hits / 2) + 0.06 * exclaim + 0.12 * length)
    s.hook -= 0.25 * min(1.0, fillers * 4)
    if connector:
        s.hook -= 0.22
    if context:
        s.hook -= 0.10
    s.hook = float(np.clip(s.hook, 0, 1))
    s.weak_start = connector
    s.strength = float(np.clip(0.30 * min(1.0, punch_hits / 2) + 0.2 * question + 0.15 * number
                               + 0.15 * min(1.0, hook_hits) + 0.1 * exclaim + 0.1 * laugh - 0.2 * fillers, 0, 1))
    s.laugh = laugh


# --------------------------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------------------------
@dataclass
class Timeline:
    duration: float
    energy: np.ndarray            # 0..1 énergie relative au contexte local
    shout: np.ndarray             # 0..1 cris / pics forts et aigus
    reaction: np.ndarray          # 0..1 sons forts sans paroles (rires, cris, applaudissements)
    laugh: np.ndarray             # 0..1 rires (texte + audio)
    rate: np.ndarray              # 0..1 débit de parole relatif
    speech: np.ndarray            # 0..1 présence de parole
    strength: np.ndarray          # 0..1 phrases fortes
    loud_db: np.ndarray = field(default_factory=lambda: np.zeros(0))
    replay: np.ndarray | None = None   # 0..1 « moments les plus revus » (YouTube), si disponible
    _cums: dict = field(default_factory=dict)

    def idx(self, t: float) -> int:
        return int(max(0, min(len(self.energy), round(t / BIN))))

    def mean(self, name: str, start: float, end: float) -> float:
        arr = getattr(self, name)
        if name not in self._cums:
            self._cums[name] = np.concatenate([[0.0], np.cumsum(arr, dtype=np.float64)])
        c = self._cums[name]
        a, b = self.idx(start), self.idx(end)
        if b <= a:
            return 0.0
        return float((c[b] - c[a]) / (b - a))

    def top_mean(self, name: str, start: float, end: float, frac: float = 0.3) -> float:
        arr = getattr(self, name)[self.idx(start):self.idx(end)]
        if arr.size == 0:
            return 0.0
        k = max(1, int(arr.size * frac))
        return float(np.mean(np.partition(arr, -k)[-k:]))


def _rolling_median(x: np.ndarray, win: int) -> np.ndarray:
    if x.size == 0:
        return x
    win = max(3, min(win, x.size) | 1)
    pad = win // 2
    xp = np.pad(x, pad, mode="edge")
    # médiane glissante par sous-échantillonnage (rapide même sur 3 h de vidéo)
    step = max(1, win // 20)
    idx = np.arange(0, x.size)
    centers = idx[::step]
    meds = np.array([np.median(xp[c:c + win:max(1, step // 2)]) for c in centers])
    return np.interp(idx, centers, meds)


def audio_timeline(wav_path: str | Path, words: list[dict], sentences: list[Sentence],
                   cancel: threading.Event | None = None) -> Timeline:
    frame_len = 400  # 25 ms à 16 kHz
    rms_list, cen_list = [], []
    sr = 16000
    for sr, chunk in media.iter_wav_chunks(wav_path, 60.0):
        if cancel is not None and cancel.is_set():
            raise media.Cancelled()
        n = chunk.size // frame_len
        if n == 0:
            continue
        frames = chunk[: n * frame_len].reshape(n, frame_len)
        rms_list.append(np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12))
        spec = np.abs(np.fft.rfft(frames * np.hanning(frame_len), axis=1))
        freqs = np.fft.rfftfreq(frame_len, 1.0 / sr)
        cen_list.append((spec * freqs).sum(axis=1) / (spec.sum(axis=1) + 1e-9))
    rms = np.concatenate(rms_list) if rms_list else np.zeros(1)
    cen = np.concatenate(cen_list) if cen_list else np.zeros(1)
    fpb = int(BIN * sr / frame_len)  # frames par case de 0,5 s
    nb = max(1, int(math.ceil(rms.size / fpb)))
    pad = nb * fpb - rms.size
    rms_b = np.pad(rms, (0, pad), constant_values=1e-6).reshape(nb, fpb)
    cen_b = np.pad(cen, (0, pad)).reshape(nb, fpb)
    db = 20 * np.log10(rms_b + 1e-6)
    loud = 20 * np.log10(np.mean(rms_b, axis=1) + 1e-6)
    peak = db.max(axis=1)
    w8 = rms_b ** 2
    centroid = (cen_b * w8).sum(axis=1) / (w8.sum(axis=1) + 1e-12)

    active = loud > np.percentile(loud, 15)
    ref = loud[active] if active.any() else loud
    mad = np.median(np.abs(ref - np.median(ref))) * 1.4826 + 1.0
    base = _rolling_median(loud, int(120 / BIN))
    energy_z = (loud - base) / mad
    peak_z = (peak - _rolling_median(peak, int(120 / BIN))) / mad
    energy = np.clip(energy_z / 2.2, 0, 1)
    cen_ref = np.median(centroid[active]) if active.any() else np.median(centroid)
    bright = np.clip((centroid - cen_ref) / (cen_ref + 1e-6) * 2, 0, 1)
    shout = np.clip((peak_z - 1.2) / 2.0, 0, 1) * (0.5 + 0.5 * bright)

    duration = nb * BIN
    speech = np.zeros(nb)
    counts = np.zeros(nb)
    for w in words:
        a, b = int(w["s"] / BIN), int(w["e"] / BIN)
        speech[max(0, a):min(nb, b + 1)] = 1.0
        if 0 <= a < nb:
            counts[a] += 1
    # débit : mots par seconde sur une fenêtre de 5 s
    k = int(5 / BIN)
    rate_raw = np.convolve(counts, np.ones(k) / (k * BIN), mode="same")
    spoken = rate_raw[speech > 0]
    med_rate = float(np.median(spoken)) if spoken.size else 2.5
    rate = np.clip((rate_raw - med_rate * 0.8) / (med_rate * 0.8 + 1e-6), 0, 1)

    # réaction : son fort sans parole autour (rires, cris, applaudissements, explosion dans un jeu)
    near_speech = np.convolve(speech, np.ones(3), mode="same") > 0
    reaction = np.clip(energy_z / 2.0, 0, 1) * (~near_speech)
    laugh = np.zeros(nb)
    strength = np.zeros(nb)
    for s in sentences:
        a, b = int(s.start / BIN), int(s.end / BIN) + 1
        if s.laugh:
            laugh[max(0, a):min(nb, b)] = 1.0
        strength[max(0, a):min(nb, b)] = np.maximum(strength[max(0, a):min(nb, b)], s.strength)
    # rire audio probable : énergie forte + spectre aigu + saccadé, pendant ou juste après une phrase
    laugh = np.maximum(laugh, np.clip(reaction * bright * 1.3, 0, 1))
    return Timeline(duration, energy, shout, reaction, laugh, rate, speech, strength, loud_db=loud)


def _resample(arr: np.ndarray, points: int, how=np.max) -> list[float]:
    edges = np.linspace(0, arr.size, min(points, arr.size) + 1).astype(int)
    return [round(float(how(arr[a:b])), 3) if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])]


def energy_profile(tl: Timeline, points: int = 320) -> list[float]:
    """Profil de volume de toute la vidéo (0 à 1), pour dessiner la timeline dans l'interface."""
    loud = tl.loud_db
    if loud.size == 0:
        return []
    lo, hi = np.percentile(loud, 5), np.percentile(loud, 99.5)
    return _resample(np.clip((loud - lo) / max(1e-6, hi - lo), 0, 1), points)


def replay_profile(tl: Timeline, points: int = 320) -> list[float] | None:
    if tl.replay is None:
        return None
    return _resample(tl.replay, points, np.mean)


def apply_heatmap(tl: Timeline, heatmap, t0: float = 0.0) -> bool:
    """Ajoute la courbe YouTube « Moments les plus revus » (liste start_time / end_time / value).

    t0 = position, dans la vidéo YouTube d'origine, du début de la partie analysée.
    """
    if not heatmap:
        return False
    nb = len(tl.energy)
    arr = np.zeros(nb)
    for seg in heatmap:
        try:
            s = float(seg["start_time"]) - t0
            e = float(seg["end_time"]) - t0
            v = float(seg["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if e <= 0 or s >= tl.duration or not 0 <= v <= 1.0001:
            continue
        a, b = max(0, int(s / BIN)), min(nb, int(math.ceil(e / BIN)))
        arr[a:b] = np.maximum(arr[a:b], v)
    if arr.max() <= 0:
        return False
    arr = np.convolve(arr, np.ones(5) / 5, mode="same")
    arr = arr / arr.max()
    med = float(np.median(arr))
    # on garde surtout les vrais pics : le niveau « normal » de la vidéo vaut 0
    tl.replay = np.clip((arr - med) / max(1e-6, 1 - med), 0, 1)
    tl._cums.pop("replay", None)
    return True


# --------------------------------------------------------------------------------------------
# Changements de scène (calculés seulement sur les meilleurs candidats, pour aller vite)
# --------------------------------------------------------------------------------------------
def scene_features(src: str | Path, start: float, end: float) -> dict:
    fps = 4.0
    diffs = []
    prev = None
    try:
        for frame in media.read_frames(src, start, end - start, fps, 64, 36, gray=True,
                                       extra_args=["-skip_frame", "noref"]):
            f = frame.astype(np.int16)
            if prev is not None:
                diffs.append(float(np.mean(np.abs(f - prev))))
            prev = f
    except Exception:
        return {"cuts": 0, "motion": 0.0, "score": 0.0}
    if not diffs:
        return {"cuts": 0, "motion": 0.0, "score": 0.0}
    d = np.array(diffs)
    thr = max(28.0, float(np.median(d)) * 4)
    cuts = int(np.sum(d > thr))
    motion = float(np.median(d))
    dur = max(1.0, end - start)
    cut_rate = cuts / dur * 10  # coupes par 10 s
    score = 0.6 * min(1.0, cut_rate / 2.0) + 0.4 * min(1.0, motion / 10.0)
    if cut_rate > 6:  # montage trop haché : souvent un générique ou une pub
        score *= 0.5
    return {"cuts": cuts, "motion": round(motion, 2), "score": round(float(score), 3)}
