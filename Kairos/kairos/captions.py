"""Sous-titres animés mot par mot (dessinés avec Pillow, incrustés image par image)."""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config
from .metadata import emoji_for


@dataclass(frozen=True)
class Style:
    id: str
    label: str
    font: str
    size: int
    upper: bool
    color: str = "#FFFFFF"
    active: str = "#FFE81F"
    stroke: str = "#000000"
    stroke_w: int = 8
    shadow: bool = True
    mode: str = "color"          # color | box | karaoke | reveal | none
    box: str | None = None       # fond derrière la ligne (style « boîte »)
    glow: str | None = None
    active_scale: float = 1.12
    line_gap: float = 0.12
    desc: str = ""


STYLES: dict[str, Style] = {
    "impact": Style("impact", "Impact", "Poppins-Black.ttf", 88, True, "#FFFFFF", "#FFE81F", "#000000", 9,
                    True, "color", active_scale=1.14,
                    desc="Gras, contour noir, mot actif jaune qui grossit. Le classique des podcasts viraux."),
    "surligne": Style("surligne", "Surligné", "Poppins-ExtraBold.ttf", 82, True, "#FFFFFF", "#7C3AED", "#000000", 6,
                      True, "box", active_scale=1.06,
                      desc="Le mot prononcé est surligné dans une bulle de couleur."),
    "karaoke": Style("karaoke", "Karaoké", "Anton-Regular.ttf", 98, True, "#FFFFFF", "#22E6C1", "#000000", 8,
                     True, "karaoke", active_scale=1.08,
                     desc="Les mots se colorent au fur et à mesure qu'ils sont dits."),
    "comic": Style("comic", "Comic", "Bangers-Regular.ttf", 104, True, "#FFE14D", "#FF4D6D", "#000000", 9,
                   True, "color", active_scale=1.16,
                   desc="Police BD jaune, idéale pour le gaming et l'humour."),
    "neon": Style("neon", "Néon", "BebasNeue-Regular.ttf", 120, True, "#FFFFFF", "#FF2E88", "#1A0010", 4,
                  False, "color", glow="#FF2E88", active_scale=1.1,
                  desc="Grandes lettres avec un halo lumineux."),
    "minimal": Style("minimal", "Minimal", "Poppins-ExtraBold.ttf", 70, False, "#FFFFFF", "#FFFFFF", "#000000", 0,
                     True, "reveal", active_scale=1.0,
                     desc="Sobre et élégant : les mots apparaissent un par un."),
    "boite": Style("boite", "Boîte", "Poppins-ExtraBold.ttf", 62, False, "#FFFFFF", "#FFD60A", "#000000", 0,
                   False, "color", box="#000000B8", active_scale=1.0,
                   desc="Texte blanc sur bandeau noir, lisible partout."),
}

SIZE_FACTORS = {"s": 0.84, "m": 1.0, "l": 1.18}
MAX_W = 940


def hex_rgba(h: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = h.lstrip("#")
    if len(h) == 8:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha


# --------------------------------------------------------------------------------------------
# Polices (avec secours pour les alphabets non latins)
# --------------------------------------------------------------------------------------------
_WIN_FONTS = Path("C:/Windows/Fonts")
_FALLBACKS = {
    "cjk": ["msyhbd.ttc", "msyh.ttc", "YuGothB.ttc", "malgunbd.ttf", "NotoSansCJK-Bold.ttc"],
    "other": ["arialbd.ttf", "seguisb.ttf", "Nirmala.ttf", "DejaVuSans-Bold.ttf"],
}
_LINUX_DIRS = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]


def _find_system_font(names: list[str]) -> str | None:
    for n in names:
        p = _WIN_FONTS / n
        if p.exists():
            return str(p)
    for d in _LINUX_DIRS:
        if d.exists():
            for n in names:
                hits = list(d.rglob(n))
                if hits:
                    return str(hits[0])
    return None


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF\uFE0F\u200D\u20E3]+")


def strip_emoji(text: str) -> str:
    return re.sub(r"\s{2,}", " ", EMOJI_RE.sub("", text)).strip()


def script_of(text: str) -> str:
    for ch in EMOJI_RE.sub("", text):
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF:
            return "cjk"
        if o > 0x024F and not (0x2000 <= o <= 0x206F) and not (0x1E00 <= o <= 0x1EFF):
            return "other"
    return "latin"


@functools.lru_cache(maxsize=64)
def get_font(name: str, size: int, script: str = "latin") -> ImageFont.FreeTypeFont:
    if script != "latin":
        sys_font = _find_system_font(_FALLBACKS[script])
        if sys_font:
            return ImageFont.truetype(sys_font, size)
    path = config.FONTS / name
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        for fallback in ("impact.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
            p = _find_system_font([fallback])
            if p:
                return ImageFont.truetype(p, size)
        return ImageFont.load_default(size)


@functools.lru_cache(maxsize=1)
def _emoji_font_path() -> str | None:
    return _find_system_font(["seguiemj.ttf", "NotoColorEmoji.ttf", "NotoColorEmoji-Regular.ttf"])


EMOJI_DIR = config.ROOT / "assets" / "emojis"


@functools.lru_cache(maxsize=128)
def render_emoji(char: str, size: int) -> Image.Image | None:
    """Emoji en couleur : images Twemoji fournies, sinon police emoji du système."""
    name = "-".join(f"{ord(c):x}" for c in char if c != "\ufe0f")
    png = EMOJI_DIR / f"{name}.png"
    if png.exists():
        img = Image.open(png).convert("RGBA")
        scale = size / max(img.size)
        return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    path = _emoji_font_path()
    if not path:
        return None
    try:
        font = ImageFont.truetype(path, 109)  # 109 : seule taille des emojis bitmap (Noto)
    except OSError:
        return None
    img = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    try:
        ImageDraw.Draw(img).text((80, 80), char, font=font, anchor="mm", embedded_color=True)
    except Exception:
        return None
    bbox = img.getbbox()
    if not bbox:
        return None
    img = img.crop(bbox)
    scale = size / max(img.size)
    return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)


# --------------------------------------------------------------------------------------------
# Découpage en « pages » de quelques mots
# --------------------------------------------------------------------------------------------
@dataclass
class Page:
    words: list[dict]
    start: float
    end: float
    emoji: str | None = None
    cache: dict = field(default_factory=dict)


def make_pages(words: list[dict], max_words: int, upper: bool) -> list[Page]:
    """Regroupe les mots par petits blocs lisibles (coupure aux fins de phrase et aux pauses)."""
    words = merge_punctuation(words)
    pages: list[Page] = []
    cur: list[dict] = []
    max_chars = {1: 14, 2: 18, 3: 22, 4: 28}.get(max_words, 22)
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x["w"]) + 1 for x in cur)
        end_sentence = w["w"].endswith((".", "?", "!", "…", ","))
        pause = nxt is not None and nxt["s"] - w["e"] > 0.55
        next_chars = chars + (len(nxt["w"]) if nxt else 0)
        if (nxt is None or len(cur) >= max_words or end_sentence or pause
                or (next_chars > max_chars and len(cur) >= 1)):
            pages.append(Page(cur, cur[0]["s"], cur[-1]["e"]))
            cur = []
    for i, p in enumerate(pages):
        nxt_start = pages[i + 1].start if i + 1 < len(pages) else p.end + 0.6
        p.end = max(p.end, min(nxt_start, p.end + 0.6))
        if i + 1 < len(pages):
            p.end = min(p.end, pages[i + 1].start)
    return pages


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


def assign_emojis(pages: list[Page]) -> None:
    last = -10
    for i, p in enumerate(pages):
        if i - last < 3:
            continue
        for w in p.words:
            e = emoji_for(w["w"])
            if e:
                p.emoji = e
                last = i
                break


def display_word(text: str, upper: bool) -> str:
    text = strip_emoji(text)
    # On retire la ponctuation finale peu esthétique, on garde ? et !
    text = re.sub(r"[.,;:…]+$", "", text)
    text = text.replace(" ,", ",")
    return text.upper() if upper else text


# --------------------------------------------------------------------------------------------
# Dessin
# --------------------------------------------------------------------------------------------
class CaptionRenderer:
    def __init__(self, words: list[dict], opts: dict):
        self.style = STYLES.get(opts.get("style", "impact"), STYLES["impact"])
        st = self.style
        self.upper = st.upper and bool(opts.get("majuscules", True))
        self.scale = SIZE_FACTORS.get(opts.get("taille", "m"), 1.0)
        self.size = int(st.size * self.scale)
        self.active_color = opts.get("couleur") or st.active
        self.pages = make_pages(words, int(opts.get("mots_par_ligne", 3)), self.upper)
        if opts.get("emojis", True):
            assign_emojis(self.pages)
        self._page_idx = 0
        self._cached_page = -1

    # ---- mise en page --------------------------------------------------------------------
    def _font(self, size: int, text: str) -> ImageFont.FreeTypeFont:
        return get_font(self.style.font, size, script_of(text))

    def _layout(self, page: Page):
        st = self.style
        tokens = [display_word(w["w"], self.upper) for w in page.words]
        sample = " ".join(tokens)
        font = self._font(self.size, sample)
        space = (font.getlength(" ") * (1.25 if st.mode == "box" else 1.0)
                 + self.size * (0.05 + max(0.0, st.active_scale - 1.0) * 0.8))
        widths = [font.getlength(t) for t in tokens]
        lines: list[list[int]] = [[]]
        cur_w = 0.0
        max_w = MAX_W * (0.9 if st.box else 1.0)
        for i, wdt in enumerate(widths):
            add = wdt if not lines[-1] else wdt + space
            if lines[-1] and cur_w + add > max_w:
                lines.append([i])
                cur_w = wdt
            else:
                lines[-1].append(i)
                cur_w += add
        # Mot trop long pour une ligne : on réduit la police
        widest = max(sum(widths[i] for i in ln) + space * (len(ln) - 1) for ln in lines)
        shrink = min(1.0, max_w / max(widest, 1))
        return tokens, widths, lines, space, font, shrink

    def _render_page(self, page: Page, active: int, now: float) -> Image.Image:
        st = self.style
        tokens, widths, lines, space, font, shrink = self._layout(page)
        size = int(self.size * shrink)
        if shrink < 1.0:
            font = self._font(size, " ".join(tokens))
            widths = [font.getlength(t) for t in tokens]
            space *= shrink
        ascent, descent = font.getmetrics()
        line_h = int((ascent + descent) * (1.0 + st.line_gap)) if not st.box else int((ascent + descent) * 1.25)
        pad = int(max(st.stroke_w * 2, 24) + size * 0.25)
        # le mot actif est dessiné plus gros : on lui réserve sa vraie largeur (pas de chevauchement)
        widths = list(widths)
        if 0 <= active < len(tokens) and st.active_scale != 1.0:
            widths[active] = self._font(int(size * st.active_scale), tokens[active]).getlength(tokens[active])
        space = space - self.size * max(0.0, st.active_scale - 1.0) * 0.8 * shrink
        line_ws = [sum(widths[i] for i in ln) + space * (len(ln) - 1) for ln in lines]
        W = int(max(line_ws) + 2 * pad + size * 0.6)
        H = int(line_h * len(lines) + 2 * pad)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        text_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(text_layer)
        back = ImageDraw.Draw(img)

        positions = []
        y = pad
        for li, ln in enumerate(lines):
            x = (W - line_ws[li]) / 2
            if st.box:
                bx0, by0 = x - size * 0.35, y - size * 0.08
                bx1, by1 = x + line_ws[li] + size * 0.35, y + line_h - size * 0.12
                back.rounded_rectangle((bx0, by0, bx1, by1), radius=int(size * 0.28), fill=hex_rgba(st.box))
            for i in ln:
                positions.append((i, x, y))
                x += widths[i] + space
            y += line_h

        for i, x, y in positions:
            word_t = page.words[i]
            is_active = i == active
            spoken = word_t["e"] <= now or is_active
            if st.mode == "reveal" and word_t["s"] > now + 0.02 and not is_active:
                continue
            color = st.color
            if st.mode == "color" and is_active:
                color = self.active_color
            elif st.mode == "karaoke" and spoken:
                color = self.active_color
            fsize = size
            if is_active and st.active_scale != 1.0:
                fsize = int(size * st.active_scale)
            f = font if fsize == size else self._font(fsize, tokens[i])
            cx = x + widths[i] / 2
            cy = y + line_h / 2
            if st.mode == "box" and is_active:
                bw = f.getlength(tokens[i])
                a2, d2 = f.getmetrics()
                back.rounded_rectangle((cx - bw / 2 - size * 0.18, cy - (a2 + d2) / 2 - size * 0.02,
                                        cx + bw / 2 + size * 0.18, cy + (a2 + d2) / 2 - size * 0.06),
                                       radius=int(size * 0.22), fill=hex_rgba(self.active_color))
            draw.text((cx, cy), tokens[i], font=f, anchor="mm", fill=hex_rgba(color),
                      stroke_width=int(st.stroke_w * self.scale * shrink), stroke_fill=hex_rgba(st.stroke))

        if st.glow:
            glow = Image.new("RGBA", (W, H), hex_rgba(st.glow, 0))
            alpha = text_layer.getchannel("A").filter(ImageFilter.GaussianBlur(size * 0.18))
            glow.putalpha(alpha.point(lambda v: min(255, int(v * 1.8))))
            img = Image.alpha_composite(img, glow)
        if st.shadow:
            alpha = text_layer.getchannel("A")
            shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            shadow.putalpha(alpha.point(lambda v: int(v * 0.55)))
            shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, size * 0.07)))
            offset = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            offset.paste(shadow, (0, int(size * 0.06)))
            img = Image.alpha_composite(img, offset)
        img = Image.alpha_composite(img, text_layer)

        if page.emoji:
            em = render_emoji(page.emoji, int(size * 1.35))
            if em is not None:
                canvas = Image.new("RGBA", (max(W, em.width), H + em.height + 10), (0, 0, 0, 0))
                canvas.paste(em, ((canvas.width - em.width) // 2, 0), em)
                canvas.paste(img, ((canvas.width - W) // 2, em.height + 10 - pad // 2), img)
                img = canvas
        return img

    # ---- API utilisée par le rendu -------------------------------------------------------
    def page_at(self, t: float) -> int:
        pages = self.pages
        i = min(self._page_idx, len(pages) - 1) if pages else 0
        if pages and pages[i].start > t:
            i = 0
        while i < len(pages) and pages[i].end <= t:
            i += 1
        self._page_idx = i
        if i < len(pages) and pages[i].start <= t < pages[i].end:
            return i
        return -1

    def frame(self, t: float) -> tuple[np.ndarray, float] | None:
        """Renvoie (image RGBA numpy, échelle d'animation) pour l'instant t, ou None."""
        pi = self.page_at(t)
        if pi < 0:
            return None
        page = self.pages[pi]
        if pi != self._cached_page:  # on ne garde en mémoire que la page en cours
            if 0 <= self._cached_page < len(self.pages):
                self.pages[self._cached_page].cache.clear()
            self._cached_page = pi
        active = -1
        for i, w in enumerate(page.words):
            if w["s"] <= t + 0.03:
                active = i
        if active >= 0 and page.words[active]["e"] + 0.25 < t and active == len(page.words) - 1:
            active = -1 if self.style.mode in ("box",) else active
        reveal_key = 0
        if self.style.mode in ("reveal", "karaoke"):
            reveal_key = sum(1 for w in page.words if w["s"] <= t + 0.02) * 10 + sum(1 for w in page.words if w["e"] <= t)
        key = (active, reveal_key)
        if key not in page.cache:
            img = self._render_page(page, active, t)
            page.cache[key] = np.asarray(img)
        age = t - page.start
        pop = 1.0
        if age < 0.16:  # petit effet « pop » à l'apparition
            x = age / 0.16
            pop = 0.78 + 0.30 * x if x < 0.75 else 1.08 - 0.08 * (x - 0.75) / 0.25
        return page.cache[key], pop


# --------------------------------------------------------------------------------------------
# Titre d'accroche affiché au début du clip
# --------------------------------------------------------------------------------------------
def render_hook(text: str, width: int = 900) -> np.ndarray:
    """Bandeau blanc avec le titre d'accroche (les emojis sont dessinés en couleur)."""
    size = 54
    font = get_font("Poppins-ExtraBold.ttf", size, script_of(text))
    space = font.getlength(" ")
    emoji_size = int(size * 1.05)
    words = []  # chaque mot = liste de morceaux (texte ou emoji) avec leur largeur
    for raw in text.split():
        parts = []
        for piece in re.split(f"({EMOJI_RE.pattern})", raw):
            if not piece or piece in ("\ufe0f", "\u200d"):
                continue
            if EMOJI_RE.fullmatch(piece):
                for ch in [c for c in piece if c not in ("\ufe0f", "\u200d")][:3]:
                    img = render_emoji(ch, emoji_size)
                    if img is not None:
                        parts.append(("emoji", img, img.width + 4))
            else:
                parts.append(("text", piece, font.getlength(piece)))
        if parts:
            words.append(parts)
    lines: list[list] = []
    cur: list = []
    cur_w = 0.0
    for wparts in words:
        ww = sum(p[2] for p in wparts)
        add = ww if not cur else ww + space
        if cur and cur_w + add > width - 80:
            lines.append(cur)
            cur, cur_w = [wparts], ww
        else:
            cur.append(wparts)
            cur_w += add
    if cur:
        lines.append(cur)
    lines = lines[:3] or [[[("text", " ", 10)]]]
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * 1.12)
    line_ws = [sum(p[2] for w in ln for p in w) + space * (len(ln) - 1) for ln in lines]
    tw = int(max(line_ws))
    W, H = tw + 80, lh * len(lines) + 50
    img = Image.new("RGBA", (W + 30, H + 30), (0, 0, 0, 0))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((15, 21, 15 + W, 21 + H), radius=28, fill=(0, 0, 0, 110))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((15, 15, 15 + W, 15 + H), radius=28, fill=(255, 255, 255, 250))
    y = 15 + 25
    for li, ln in enumerate(lines):
        x = 15 + (W - line_ws[li]) / 2
        cy = y + lh / 2
        for wi, wparts in enumerate(ln):
            for kind, val, w in wparts:
                if kind == "text":
                    d.text((x, cy), val, font=font, anchor="lm", fill=(12, 12, 16, 255))
                else:
                    img.paste(val, (int(x + 2), int(cy - val.height / 2)), val)
                x += w
            x += space
        y += lh
    return np.asarray(img)


def render_cover(frame_bgr: np.ndarray, text: str) -> np.ndarray:
    """Couverture 1080x1920 : une image du clip + le titre d'accroche en très gros (dernière ligne en jaune)."""
    img = Image.fromarray(np.ascontiguousarray(frame_bgr[..., ::-1])).convert("RGBA")
    W, H = img.size
    shade = np.zeros((H, W, 4), dtype=np.uint8)
    ys = np.linspace(0, 1, H)
    alpha = np.clip((ys - 0.35) / 0.65, 0, 1) ** 1.4 * 215 + np.clip((0.22 - ys) / 0.22, 0, 1) * 110
    shade[..., 3] = alpha[:, None].astype(np.uint8)
    img = Image.alpha_composite(img, Image.fromarray(shade, "RGBA"))
    text = strip_emoji(text or "").upper().strip(" .…")
    if text:
        size = 112
        while True:
            font = get_font("Poppins-Black.ttf", size, script_of(text))
            words, lines, cur = text.split(), [], ""
            for w in words:
                test = (cur + " " + w).strip()
                if font.getlength(test) > W - 140 and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = test
            if cur:
                lines.append(cur)
            if len(lines) <= 4 or size <= 64:
                break
            size -= 8
        asc, desc = font.getmetrics()
        lh = int((asc + desc) * 1.02)
        y = int(H * 0.64 - lh * len(lines) / 2)
        d = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            color = (255, 232, 31, 255) if i == len(lines) - 1 and len(lines) > 1 else (255, 255, 255, 255)
            d.text((W / 2, y + lh / 2), line, font=font, anchor="mm", fill=color,
                   stroke_width=max(6, size // 11), stroke_fill=(0, 0, 0, 255))
            y += lh
    return np.asarray(img.convert("RGB"))[..., ::-1].copy()


def to_srt(words: list[dict], max_words: int = 6) -> str:
    pages = make_pages(words, max_words, False)

    def ts(t: float) -> str:
        t = max(0.0, t)
        h, rem = divmod(int(t * 1000), 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, ms = divmod(rem, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    out = []
    for i, p in enumerate(pages, 1):
        out.append(f"{i}\n{ts(p.start)} --> {ts(p.end)}\n{' '.join(w['w'] for w in p.words)}\n")
    return "\n".join(out)


def style_preview(style_id: str, color: str = "") -> Image.Image:
    """Petite image d'aperçu d'un style (affichée dans l'interface)."""
    words = [{"w": "Personne", "s": 0.0, "e": 0.4}, {"w": "ne", "s": 0.4, "e": 0.6},
             {"w": "te", "s": 0.6, "e": 0.8}, {"w": "dit", "s": 0.8, "e": 1.0}, {"w": "ça", "s": 1.0, "e": 1.3}]
    r = CaptionRenderer(words, {"style": style_id, "mots_par_ligne": 3, "emojis": False, "couleur": color,
                                "majuscules": True})
    page = r.pages[0]
    img = r._render_page(page, 1, 0.5 if r.style.mode != "reveal" else 5.0)
    W, H = 720, 360
    # fond neutre façon image vidéo : gris graphite avec léger vignettage
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vign = 1 - 0.55 * (((xx / W - 0.5) ** 2) * 1.6 + ((yy / H - 0.5) ** 2) * 2.2)
    base = np.array([44, 46, 52], dtype=np.float32)  # RVB
    arr = base[None, None, :] * vign[..., None]
    bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
    scale = min(1.0, (W - 40) / img.width, (H - 40) / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    bg.paste(img, ((W - img.width) // 2, (H - img.height) // 2), img)
    return bg.convert("RGB")
