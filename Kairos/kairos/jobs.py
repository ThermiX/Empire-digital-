"""File d'attente des projets : un projet = une vidéo source. Tout est sauvegardé sur le disque."""
from __future__ import annotations

import copy
import json
import os
import queue
import secrets
import shutil
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import config

ACTIVE = ("attente", "en_cours")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class JobManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs: dict[str, dict] = {}
        self.cancels: dict[str, threading.Event] = {}
        self.tasks: queue.Queue = queue.Queue()
        self.edits: queue.Queue = queue.Queue()  # retouches de clips : file à part, pour ne pas attendre
        self._last_save: dict[str, float] = {}
        self.running: str | None = None
        self._load()
        self.worker = threading.Thread(target=self._loop, args=(self.tasks,), name="kairos-worker", daemon=True)
        self.worker.start()
        self.edit_worker = threading.Thread(target=self._loop, args=(self.edits,), name="kairos-edits",
                                            daemon=True)
        self.edit_worker.start()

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
            redo = []
            for c in job.get("clips", []):
                if c.get("etat") in ("rendu", "attente"):
                    c["etat"] = "attente"
                    redo.append(c["n"])
            if job.get("etat") in ACTIVE:
                job["etat"] = "attente"
                job["message"] = "Reprise après redémarrage…"
                resume.append(job["id"])
            self.jobs[job["id"]] = job
            self.cancels[job["id"]] = threading.Event()
            if job.get("etat") not in ACTIVE:
                for n in redo:  # retouche de clip interrompue
                    self.edits.put(("rerender", job["id"], n))
        for jid in sorted(resume, key=lambda j: self.jobs[j].get("cree_le", "")):
            self.tasks.put(("process", jid, None))

    def save(self, job: dict, force: bool = True) -> None:
        jid = job["id"]
        now = time.time()
        if not force and now - self._last_save.get(jid, 0) < 1.5:
            return
        self._last_save[jid] = now
        with self.lock:
            data = json.dumps(job, ensure_ascii=False, indent=1)
        d = self.dir(jid)
        if not d.exists():
            return
        tmp = d / "projet.json.tmp"
        tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, d / "projet.json")

    # ---- création ---------------------------------------------------------------------------
    def _new(self, source: dict, options: dict, title: str) -> dict:
        jid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        self.dir(jid).mkdir(parents=True, exist_ok=True)
        job = {
            "id": jid, "source": source, "titre": title, "etat": "attente", "etape": "",
            "progression": 0.0, "etape_progression": 0.0, "message": "En attente…",
            "options": options, "cree_le": now_iso(), "termine_le": "", "langue": "", "duree": 0,
            "clips": [], "erreur": "", "notes": [], "auteur": "",
        }
        with self.lock:
            self.jobs[jid] = job
            self.cancels[jid] = threading.Event()
        self.save(job)
        return job

    def create_url(self, url: str, options: dict) -> dict:
        job = self._new({"type": "lien", "url": url}, options, url)
        self.tasks.put(("process", job["id"], None))
        return self.snapshot(job["id"])

    def create_idea(self, texte: str, params: dict, options: dict) -> dict:
        words = texte.split()
        title = " ".join(words[:9]) + ("…" if len(words) > 9 else "")
        job = self._new({"type": "idee", "texte": texte, **params}, options, title or "Vidéo depuis une idée")
        self.tasks.put(("process", job["id"], None))
        return self.snapshot(job["id"])

    def create_file(self, temp_path: Path, name: str, options: dict) -> dict:
        job = self._new({"type": "fichier", "nom": name}, options, Path(name).stem)
        ext = Path(name).suffix.lower() or ".mp4"
        dst = self.dir(job["id"]) / f"source{ext}"
        shutil.move(str(temp_path), dst)
        job["source"]["chemin"] = str(dst)
        self.save(job)
        self.tasks.put(("process", job["id"], None))
        return self.snapshot(job["id"])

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
                                              "termine_le", "duree", "langue", "erreur", "auteur")}
                s["source"] = job.get("source", {}).get("url") or job.get("source", {}).get("nom")
                s["type"] = job.get("source", {}).get("type", "")
                s["nb_clips"] = sum(1 for c in job.get("clips", []) if c.get("etat") == "pret")
                s["nb_clips_total"] = len(job.get("clips", []))
                best = sorted(job.get("clips", []), key=lambda c: c.get("score", 0), reverse=True)
                s["miniature"] = next((c["miniature"] for c in best if c.get("etat") == "pret"), None)
                s["meilleur_score"] = best[0].get("score") if best else None
                out.append(s)
        out.sort(key=lambda s: s["cree_le"] or "", reverse=True)
        return out

    def queue_position(self, jid: str) -> int:
        with self.tasks.mutex:
            ids = [t[1] for t in list(self.tasks.queue) if t[0] == "process"]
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

    def retry(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job or job["etat"] in ACTIVE:
            return False
        self.cancels[jid] = threading.Event()
        self.update(jid, force=True, etat="attente", erreur="", message="En attente…")
        self.tasks.put(("process", jid, None))
        return True

    def regenerate(self, jid: str, options: dict) -> bool:
        job = self.jobs.get(jid)
        if not job or job["etat"] in ACTIVE:
            return False
        self.cancels[jid] = threading.Event()
        with self.lock:
            job["options"] = options
        self.update(jid, force=True, etat="attente", erreur="", message="Nouvelle sélection en attente…")
        self.tasks.put(("regenerate", jid, None))
        return True

    def rerender(self, jid: str, n: int) -> bool:
        job = self.jobs.get(jid)
        if not job:
            return False
        with self.lock:
            clip = next((c for c in job["clips"] if c["n"] == n), None)
            if not clip:
                return False
            clip["etat"] = "attente"
            clip["progression"] = 0.0
        self.save(job)
        self.edits.put(("rerender", jid, n))
        return True

    def delete(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job:
            return False
        if job["etat"] in ACTIVE:
            self.cancel(jid)
            for _ in range(40):
                if self.running != jid:
                    break
                time.sleep(0.25)
        with self.lock:
            self.jobs.pop(jid, None)
        shutil.rmtree(self.dir(jid), ignore_errors=True)
        return True

    # ---- boucle de travail ------------------------------------------------------------------
    def _loop(self, tasks: queue.Queue) -> None:
        from . import pipeline

        while True:
            kind, jid, arg = tasks.get()
            job = self.jobs.get(jid)
            if not job:
                continue
            if kind in ("process", "regenerate") and job["etat"] == "annule":
                continue
            if kind == "rerender":
                cancel = threading.Event()  # une retouche n'est jamais annulée par le projet
            else:
                cancel = self.cancels.setdefault(jid, threading.Event())
                cancel.clear()
            if kind != "rerender":
                self.running = jid
            try:
                if kind == "process":
                    pipeline.process(self, jid, cancel)
                elif kind == "regenerate":
                    pipeline.process(self, jid, cancel, regenerate=True)
                elif kind == "rerender":
                    pipeline.rerender(self, jid, arg, cancel)
            except Exception as exc:  # noqa: BLE001 — on ne laisse jamais mourir la file
                traceback.print_exc()
                self.update(jid, force=True, etat="erreur", erreur=f"Erreur inattendue : {exc}",
                            message="Erreur")
            finally:
                if kind != "rerender":
                    self.running = None
