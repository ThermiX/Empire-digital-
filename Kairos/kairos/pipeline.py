"""Enchaînement complet : téléchargement -> transcription -> analyse -> sélection -> recadrage -> rendu."""
from __future__ import annotations

import difflib
import json
import os
import shutil
import threading
import time
import traceback
from pathlib import Path

from . import analysis, captions, config, download, gemini, media, metadata, reframe, render, selection
from . import transcribe as tr

STEPS = {  # (début, fin) de chaque étape dans la barre de progression globale
    "telechargement": (0.0, 0.18),
    "transcription": (0.18, 0.50),
    "analyse": (0.50, 0.58),
    "rendu": (0.58, 1.0),
}
STEP_LABELS = {
    "telechargement": "Téléchargement",
    "transcription": "Transcription",
    "analyse": "Recherche des meilleurs moments",
    "rendu": "Création des clips",
}


class Reporter:
    def __init__(self, jm, jid: str):
        self.jm, self.jid = jm, jid

    def step(self, name: str, frac: float, message: str | None = None, force: bool = False) -> None:
        a, b = STEPS[name]
        frac = max(0.0, min(1.0, frac))
        fields = {"etape": name, "etape_progression": round(frac, 4), "progression": round(a + (b - a) * frac, 4)}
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


def process(jm, jid: str, cancel: threading.Event, regenerate: bool = False) -> None:
    rep = Reporter(jm, jid)
    job = jm.jobs[jid]
    d = jm.dir(jid)
    opts = config.clean_options(job.get("options"))
    jm.update(jid, force=True, etat="en_cours", erreur="", message="Démarrage…", options=opts, notes=[])
    t0 = time.time()
    try:
        if job["source"].get("type") == "idee":  # vidéo depuis une idée
            from . import idee

            idee.process(jm, jid, job, d, opts, rep, cancel)
            took = time.time() - t0
            jm.update(jid, force=True, etat="termine", etape="", progression=1.0, termine_le=_now(),
                      message=f"Vidéo prête en {media.fmt_time(took)}")
            return
        # 1. Source ----------------------------------------------------------------------------
        src, offset, end_limit = _source(jm, jid, job, d, opts, rep, cancel)
        info = media.probe(src)
        if not info.has_audio:
            raise RuntimeError("Cette vidéo n'a pas de son : impossible de trouver les moments forts.")
        jm.update(jid, duree=round(info.duration, 1))
        _check(cancel)
        if opts.get("seulement_video"):  # l'utilisateur voulait juste la vidéo
            jm.update(jid, force=True, etat="termine", etape="", progression=1.0, termine_le=_now(),
                      message="Vidéo téléchargée")
            return

        # 2. Transcription ---------------------------------------------------------------------
        transcript = _transcript(jm, jid, d, src, info, opts, offset, end_limit, rep, cancel)
        words = transcript["words"]
        jm.update(jid, langue=transcript["language"])
        if len(words) < 20:
            raise RuntimeError("Presque aucune parole détectée dans cette vidéo. Kairos a besoin de voix "
                               "pour choisir les moments (essaie le modèle « Précis » si la voix est faible).")

        # Reprise après redémarrage : les clips sont déjà choisis, on finit juste le rendu
        if not regenerate and job.get("clips") and all("mots" in c for c in job["clips"]):
            rep.step("analyse", 1.0, "Reprise de la création des clips…", force=True)
            _render_all(jm, jid, src, info, offset, opts, rep, cancel)
            jm.update(jid, force=True, etat="termine", etape="", progression=1.0, termine_le=_now(),
                      message=f"{len(job['clips'])} clips prêts")
            return

        # 3. Analyse + sélection ---------------------------------------------------------------
        rep.step("analyse", 0.05, "Analyse du son (énergie, rires, cris)…", force=True)
        sentences = analysis.build_sentences(words)
        tl = analysis.audio_timeline(d / "audio.wav", words, sentences, cancel)
        _check(cancel)
        _use_heatmap(job, d, tl, offset, rep)
        jm.update(jid, energie=analysis.energy_profile(tl), duree_analyse=round(tl.duration, 2),
                  revus=analysis.replay_profile(tl))
        n = opts["nb_clips"]
        target = selection.effective_target(tl.duration, n, opts["duree"])
        if target < opts["duree"] - 1:
            rep.note(f"Vidéo courte ({media.fmt_time(tl.duration)}) : les clips durent environ {round(target)} s "
                     f"au lieu de {opts['duree']} s pour en obtenir {n}.")
        pool, pre = selection.shortlist(sentences, tl, target, n)
        rep.step("analyse", 0.35, "Détection des changements de scène…")
        scenes = {}
        for i, c in enumerate(pre):
            _check(cancel)
            scenes[i] = analysis.scene_features(src, c.start + offset, c.end + offset)
            rep.step("analyse", 0.35 + 0.4 * (i + 1) / max(1, len(pre)))
        selection.apply_scene_scores(pre, scenes)
        settings = config.load_settings()
        if opts.get("gemini") and settings.get("gemini_key"):
            rep.step("analyse", 0.8, "Classement par l'IA Gemini…", force=True)
            try:
                items = [{"id": i, "texte": " ".join(w["w"] for w in words[sentences[c.s0].i0:sentences[c.s1].i1 + 1]),
                          "duree": c.duration} for i, c in enumerate(pre[:25])]
                res = gemini.rank_clips(settings["gemini_key"], settings.get("gemini_model", ""), items,
                                        transcript["language"], job.get("titre", ""))
                selection.apply_ai_scores(pre, res)
            except Exception as exc:  # noqa: BLE001
                rep.note("Gemini n'a pas répondu, sélection faite en mode local. (" + str(exc)[:120] + ")")
        picked = selection.finalize(pool, pre, sentences, tl, n, target)
        if len(picked) < n:
            rep.note(f"La vidéo est trop courte pour {n} clips sans chevauchement : {len(picked)} clips créés.")
        counts = metadata.full_counts(words)
        used_titles: set = set()
        clips = []
        old = {c["n"]: c for c in job.get("clips", [])} if regenerate else {}
        for c in old.values():
            for key in ("fichier", "miniature", "srt", "couverture"):
                if c.get(key):
                    (d / c[key]).unlink(missing_ok=True)
        for k, c in enumerate(picked, 1):
            start, end = selection.padded_bounds(c, words, sentences, tl.duration)
            clip_words = words_between(words, start, end)
            text = " ".join(w["w"] for w in clip_words)
            meta = metadata.build(sentences, c.s0, c.s1, text, counts, len(words), transcript["language"],
                                  _title_hint(job), seed=k, used=used_titles)
            if c.ai:
                meta = _merge_ai(meta, c.ai)
            clips.append({
                "n": k, "debut": round(start, 3), "fin": round(end, 3), "duree": round(end - start, 1),
                "debut_source": round(start + offset, 3), "score": c.score, "details": selection.parts_for_ui(c),
                **meta, "texte": text, "mots": rel_words(clip_words, start), "etat": "attente", "progression": 0.0,
                "fichier": f"clip_{k:02d}.mp4", "miniature": f"clip_{k:02d}.jpg", "srt": f"clip_{k:02d}.srt",
                "couverture": f"clip_{k:02d}_couverture.jpg",
                "options": {}, "note": "", "version": 1,
            })
        with jm.lock:
            job["clips"] = clips
        rep.step("analyse", 1.0, f"{len(clips)} moments trouvés", force=True)

        # 4. Rendu ------------------------------------------------------------------------------
        _render_all(jm, jid, src, info, offset, opts, rep, cancel)
        took = time.time() - t0
        jm.update(jid, force=True, etat="termine", etape="", progression=1.0, termine_le=_now(),
                  message=f"{len(clips)} clips prêts en {media.fmt_time(took)}")
    except media.Cancelled:
        jm.update(jid, force=True, etat="annule", message="Annulé")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        jm.update(jid, force=True, etat="erreur", erreur=_explain(exc), message="Erreur")


def _use_heatmap(job: dict, d: Path, tl, offset: float, rep: Reporter) -> None:
    """Courbe YouTube « Moments les plus revus » : les passages les plus rejoués comptent davantage."""
    src = job.get("source", {})
    heat_file = d / "heatmap.json"
    heatmap = None
    if heat_file.exists():
        try:
            heatmap = json.loads(heat_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            heatmap = None
    # position du début de la partie analysée dans la vidéo d'origine
    t0 = float((src.get("plage") or [0])[0] or 0) if src.get("type") == "lien" else float(offset or 0)
    if analysis.apply_heatmap(tl, heatmap, t0):
        rep.note("Courbe YouTube « Moments les plus revus » utilisée : les passages que les spectateurs "
                 "rejouent le plus sont prioritaires.")
    elif "youtube" in str(src.get("site", "")).lower() or "youtu" in str(src.get("url", "")).lower():
        rep.note("YouTube ne donne pas de courbe « Moments les plus revus » pour cette vidéo (trop récente ou "
                 "pas assez vue) : le classement se fait sur le son et le texte.")


def _title_hint(job: dict) -> str:
    title = job.get("titre", "")
    return "" if title.startswith("http") else title


def _now() -> str:
    from .jobs import now_iso

    return now_iso()


def _explain(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    low = text.lower()
    if "no space left" in low or "errno 28" in low:
        return "Plus assez d'espace sur le disque. Supprime d'anciens projets puis réessaie."
    if "memoryerror" in low or isinstance(exc, MemoryError):
        return "Pas assez de mémoire (RAM). Ferme d'autres programmes ou choisis le modèle « Rapide »."
    return text


def _source(jm, jid, job, d: Path, opts, rep: Reporter, cancel) -> tuple[str, float, float | None]:
    """Renvoie (chemin de la vidéo, décalage de la plage, fin de plage)."""
    start = config.parse_timecode(opts.get("debut", ""))
    end = config.parse_timecode(opts.get("fin", ""))
    if end is not None and start is not None and end <= start:
        end = None
    src_info = job["source"]
    if src_info["type"] == "lien":
        existing = src_info.get("chemin")
        if existing and Path(existing).exists() and src_info.get("plage") == [start, end]:
            return existing, 0.0, None
        rep.step("telechargement", 0.0, "Connexion au site…", force=True)
        url = download.normalize_url(src_info["url"])

        def prog(frac, msg):
            rep.step("telechargement", frac, msg)

        def on_info(meta):
            with jm.lock:
                job["titre"] = meta["titre"]
                job["auteur"] = meta["auteur"]
                job["miniature_source"] = meta["miniature"]
                if meta["duree"]:
                    job["duree"] = round(float(meta["duree"]), 1)
            jm.save(job)

        res = download.download(url, d, opts["qualite"], prog, cancel, start, end, on_info)
        heat = d / "heatmap.json"
        if res.get("heatmap"):
            heat.write_text(json.dumps(res["heatmap"]), encoding="utf-8")
        else:
            heat.unlink(missing_ok=True)
        with jm.lock:
            src_info.update(chemin=res["path"], plage=[start, end], site=res.get("extractor", ""))
            job["titre"] = res["title"]
            job["auteur"] = res["uploader"]
            job["miniature_source"] = res.get("miniature") or job.get("miniature_source", "")
        for f in ("audio.wav", "transcription.json"):
            (d / f).unlink(missing_ok=True)
        rep.step("telechargement", 1.0, "Vidéo téléchargée", force=True)
        return res["path"], 0.0, None
    path = src_info.get("chemin")
    if not path or not Path(path).exists():
        raise RuntimeError("Le fichier vidéo de ce projet est introuvable.")
    rep.step("telechargement", 1.0, "Fichier reçu", force=True)
    return path, float(start or 0.0), end


def _transcript(jm, jid, d: Path, src, info, opts, offset, end_limit, rep: Reporter, cancel) -> dict:
    tpath = d / "transcription.json"
    wav = d / "audio.wav"
    key = {"modele": opts["modele"], "langue": opts["langue"], "debut": offset, "fin": end_limit}
    if tpath.exists() and wav.exists():
        try:
            data = json.loads(tpath.read_text(encoding="utf-8"))
            if data.get("cle") == key:
                rep.step("transcription", 1.0, "Transcription déjà faite (réutilisée)", force=True)
                return data
        except Exception:
            pass
    rep.step("transcription", 0.0, "Extraction du son…", force=True)
    media.extract_audio(src, wav, offset or None, end_limit, cancel)

    def prog(frac, msg):
        rep.step("transcription", frac, msg)

    data = tr.transcribe(str(wav), opts["modele"], opts["langue"], prog, cancel)
    data["cle"] = key
    tpath.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def words_between(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["s"] >= start - 0.05 and w["e"] <= end + 0.3 and w["s"] < end]


def rel_words(words: list[dict], start: float) -> list[dict]:
    return [{"w": w["w"], "s": round(max(0.0, w["s"] - start), 3), "e": round(max(0.0, w["e"] - start), 3)}
            for w in words]


def _merge_ai(meta: dict, ai: dict) -> dict:
    out = dict(meta)
    for src_key, dst_key in (("titre", "titre"), ("hook", "hook"), ("description", "description")):
        val = ai.get(src_key)
        if isinstance(val, str) and val.strip():
            out[dst_key] = val.strip()
    tags = ai.get("hashtags")
    if isinstance(tags, list) and tags:
        clean = []
        for t in tags:
            t = str(t).strip().replace(" ", "")
            if t and not t.startswith("#"):
                t = "#" + t
            if len(t) > 2:
                clean.append(t)
        if clean:
            out["hashtags"] = clean[:8]
    out["ia"] = True
    return out


def _render_all(jm, jid, src, info, offset, opts, rep: Reporter, cancel) -> None:
    job = jm.jobs[jid]
    clips = [c for c in job["clips"] if c["etat"] != "pret" or not (jm.dir(jid) / c["fichier"]).exists()]
    need_faces = any((c.get("options") or {}).get("recadrage", opts["recadrage"]) in ("visage", "split")
                     for c in job["clips"])
    engine = reframe.FaceEngine(want_mouth=True) if need_faces else None
    cache: dict = {"sample_times": [c["debut_source"] + c["duree"] / 2 for c in job["clips"]]}
    total = len(clips)
    try:
        for idx, clip in enumerate(clips):
            _check(cancel)
            base = idx / max(1, total)

            def prog(frac, idx=idx, clip=clip):
                clip["progression"] = round(frac, 3)
                rep.step("rendu", (idx + frac) / max(1, total),
                         f"Clip {clip['n']} / {len(job['clips'])} · {int(frac * 100)} %")

            rep.step("rendu", base, f"Recadrage du clip {clip['n']}…", force=True)
            render_one(jm, jid, clip, src, info, offset, opts, engine, cache, prog, cancel)
    finally:
        if engine is not None:
            engine.close()


def render_one(jm, jid, clip, src, info, offset, opts, engine, cache, prog, cancel) -> None:
    d = jm.dir(jid)
    copts = {**opts, **(clip.get("options") or {})}
    clip["etat"] = "rendu"
    clip["note"] = ""
    start = clip["debut"] + offset
    end = clip["fin"] + offset
    plan = reframe.build_plan(copts["recadrage"], src, start, end, info, engine, copts, cache, cancel)
    if plan.get("note"):
        clip["note"] = plan["note"]
    clip["recadrage_utilise"] = plan["mode"]
    out = d / clip["fichier"]
    thumb = d / clip["miniature"]
    thumb.unlink(missing_ok=True)
    clip.setdefault("couverture", clip["fichier"].replace(".mp4", "_couverture.jpg"))
    cover = d / clip["couverture"]
    hook = clip.get("hook", "") if copts.get("hook_ecran", True) else ""
    try:
        res = render.render_clip(src, start, end, out, plan, info, clip["mots"], hook, copts, prog, cancel, thumb,
                                 cover)
    except media.Cancelled:
        clip["etat"] = "attente"
        raise
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        clip["etat"] = "erreur"
        clip["note"] = "Ce clip n'a pas pu être créé : " + str(exc)[:200]
        jm.save(jm.jobs[jid])
        return
    # sous-titres .srt et durée de la vidéo finale (après la coupe des blancs)
    (d / clip["srt"]).write_text(captions.to_srt(res["mots"]), encoding="utf-8")
    clip["duree"] = res["duree"]
    clip["coupes"] = res["coupes"]
    clip["etat"] = "pret"
    clip["progression"] = 1.0
    clip["version"] = int(clip.get("version", 1)) + 1
    jm.save(jm.jobs[jid])


def rerender(jm, jid: str, n: int, cancel: threading.Event) -> None:
    job = jm.jobs[jid]
    clip = next((c for c in job["clips"] if c["n"] == n), None)
    if clip is None:
        return
    opts = config.clean_options(job.get("options"))
    src = job["source"].get("chemin")
    if not src or not Path(src).exists():
        clip["etat"] = "erreur"
        clip["note"] = "La vidéo source a été supprimée : impossible de refaire ce clip."
        jm.save(job)
        return
    try:
        info = media.probe(src)
        offset = float(clip.get("debut_source", clip["debut"])) - float(clip["debut"])
        copts = {**opts, **(clip.get("options") or {})}
        engine = reframe.FaceEngine() if copts["recadrage"] in ("visage", "split") else None
        try:
            def prog(frac):
                clip["progression"] = round(frac, 3)
                jm.save(job, force=False)

            render_one(jm, jid, clip, src, info, offset, opts, engine, {}, prog, cancel)
        finally:
            if engine is not None:
                engine.close()
    except media.Cancelled:
        clip["etat"] = "pret" if (jm.dir(jid) / clip["fichier"]).exists() else "erreur"
    except Exception as exc:  # noqa: BLE001
        clip["etat"] = "erreur"
        clip["note"] = "Ce clip n'a pas pu être recréé : " + str(exc)[:200]
    finally:
        jm.save(job)


# --------------------------------------------------------------------------------------------
# Modifications d'un clip depuis l'interface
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
            continue  # mots supprimés
        if a1 > a0:
            s, e = old[a0]["s"], old[a1 - 1]["e"]
        else:  # insertion : on prend la place libre autour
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
    needs_render = False
    with jm.lock:
        for key in ("titre", "hook", "description"):
            if key in patch and isinstance(patch[key], str):
                if key == "hook" and patch[key] != clip.get("hook"):
                    needs_render = True
                clip[key] = patch[key].strip()
        if "hashtags" in patch:
            tags = patch["hashtags"]
            if isinstance(tags, str):
                tags = tags.replace(",", " ").split()
            clip["hashtags"] = [t if t.startswith("#") else "#" + t for t in tags if t.strip("#")][:12]
        if "debut" in patch or "fin" in patch:
            try:
                start = float(patch.get("debut", clip["debut"]))
                end = float(patch.get("fin", clip["fin"]))
            except (TypeError, ValueError):
                return False, "Début ou fin invalide."
            if end - start < 3:
                return False, "Le clip doit durer au moins 3 secondes."
            if end - start > 180:
                return False, "Le clip ne peut pas dépasser 3 minutes."
            if abs(start - clip["debut"]) > 0.01 or abs(end - clip["fin"]) > 0.01:
                tpath = jm.dir(jid) / "transcription.json"
                words = json.loads(tpath.read_text(encoding="utf-8"))["words"] if tpath.exists() else []
                offset = clip.get("debut_source", clip["debut"]) - clip["debut"]
                dur = job.get("duree") or end
                clip["debut"], clip["fin"] = max(0.0, start), min(end, dur)
                clip["duree"] = round(clip["fin"] - clip["debut"], 1)  # recalculée au rendu
                clip["debut_source"] = round(clip["debut"] + offset, 3)
                cw = words_between(words, clip["debut"], clip["fin"])
                clip["mots"] = rel_words(cw, clip["debut"])
                clip["texte"] = " ".join(w["w"] for w in cw)
                needs_render = True
        if isinstance(patch.get("texte"), str):
            new_text = " ".join(patch["texte"].split())
            if new_text != " ".join(w["w"] for w in clip["mots"]):
                clip["mots"] = realign(clip["mots"], new_text)
                clip["texte"] = new_text
                needs_render = True
        if isinstance(patch.get("options"), dict):
            allowed = {"style", "recadrage", "couleur", "taille", "position", "mots_par_ligne", "majuscules",
                       "emojis", "hook_ecran", "barre_progression", "facecam", "split_ratio", "coupes", "zooms",
                       "sons", "musique", "logo", "logo_position"}
            merged = {**(clip.get("options") or {}), **{k: v for k, v in patch["options"].items() if k in allowed}}
            cleaned = config.clean_options({**job.get("options", {}), **merged})
            new_opts = {k: cleaned[k] for k in merged}
            if new_opts != (clip.get("options") or {}):
                clip["options"] = new_opts
                needs_render = True
    jm.save(job)
    if patch.get("rendre", True) and needs_render:
        jm.rerender(jid, n)
        return True, "Le clip est en train d'être recréé."
    return True, "Modifications enregistrées."


def free_space(jm, jid: str) -> int:
    """Supprime la vidéo source et l'audio d'un projet terminé. Renvoie les octets libérés."""
    job = jm.jobs.get(jid)
    if not job or job["etat"] in ("attente", "en_cours"):
        return 0
    d = jm.dir(jid)
    freed = 0
    for f in list(d.glob("source*")) + [d / "audio.wav"]:
        if f.exists():
            freed += f.stat().st_size
            f.unlink(missing_ok=True)
    with jm.lock:
        job["source"]["chemin"] = ""
        job["source_supprimee"] = True
    jm.save(job)
    return freed


def zip_project(jm, jid: str) -> Path:
    import zipfile

    job = jm.jobs[jid]
    d = jm.dir(jid)
    out = d / "clips.zip"
    tmp = d / "clips.zip.tmp"
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
        lines = []
        for c in sorted(job["clips"], key=lambda c: c["n"]):
            f = d / c["fichier"]
            if c.get("etat") != "pret" or not f.exists():
                continue
            base = f"clip_{c['n']:02d}_score{c.get('score', 0)}"
            z.write(f, f"{base}.mp4")
            if (d / c["srt"]).exists():
                z.write(d / c["srt"], f"{base}.srt")
            if c.get("couverture") and (d / c["couverture"]).exists():
                z.write(d / c["couverture"], f"{base}_couverture.jpg")
            txt = f"{c.get('titre', '')}\n\n{c.get('description', '')}\n\n{' '.join(c.get('hashtags', []))}\n"
            z.writestr(f"{base}.txt", txt)
            lines.append(f"Clip {c['n']} · score {c.get('score')} · {media.fmt_time(c.get('debut_source', c['debut']))}"
                         f" → {media.fmt_time(c.get('debut_source', c['debut']) + c['duree'])}\n{txt}")
        z.writestr("descriptions.txt", ("\n" + "-" * 40 + "\n").join(lines))
    os.replace(tmp, out)
    return out


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
