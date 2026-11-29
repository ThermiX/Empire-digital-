"""Sous-titres animés : fichiers .ass (libass) incrustés par FFmpeg.

Tout est placé à la main (lignes de 28 caractères maximum, zones de sécurité TikTok),
donc le rendu final est identique quelle que soit la vidéo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import config

W, H = 1080, 1920                 # repère du fichier .ass (mis à l'échelle par libass si besoin)
SAFE_LEFT, SAFE_RIGHT = 60, 150   # TikTok : boutons à droite
SAFE_TOP, SAFE_BOTTOM = 150, 250  # TikTok : barre du haut, légende et boutons en bas
TEXT_X0, TEXT_X1 = SAFE_LEFT, W - SAFE_RIGHT
TEXT_CX = (TEXT_X0 + TEXT_X1) / 2
TEXT_MAX_W = TEXT_X1 - TEXT_X0 - 20
MAX_CHARS = 28

FONTS = {  # police -> fichiers (graisse -> fichier dans fonts/)
    "inter": ("Inter", {600: "Inter-SemiBold", 700: "Inter-Bold", 800: "Inter-ExtraBold", 900: "Inter-Black"}),
    "montserrat": ("Montserrat", {700: "Montserrat-Bold", 800: "Montserrat-ExtraBold", 900: "Montserrat-Black"}),
    "manrope": ("Manrope", {600: "Manrope-SemiBold", 700: "Manrope-Bold", 800: "Manrope-ExtraBold"}),
}
FONT_LABELS = {"inter": "Inter", "montserrat": "Montserrat", "manrope": "Manrope"}


@dataclass(frozen=True)
class Style:
    id: str
    nom: str
    description: str
    mots: int            # mots par groupe à l'écran
    lignes: int          # lignes maximum
    poids: int
    majuscules: bool
    contour: float       # facteur appliqué au réglage « contour »
    ombre: int
    surligne: bool       # le mot prononcé change de couleur
    boite: bool = False  # fond de couleur derrière le mot prononcé
    pop: bool = False    # un mot à la fois qui grossit


STYLES: dict[str, Style] = {s.id: s for s in [
    Style("karaoke", "Karaoké", "3 ou 4 mots, le mot prononcé change de couleur", 4, 1, 800, False, 1.0, 2, True),
    Style("pop", "Pop", "Un seul mot qui apparaît en grossissant", 1, 1, 900, True, 1.2, 3, False, pop=True),
    Style("boite", "Boîte", "Fond de couleur derrière le mot prononcé", 3, 1, 800, False, 0.0, 0, True, boite=True),
    Style("impact", "Gras impact", "Majuscules, gros contour noir, ombre portée", 3, 1, 900, True, 1.6, 6, True),
    Style("sobre", "Sobre", "Texte blanc, 2 lignes maximum, ombre légère", 10, 2, 700, False, 0.35, 2, False),
]}

DEFAULTS = {
    "style": "karaoke",
    "police": "montserrat",
    "taille": 78,              # px sur une vidéo 1080x1920
    "couleur_texte": "#FFFFFF",
    "couleur_active": "#FFD400",
    "contour": 6,              # px
    "position": "bas",         # haut | milieu | bas
    "mots_karaoke": 4,         # 3 ou 4
}


# --------------------------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------------------------
def ass_color(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB -> &HAABBGGRR (alpha 0 = opaque, 255 = invisible)."""
    h = (hex_color or "#FFFFFF").lstrip("#")
    if len(h) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def is_light(hex_color: str) -> bool:
    h = (hex_color or "#FFFFFF").lstrip("#")
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return True
    return 0.299 * r + 0.587 * g + 0.114 * b > 150


def ts(t: float) -> str:
    """Temps .ass : h:mm:ss.cc"""
    cs = max(0, int(round(t * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def esc(text: str) -> str:
    """Le texte ne doit jamais être lu comme une balise .ass."""
    return text.replace("\\", "\u29F5").replace("{", "(").replace("}", ")").replace("\n", " ")


def font_file(police: str, poids: int) -> tuple[str, Path]:
    """(nom de famille pour libass, fichier). Pour « Bold », la famille est la simple : voir is_bold()."""
    fam, files = FONTS.get(police, FONTS["montserrat"])
    best = min(files, key=lambda w: abs(w - poids))
    name = files[best]
    # nom de famille « simple » de chaque fichier (Inter, Inter ExtraBold…) : c'est celui que libass cherche
    style = name.split("-", 1)[1]
    family = fam if style in ("Regular", "Bold") else f"{fam} {style}"
    return family, config.FONTS / f"{name}.ttf"


def is_bold(police: str, poids: int) -> bool:
    _, path = font_file(police, poids)
    return path.stem.endswith("-Bold")


def _win_metrics(path: str) -> tuple[int, int, int] | None:
    """(unitsPerEm, usWinAscent, usWinDescent) lus directement dans le fichier .ttf."""
    import struct

    try:
        data = Path(path).read_bytes()
        num = struct.unpack(">H", data[4:6])[0]
        tables = {}
        for i in range(num):
            tag, _, off, _ = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
            tables[tag] = off
        upem = struct.unpack(">H", data[tables[b"head"] + 18: tables[b"head"] + 20])[0]
        o = tables[b"OS/2"]
        asc, desc = struct.unpack(">HH", data[o + 74: o + 78])
        return upem, asc, desc
    except Exception:
        return None


@lru_cache(maxsize=64)
def _pil_font(path: str):
    from PIL import ImageFont

    f = ImageFont.truetype(path, 1000)
    # libass (comme Windows) : taille de police = usWinAscent + usWinDescent
    m = _win_metrics(path)
    if m:
        upem, asc, desc = m
        return f, upem / float(asc + desc)
    asc, desc = f.getmetrics()
    return f, 1000.0 / (asc + desc)


def text_width(text: str, police: str, poids: int, size: float) -> float:
    """Largeur (px) d'un texte tel que libass le dessinera."""
    _, path = font_file(police, poids)
    if not path.exists():
        return len(text) * size * 0.55
    f, em_per_size = _pil_font(str(path))
    return f.getlength(text) / 1000.0 * size * em_per_size


# --------------------------------------------------------------------------------------------
# Mots -> groupes affichés ensemble
# --------------------------------------------------------------------------------------------
@dataclass
class Group:
    words: list[dict]
    lines: list[list[int]] = field(default_factory=list)  # indices des mots de chaque ligne
    start: float = 0.0
    end: float = 0.0


_END_PUNCT = (".", "!", "?", "…")


def clean_word(text: str, upper: bool) -> str:
    text = re.sub(r"[.,;:…]+$", "", text.strip())  # on garde ? et !
    text = text.replace(" ,", ",")
    return text.upper() if upper else text


def wrap(tokens: list[str], max_chars: int = MAX_CHARS) -> list[list[int]]:
    """Coupe entre les mots, jamais au milieu, lignes de max_chars caractères."""
    lines: list[list[int]] = [[]]
    length = 0
    for i, tok in enumerate(tokens):
        add = len(tok) + (1 if lines[-1] else 0)
        if lines[-1] and length + add > max_chars:
            lines.append([i])
            length = len(tok)
        else:
            lines[-1].append(i)
            length += add
    return [ln for ln in lines if ln]


def make_groups(words: list[dict], style: Style, upper: bool, per_group: int) -> list[Group]:
    groups: list[Group] = []
    cur: list[dict] = []

    def flush():
        if cur:
            groups.append(Group(list(cur)))
            cur.clear()

    for i, w in enumerate(words):
        if not clean_word(w["w"], upper):
            continue
        if cur:
            gap = w["s"] - cur[-1]["e"]
            text_len = len(" ".join(clean_word(x["w"], upper) for x in cur + [w]))
            too_long = text_len > MAX_CHARS * style.lignes
            if len(cur) >= per_group or gap > 0.6 or too_long or cur[-1]["w"].rstrip().endswith(_END_PUNCT):
                flush()
        cur.append(w)
    flush()
    for gi, g in enumerate(groups):
        toks = [clean_word(w["w"], upper) for w in g.words]
        g.lines = wrap(toks)
        if len(g.lines) > style.lignes:  # ne devrait pas arriver : on garde la première partie
            keep = sum(len(ln) for ln in g.lines[: style.lignes])
            g.words = g.words[:keep]
            g.lines = g.lines[: style.lignes]
        g.start = g.words[0]["s"]
        g.end = g.words[-1]["e"] + 0.35
    for a, b in zip(groups, groups[1:]):
        a.end = max(a.start + 0.2, min(a.end, b.start))
    return groups


# --------------------------------------------------------------------------------------------
# Fichier .ass
# --------------------------------------------------------------------------------------------
def options(opts: dict) -> dict:
    o = {**DEFAULTS, **{k: v for k, v in (opts or {}).items() if k in DEFAULTS}}
    if o["style"] not in STYLES:
        o["style"] = DEFAULTS["style"]
    if o["police"] not in FONTS:
        o["police"] = DEFAULTS["police"]
    try:
        o["taille"] = max(40, min(130, int(float(o["taille"]))))
    except (TypeError, ValueError):
        o["taille"] = DEFAULTS["taille"]
    try:
        o["contour"] = max(0, min(14, int(float(o["contour"]))))
    except (TypeError, ValueError):
        o["contour"] = DEFAULTS["contour"]
    if o["position"] not in ("haut", "milieu", "bas"):
        o["position"] = "bas"
    for k in ("couleur_texte", "couleur_active"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(o[k])):
            o[k] = DEFAULTS[k]
    o["mots_karaoke"] = 3 if str(o["mots_karaoke"]) == "3" else 4
    return o


class AssBuilder:
    def __init__(self, play_w: int = W, play_h: int = H):
        self.events: list[str] = []
        self.styles: list[str] = []
        self.play_w, self.play_h = play_w, play_h

    def style(self, name: str, family: str, size: float, primary: str, outline_color: str, back: str,
              bold: bool, outline: float, shadow: float, border_style: int = 1) -> None:
        self.styles.append(
            f"Style: {name},{family},{size:.0f},{primary},{primary},{outline_color},{back},{-1 if bold else 0},0,0,0,"
            f"100,100,0,0,{border_style},{outline:.1f},{shadow:.1f},5,0,0,0,1")

    def add(self, layer: int, start: float, end: float, style: str, text: str) -> None:
        if end - start < 0.02:
            return
        self.events.append(f"Dialogue: {layer},{ts(start)},{ts(end)},{style},,0,0,0,,{text}")

    def text(self) -> str:
        head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {self.play_w}", f"PlayResY: {self.play_h}",
                "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding",
                *self.styles, "", "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        return "\n".join(head + self.events) + "\n"


def _block_center_y(position: str, n_lines: int, line_h: float) -> float:
    block = n_lines * line_h
    if position == "haut":
        return 470 + block / 2           # sous l'accroche
    if position == "milieu":
        return H * 0.5
    return H - SAFE_BOTTOM - 30 - block / 2  # bas : 250 px libres sous le texte


def build_ass(words: list[dict], opts: dict, duration: float, hook: str = "", credit: str = "",
              progress_bar: bool = False, hook_seconds: float = 3.0) -> str:
    """Crée tout le texte du clip : sous-titres, accroche, crédit et barre de progression."""
    o = options(opts)
    st = STYLES[o["style"]]
    upper = st.majuscules
    per_group = o["mots_karaoke"] if st.id == "karaoke" else st.mots
    family, _ = font_file(o["police"], st.poids)
    size = float(o["taille"]) * (0.86 if st.id == "sobre" else 1.0) * (1.12 if st.pop else 1.0)
    line_h = size * 1.18
    outline = o["contour"] * st.contour
    base_c, act_c = o["couleur_texte"], o["couleur_active"]
    b = AssBuilder()
    shadow_col = ass_color("#000000", 0x60 if st.id != "impact" else 0x00)
    b.style("Sub", family, size, ass_color(base_c), ass_color("#000000"), shadow_col, is_bold(o["police"], st.poids),
            outline, st.ombre)
    hook_family, _ = font_file(o["police"], 800)
    b.style("Hook", hook_family, 60, ass_color("#111111"), ass_color("#FFFFFF"), ass_color("#FFFFFF"), False,
            18, 0, border_style=3)
    credit_family, _ = font_file("inter", 600)
    b.style("Credit", credit_family, 34, ass_color("#FFFFFF", 0x40), ass_color("#000000", 0x80),
            ass_color("#000000", 0xA0), False, 1.5, 1)
    b.style("Bar", "Arial", 10, ass_color(act_c), ass_color(act_c), ass_color("#000000", 0xFF), False, 0, 0)

    for g in make_groups(words, st, upper, per_group):
        toks = [esc(clean_word(w["w"], upper)) for w in g.words]
        widths = [text_width(" ".join(toks[i] for i in ln), o["police"], st.poids, size) for ln in g.lines]
        grow = 1.1 if st.pop else 1.0  # le style Pop grossit jusqu'à 110 % : il doit rester dans la zone sûre
        scale = min(1.0, TEXT_MAX_W / (max(widths) * grow)) if widths else 1.0
        fs = f"\\fscx{scale * 100:.0f}\\fscy{scale * 100:.0f}" if scale < 0.999 else ""
        cy0 = _block_center_y(o["position"], len(g.lines), line_h * scale)
        # instants où le mot actif change
        cuts = [g.start] + [w["s"] for w in g.words[1:]] + [g.end]
        cuts = [max(g.start, min(g.end, c)) for c in cuts]
        for li, ln in enumerate(g.lines):
            y = cy0 + (li - (len(g.lines) - 1) / 2) * line_h * scale
            pos = f"\\an5\\pos({TEXT_CX:.0f},{y:.0f})"
            if st.pop:  # un seul mot qui grossit : 80 % -> 110 % -> 100 %
                for i in ln:
                    t0, t1 = cuts[i], cuts[i + 1]
                    s = scale * 100
                    anim = (f"\\fscx{s * 0.8:.0f}\\fscy{s * 0.8:.0f}\\t(0,90,\\fscx{s * 1.1:.0f}\\fscy{s * 1.1:.0f})"
                            f"\\t(90,170,\\fscx{s:.0f}\\fscy{s:.0f})")
                    b.add(1, t0, t1, "Sub", f"{{{pos}{anim}}}{toks[i]}")
                continue
            if not st.surligne:  # sobre : le groupe entier, sans mot actif
                b.add(1, g.start, g.end, "Sub", f"{{{pos}{fs}}}" + " ".join(toks[i] for i in ln))
                continue
            line_text_w = text_width(" ".join(toks[i] for i in ln), o["police"], st.poids, size) * scale
            for i in ln:
                t0, t1 = cuts[i], cuts[i + 1]
                parts = []
                for j in ln:
                    if j == i:
                        col = ("#111111" if is_light(act_c) else "#FFFFFF") if st.boite else act_c
                        parts.append(f"{{\\c{ass_color(col)}}}{toks[j]}{{\\c{ass_color(base_c)}}}")
                    else:
                        parts.append(toks[j])
                b.add(1, t0, t1, "Sub", f"{{{pos}{fs}}}" + " ".join(parts))
                if st.boite:  # rectangle derrière le mot actif (dessin .ass)
                    before = " ".join(toks[j] for j in ln[: ln.index(i)])
                    x_left = TEXT_CX - line_text_w / 2
                    if before:
                        x_left += text_width(before + " ", o["police"], st.poids, size) * scale
                    ww = text_width(toks[i], o["police"], st.poids, size) * scale
                    pad_x, pad_y = 0.16 * size * scale, 0.10 * size * scale
                    bw, bh = ww + 2 * pad_x, line_h * scale * 0.92 + 2 * pad_y - 0.18 * size * scale
                    r = min(12, bh / 4)
                    shape = _round_rect(bw, bh, r)
                    b.add(0, t0, t1, "Sub",
                          f"{{\\an7\\pos({x_left - pad_x:.1f},{y - bh / 2:.1f})\\bord0\\shad0"
                          f"\\1c{ass_color(act_c)}\\p1}}{shape}{{\\p0}}")
    # accroche en haut pendant les 3 premières secondes
    if hook:
        hook_toks = esc(hook).split()
        lines = [" ".join(hook_toks[i] for i in ln) for ln in wrap(hook_toks, 22)][:3]
        widths = [text_width(ln, o["police"], 800, 60) for ln in lines]
        scale = min(1.0, (TEXT_MAX_W - 40) / max(widths)) if widths else 1.0
        fs = f"\\fscx{scale * 100:.0f}\\fscy{scale * 100:.0f}" if scale < 0.999 else ""
        b.add(2, 0.0, min(hook_seconds, duration), "Hook",
              f"{{\\an8\\pos({TEXT_CX:.0f},{SAFE_TOP + 70})\\fad(120,220){fs}}}" + "\\N".join(lines))
    if credit:
        b.add(2, 0.0, duration, "Credit", f"{{\\an7\\pos({SAFE_LEFT},{SAFE_TOP - 50})}}{esc(credit)}")
    if progress_bar and duration > 0:  # barre fine en haut, qui avance avec le clip
        bar = "m 0 0 l 1080 0 1080 8 0 8"
        b.add(3, 0.0, duration, "Bar", f"{{\\an7\\pos(0,0)\\1c&H000000&\\1a&HA0&\\p1}}{bar}{{\\p0}}")
        b.add(4, 0.0, duration, "Bar",
              f"{{\\an7\\pos(0,0)\\fscx0\\t(0,{int(duration * 1000)},\\fscx100)\\p1}}{bar}{{\\p0}}")
    return b.text()


def _round_rect(w: float, h: float, r: float) -> str:
    """Rectangle aux coins arrondis, en dessin .ass (courbes de Bézier)."""
    k = r * 0.45
    return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - k:.1f} 0 {w:.1f} {k:.1f} {w:.1f} {r:.1f} "
            f"l {w:.1f} {h - r:.1f} b {w:.1f} {h - k:.1f} {w - k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
            f"l {r:.1f} {h:.1f} b {k:.1f} {h:.1f} 0 {h - k:.1f} 0 {h - r:.1f} "
            f"l 0 {r:.1f} b 0 {k:.1f} {k:.1f} 0 {r:.1f} 0")


def check_layout(ass_text: str) -> list[str]:
    """Contrôle : aucun texte ne doit sortir de la zone sûre (utilisé par les tests)."""
    problems = []
    for line in ass_text.splitlines():
        m = re.search(r"\\pos\(([\d.]+),([\d.]+)\)", line)
        if not m or "\\p1" in line:
            continue
        y = float(m.group(2))
        if y > H - SAFE_BOTTOM:
            problems.append(f"trop bas : {line[:80]}")
    return problems


# --------------------------------------------------------------------------------------------
# Transcription : ponctuation et .srt
# --------------------------------------------------------------------------------------------
_PUNCT_ONLY = re.compile(r"^[^\w]+$", re.UNICODE)


def merge_punctuation(words: list[dict]) -> list[dict]:
    """« bien » + « ! » -> « bien ! » (Whisper sépare parfois la ponctuation française)."""
    out: list[dict] = []
    for w in words:
        if out and _PUNCT_ONLY.match(w["w"].strip()):
            prev = dict(out[-1])
            sep = " " if w["w"].strip() in ("!", "?", ":", ";") else ""
            prev["w"] = prev["w"] + sep + w["w"].strip()
            prev["e"] = max(prev["e"], w["e"])
            out[-1] = prev
        else:
            out.append(w)
    return out


def to_srt(words: list[dict], per_line: int = 7) -> str:
    def stamp(t: float) -> str:
        t = max(0.0, t)
        h, rem = divmod(int(t * 1000), 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, ms = divmod(rem, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    groups = make_groups(words, STYLES["sobre"], False, per_line)
    return "\n".join(f"{i}\n{stamp(g.start)} --> {stamp(g.end)}\n{' '.join(w['w'] for w in g.words)}\n"
                     for i, g in enumerate(groups, 1))


def styles_for_ui() -> list[dict]:
    return [{"id": s.id, "nom": s.nom, "description": s.description} for s in STYLES.values()]
