"""Enchaînement : vidéo -> transcription (avec cache) -> choix des moments -> export des clips cochés."""
from __future__ import annotations

import difflib
import json
import logging
import re
import threading
import time
from pathlib import Path

from . import config, media, metadata, recadrage, rendu, scoring, soustitres
from . import transcription as tr

log = logging.getLogger("pepite")

STEPS = {  # (début, fin) de chaque étape dans la barre de progression de l'analyse
    "telechargement": (0.0, 0.2),
    "preparation": (0.2, 0.23),
    "transcription": (0.23, 0.88),
    "reglages": (0.88, 0.88),
    "analyse": (0.88, 1.0),
}


class Reporter:
    def __init__(self, jm, jid: str):
        self.jm, self.jid = jm, jid

    def step(self, name: str, frac: float, message: str | None = None, force: bool = False) -> None:
        a, b = STEPS[name]
        frac = max(0.0, min(1.0, frac))
        fields = {"etape": name, "progression": round(a + (b - a) * frac, 4)}
        if message:
            fields["message"] = message
        self.jm.update(self.jid, force=force, **fields)

    def note(self, text: str) -> None:
        job = self.jm.jobs.get(self.jid)
        if job is not None and text not in job["notes"]:
            job["notes"].append(text)


def _check(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise media.Cancelled()


def _now() -> str:
    from .jobs import now_iso

    return now_iso()


def explain(exc: Exception) -> str:
    """Message d'erreur en français simple, avec la solution."""
    text = str(exc) or exc.__class__.__name__
    low = text.lower()
    if isinstance(exc, media.FFmpegMissing):
        return text
    if "no space left" in low or "errno 28" in low:
        return "Plus assez d'espace sur le disque. Libère de la place (supprime d'anciens clips) puis réessaie."
    if isinstance(exc, MemoryError) or "memoryerror" in low or "out of memory" in low:
        return "Pas assez de mémoire. Ferme d'autres programmes ou choisis le modèle « Rapide (small) »."
    if "permission denied" in low or "errno 13" in low:
        return "Pépite n'a pas le droit d'écrire ici. Ferme le clip s'il est ouvert dans un lecteur vidéo, puis réessaie."
    if "invalid data" in low or "illisible" in low or "moov atom" in low:
        return "Cette vidéo est illisible ou abîmée. Essaie de la réexporter en MP4."
    return text


# --------------------------------------------------------------------------------------------
# 1. Analyse : transcription + meilleurs moments
# --------------------------------------------------------------------------------------------
def analyse(jm, jid: str, cancel: threading.Event) -> None:
    rep = Reporter(jm, jid)
    job = jm.jobs[jid]
    d = jm.dir(jid)
    params = config.clean_analyse(job.get("analyse"))
    jm.update(jid, force=True, etat="en_cours", erreur="", message="Préparation…", analyse=params, notes=[])
    t0 = time.time()
    try:
        if job["source"].get("type") == "idee":  # vidéo d'une idée : texte, voix off, fond, montage
            from . import idee

            idee.process(jm, jid, job, d, rep, cancel)
            return
        src = job["source"].get("chemin")
        if job["source"].get("type") == "lien" and (not src or not Path(src).exists()):
            src = _download(jm, jid, job, d, rep, cancel)
        if not src or not Path(src).exists():
            raise RuntimeError("La vidéo est introuvable. Elle a peut-être été déplacée ou supprimée : "
                               "ajoute-la de nouveau.")
        info = media.probe(src)
        if not info.has_audio:
            raise RuntimeError("Cette vidéo n'a pas de son : Pépite a besoin de la voix pour trouver les moments forts.")
        if not info.has_video:
            raise RuntimeError("Ce fichier ne contient pas d'image. Choisis un fichier vidéo (MP4, MOV, MKV, WEBM).")
        jm.update(jid, duree=round(info.duration, 1), largeur=info.width, hauteur=info.height,
                  fps=round(info.fps, 2))
        if not (d / "miniature.jpg").exists():
            media.thumbnail(src, min(info.duration * 0.1, 30), d / "miniature.jpg", 480)
        _check(cancel)

        # Transcription (jamais refaite pour la même vidéo)
        rep.step("preparation", 0.3, "Calcul de l'empreinte de la vidéo…", force=True)
        fp = job.get("empreinte") or tr.fingerprint(src)
        jm.update(jid, empreinte=fp)
        data = tr.load_cached(src, fp, params["modele"], params["langue"])
        if data is not None:
            rep.step("transcription", 1.0, "Transcription déjà faite : reprise instantanée", force=True)
            jm.update(jid, cache=True)
        else:
            wav = d / "audio.wav"
            rep.step("preparation", 0.6, "Extraction du son…", force=True)
            media.extract_audio(src, wav, None, None, cancel)
            data = tr.transcribe(str(wav), params["modele"], params["langue"],
                                 lambda f, m: rep.step("transcription", f, m), cancel)
            tr.save_cached(src, fp, params["modele"], params["langue"], data)
            jm.update(jid, cache=False)
        (d / "transcription.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        words = data["words"]
        jm.update(jid, langue=data.get("language", ""))
        if len(words) < 20:
            raise RuntimeError("Presque aucune parole détectée. Pépite a besoin de voix pour choisir les moments. "
                               "Si la voix est faible, essaie le modèle « Précis (medium) ».")

        # On attend que l'utilisateur ait choisi ses réglages (il les remplit pendant la transcription)
        if not job.get("valide"):
            rep.step("reglages", 0.0, "Transcription terminée : choisis tes réglages pour couper la vidéo", force=True)
            while not job.get("valide"):
                _check(cancel)
                time.sleep(0.4)
        params = config.clean_analyse(job.get("analyse"))

        # Choix des moments
        rep.step("analyse", 0.1, "Recherche des meilleurs moments…", force=True)
        sentences = scoring.build_sentences(words)
        wav = d / "audio.wav"
        if not wav.exists():
            media.extract_audio(src, wav, None, None, cancel)
        tl = scoring.audio_timeline(wav, words, sentences, cancel)
        heat = d / "heatmap.json"
        if heat.exists():
            try:
                if scoring.apply_heatmap(tl, json.loads(heat.read_text(encoding="utf-8"))):
                    rep.note("Courbe YouTube « Moments les plus revus » utilisée : les passages les plus rejoués "
                             "sont prioritaires.")
            except (OSError, ValueError):
                pass
        _check(cancel)
        picked = scoring.select(sentences, tl, params["nb_clips"], params["duree_min"], params["duree_max"])
        if len(picked) < params["nb_clips"]:
            rep.note(f"La vidéo est trop courte pour {params['nb_clips']} clips sans chevauchement : "
                     f"{len(picked)} proposés.")
        counts = metadata.full_counts(words)
        defaults = config.clean_clip(job.get("options") or config.load_settings()["clip"])
        clips = []
        for k, c in enumerate(picked, 1):
            start, end = scoring.padded_bounds(c, words, sentences, tl.duration)
            cw = words_between(words, start, end)
            text = " ".join(w["w"] for w in cw)
            meta = metadata.clip_meta(sentences, c.s0, c.s1, text, counts, len(words), data.get("language", ""),
                                      job.get("titre", ""))
            first = sentences[c.s0].text if c.s0 >= 0 else text
            clips.append({
                "n": k, "nom": f"Clip {k:02d}", "coche": True, "debut": round(start, 3), "fin": round(end, 3),
                "score": c.score, "details": scoring.parts_for_ui(c), "raisons": scoring.reasons(c, sentences),
                "premiere_phrase": metadata.shorten(first, 22, 140), "texte": text,
                "mots": rel_words(cw, start), "accroche": meta["accroche"], "description": meta["description"],
                "hashtags": meta["hashtags"], "options": dict(defaults), "miniature": f"clip_{k:02d}.jpg",
                "export": {"etat": "", "progression": 0.0, "fichier": "", "erreur": ""},
                "apercu": {"etat": "", "fichier": "", "version": 0},
            })
            rep.step("analyse", 0.3 + 0.3 * k / max(1, len(picked)))
        # Visage de chaque clip : miniature 9:16 centrée dessus, et cadrage de l'aperçu en direct
        rep.step("analyse", 0.65, "Préparation des miniatures…")
        engine = recadrage.FaceEngine(want_mouth=False)
        try:
            for i, c in enumerate(clips):
                _check(cancel)
                times = [c["debut"] + (c["fin"] - c["debut"]) * f for f in (0.15, 0.4, 0.65, 0.9)]
                c["visage_x"] = recadrage.face_center(src, times, info, engine)
                _thumb_916(src, c["debut"] + min(1.5, (c["fin"] - c["debut"]) / 3), d / c["miniature"], info,
                           c["visage_x"])
                rep.step("analyse", 0.65 + 0.35 * (i + 1) / max(1, len(clips)))
        finally:
            engine.close()
        with jm.lock:
            job["clips"] = clips
            job["energie"] = scoring.energy_profile(tl)
        took = time.time() - t0
        jm.update(jid, force=True, etat="termine", etape="", progression=1.0, termine_le=_now(),
                  message=f"{len(clips)} moments trouvés en {media.fmt_time(took)}")
        jm.export(jid, [c["n"] for c in clips])  # la découpe des clips commence tout de suite
    except media.Cancelled:
        jm.update(jid, force=True, etat="annule", message="Analyse annulée")
    except Exception as exc:  # noqa: BLE001
        log.exception("Analyse du projet %s", jid)
        jm.update(jid, force=True, etat="erreur", erreur=explain(exc), message="Erreur")


def _thumb_916(src: str, t: float, dst: Path, info: media.MediaInfo, cx: float) -> None:
    """Miniature verticale centrée sur le visage."""
    if info.height >= info.width * 1.2:
        media.thumbnail(src, t, dst, 180)
        return
    cw = info.height * 9 / 16
    x = int(max(0, min(info.width - cw, cx * info.width - cw / 2)))
    args = [media.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", src,
            "-frames:v", "1", "-vf", f"crop={int(cw) // 2 * 2}:{info.height}:{x}:0,scale=180:-2", "-q:v", "4", str(dst)]
    try:
        media.run(args, timeout=60)
    except Exception:  # noqa: BLE001
        pass
    if not dst.exists():
        media.thumbnail(src, t, dst, 180)


def _download(jm, jid: str, job: dict, d: Path, rep: Reporter, cancel) -> str:
    """Lien YouTube, TikTok, Twitch… : téléchargement de la vidéo dans le projet."""
    from . import download

    rep.step("telechargement", 0.0, "Connexion au site…", force=True)

    def on_info(meta):
        with jm.lock:
            job["titre"] = meta["titre"]
            job["source"]["nom"] = meta["titre"]
            job["miniature_source"] = meta["miniature"]
        jm.save(job)

    res = download.download(download.normalize_url(job["source"]["url"]), d, "1080",
                            lambda f, m: rep.step("telechargement", f, m), cancel, None, None, on_info)
    if res.get("heatmap"):
        (d / "heatmap.json").write_text(json.dumps(res["heatmap"]), encoding="utf-8")
    with jm.lock:
        job["source"]["chemin"] = res["path"]
        job["titre"] = res["title"]
        job["source"]["nom"] = res["title"]
    jm.save(job)
    rep.step("telechargement", 1.0, "Vidéo téléchargée", force=True)
    return res["path"]


def words_between(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["s"] >= start - 0.05 and w["e"] <= end + 0.3 and w["s"] < end]


def rel_words(words: list[dict], start: float) -> list[dict]:
    return [{"w": w["w"], "s": round(max(0.0, w["s"] - start), 3), "e": round(max(0.0, w["e"] - start), 3)}
            for w in words]


# --------------------------------------------------------------------------------------------
# 2. Aperçu rapide (5 s, basse qualité) et export
# --------------------------------------------------------------------------------------------
def _render(jm, jid: str, clip: dict, out: Path, cancel, progress, preview: bool) -> dict:
    job = jm.jobs[jid]
    src = job["source"]["chemin"]
    if not src or not Path(src).exists():
        raise RuntimeError("La vidéo source est introuvable (déplacée ou supprimée). Ajoute-la de nouveau.")
    info = media.probe(src)
    opts = config.clean_clip(clip.get("options"))
    start, end = float(clip["debut"]), float(clip["fin"])
    engine = None
    if opts["format"] in ("visage", "split"):
        engine = recadrage.FaceEngine(want_mouth=True)
    try:
        plan_end = min(end, start + rendu.PREVIEW_SECONDS * 2.5) if preview else end
        plan = recadrage.build_plan(src, start, plan_end, info, engine, opts, cancel, seed=f"{jid}-{clip['n']}")
    finally:
        if engine is not None:
            engine.close()
    credit = job.get("credit", "")
    res = rendu.render_clip(src, start, end, out, plan, info, clip["mots"], opts, progress, cancel,
                            hook=clip.get("accroche", ""), credit=credit, preview=preview)
    res["note"] = plan.get("note", "")
    return res


def preview(jm, jid: str, n: int, cancel: threading.Event) -> None:
    job = jm.jobs.get(jid)
    clip = next((c for c in (job or {}).get("clips", []) if c["n"] == n), None)
    if clip is None:
        return
    d = jm.dir(jid)
    ap = clip.setdefault("apercu", {"etat": "", "fichier": "", "version": 0})
    version = int(ap.get("version", 0)) + 1
    out = d / f"apercu_{n:02d}_{version}.mp4"
    ap.update(etat="en_cours", erreur="")
    jm.save(job)
    try:
        res = _render(jm, jid, clip, out, cancel, lambda f: None, preview=True)
        old = ap.get("fichier")
        if old and (d / old).exists() and old != out.name:
            (d / old).unlink(missing_ok=True)
        ap.update(etat="pret", fichier=out.name, version=version, note=res.get("note", ""))
    except media.Cancelled:
        ap.update(etat="", erreur="")
    except Exception as exc:  # noqa: BLE001
        log.exception("Aperçu du clip %s/%s", jid, n)
        ap.update(etat="erreur", erreur=explain(exc))
    jm.save(job)


def safe_name(text: str, fallback: str = "video") -> str:
    """Nom de dossier ou de fichier valable sous Windows (accents et espaces gardés)."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or "")
    text = " ".join(text.split()).strip(" .…")
    return text[:60] or fallback


def signature(c: dict, job: dict) -> str:
    """Empreinte de tout ce qui change l'image d'un clip : sert à savoir s'il faut le refaire."""
    import hashlib

    data = json.dumps([c.get("options"), c.get("debut"), c.get("fin"), c.get("accroche"),
                       [w["w"] for w in c.get("mots", [])], job.get("credit")], sort_keys=True, ensure_ascii=False)
    return hashlib.md5(data.encode("utf-8")).hexdigest()[:12]


def export(jm, jid: str, ns: list[int], cancel: threading.Event) -> None:
    """Export par lot des clips cochés, l'un après l'autre (progression par clip et au total)."""
    job = jm.jobs[jid]
    clips = [c for c in job["clips"] if c["n"] in ns]
    folder = config.SORTIES / safe_name(job.get("titre", ""), job["id"])
    folder.mkdir(parents=True, exist_ok=True)
    state = {"etat": "en_cours", "total": len(clips), "fait": 0, "progression": 0.0, "clip": None,
             "reste": None, "dossier": str(folder), "erreurs": 0, "debut": time.time()}
    with jm.lock:
        job["export"] = state
        for c in clips:
            c["export"] = {"etat": "attente", "progression": 0.0, "fichier": "", "erreur": ""}
    jm.save(job)
    durations = [max(1.0, float(c["fin"]) - float(c["debut"])) for c in clips]
    total_d = sum(durations) or 1.0
    t0 = time.time()
    done_d = 0.0
    try:
        for idx, c in enumerate(clips):
            _check(cancel)
            opts = config.clean_clip(c.get("options"))
            base = f"clip{c['n']:02d}_{opts['style']}"
            out = folder / f"{base}.mp4"
            c["export"].update(etat="en_cours", progression=0.0, signature=signature(c, job))
            state["clip"] = c["n"]

            def prog(frac, c=c, idx=idx):
                c["export"]["progression"] = round(frac, 3)
                overall = (done_d + durations[idx] * frac) / total_d
                state["progression"] = round(overall, 4)
                spent = time.time() - t0
                state["reste"] = round(spent / overall * (1 - overall)) if overall > 0.03 else None
                jm.save(job, force=False)

            try:
                res = _render(jm, jid, c, out, cancel, prog, preview=False)
                (folder / f"{base}.txt").write_text(_txt(c, job), encoding="utf-8")
                (folder / f"{base}.srt").write_text(soustitres.to_srt(res["mots"]), encoding="utf-8")
                c["export"].update(etat="pret", progression=1.0, fichier=str(out), note=res.get("note", ""),
                                   duree=res["duree"])
            except media.Cancelled:
                raise
            except Exception as exc:  # noqa: BLE001
                log.exception("Export du clip %s/%s", jid, c["n"])
                c["export"].update(etat="erreur", erreur=explain(exc))
                state["erreurs"] += 1
            done_d += durations[idx]
            state["fait"] = idx + 1
            state["progression"] = round(done_d / total_d, 4)
            jm.save(job)
        state.update(etat="termine", progression=1.0, reste=0, clip=None, duree=round(time.time() - t0))
    except media.Cancelled:
        for c in clips:
            if c["export"]["etat"] in ("attente", "en_cours"):
                c["export"].update(etat="annule", progression=0.0)
        for f in folder.glob("*.tmp.mp4"):
            f.unlink(missing_ok=True)
        state.update(etat="annule", clip=None, reste=None)
    finally:
        jm.save(job)


def _txt(c: dict, job: dict) -> str:
    lines = [c.get("description", "").strip(), "", " ".join(c.get("hashtags", [])[:5])]
    credit = job.get("credit", "")
    if credit:
        lines += ["", f"Crédit : {credit}"]
    return "\n".join(lines).strip() + "\n"


# --------------------------------------------------------------------------------------------
# 3. Modifications d'un clip depuis l'interface
# --------------------------------------------------------------------------------------------
def realign(old: list[dict], new_text: str) -> list[dict]:
    """Applique un texte corrigé à la main en gardant le minutage des mots inchangés."""
    new_tokens = new_text.split()
    if not new_tokens:
        return []
    old_tokens = [w["w"] for w in old]
    sm = difflib.SequenceMatcher(a=[t.lower() for t in old_tokens], b=[t.lower() for t in new_tokens],
                                 autojunk=False)
    out: list[dict] = []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            for i, j in zip(range(a0, a1), range(b0, b1)):
                out.append({**old[i], "w": new_tokens[j]})
            continue
        if b1 == b0:
            continue
        if a1 > a0:
            s, e = old[a0]["s"], old[a1 - 1]["e"]
        else:
            s = old[a0 - 1]["e"] if a0 > 0 else (old[0]["s"] if old else 0.0)
            e = old[a0]["s"] if a0 < len(old) else s + 0.3 * (b1 - b0)
            if e - s < 0.15 * (b1 - b0):
                e = s + 0.15 * (b1 - b0)
        chunk = new_tokens[b0:b1]
        total_chars = sum(len(t) for t in chunk) or 1
        t = s
        for tok in chunk:
            dur = (e - s) * len(tok) / total_chars
            out.append({"w": tok, "s": round(t, 3), "e": round(t + dur, 3)})
            t += dur
    out.sort(key=lambda w: w["s"])
    return out


def edit_clip(jm, jid: str, n: int, patch: dict) -> tuple[bool, str]:
    job = jm.jobs.get(jid)
    if not job:
        return False, "Projet introuvable."
    clip = next((c for c in job["clips"] if c["n"] == n), None)
    if not clip:
        return False, "Clip introuvable."
    with jm.lock:
        if isinstance(patch.get("nom"), str):
            clip["nom"] = " ".join(patch["nom"].split())[:60] or clip["nom"]
        if "coche" in patch:
            clip["coche"] = bool(patch["coche"])
        for key in ("accroche", "description"):
            if isinstance(patch.get(key), str):
                val = " ".join(patch[key].split())
                clip[key] = " ".join(val.split()[:8]) if key == "accroche" else val[:300]
        if "hashtags" in patch:
            tags = patch["hashtags"]
            if isinstance(tags, str):
                tags = tags.replace(",", " ").split()
            clip["hashtags"] = [t if t.startswith("#") else "#" + t for t in tags if t.strip("#")][:5]
        if "debut" in patch or "fin" in patch:
            try:
                start = float(patch.get("debut", clip["debut"]))
                end = float(patch.get("fin", clip["fin"]))
            except (TypeError, ValueError):
                return False, "Début ou fin invalide."
            dur_video = float(job.get("duree") or end)
            start, end = max(0.0, start), min(end, dur_video)
            if end - start < 3:
                return False, "Le clip doit durer au moins 3 secondes."
            if end - start > 180:
                return False, "Le clip ne peut pas dépasser 3 minutes."
            tpath = jm.dir(jid) / "transcription.json"
            words = json.loads(tpath.read_text(encoding="utf-8"))["words"] if tpath.exists() else []
            clip["debut"], clip["fin"] = round(start, 3), round(end, 3)
            cw = words_between(words, start, end)
            clip["mots"] = rel_words(cw, start)
            clip["texte"] = " ".join(w["w"] for w in cw)
        if isinstance(patch.get("mot"), dict):  # correction d'un mot mal transcrit
            i = patch["mot"].get("i")
            txt = " ".join(str(patch["mot"].get("w", "")).split())
            if isinstance(i, int) and 0 <= i < len(clip["mots"]):
                if txt:
                    clip["mots"][i]["w"] = txt
                else:
                    clip["mots"].pop(i)
                clip["texte"] = " ".join(w["w"] for w in clip["mots"])
        if isinstance(patch.get("texte"), str):
            new_text = " ".join(patch["texte"].split())
            if new_text != " ".join(w["w"] for w in clip["mots"]):
                clip["mots"] = realign(clip["mots"], new_text)
                clip["texte"] = new_text
        if isinstance(patch.get("options"), dict):
            clip["options"] = config.clean_clip({**clip.get("options", {}), **patch["options"]})
    jm.save(job)
    if isinstance(patch.get("options"), dict):  # les derniers réglages deviennent ceux par défaut
        config.save_settings({"clip": clip["options"]})
    return True, "Enregistré."


def apply_to_all(jm, jid: str, n: int) -> int:
    job = jm.jobs.get(jid)
    src = next((c for c in (job or {}).get("clips", []) if c["n"] == n), None)
    if not src:
        return 0
    with jm.lock:
        for c in job["clips"]:
            c["options"] = dict(src["options"])
    jm.save(job)
    return len(job["clips"])
