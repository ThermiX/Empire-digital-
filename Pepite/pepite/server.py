"""Interface : petit serveur local qui sert la page web de Pépite et son API (PC + téléphone sur le même Wi-Fi)."""
from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import logging
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, config, download, hardware, idee, media, pipeline, soustitres
from .jobs import JobManager

log = logging.getLogger("pepite")
app = FastAPI(title="Pépite", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
STATE: dict = {"jm": None, "port": config.DEFAULT_PORT, "hw": None}
_jm_lock = threading.Lock()


def manager() -> JobManager:
    with _jm_lock:
        if STATE["jm"] is None:
            STATE["jm"] = JobManager()
        return STATE["jm"]


@app.exception_handler(Exception)
async def on_error(request: Request, exc: Exception):
    """L'interface ne plante jamais : toute erreur devient un message clair."""
    log.exception("Erreur sur %s", request.url.path)
    return JSONResponse({"detail": pipeline.explain(exc)}, status_code=500)


async def _in_thread(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(None, fn, *args)


# --------------------------------------------------------------------------------------------
# Téléphone : même Wi-Fi, accès protégé par une clé (dans le QR code)
# --------------------------------------------------------------------------------------------
def lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if info[4][0] not in ips:
                ips.append(info[4][0])
    except OSError:
        pass
    ips = [ip for ip in ips if not ip.startswith(("127.", "169.254."))]
    return sorted(ips, key=lambda ip: 0 if ip.startswith("192.168.") else 1 if ip.startswith("10.") else 2)


def _token() -> str:
    if not STATE.get("token"):
        STATE["token"] = config.load_settings()["token"]
    return STATE["token"]


def urls() -> dict:
    port = STATE["port"]
    ips = lan_ips()
    return {"local": f"http://127.0.0.1:{port}/",
            "telephone": f"http://{ips[0]}:{port}/?t={_token()}" if ips else ""}


def is_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


LOCKED_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Pépite</title>
<style>body{font-family:system-ui,sans-serif;background:#0E0D0B;color:#F4EFE6;display:grid;place-items:center;
min-height:100vh;margin:0;padding:24px;text-align:center}div{max-width:420px}h1{font-size:20px}
p{color:#9C9385;line-height:1.5}</style></head><body><div><h1>Accès protégé</h1>
<p>Pour ouvrir Pépite sur ton téléphone, scanne le QR code affiché sur ton PC
(bouton « Téléphone » sur la page d'accueil).</p></div></body></html>"""


@app.middleware("http")
async def guard(request: Request, call_next):
    if is_local(request):
        return await call_next(request)
    given = request.query_params.get("t") or request.cookies.get("pepite_token") or ""
    if not secrets.compare_digest(given, _token()):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Accès refusé : scanne le QR code affiché sur ton PC."}, status_code=401)
        return HTMLResponse(LOCKED_PAGE, status_code=401)
    response = await call_next(request)
    if request.query_params.get("t"):
        response.set_cookie("pepite_token", _token(), max_age=60 * 60 * 24 * 365, samesite="lax", httponly=True)
    return response


@app.get("/api/qr.svg")
def qr_svg():
    import segno

    u = urls()
    buf = io.BytesIO()
    segno.make(u["telephone"] or u["local"], error="m").save(buf, kind="svg", scale=8, border=2,
                                                            dark="#0E0D0B", light="#FFFFFF")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------------------------
# Page et informations
# --------------------------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(config.WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=str(config.WEB)), name="static")
app.mount("/fonts", StaticFiles(directory=str(config.FONTS)), name="fonts")


def ffmpeg_state() -> dict:
    try:
        return {"ok": True, "chemin": media.ffmpeg_exe(), "message": ""}
    except media.FFmpegMissing as exc:
        return {"ok": False, "chemin": "", "message": str(exc)}


@app.get("/api/info")
def info(request: Request):
    if STATE["hw"] is None:
        try:
            STATE["hw"] = hardware.summary()
        except Exception:  # noqa: BLE001
            STATE["hw"] = {"transcription": "Processeur (CPU)", "encodage": "Processeur (CPU)", "cuda": False}
    return {
        "version": __version__,
        "ffmpeg": ffmpeg_state(),
        "materiel": STATE["hw"],
        "styles": soustitres.styles_for_ui(),
        "polices": [{"id": k, "nom": v} for k, v in soustitres.FONT_LABELS.items()],
        "musiques": config.music_files(),
        "gameplay": len(config.gameplay_files()),
        "dossiers": {"sorties": str(config.SORTIES), "gameplay": str(config.GAMEPLAY),
                     "musique": str(config.MUSIQUE), "logs": str(config.LOGS)},
        "dialogue": is_local(request) and (sys.platform.startswith("win") or _has_tk()),
        "sur_pc": is_local(request),
        "urls": urls(),
        "reglages": _public_settings(),
        "cles": {"gemini": bool(config.load_settings().get("gemini_key")),
                 "pexels": bool(config.load_settings().get("pexels_key"))},
        "voix": [{"id": k, "nom": v[1], "type": v[2]} for k, v in idee.VOICES.items()],
    }


def _public_settings() -> dict:
    """Les réglages pour la page, sans les clés (elles restent sur le PC)."""
    s = dict(config.load_settings())
    for k in ("gemini_key", "pexels_key", "token"):
        s.pop(k, None)
    return s


def _has_tk() -> bool:
    try:
        import tkinter  # noqa: F401
        return bool(__import__("os").environ.get("DISPLAY"))
    except Exception:
        return False


@app.put("/api/reglages")
async def set_settings(request: Request):
    body = await request.json()
    body = {k: v for k, v in (body if isinstance(body, dict) else {}).items() if k not in ("gemini_key", "pexels_key", "token")}
    config.save_settings(body)
    return _public_settings()


@app.get("/api/gameplay/{i}")
def gameplay_video(i: int):
    """Vidéo de gameplay pour l'aperçu en direct du split-screen."""
    files = config.gameplay_files()
    if not files:
        raise HTTPException(404, "Aucune vidéo dans le dossier gameplay.")
    return FileResponse(files[i % len(files)], media_type="video/mp4")


@app.post("/api/ouvrir/{quoi}")
def open_dir(quoi: str, request: Request):
    if not is_local(request):
        raise HTTPException(400, "Ce bouton marche seulement sur le PC.")
    folder = {"sorties": config.SORTIES, "gameplay": config.GAMEPLAY, "musique": config.MUSIQUE,
              "logs": config.LOGS}.get(quoi)
    if folder is None:
        raise HTTPException(404, "Dossier inconnu.")
    folder.mkdir(parents=True, exist_ok=True)
    media.open_folder(folder)
    return {"ok": True}


# --------------------------------------------------------------------------------------------
# Ajout de vidéos
# --------------------------------------------------------------------------------------------
_PICK_SCRIPT = r"""
import json, sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk(); root.withdraw()
try:
    root.attributes("-topmost", True)
except Exception:
    pass
paths = filedialog.askopenfilenames(title="Choisir une ou plusieurs vidéos",
    filetypes=[("Vidéos", "*.mp4 *.mov *.mkv *.webm *.m4v *.avi"), ("Tous les fichiers", "*.*")])
sys.stdout.write(json.dumps(list(paths)))
"""


def _pick_files() -> list[str]:
    """Fenêtre Windows « Ouvrir » : on récupère le vrai chemin (aucune copie de la vidéo)."""
    res = subprocess.run([sys.executable, "-c", _PICK_SCRIPT], capture_output=True, timeout=600,
                         creationflags=media.CREATE_FLAGS)
    try:
        return [p for p in json.loads(res.stdout.decode("utf-8") or "[]") if p]
    except ValueError:
        return []


def _analyse_params(body: dict) -> dict:
    settings = config.load_settings()
    params = config.clean_analyse({**settings["analyse"], **(body.get("analyse") or {})})
    config.save_settings({"analyse": params})
    return params


def _credit(body: dict) -> str:
    credit = config.clean_credit(body.get("credit", config.load_settings().get("credit", "")))
    config.save_settings({"credit": credit})
    return credit


def _check_video(path: Path) -> None:
    if path.suffix.lower() not in config.VIDEO_EXT:
        raise HTTPException(400, f"« {path.name} » n'est pas une vidéo prise en charge. "
                                 "Formats acceptés : MP4, MOV, MKV, WEBM.")
    try:
        info = media.probe(path)
    except media.FFmpegMissing:
        raise
    except Exception:
        raise HTTPException(400, f"« {path.name} » est illisible ou abîmée. Essaie de la réexporter en MP4.")
    if not info.has_video:
        raise HTTPException(400, f"« {path.name} » ne contient pas d'image.")


@app.get("/api/lien")
async def link_info(url: str):
    """Aperçu d'un lien avant de lancer : titre, miniature, durée."""
    url = download.normalize_url(url)
    if not download.is_url(url):
        raise HTTPException(400, "Ce n'est pas un lien valide. Copie l'adresse complète de la vidéo (https://…).")
    cache = STATE.setdefault("liens", {})
    if url not in cache:
        try:
            cache[url] = await _in_thread(download.quick_info, url)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc)[:300])
    return cache[url]


@app.post("/api/projets")
async def create_from_link(request: Request):
    body = await request.json()
    url = download.normalize_url(str(body.get("lien") or ""))
    if not download.is_url(url):
        raise HTTPException(400, "Ce n'est pas un lien valide. Copie l'adresse complète de la vidéo (https://…).")
    return {"projet": manager().create_url(url, _credit(body), _analyse_params(body))}


@app.post("/api/idees")
async def create_idea(request: Request):
    """Vidéo d'une idée (ou de ton texte) : voix off, fond animé, sous-titres et montage."""
    body = await request.json()
    texte = idee.clean_text(str(body.get("texte") or ""))
    if len(texte.split()) < 3:
        raise HTTPException(400, "Écris ton idée ou ton texte d'abord.")
    if idee.needs_ai(texte) and not config.load_settings().get("gemini_key"):
        raise HTTPException(400, "Ton texte est court (moins de 40 mots). Pour qu'une simple idée devienne une vidéo, "
                                 "ajoute ta clé Gemini gratuite avec le bouton « Clé Gemini ». Sinon, écris ton texte "
                                 "complet de voix off (40 mots ou plus).")
    voix = body.get("voix") if body.get("voix") in idee.VOICES else "henri"
    try:
        duree = int(body.get("duree") or 45)
    except (TypeError, ValueError):
        duree = 45
    duree = duree if duree in idee.DUREES else 45
    fond = body.get("fond") if body.get("fond") in idee.FONDS else "anime"
    options = config.clean_clip({**config.load_settings()["clip"], **(body.get("options") or {})})
    config.save_settings({"clip": options})
    job = manager().create_idea(texte, {"voix": voix, "duree_visee": duree, "fond": fond}, _credit(body), options)
    return {"projet": job}


@app.post("/api/cles/gemini")
async def save_gemini_key(request: Request):
    """Vérifie la clé Gemini avant de l'enregistrer (elle reste sur ce PC, dans settings.json)."""
    from . import gemini

    body = await request.json()
    key = str(body.get("cle") or "").strip()
    if not key:
        config.save_settings({"gemini_key": "", "gemini_model": ""})
        return {"ok": True, "message": "Clé Gemini retirée."}
    ok, info = await _in_thread(gemini.test_key, key)
    if not ok:
        raise HTTPException(400, info)
    config.save_settings({"gemini_key": key, "gemini_model": info})
    return {"ok": True, "message": "Clé Gemini enregistrée : une simple idée suffit maintenant."}


@app.post("/api/cles/pexels")
async def save_pexels_key(request: Request):
    body = await request.json()
    key = str(body.get("cle") or "").strip()
    config.save_settings({"pexels_key": key})
    return {"ok": True, "message": "Clé Pexels enregistrée." if key else "Clé Pexels retirée."}


@app.post("/api/projets/{jid}/valider")
async def validate(jid: str, request: Request):
    """Réglages choisis : Pépite peut couper la vidéo."""
    body = await request.json()
    options = config.clean_clip({**config.load_settings()["clip"], **(body.get("options") or {})})
    config.save_settings({"clip": options})
    if not manager().validate(jid, options, _analyse_params(body), _credit(body)):
        raise HTTPException(404, "Cette vidéo n'existe plus dans la liste.")
    return {"ok": True}


@app.post("/api/choisir")
async def pick(request: Request):
    if not is_local(request):
        raise HTTPException(400, "Sur le téléphone, utilise le bouton « Importer une vidéo ».")
    body = await request.json()
    paths = await _in_thread(_pick_files)
    if not paths:
        return {"projets": [], "message": "Aucune vidéo choisie."}
    params, credit = _analyse_params(body), _credit(body)
    created, errors = [], []
    for p in paths:
        try:
            await _in_thread(_check_video, Path(p))
            created.append(manager().create_path(p, credit, params))
        except HTTPException as exc:
            errors.append(exc.detail)
    return {"projets": created, "erreurs": errors}


@app.put("/api/envoi")
async def upload(request: Request, nom: str = "video.mp4", credit: str = "", analyse: str = "{}"):
    """Vidéo glissée dans la fenêtre (corps brut : gère les très gros fichiers)."""
    ext = Path(nom).suffix.lower()
    if ext not in config.VIDEO_EXT:
        raise HTTPException(400, "Format non pris en charge. Formats acceptés : MP4, MOV, MKV, WEBM.")
    tmp_dir = config.DATA / "envois"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"{secrets.token_hex(6)}{ext}"
    size = 0
    try:
        with open(tmp, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
                size += len(chunk)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "L'envoi de la vidéo a été interrompu. Réessaie.")
    if size < 1000:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "Le fichier reçu est vide.")
    try:
        await _in_thread(_check_video, tmp)
    except HTTPException as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, exc.detail.replace(tmp.name, Path(nom).name))
    try:
        a = json.loads(analyse)
    except ValueError:
        a = {}
    body = {"credit": credit, "analyse": a if isinstance(a, dict) else {}}
    job = manager().create_upload(tmp, Path(nom).name, _credit(body), _analyse_params(body))
    return {"projet": job}


# --------------------------------------------------------------------------------------------
# Projets (une vidéo = un projet)
# --------------------------------------------------------------------------------------------
def _job(jid: str) -> dict:
    job = manager().snapshot(jid)
    if not job:
        raise HTTPException(404, "Cette vidéo n'existe plus dans la liste.")
    return job


@app.get("/api/projets")
def list_jobs():
    return {"projets": manager().summaries()}


@app.get("/api/projets/{jid}")
def get_job(jid: str):
    job = _job(jid)
    job["position"] = manager().queue_position(jid)
    job["source_dispo"] = bool(job["source"].get("chemin")) and Path(job["source"]["chemin"]).exists()
    for c in job.get("clips", []):  # réglages changés depuis la découpe : le clip est à refaire
        ex = c.get("export") or {}
        c["a_refaire"] = ex.get("etat") == "pret" and ex.get("signature") != pipeline.signature(c, job)
    return job


@app.patch("/api/projets/{jid}")
async def edit_job(jid: str, request: Request):
    body = await request.json()
    jm = manager()
    if jid not in jm.jobs:
        raise HTTPException(404, "Cette vidéo n'existe plus dans la liste.")
    if isinstance(body.get("credit"), str):
        jm.update(jid, force=True, credit=config.clean_credit(body["credit"]))
        config.save_settings({"credit": body["credit"]})
    return {"ok": True}


@app.post("/api/projets/{jid}/annuler")
def cancel_job(jid: str):
    if not manager().cancel(jid):
        raise HTTPException(400, "Rien à annuler.")
    return {"ok": True}


@app.post("/api/projets/{jid}/relancer")
async def retry_job(jid: str, request: Request):
    body = await request.json()
    if not manager().retry(jid, _analyse_params(body)):
        raise HTTPException(400, "Cette vidéo est déjà en cours d'analyse.")
    return {"ok": True}


@app.delete("/api/projets/{jid}")
def delete_job(jid: str):
    if not manager().delete(jid):
        raise HTTPException(404, "Cette vidéo n'existe plus dans la liste.")
    return {"ok": True}


@app.get("/api/projets/{jid}/source")
def source_video(jid: str):
    job = _job(jid)
    path = Path(job["source"].get("chemin") or "")
    if not path.exists():
        raise HTTPException(404, "La vidéo source est introuvable (déplacée ou supprimée).")
    media_type = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
                  ".mkv": "video/x-matroska"}.get(path.suffix.lower(), "video/mp4")
    return FileResponse(path, media_type=media_type)


@app.get("/api/projets/{jid}/fichier/{name}")
def job_file(jid: str, name: str):
    """Miniatures et aperçus d'un projet."""
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(400, "Nom de fichier invalide.")
    path = manager().dir(jid) / name
    if not path.exists():
        raise HTTPException(404, "Fichier introuvable.")
    mt = "video/mp4" if name.endswith(".mp4") else "image/jpeg"
    return FileResponse(path, media_type=mt, headers={"Cache-Control": "no-cache"})


@app.patch("/api/projets/{jid}/clips/{n}")
async def edit_clip(jid: str, n: int, request: Request):
    body = await request.json()
    ok, msg = pipeline.edit_clip(manager(), jid, n, body if isinstance(body, dict) else {})
    if not ok:
        raise HTTPException(400, msg)
    job = _job(jid)
    return {"clip": next(c for c in job["clips"] if c["n"] == n), "message": msg}


@app.post("/api/projets/{jid}/clips/{n}/tous")
def apply_all(jid: str, n: int):
    count = pipeline.apply_to_all(manager(), jid, n)
    return {"ok": True, "nb": count}


@app.post("/api/projets/{jid}/clips/{n}/apercu")
def make_preview(jid: str, n: int):
    if not manager().preview(jid, n):
        raise HTTPException(404, "Clip introuvable.")
    return {"ok": True}


@app.post("/api/projets/{jid}/export")
async def export(jid: str, request: Request):
    body = await request.json()
    ns = [int(x) for x in (body.get("clips") or []) if str(x).isdigit()]
    ok, msg = manager().export(jid, ns)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "message": msg}


@app.post("/api/projets/{jid}/export/annuler")
def cancel_export(jid: str):
    if not manager().cancel_export(jid):
        raise HTTPException(400, "Aucun export en cours.")
    return {"ok": True}


@app.get("/api/projets/{jid}/clips/{n}/video")
def clip_video(jid: str, n: int, telecharger: int = 0):
    """Clip exporté (pour le regarder, ou l'enregistrer dans la galerie du téléphone)."""
    job = _job(jid)
    clip = next((c for c in job["clips"] if c["n"] == n), None)
    path = Path(((clip or {}).get("export") or {}).get("fichier") or "")
    if not clip or not path.is_file():
        raise HTTPException(404, "Ce clip n'est pas encore prêt.")
    headers = {"Cache-Control": "no-cache"}
    if telecharger:
        from urllib.parse import quote

        name = f"{pipeline.safe_name(clip.get('nom', ''), 'clip')}.mp4"
        headers["Content-Disposition"] = f"attachment; filename=\"clip_{n:02d}.mp4\"; filename*=UTF-8''{quote(name)}"
    return FileResponse(path, media_type="video/mp4", headers=headers)


@app.post("/api/projets/{jid}/export/dossier")
def open_export_folder(jid: str, request: Request):
    if not is_local(request):
        raise HTTPException(400, "Sur le téléphone, appuie sur « Enregistrer » sous chaque clip.")
    job = _job(jid)
    folder = Path((job.get("export") or {}).get("dossier") or config.SORTIES)
    if not folder.exists():
        folder = config.SORTIES
    media.open_folder(folder)
    return {"ok": True}


def warmup() -> None:
    """Prépare en arrière-plan ce qui est lent (file d'attente, détection de la carte graphique)."""
    def run():
        manager()
        try:
            STATE["hw"] = hardware.summary()
        except Exception:  # noqa: BLE001
            log.exception("Détection du matériel")

    threading.Thread(target=run, daemon=True).start()
