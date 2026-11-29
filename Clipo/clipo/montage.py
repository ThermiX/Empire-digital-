"""Montage automatique : jump cuts (blancs et « euh »), zoom punch sur les mots forts, musique de fond."""
from __future__ import annotations

import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .scoring import NUMBER_RE, PUNCH_WORDS, norm
from .metadata import emoji_for

FILLERS = {"euh", "heu", "hum", "hmm", "bah", "um", "uh", "uhm", "erm", "euhh", "heuu", "mmh"}


def _key(word: str) -> str:
    return norm(re.sub(r"[^\w']", "", word))


def is_filler(word: str) -> bool:
    return _key(word) in FILLERS


def is_emphasis(word: str) -> bool:
    k = _key(word)
    return bool(k) and (k in PUNCH_WORDS or bool(NUMBER_RE.search(k)) or word.rstrip().endswith("!")
                        or emoji_for(word) is not None)


# --------------------------------------------------------------------------------------------
# Coupes (« jump cuts »)
# --------------------------------------------------------------------------------------------
def _q(t: float, fps: int) -> float:
    return round(t * fps) / fps


def plan_cuts(words: list[dict], duration: float, fps: int, gap_max: float = 0.6) -> list[tuple[float, float]]:
    """Passages à garder (en secondes, depuis le début du clip), calés sur les images."""
    full = [(0.0, _q(duration, fps))]
    ws = sorted(words, key=lambda w: w["s"])
    real = [w for w in ws if not is_filler(w["w"])]
    if not real:
        return full
    cuts: list[tuple[float, float]] = []
    for w in ws:
        if is_filler(w["w"]):
            cuts.append((w["s"] - 0.03, w["e"] + 0.03))
    for a, b in zip(real, real[1:]):
        if b["s"] - a["e"] > gap_max:
            cuts.append((a["e"] + 0.12, b["s"] - 0.08))
    if real[0]["s"] > 0.5:
        cuts.append((0.0, real[0]["s"] - 0.15))
    if duration - real[-1]["e"] > 0.8:
        cuts.append((real[-1]["e"] + 0.45, duration))
    cuts = sorted((max(0.0, a), min(duration, b)) for a, b in cuts if b - a > 0.12)
    merged: list[list[float]] = []
    for a, b in cuts:
        if merged and a <= merged[-1][1] + 0.15:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    keep, t = [], 0.0
    for a, b in merged:
        if a - t >= 0.25:
            keep.append((t, a))
        t = max(t, b)
    if duration - t >= 0.25:
        keep.append((t, duration))
    keep = [(_q(a, fps), _q(b, fps)) for a, b in keep]
    keep = [(a, b) for a, b in keep if b - a >= 2 / fps]
    if not keep or duration - sum(b - a for a, b in keep) < 0.3:
        return full
    return keep


def remap_words(words: list[dict], keep: list[tuple[float, float]]) -> tuple[list[dict], float]:
    """Recale les mots sur la vidéo coupée (les « euh » disparaissent aussi des sous-titres)."""
    segs, acc = [], 0.0
    for a, b in keep:
        segs.append((a, b, acc))
        acc += b - a
    out = []
    for w in words:
        if is_filler(w["w"]):
            continue
        c = (w["s"] + w["e"]) / 2
        for a, b, o in segs:
            if a <= c < b:
                s = max(a, w["s"]) - a + o
                e = min(b, w["e"]) - a + o
                out.append({**w, "s": round(s, 3), "e": round(max(e, s + 0.05), 3)})
                break
    return out, acc


def cut_points(keep: list[tuple[float, float]]) -> list[float]:
    """Instants (dans la vidéo finale) où une coupe a lieu."""
    pts, acc = [], 0.0
    for a, b in keep[:-1]:
        acc += b - a
        pts.append(acc)
    return pts


# --------------------------------------------------------------------------------------------
# Zooms dynamiques
# --------------------------------------------------------------------------------------------
def _smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


@dataclass
class ZoomPlan:
    cuts: list[float]
    events: list[tuple[float, float]]
    base_in: float = 1.0      # pas de zoom fixe
    bump: float = 0.08        # « zoom punch » : 100 % -> 108 % sur un mot fort

    def at(self, t: float) -> float:
        seg = sum(1 for c in self.cuts if c <= t)
        z = self.base_in if seg % 2 == 1 else 1.0
        for s, e in self.events:
            if t < s - 0.06 or t > e + 0.75:
                continue
            up = _smooth((t - (s - 0.06)) / 0.16)
            down = 1 - _smooth((t - (e + 0.35)) / 0.4)
            z *= 1 + self.bump * min(up, down)
        return z


def plan_zooms(words_out: list[dict], keep: list[tuple[float, float]], duration: float) -> ZoomPlan:
    events, last = [], -10.0
    for w in words_out:
        if w["s"] < 0.8 or w["s"] > duration - 0.6:
            continue
        if is_emphasis(w["w"]) and w["s"] - last >= 2.6:
            events.append((w["s"], w["e"]))
            last = w["s"]
    return ZoomPlan(cut_points(keep), events)


# --------------------------------------------------------------------------------------------
# Effets sonores (générés : aucun fichier, aucun droit d'auteur)
# --------------------------------------------------------------------------------------------
SR = 48000


def _whoosh(seconds: float = 0.5) -> np.ndarray:
    n = int(SR * seconds)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n)
    # filtre passe-bas dont la fréquence monte puis redescend : le souffle « passe »
    cutoff = 300 + 5200 * np.sin(np.pi * t) ** 1.5
    alpha = 1 - np.exp(-2 * np.pi * cutoff / SR)
    out = np.empty(n, dtype=np.float32)
    acc = 0.0
    for i in range(n):
        acc += alpha[i] * (noise[i] - acc)
        out[i] = acc
    env = np.sin(np.pi * t) ** 2
    out = out * env
    return out / (np.abs(out).max() + 1e-6) * 0.32


def _pop(seconds: float = 0.09) -> np.ndarray:
    n = int(SR * seconds)
    t = np.arange(n) / SR
    freq = 1250 * np.exp(-t * 18) + 420
    phase = 2 * np.pi * np.cumsum(freq) / SR
    env = np.exp(-t * 55) * np.minimum(1.0, t * 900)
    return (np.sin(phase) * env * 0.36).astype(np.float32)


def sfx_events(words_out: list[dict], zooms: ZoomPlan | None, emoji_times: list[float], with_hook: bool,
               duration: float) -> list[tuple[float, str]]:
    ev: list[tuple[float, str]] = []
    if with_hook:
        ev.append((0.0, "whoosh"))
    pops = sorted(set([round(s, 2) for s, _ in (zooms.events if zooms else [])] + [round(t, 2) for t in emoji_times]))
    last = -10.0
    for t in pops:
        if t - last >= 1.8 and 0.5 < t < duration - 0.3:
            ev.append((t, "pop"))
            last = t
    return ev


def write_sfx(events: list[tuple[float, str]], duration: float, path: Path) -> bool:
    if not events:
        return False
    total = np.zeros(int(SR * (duration + 0.6)), dtype=np.float32)
    sounds = {"whoosh": _whoosh(), "pop": _pop()}
    for t, kind in events:
        snd = sounds[kind]
        a = int(max(0.0, t - (0.18 if kind == "whoosh" else 0.0)) * SR)
        b = min(total.size, a + snd.size)
        total[a:b] += snd[: b - a]
    total = np.clip(total, -1, 1)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((total * 32767).astype(np.int16).tobytes())
    return True


def audio_graph(keep: list[tuple[float, float]], has_sfx: bool, has_music: bool, sfx_idx: int,
                music_idx: int, music_volume: float = 0.12) -> str:
    """Graphe FFmpeg : passages gardés recollés (avec micro-fondus), volume normalisé, sons et musique."""
    parts = []
    k = len(keep)
    if k == 1 and keep[0][0] == 0.0:
        parts.append("[1:a]anull[v0]")
    else:
        parts.append(f"[1:a]asplit={k}" + "".join(f"[s{i}]" for i in range(k)))
        chain = []
        for i, (a, b) in enumerate(keep):
            d = b - a
            fade = min(0.012, d / 4)
            parts.append(f"[s{i}]atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS,"
                         f"afade=t=in:d={fade:.4f},afade=t=out:st={max(0.0, d - fade):.4f}:d={fade:.4f}[c{i}]")
            chain.append(f"[c{i}]")
        parts.append("".join(chain) + f"concat=n={k}:v=0:a=1[v0]")
    parts.append("[v0]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[voice]")
    mix = ["[voice]"]
    if has_music:
        parts.append("[voice]asplit=2[voice2][sc]")
        mix = ["[voice2]"]
        parts.append(f"[{music_idx}:a]aresample=48000,volume={music_volume:.3f}[mus]")
        parts.append("[mus][sc]sidechaincompress=threshold=0.015:ratio=9:attack=20:release=400[duck]")
        mix.append("[duck]")
    if has_sfx:
        parts.append(f"[{sfx_idx}:a]aresample=48000,volume=0.9[fx]")
        mix.append("[fx]")
    if len(mix) > 1:
        parts.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.95[aout]")
    else:
        parts.append(f"{mix[0]}anull[aout]")
    return ";".join(parts)


def frame_keep_mask(keep: list[tuple[float, float]], fps: int, total_src_frames: int) -> np.ndarray:
    mask = np.zeros(total_src_frames + 2, dtype=bool)
    for a, b in keep:
        mask[int(round(a * fps)):int(round(b * fps))] = True
    return mask


def zoom_frame(img: np.ndarray, z: float, cy_frac: float):
    """Zoom centré (le haut du cadre garde le visage)."""
    import cv2

    if z <= 1.002:
        return img
    H, W = img.shape[:2]
    cw, ch = int(W / z), int(H / z)
    x0 = (W - cw) // 2
    y0 = int(min(max(0, H * cy_frac - ch / 2), H - ch))
    return cv2.resize(img[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)


def cover_time(duration: float) -> float:
    return max(0.5, min(duration - 0.2, duration * 0.35))

