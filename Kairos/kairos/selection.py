"""Choix des meilleurs moments : candidats calés sur les phrases, score viral 0-100, sans chevauchement."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .analysis import Sentence, Timeline

WEIGHTS = {
    "hook": 0.26,
    "energie": 0.18,
    "emotion": 0.14,
    "texte": 0.18,
    "rythme": 0.10,
    "fin": 0.08,
    "duree": 0.06,
}
PART_LABELS = {
    "hook": "Accroche",
    "energie": "Énergie",
    "emotion": "Émotion",
    "texte": "Phrases fortes",
    "rythme": "Rythme",
    "scenes": "Dynamisme",
    "ia": "Avis IA",
    "revus": "Les plus revus",
}
REPLAY_WEIGHT = 0.3  # part du score donnée à la courbe YouTube quand elle existe


@dataclass
class Candidate:
    s0: int
    s1: int
    start: float
    end: float
    parts: dict = field(default_factory=dict)
    raw: float = 0.0
    score: int = 0
    ai: dict = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return self.end - self.start

    def overlaps(self, other: "Candidate", gap: float = 1.0) -> bool:
        return self.start < other.end + gap and self.end > other.start - gap


def duration_bounds(target: int) -> tuple[float, float]:
    return max(12.0, target * 0.72), min(95.0, target * 1.3)


def generate(sentences: list[Sentence], tl: Timeline, target: float, min_d: float, max_d: float,
             allow_incomplete: bool = False, per_start: int = 3) -> list[Candidate]:
    out: list[Candidate] = []
    n = len(sentences)
    for a in range(n):
        sa = sentences[a]
        ends: list[tuple[float, int]] = []
        for b in range(a, n):
            sb = sentences[b]
            dur = sb.end - sa.start
            if dur > max_d:
                break
            if dur < min_d:
                continue
            if not sb.complete and not allow_incomplete:
                continue
            closeness = 1 - abs(dur - target) / max(target, 1)
            ends.append((closeness + 0.25 * sb.strength + (0.15 if sb.complete else 0), b))
        ends.sort(reverse=True)
        for _, b in ends[:per_start]:
            c = Candidate(a, b, sa.start, sentences[b].end)
            score_candidate(c, sentences, tl, target)
            out.append(c)
    return out


def score_candidate(c: Candidate, sentences: list[Sentence], tl: Timeline, target: float) -> None:
    sa, sb = sentences[c.s0], sentences[c.s1]
    st, en = c.start, c.end
    inner = sentences[c.s0:c.s1 + 1]
    strengths = sorted((s.strength for s in inner), reverse=True)
    hook = 0.75 * sa.hook + 0.25 * tl.top_mean("energy", st, min(en, st + 3.0), 0.5)
    if len(inner) > 1:  # une 2e phrase forte juste après l'accroche aide aussi
        hook = max(hook, 0.85 * hook + 0.15 * inner[1].hook)
    energie = 0.6 * tl.top_mean("energy", st, en, 0.3) + 0.4 * tl.top_mean("shout", st, en, 0.15)
    emotion = min(1.0, 2.5 * tl.mean("laugh", st, en) + 2.0 * tl.mean("reaction", st, en)
                  + 0.5 * tl.top_mean("shout", st, en, 0.1))
    texte = 0.5 * float(np.mean(strengths)) + 0.5 * float(np.mean(strengths[:2]))
    rythme = 0.55 * tl.mean("rate", st, en) + 0.45 * tl.mean("speech", st, en)
    fin = (1.0 if sb.complete else 0.4) * (0.6 + 0.4 * max(sb.strength, 1.0 if sb.text.rstrip().endswith(("!", "?")) else 0.0))
    duree = max(0.0, 1 - abs(c.duration - target) / max(target, 1))
    c.parts = {"hook": hook, "energie": energie, "emotion": emotion, "texte": texte, "rythme": rythme,
               "fin": fin, "duree": duree}
    c.raw = sum(WEIGHTS[k] * v for k, v in c.parts.items())
    if tl.replay is not None:  # ce que les spectateurs YouTube rejouent le plus
        rv = 0.6 * tl.top_mean("replay", st, en, 0.3) + 0.4 * tl.mean("replay", st, en)
        c.parts["revus"] = rv
        c.raw = (1 - REPLAY_WEIGHT) * c.raw + REPLAY_WEIGHT * rv


def nms(cands: list[Candidate], n: int, taken: list[Candidate] | None = None, gap: float = 1.0) -> list[Candidate]:
    """Garde les meilleurs candidats sans aucun chevauchement entre eux (ni avec 'taken')."""
    picked: list[Candidate] = []
    blockers = list(taken or [])
    for c in sorted(cands, key=lambda x: x.raw, reverse=True):
        if len(picked) >= n:
            break
        if any(c.overlaps(p, gap) for p in blockers):
            continue
        picked.append(c)
        blockers.append(c)
    return picked


def effective_target(duration: float, n: int, target: float) -> float:
    """Vidéo trop courte pour n clips de cette durée : on raccourcit les clips pour garder n clips."""
    usable = duration * 0.8
    if n * target > usable:
        return max(10.0, usable / n)
    return float(target)


def shortlist(sentences: list[Sentence], tl: Timeline, target: float, n: int) -> tuple[list[Candidate], list[Candidate]]:
    """Renvoie (pool complet, présélection variée de ~3n candidats)."""
    min_d, max_d = duration_bounds(target)
    if target < 30:  # vidéo courte ou clips courts : fourchette plus large pour bien remplir
        min_d, max_d = max(6.0, target * 0.55), target * 1.3
    pool = generate(sentences, tl, target, min_d, max_d)
    pre = nms(pool, max(3 * n, 24))
    if len(pre) < n:  # encore trop peu : on assouplit les durées et les fins de phrase
        extra = generate(sentences, tl, target, max(6.0, min_d * 0.6), max_d, allow_incomplete=True)
        pool += extra
        pre = nms(pool, max(3 * n, 24))
    return pool, pre


def finalize(pool: list[Candidate], pre: list[Candidate], sentences: list[Sentence], tl: Timeline,
             n: int, target: int) -> list[Candidate]:
    picked = nms(pre, n)
    if len(picked) < n:
        picked += nms(pool, n - len(picked), taken=picked)
    if len(picked) < n:  # on comble les trous restants avec des clips plus courts
        short = generate(sentences, tl, max(8.0, target * 0.6), 6.0, max(10.0, target * 0.9),
                         allow_incomplete=True)
        picked += nms(short, n - len(picked), taken=picked, gap=0.3)
    if len(picked) < n:
        picked += _fill_windows(sentences, tl, n - len(picked), picked, target)
    # Score 0-100 : niveau absolu + rang parmi tous les moments possibles de la vidéo
    raws = np.array(sorted(c.raw for c in pool)) if pool else np.array([0.0])
    for c in picked:
        pct = float(np.searchsorted(raws, c.raw, side="right")) / max(1, len(raws))
        absolute = float(np.clip((c.raw - 0.16) / 0.5, 0, 1))
        c.score = int(np.clip(round(30 + 69 * (0.55 * absolute + 0.45 * pct)), 25, 99))
    picked.sort(key=lambda c: (c.score, c.raw), reverse=True)
    return picked


def _fill_windows(sentences: list[Sentence], tl: Timeline, missing: int, taken: list[Candidate],
                  target: float) -> list[Candidate]:
    """Dernier recours (vidéo courte) : on place des clips dans les trous libres, calés sur les phrases."""
    out: list[Candidate] = []
    for _ in range(missing):
        busy = sorted(taken + out, key=lambda c: c.start)
        gaps, cursor = [], 0.0
        for c in busy:
            if c.start - 0.3 - cursor >= 6:
                gaps.append((cursor, c.start - 0.3))
            cursor = max(cursor, c.end + 0.3)
        if tl.duration - cursor >= 6:
            gaps.append((cursor, tl.duration))
        best: Candidate | None = None
        for g0, g1 in gaps:
            idx = [i for i, s in enumerate(sentences) if s.start >= g0 and s.end <= g1]
            for ai, a in enumerate(idx):
                for bj in idx[ai:]:
                    if bj - a != idx.index(bj) - ai:  # phrases contiguës seulement
                        break
                    dur = sentences[bj].end - sentences[a].start
                    if dur > target * 1.3:
                        break
                    if dur < 6:
                        continue
                    c = Candidate(a, bj, sentences[a].start, sentences[bj].end)
                    score_candidate(c, sentences, tl, target)
                    if best is None or c.raw > best.raw:
                        best = c
            if best is None and g1 - g0 >= 6:  # aucun découpage en phrases possible
                c = Candidate(-1, -1, g0, min(g1, g0 + target))
                c.raw, c.parts = 0.2, {k: 0.2 for k in WEIGHTS}
                best = c
        if best is None:
            break
        out.append(best)
    return out


def apply_scene_scores(cands: list[Candidate], scenes: dict[int, dict]) -> None:
    for i, c in enumerate(cands):
        sc = scenes.get(i)
        if sc is None:
            continue
        c.parts["scenes"] = sc["score"]
        c.raw = c.raw * 0.92 + 0.08 * sc["score"]


def apply_ai_scores(cands: list[Candidate], results: dict[int, dict]) -> None:
    for i, c in enumerate(cands):
        r = results.get(i)
        if not r:
            continue
        try:
            ai = float(r.get("score", 0)) / 100.0
        except (TypeError, ValueError):
            continue
        c.ai = r
        c.parts["ia"] = max(0.0, min(1.0, ai))
        c.raw = 0.65 * c.raw + 0.35 * c.parts["ia"] * 0.75  # l'IA corrige le classement sans l'écraser


def padded_bounds(c: Candidate, words: list[dict], sentences: list[Sentence], video_duration: float) -> tuple[float, float]:
    """Ajoute une marge pour ne jamais couper la première ou la dernière syllabe."""
    if c.s0 < 0:
        return c.start, c.end
    i0, i1 = sentences[c.s0].i0, sentences[c.s1].i1
    prev_end = words[i0 - 1]["e"] if i0 > 0 else 0.0
    next_start = words[i1 + 1]["s"] if i1 + 1 < len(words) else video_duration
    start = max(prev_end + 0.02, words[i0]["s"] - 0.15, 0.0)
    end = min(next_start - 0.04, words[i1]["e"] + 0.45, video_duration)
    if end <= start + 1:
        return c.start, c.end
    return round(start, 3), round(end, 3)


def parts_for_ui(c: Candidate) -> dict:
    keys = ["revus", "hook", "energie", "emotion", "texte", "rythme", "scenes", "ia"]
    return {k: int(round(100 * c.parts[k])) for k in keys if k in c.parts}
