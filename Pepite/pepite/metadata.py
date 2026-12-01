"""Titre d'accroche, description et hashtags générés sans IA payante (mode 100 % local)."""
from __future__ import annotations

import random
import re
from collections import Counter

from .scoring import FILLERS, Sentence, norm, strip_accents

STOPWORDS_FR = set("""
a à ai aie aient ait alors as au aucun aussi autre aux avais avait avant avec avez avoir avons bah ben bien bon
c ça ca car ce cela celle celles celui ces cet cette ceux chaque chez ci comme comment d dans de des deux
dit dois doit donc dont du elle elles en encore es est et etc été être eu eux fait faire fais faut fois font
genre gens hein ici il ils j je jusqu l la le les leur leurs lui m ma mais me même mes moi mon n ne ni non nos
notre nous on ont ou où oui par parce pas peu peut peux plus pour pourquoi qu quand que quel quelle quelque
quelques qui quoi s sa sans se ses si sien son sont sous suis sur t ta te tes toi ton tous tout toute toutes
très trop tu un une va vais vas voilà vos votre vous vu y à là était étaient étais avoir truc trucs chose
choses euh heu hum ouais ok okay voila enfin juste vraiment déjà deja aller allez allons bref donc puis
""".split())
STOPWORDS_EN = set("""
a about after again all also am an and any are as at be because been before being but by can could did do
does doing don down even every for from get got had has have having he her here hers him his how i if in into
is it its it's just know like me more most my no not now of off on once one only or other our out over own
really right same say said she should so some such than that that's the their them then there these they
thing things think this those through to too um uh up very was way we well were what when where which while
who why will with would yeah yes you your you're gonna wanna gotta okay ok oh
""".split())

EMOJI_MAP = {
    # argent / business
    "argent": "💰", "money": "💰", "fric": "💰", "thune": "💰", "euros": "💶", "euro": "💶", "dollars": "💵",
    "dollar": "💵", "riche": "🤑", "rich": "🤑", "million": "💸", "millions": "💸", "milliard": "💸",
    "business": "💼", "entreprise": "💼", "travail": "💼", "job": "💼", "boulot": "💼",
    # émotions
    "rire": "😂", "mdr": "😂", "ptdr": "😂", "haha": "😂", "drole": "😂", "funny": "😂", "lol": "😂",
    "peur": "😱", "fear": "😱", "choque": "😱", "shocking": "😱", "incroyable": "🤯", "dingue": "🤯",
    "fou": "🤯", "crazy": "🤯", "insane": "🤯", "ouf": "🤯", "amour": "❤️", "love": "❤️", "aime": "❤️",
    "triste": "😢", "sad": "😢", "pleure": "😭", "colere": "😡", "angry": "😡", "enerve": "😡",
    "content": "😁", "heureux": "😁", "happy": "😁",
    # idées
    "idee": "💡", "idea": "💡", "secret": "🤫", "astuce": "💡", "conseil": "💡", "tip": "💡", "verite": "👀",
    "truth": "👀", "attention": "⚠️", "danger": "⚠️", "probleme": "⚠️", "problem": "⚠️", "erreur": "❌",
    "mistake": "❌", "jamais": "🚫", "never": "🚫", "question": "❓", "pourquoi": "🤔", "why": "🤔",
    # sujets
    "feu": "🔥", "fire": "🔥", "chaud": "🔥", "hot": "🔥", "jeu": "🎮", "game": "🎮", "gaming": "🎮",
    "musique": "🎵", "music": "🎵", "sport": "⚽", "foot": "⚽", "football": "⚽", "basket": "🏀",
    "voiture": "🚗", "car": "🚗", "maison": "🏠", "house": "🏠", "temps": "⏰", "time": "⏰",
    "manger": "🍔", "food": "🍔", "bouffe": "🍔", "cerveau": "🧠", "brain": "🧠", "mort": "💀", "dead": "💀",
    "gagner": "🏆", "win": "🏆", "victoire": "🏆", "champion": "🏆", "record": "🏆", "perdre": "📉",
    "lose": "📉", "monde": "🌍", "world": "🌍", "telephone": "📱", "phone": "📱", "instagram": "📸",
    "tiktok": "📱", "youtube": "▶️", "ecole": "🎓", "school": "🎓", "fille": "👀", "girl": "👀",
    "muscle": "💪", "force": "💪", "strong": "💪", "rapide": "⚡", "fast": "⚡",
    "boom": "💥", "explose": "💥", "bombe": "💣", "mensonge": "🤥", "lie": "🤥", "arnaque": "🚨", "scam": "🚨",
}

GENERIC_TAGS = {
    "fr": ["#pourtoi", "#fyp", "#viral", "#clip"],
    "en": ["#fyp", "#viral", "#foryou", "#clips"],
}
CTAS = {
    "fr": ["Abonne-toi pour ne rien rater 🔔", "Tu en penses quoi ? Dis-le en commentaire 👇",
           "Partage à quelqu'un qui doit voir ça 📲", "Enregistre pour plus tard 📌",
           "La suite dans le prochain clip 🔥"],
    "en": ["Follow for more 🔔", "What do you think? Comment below 👇", "Send this to someone who needs it 📲",
           "Save this for later 📌", "Part 2 coming soon 🔥"],
}
LEAD_FILLERS = re.compile(
    r"^((euh|heu|hum|bah|ben|bon|alors|donc|du coup|en fait|et|mais bon|voila|ok|okay|ouais|oui|"
    r"so|well|um|uh|like|and|yeah|you know|i mean)[\s,.!]+)+", re.IGNORECASE)


def lang_of(code: str | None) -> str:
    return "fr" if (code or "").startswith("fr") else "en"


def emoji_for(word: str) -> str | None:
    key = norm(re.sub(r"[^\w']", "", word))
    if not key:
        return None
    if key in EMOJI_MAP:
        return EMOJI_MAP[key]
    if len(key) > 5 and key.endswith("s") and key[:-1] in EMOJI_MAP:
        return EMOJI_MAP[key[:-1]]
    return None


def clean_line(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    prev = None
    while prev != text:
        prev = text
        text = LEAD_FILLERS.sub("", text).strip()
    words = [w for w in text.split(" ") if norm(w.strip(",.!?")) not in FILLERS]
    text = " ".join(words).strip(" ,;:-")
    return (text[:1].upper() + text[1:]) if text else text


def shorten(text: str, max_words: int = 10, max_chars: int = 70) -> str:
    text = clean_line(text)
    words = text.split(" ")
    if len(words) > max_words:
        cut = " ".join(words[:max_words])
        # coupe proprement à une virgule si possible (la proposition reste complète)
        if "," in cut[len(cut) // 3:]:
            text = cut[: cut.rfind(",")].rstrip(",;: ")
        else:
            text = cut.rstrip(",;: ") + "…"
    if len(text) > max_chars:
        text = text[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;: ") + "…"
    return text.rstrip(".")


EXTRA_STOP = set("""
etait etaient serait seraient ferais ferait faisait franchement vraiment carrement totalement exactement
simplement seulement surtout toujours jamais souvent rien tout tous toute toutes autre autres meme memes
chaque quelque quelques plusieurs beaucoup assez moins plus tres trop bien mieux voici voila alors ensuite
quatre cinq trois deux dix vingt vingts trente quarante cinquante soixante cent cents mille premier premiere
dernier derniere hundred thousand twenty thirty forty fifty sixty
long longue petit petite grand grande nouveau nouvel nouvelle vrai vraie gros grosse
sais savais savait savez pense penses pensait crois croyais veux voulais voulait peux pouvais dois devrais
faut fallait dire disait dit fais faire fait vais allait aller venir viens vient prendre prends
semaine semaines mois annee annees jour jours heure heures minute minutes temps fois moment
gens personne personnes chose choses truc trucs genre facon maniere
really actually literally basically something nothing everything anything someone everyone people thing
things stuff guys going doing being would could should because about there their where which
""".split())
VERB_ENDINGS = ("ais", "ait", "aient", "ions", "iez", "erai", "erais", "erait", "erons", "eront", "ient")
TOPICS = {
    "fr": [
        ({"argent", "euros", "euro", "riche", "fric", "thune", "investir", "investis", "investissement", "bourse",
          "crypto", "bitcoin", "salaire", "depense", "depenses", "epargne", "budget", "million", "millions"},
         ["#argent", "#finance"]),
        ({"business", "entreprise", "client", "clients", "vendre", "vente", "marketing", "startup", "entrepreneur"},
         ["#business", "#entrepreneur"]),
        ({"motivation", "reussir", "reussite", "objectif", "discipline", "mental", "abandonner", "echec"},
         ["#motivation", "#mindset"]),
        ({"jeu", "partie", "game", "gaming", "fortnite", "valorant", "minecraft", "stream", "live", "twitch",
          "kick", "joueur", "manette"}, ["#gaming", "#stream"]),
        ({"amour", "couple", "copine", "copain", "relation", "rupture", "mariage", "fille", "meuf", "mec"},
         ["#relation", "#couple"]),
        ({"sport", "foot", "football", "match", "muscu", "salle", "entrainement", "basket"}, ["#sport"]),
        ({"rire", "drole", "blague", "mdr", "ptdr", "haha", "humour"}, ["#humour", "#drole"]),
        ({"sante", "manger", "regime", "sommeil", "corps", "medecin"}, ["#sante", "#bienetre"]),
    ],
    "en": [
        ({"money", "rich", "invest", "investing", "stocks", "crypto", "bitcoin", "salary", "million", "millions",
          "dollars", "budget"}, ["#money", "#finance"]),
        ({"business", "company", "client", "clients", "sell", "sales", "marketing", "startup", "entrepreneur"},
         ["#business", "#entrepreneur"]),
        ({"motivation", "success", "goal", "goals", "discipline", "mindset", "failure", "quit"},
         ["#motivation", "#mindset"]),
        ({"game", "gaming", "fortnite", "valorant", "minecraft", "stream", "twitch", "kick", "player", "gamer"},
         ["#gaming", "#stream"]),
        ({"love", "girlfriend", "boyfriend", "relationship", "dating", "marriage", "breakup"},
         ["#relationship", "#dating"]),
        ({"sport", "football", "soccer", "basketball", "gym", "workout", "training"}, ["#sports"]),
        ({"funny", "joke", "laugh", "haha", "lmao", "lol"}, ["#funny", "#comedy"]),
        ({"health", "diet", "sleep", "food", "doctor", "body"}, ["#health", "#wellness"]),
    ],
}


def _tokens(text: str) -> list[str]:
    toks = [norm(t) for t in re.findall(r"[\w']+", text.lower())]
    return [t.split("'")[-1] for t in toks]


def keywords(clip_text: str, full_counts: Counter, total_words: int, lang: str, k: int = 4) -> list[str]:
    stop = STOPWORDS_FR | STOPWORDS_EN | EXTRA_STOP
    toks = [t for t in _tokens(clip_text)
            if len(t) >= 5 and t not in stop and not t.isdigit() and not t.endswith(VERB_ENDINGS)
            and not t.endswith("ment")]
    if not toks:
        return []
    cnt = Counter(toks)
    scored = []
    for tok, c in cnt.items():
        rarity = 1.0 / (1 + full_counts.get(tok, 0) / max(1, total_words) * 2000)
        scored.append((c * (0.4 + rarity) + 0.02 * len(tok), tok))
    scored.sort(reverse=True)
    return [t for _, t in scored[:k]]


def topic_tags(text: str, lang: str) -> list[str]:
    toks = set(_tokens(text))
    out: list[str] = []
    best = []
    for words, tags in TOPICS[lang]:
        hits = len(toks & words)
        if hits:
            best.append((hits, tags))
    best.sort(key=lambda x: -x[0])
    for _, tags in best[:2]:
        out += [t for t in tags if t not in out]
    return out


def hashtag(word: str) -> str:
    w = strip_accents(word.lower())
    w = re.sub(r"[^a-z0-9]", "", w)
    return f"#{w}" if len(w) >= 3 else ""


def build(sentences: list[Sentence], s0: int, s1: int, clip_text: str, full_counts: Counter,
          total_words: int, lang_code: str, source_title: str = "", seed: int = 0,
          used: set | None = None) -> dict:
    """Crée titre, accroche, description et hashtags d'un clip."""
    lang = lang_of(lang_code)
    rnd = random.Random(seed)
    used = used if used is not None else set()
    inner = sentences[s0:s1 + 1] if s0 >= 0 else []
    hook_src = title_src = teaser_src = None
    if inner:
        first = inner[0]
        ranked = sorted(inner, key=lambda s: s.hook + 0.5 * s.strength, reverse=True)
        hook_src = first if first.hook >= ranked[0].hook * 0.8 else ranked[0]
        candidates = sorted(inner[:4], key=lambda s: s.hook + s.strength, reverse=True) + ranked
        for cand in candidates:
            if shorten(cand.text, 11, 72).lower() not in used and len(cand.text.split()) >= 3:
                title_src = cand
                break
        title_src = title_src or first
        teaser_cands = [s for s in inner if s is not hook_src and s is not title_src and len(s.text.split()) >= 5]
        teaser_src = max(teaser_cands, key=lambda s: s.strength) if teaser_cands else None

    hook = shorten(hook_src.text, 9, 60) if hook_src else shorten(clip_text, 9, 60)
    title = shorten(title_src.text, 11, 72) if title_src else hook
    if not hook:
        hook = "Regarde jusqu'à la fin 👀" if lang == "fr" else "Watch till the end 👀"
    if not title:
        title = hook
    used.add(title.lower())

    kws = keywords(clip_text, full_counts, total_words, lang)
    tags: list[str] = []
    for t in topic_tags(clip_text + " " + source_title, lang) + [hashtag(k) for k in kws[:3]]:
        if t and t not in tags:
            tags.append(t)
    tags = tags[:5]
    for t in GENERIC_TAGS[lang]:
        if t not in tags and len(tags) < 8:
            tags.append(t)

    emo = next((e for e in (emoji_for(w) for w in clip_text.split()) if e), "🔥")
    teaser = shorten(teaser_src.text, 18, 140) if teaser_src else ""
    cta = rnd.choice(CTAS[lang])
    parts = [f"{title} {emo}"]
    t_low, title_low = teaser.rstrip("…").lower(), title.rstrip("…").lower()
    if teaser and t_low not in title_low and title_low[:30] not in t_low:
        parts.append(f"« {teaser} »" if lang == "fr" else f"\"{teaser}\"")
    parts.append(cta)
    description = "\n\n".join(parts)
    # 3 titres au choix (phrases différentes du clip)
    titres = [title]
    pool = []
    if inner:
        pool = sorted(inner, key=lambda s: s.hook + s.strength, reverse=True)
    for cand in [hook_src] + pool:
        if cand is None:
            continue
        alt = shorten(cand.text, 11, 72)
        if alt and len(alt.split()) >= 3 and alt.lower() not in (t.lower() for t in titres):
            titres.append(alt)
        if len(titres) == 3:
            break
    return {
        "titre": title,
        "titres": titres,
        "hook": hook,
        "description": description,
        "hashtags": tags,
        "mots_cles": kws,
    }


def full_counts(words: list[dict]) -> Counter:
    c: Counter = Counter()
    for w in words:
        t = norm(re.sub(r"[^\w']", "", w["w"])).split("'")[-1]
        if len(t) >= 4:
            c[t] += 1
    return c


TAIL_WORDS = {"sans", "de", "du", "des", "la", "le", "les", "l", "un", "une", "et", "ou", "à", "a", "au", "aux",
              "pour", "par", "en", "dans", "sur", "avec", "que", "qui", "ce", "cette", "ces", "mon", "ma", "mes",
              "ton", "ta", "tes", "son", "sa", "ses", "ne", "pas", "plus", "très", "of", "the", "to", "and", "a", "an"}


def hook_title(inner: list[Sentence], best: Sentence) -> str:
    """Titre d'accroche de 8 mots maximum qui reste une phrase entière quand c'est possible."""
    strong = sorted(inner[:6], key=lambda s: s.hook + 0.6 * s.strength, reverse=True)
    for s in strong:
        n = len(s.text.split())
        if 3 <= n <= 8 and s.hook + 0.6 * s.strength >= 0.6 * (best.hook + 0.6 * best.strength):
            return clean_line(s.text).rstrip(".")
    words = clean_line(best.text).split()[:8]
    if "," in " ".join(words[3:]):  # coupe à une virgule si elle tombe dans les 8 mots
        joined = " ".join(words)
        words = joined[: joined.rfind(",")].split()
    while len(words) > 3 and norm(words[-1].strip(",;:")).split("'")[-1] in TAIL_WORDS:
        words.pop()
    return " ".join(words).rstrip(",;:")


def clip_meta(sentences: list[Sentence], s0: int, s1: int, clip_text: str, counts: Counter, total_words: int,
              lang_code: str, video_title: str = "") -> dict:
    """Pour Pépite : accroche (phrase la plus forte, 8 mots max), phrase de description, 5 hashtags."""
    lang = lang_of(lang_code)
    inner = sentences[s0:s1 + 1] if s0 >= 0 else []
    if inner:
        best = max(inner, key=lambda s: s.hook + 0.6 * s.strength)
        accroche = hook_title(inner, best)
        others = [s for s in inner if s is not best and 6 <= len(s.text.split()) <= 30]
        desc_src = max(others, key=lambda s: s.strength + 0.3 * s.hook) if others else best
        description = shorten(desc_src.text, 22, 150)
    else:
        accroche = shorten(clip_text, 8, 56)
        description = shorten(clip_text, 22, 150)
    accroche = re.sub(r"\s*…$", "", accroche)
    if description and not description.endswith(("!", "?", "…")):
        description += "."
    kws = keywords(clip_text, counts, total_words, lang, k=6)
    tags: list[str] = []
    for t in topic_tags(clip_text + " " + video_title, lang) + [hashtag(k) for k in kws]:
        if t and t not in tags:
            tags.append(t)
    for t in GENERIC_TAGS[lang]:
        if len(tags) >= 5:
            break
        if t not in tags:
            tags.append(t)
    return {"titre": accroche, "accroche": accroche, "description": description, "hashtags": tags[:5]}
