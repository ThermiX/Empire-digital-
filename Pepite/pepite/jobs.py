"""File d'attente : chaque vidéo ajoutée est analysée l'une après l'autre. Tout est sauvegardé sur le disque.

Trois travailleurs séparés : analyse des vidéos, export des clips, aperçus rapides.
L'interface ne fait qu'envoyer des demandes : elle ne gèle jamais.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import queue
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config

log = logging.getLogger("pepite")
ACTIVE = ("attente", "en_cours")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class JobManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs: dict[str, dict] = {}
        self.cancels: dict[str, threading.Event] = {}         # analyse
        self.export_cancels: dict[str, threading.Event] = {}  # export
        self.analyses: queue.Queue = queue.Queue()
        self.exports: queue.Queue = queue.Queue()
        self.previews: queue.Queue = queue.Queue()
        self._last_save: dict[str, float] = {}
        self.running: str | None = None
        self._load()
        for q, name in ((self.analyses, "analyse"), (self.exports, "export"), (self.previews, "apercu")):
            threading.Thread(target=self._loop, args=(q,), name=f"pepite-{name}", daemon=True).start()

    # ---- persistance ------------------------------------------------------------------------
    def dir(self, job_id: str) -> Path:
        return config.PROJECTS / job_id

    def _load(self) -> None:
        config.ensure_dirs()
        resume = []
        for d in sorted(config.PROJECTS.iterdir()):
            f = d / "projet.json"
            if not f.exists():
                continue
            try:
                job = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if "analyse" not in job:  # ancien projet (autre version) : ignoré
                continue
            if job.get("etat") in ACTIVE:
                job["etat"] = "attente"
                job["message"] = "Reprise après redémarrage…"
                resume.append(job["id"])
            exp = job.get("export") or {}
            if exp.get("etat") == "en_cours":  # export interrompu par la fermeture de Pépite
                exp["etat"] = "annule"
                for c in job.get("clips", []):
                    if (c.get("export") or {}).get("etat") in ("attente", "en_cours"):
                        c["export"]["etat"] = "annule"
            for c in job.get("clips", []):
                if (c.get("apercu") or {}).get("etat") == "en_cours":
                    c["apercu"]["etat"] = ""
            self.jobs[job["id"]] = job
            self.cancels[job["id"]] = threading.Event()
        for jid in sorted(resume, key=lambda j: self.jobs[j].get("cree_le", "")):
            self.analyses.put(("analyse", jid, None))

    def save(self, job: dict, force: bool = True) -> None:
        jid = job["id"]
        now = time.time()
        if not force and now - self._last_save.get(jid, 0) < 1.0:
            return
        self._last_save[jid] = now
        with self.lock:
            data = json.dumps(job, ensure_ascii=False, indent=1)
        d = self.dir(jid)
        if not d.exists():
            return
        tmp = d / "projet.json.tmp"
        try:
            tmp.write_text(data, encoding="utf-8")
            os.replace(tmp, d / "projet.json")
        except OSError:
            log.exception("Sauvegarde du projet %s", jid)

    # ---- création ---------------------------------------------------------------------------
    def _new(self, path: str, name: str, credit: str, analyse: dict, source: dict | None = None) -> dict:
        jid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        self.dir(jid).mkdir(parents=True, exist_ok=True)
        job = {
            "id": jid, "source": source or {"type": "fichier", "chemin": path, "nom": name},
            "titre": name if source else Path(name).stem, "etat": "attente",
            "etape": "", "progression": 0.0, "message": "En attente…", "analyse": analyse, "credit": credit,
            "cree_le": now_iso(), "termine_le": "", "langue": "", "duree": 0, "largeur": 0, "hauteur": 0,
            "clips": [], "erreur": "", "notes": [], "export": None, "valide": False, "options": None,
        }
        with self.lock:
            self.jobs[jid] = job
            self.cancels[jid] = threading.Event()
        self.save(job)
        self.analyses.put(("analyse", jid, None))
        return job

    def create_url(self, url: str, credit: str, analyse: dict) -> dict:
        """Lien YouTube, TikTok, Twitch… : la vidéo est téléchargée au début de l'analyse."""
        job = self._new("", url, credit, analyse, source={"type": "lien", "url": url, "chemin": "", "nom": url})
        return self.snapshot(job["id"])

    def create_idea(self, texte: str, params: dict, credit: str, options: dict) -> dict:
        """Vidéo d'une idée : pas de page de réglages, les pastilles ont déjà tout choisi."""
        words = texte.split()
        name = " ".join(words[:9]) + ("…" if len(words) > 9 else "")
        job = self._new("", name or "Vidéo d'une idée", credit, config.clean_analyse({}),
                        source={"type": "idee", "texte": texte, "nom": name or "Vidéo d'une idée", "chemin": "",
                                **params})
        with self.lock:
            job["options"] = options
            job["valide"] = True
        self.save(job)
        return self.snapshot(job["id"])

    def validate(self, jid: str, options: dict, analyse: dict, credit: str) -> bool:
        """L'utilisateur a choisi ses réglages : la découpe peut se faire."""
        job = self.jobs.get(jid)
        if not job:
            return False
        with self.lock:
            job["options"] = options
            job["analyse"] = analyse
            job["credit"] = credit
            job["valide"] = True
        self.save(job)
        return True

    def create_path(self, path: str, credit: str, analyse: dict) -> dict:
        """Vidéo choisie sur le PC : on travaille directement dessus (aucune copie)."""
        return self.snapshot(self._new(path, Path(path).name, credit, analyse)["id"])

    def create_upload(self, temp_path: Path, name: str, credit: str, analyse: dict) -> dict:
        """Vidéo glissée dans la fenêtre : le navigateur l'envoie, on la garde dans le projet."""
        jid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        d = self.dir(jid)
        d.mkdir(parents=True, exist_ok=True)
        dst = d / ("source" + (Path(name).suffix.lower() or ".mp4"))
        shutil.move(str(temp_path), dst)
        job = {
            "id": jid, "source": {"type": "fichier", "chemin": str(dst), "nom": name}, "titre": Path(name).stem, "etat": "attente",
            "etape": "", "progression": 0.0, "message": "En attente…", "analyse": analyse, "credit": credit,
            "cree_le": now_iso(), "termine_le": "", "langue": "", "duree": 0, "largeur": 0, "hauteur": 0,
            "clips": [], "erreur": "", "notes": [], "export": None, "valide": False, "options": None,
        }
        with self.lock:
            self.jobs[jid] = job
            self.cancels[jid] = threading.Event()
        self.save(job)
        self.analyses.put(("analyse", jid, None))
        return self.snapshot(jid)

    # ---- lecture ----------------------------------------------------------------------------
    def snapshot(self, jid: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(jid)
            return copy.deepcopy(job) if job else None

    def summaries(self) -> list[dict]:
        with self.lock:
            out = []
            for job in self.jobs.values():
                s = {k: job.get(k) for k in ("id", "titre", "etat", "etape", "progression", "message", "cree_le",
                                              "duree", "largeur", "hauteur", "erreur", "credit", "valide")}
                s["nom"] = job.get("source", {}).get("nom", "")
                s["nb_clips"] = len(job.get("clips", []))
                s["position"] = self.queue_position(job["id"])
                exp = job.get("export") or {}
                s["export"] = {k: exp.get(k) for k in ("etat", "progression", "fait", "total")} if exp else None
                out.append(s)
        out.sort(key=lambda s: s["cree_le"] or "")
        return out

    def queue_position(self, jid: str) -> int:
        with self.analyses.mutex:
            ids = [t[1] for t in list(self.analyses.queue) if t[0] == "analyse"]
        return ids.index(jid) + 1 if jid in ids else 0

    # ---- actions ----------------------------------------------------------------------------
    def update(self, jid: str, force: bool = False, **fields) -> None:
        with self.lock:
            job = self.jobs.get(jid)
            if not job:
                return
            job.update(fields)
        self.save(job, force=force)

    def cancel(self, jid: str) -> bool:
        ev = self.cancels.get(jid)
        job = self.jobs.get(jid)
        if not ev or not job:
            return False
        ev.set()
        if job["etat"] == "attente":
            self.update(jid, force=True, etat="annule", message="Annulé")
        return True

    def retry(self, jid: str, analyse: dict | None = None) -> bool:
        job = self.jobs.get(jid)
        if not job or job["etat"] in ACTIVE:
            return False
        self.cancels[jid] = threading.Event()
        if analyse:
            job["analyse"] = analyse
        self.update(jid, force=True, etat="attente", erreur="", message="En attente…", progression=0.0)
        self.analyses.put(("analyse", jid, None))
        return True

    def export(self, jid: str, ns: list[int]) -> tuple[bool, str]:
        job = self.jobs.get(jid)
        if not job:
            return False, "Projet introuvable."
        if (job.get("export") or {}).get("etat") == "en_cours":
            return False, "Un export est déjà en cours pour cette vidéo."
        if not ns:
            return False, "Coche au moins un clip à exporter."
        self.export_cancels[jid] = threading.Event()
        with self.lock:
            job["export"] = {"etat": "en_cours", "total": len(ns), "fait": 0, "progression": 0.0, "clip": None,
                             "reste": None, "dossier": "", "erreurs": 0}
        self.save(job)
        self.exports.put(("export", jid, ns))
        return True, "Export lancé."

    def cancel_export(self, jid: str) -> bool:
        ev = self.export_cancels.get(jid)
        if ev is None:
            return False
        ev.set()
        return True

    def preview(self, jid: str, n: int) -> bool:
        job = self.jobs.get(jid)
        clip = next((c for c in (job or {}).get("clips", []) if c["n"] == n), None)
        if clip is None:
            return False
        clip.setdefault("apercu", {"etat": "", "fichier": "", "version": 0})["etat"] = "en_cours"
        self.save(job)
        self.previews.put(("apercu", jid, n))
        return True

    def delete(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job:
            return False
        self.cancel(jid)
        self.cancel_export(jid)
        for _ in range(40):
            if self.running != jid:
                break
            time.sleep(0.25)
        with self.lock:
            self.jobs.pop(jid, None)
        shutil.rmtree(self.dir(jid), ignore_errors=True)
        return True

    # ---- boucles de travail -------------------------------------------------------------------
    def _loop(self, tasks: queue.Queue) -> None:
        from . import pipeline

        while True:
            kind, jid, arg = tasks.get()
            job = self.jobs.get(jid)
            if not job:
                continue
            try:
                if kind == "analyse":
                    if job["etat"] == "annule":
                        continue
                    cancel = self.cancels.setdefault(jid, threading.Event())
                    cancel.clear()
                    self.running = jid
                    pipeline.analyse(self, jid, cancel)
                elif kind == "export":
                    pipeline.export(self, jid, arg, self.export_cancels.setdefault(jid, threading.Event()))
                elif kind == "apercu":
                    pipeline.preview(self, jid, arg, threading.Event())
            except Exception as exc:  # noqa: BLE001 — on ne laisse jamais mourir la file
                log.exception("Tâche %s du projet %s", kind, jid)
                if kind == "analyse":
                    self.update(jid, force=True, etat="erreur", erreur=f"Erreur inattendue : {exc}",
                                message="Erreur")
            finally:
                if kind == "analyse":
                    self.running = None
