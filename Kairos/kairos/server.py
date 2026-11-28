"""Serveur web local (FastAPI) : interface + API, accessible depuis le téléphone sur le même Wi-Fi."""
from __future__ import annotations

import io
import ipaddress
import json
import secrets
import socket
import threading
import urllib.parse
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, captions, config, download, hardware, media, pipeline, transcribe
from .jobs import JobManager

app = FastAPI(title="Kairos", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
jm: JobManager | None = None
STATE: dict = {"port": config.DEFAULT_PORT, "hardware": None}


def manager() -> JobManager:
    global jm
    if jm is None:
        jm = JobManager()
    return jm


# --------------------------------------------------------------------------------------------
# Réseau local : adresse IP + QR code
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
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    def rank(ip: str) -> int:
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        if ip.startswith("172."):
            return 2
        return 3

    ips = [ip for ip in ips if not ip.startswith("127.") and not ip.startswith("169.254.")]
    return sorted(ips, key=rank)


def urls() -> dict:
    port = STATE["port"]
    token = _token()
    ips = lan_ips()
    lan = f"http://{ips[0]}:{port}/?t={token}" if ips else ""
    return {"local": f"http://localhost:{port}/", "telephone": lan, "ips": ips, "port": port}


def is_local(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


# --------------------------------------------------------------------------------------------
# Accès depuis le Wi-Fi protégé par un jeton (contenu dans le QR code)
# --------------------------------------------------------------------------------------------
LOCKED_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Kairos</title>
<style>body{font-family:system-ui,sans-serif;background:#0b0b10;color:#f4f4f6;display:grid;place-items:center;
min-height:100vh;margin:0;padding:24px;text-align:center}div{max-width:420px}h1{font-size:22px}
p{color:#a1a1aa;line-height:1.5}</style></head><body><div><h1>🔒 Accès protégé</h1>
<p>Pour ouvrir Kairos sur ton téléphone, scanne le QR code affiché sur ton PC
(bouton « Téléphone » en haut de l'interface).</p></div></body></html>"""


def _token() -> str:
    if not STATE.get("token"):
        STATE["token"] = config.load_settings()["token"]
    return STATE["token"]


@app.middleware("http")
async def guard(request: Request, call_next):
    if is_local(request):
        return await call_next(request)
    token = _token()
    given = request.query_params.get("t") or request.cookies.get("kairos_token") or ""
    if not secrets.compare_digest(given, token):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Accès refusé : scanne le QR code affiché sur ton PC."}, status_code=401)
        return HTMLResponse(LOCKED_PAGE, status_code=401)
    response = await call_next(request)
    if request.query_params.get("t"):
        response.set_cookie("kairos_token", token, max_age=60 * 60 * 24 * 365, samesite="lax", httponly=True)
    return response


# --------------------------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(config.WEB / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=str(config.WEB)), name="static")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest(request: Request):
    # Sur le téléphone, l'icône de l'écran d'accueil garde la clé d'accès (cookies séparés sur iPhone)
    start = "/" if is_local(request) else f"/?t={_token()}"
    data = {
        "name": "Kairos", "short_name": "Kairos", "start_url": start, "display": "standalone",
        "background_color": "#0b0b10", "theme_color": "#0b0b10",
        "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}],
    }
    return JSONResponse(data, media_type="application/manifest+json")


# --------------------------------------------------------------------------------------------
# Infos générales
# --------------------------------------------------------------------------------------------
@app.get("/api/info")
def info(request: Request):
    s = config.load_settings()
    return {
        "version": __version__,
        "urls": urls(),
        "sur_pc": is_local(request),
        "materiel": STATE.get("hardware"),
        "gemini": bool(s.get("gemini_key")),
        "medias": medias_state(),
        "options": s["options"],
        "styles": [{"id": st.id, "nom": st.label, "description": st.desc, "couleur": st.active}
                   for st in captions.STYLES.values()],
        "modeles": [{"id": k, "nom": v, "telecharge": _model_downloaded(transcribe.MODELS[k])}
                    for k, v in transcribe.MODEL_LABELS.items()],
    }


def _model_downloaded(name: str) -> bool:
    folder = config.WHISPER_MODELS
    if not folder.exists():
        return False
    key = name.replace("large-v3-turbo", "turbo")
    return any(key in p.name and (p / "snapshots").exists() for p in folder.iterdir())


@app.get("/api/qr.svg")
def qr_svg():
    import segno

    url = urls()["telephone"] or urls()["local"]
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=8, border=2, dark="#0b0b10", light="#ffffff")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.get("/api/styles/{style_id}.png")
def style_png(style_id: str, couleur: str = ""):
    if style_id not in captions.STYLES:
        raise HTTPException(404, "Style inconnu")
    couleur = couleur if (len(couleur) == 7 and couleur.startswith("#")) else ""
    cache = config.DATA / "apercus" / f"v2-{style_id}{couleur.strip('#')}.png"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        captions.style_preview(style_id, couleur).save(cache, optimize=True)
    return FileResponse(cache, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


# --------------------------------------------------------------------------------------------
# Réglages
# --------------------------------------------------------------------------------------------
@app.get("/api/reglages")
def get_settings():
    s = config.load_settings()
    key = s.get("gemini_key", "")
    return {"gemini_configuree": bool(key), "gemini_fin": key[-4:] if key else "",
            "pexels_configuree": bool(s.get("pexels_key")),
            "gemini_model": s.get("gemini_model", ""), "cookies_navigateur": s.get("cookies_navigateur", ""),
            "options": s["options"]}


@app.post("/api/reglages")
async def set_settings(request: Request):
    body = await request.json()
    patch = {}
    if "gemini_key" in body:
        patch["gemini_key"] = str(body["gemini_key"] or "").strip()
    if "gemini_model" in body:
        patch["gemini_model"] = str(body["gemini_model"] or "").strip()
    if "pexels_key" in body:
        patch["pexels_key"] = str(body["pexels_key"] or "").strip()
    if "cookies_navigateur" in body:
        b = str(body["cookies_navigateur"] or "").strip().lower()
        patch["cookies_navigateur"] = b if b in ("", "firefox", "edge", "chrome", "brave", "opera", "vivaldi") else ""
    if isinstance(body.get("options"), dict):
        patch["options"] = body["options"]
    config.save_settings(patch)
    return get_settings()


@app.post("/api/gemini/test")
async def gemini_test(request: Request):
    from . import gemini

    body = await request.json()
    key = str(body.get("gemini_key") or config.load_settings().get("gemini_key") or "").strip()
    if not key:
        return {"ok": False, "message": "Aucune clé enregistrée."}
    ok, msg = await _in_thread(gemini.test_key, key, config.load_settings().get("gemini_model", ""))
    return {"ok": ok, "message": f"Gemini fonctionne ({msg})." if ok else msg}


async def _in_thread(fn, *args):
    import anyio

    return await anyio.to_thread.run_sync(lambda: fn(*args))


# --------------------------------------------------------------------------------------------
# Projets
# --------------------------------------------------------------------------------------------
@app.get("/api/projets")
def list_jobs():
    m = manager()
    items = m.summaries()
    for it in items:
        it["position"] = m.queue_position(it["id"]) if it["etat"] == "attente" else 0
    return {"projets": items, "occupe": m.running}


@app.post("/api/projets")
async def create_jobs(request: Request):
    body = await request.json()
    raw = body.get("liens") or []
    if isinstance(raw, str):
        raw = raw.split()
    options = config.clean_options(body.get("options"))
    created, refused = [], []
    for item in raw:
        item = str(item).strip()
        if not item:
            continue
        if not download.is_url(item):
            refused.append(item)
            continue
        created.append(manager().create_url(download.normalize_url(item), options))
    if not created and refused:
        raise HTTPException(400, "Ce texte n'est pas un lien valide. Colle l'adresse complète (https://…).")
    if not created:
        raise HTTPException(400, "Colle au moins un lien de vidéo.")
    config.save_settings({"options": {**options, "seulement_video": False}})
    return {"projets": created, "refuses": refused}


@app.post("/api/idees")
async def create_idea(request: Request):
    """Vidéo depuis une idée ou un texte : voix off + fond + sous-titres."""
    body = await request.json()
    texte = str(body.get("texte") or "").strip()
    if len(texte) < 8:
        raise HTTPException(400, "Décris ton idée ou colle ton texte.")
    if len(texte) > 6000:
        raise HTTPException(400, "Texte trop long : garde-le sous 6 000 caractères (environ 4 minutes de voix).")
    voix = str(body.get("voix") or "henri")
    voix = voix if voix in ("henri", "denise", "remy", "vivienne") else "henri"
    try:
        duree = max(15, min(90, int(body.get("duree") or 45)))
    except (TypeError, ValueError):
        duree = 45
    fond = "stock" if body.get("fond") == "stock" else "degrade"
    options = config.clean_options(body.get("options"))
    job = manager().create_idea(texte, {"voix": voix, "duree_visee": duree, "fond": fond}, options)
    return {"projet": job}


ALLOWED_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv", ".ts", ".mpg", ".mpeg", ".wmv", ".3gp",
               ".mp3", ".m4a", ".wav"}


@app.put("/api/envoi")
async def upload(request: Request, nom: str = "video.mp4", options: str = "{}"):
    """Envoi d'un fichier vidéo (corps brut de la requête, pour gérer les très gros fichiers)."""
    ext = Path(nom).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, "Format non pris en charge. Envoie une vidéo (MP4, MOV, MKV, WEBM…).")
    try:
        opts = config.clean_options(json.loads(options))
    except json.JSONDecodeError:
        opts = config.clean_options({})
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
        raise HTTPException(400, "L'envoi du fichier a été interrompu. Réessaie.")
    if size < 1000:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "Le fichier reçu est vide.")
    try:
        await _in_thread(media.probe, tmp)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, "Ce fichier n'est pas une vidéo lisible.")
    job = manager().create_file(tmp, Path(nom).name, opts)
    config.save_settings({"options": opts})
    return {"projet": job}


def _job_or_404(jid: str) -> dict:
    job = manager().snapshot(jid)
    if not job:
        raise HTTPException(404, "Projet introuvable.")
    return job


@app.get("/api/projets/{jid}")
def get_job(jid: str):
    job = _job_or_404(jid)
    job["position"] = manager().queue_position(jid) if job["etat"] == "attente" else 0
    for c in job.get("clips", []):
        c.pop("mots", None)
    job["source_dispo"] = bool(job.get("source", {}).get("chemin")) and Path(job["source"]["chemin"]).exists()
    return job


@app.get("/api/projets/{jid}/clips/{n}/mots")
def get_words(jid: str, n: int):
    job = _job_or_404(jid)
    clip = next((c for c in job["clips"] if c["n"] == n), None)
    if not clip:
        raise HTTPException(404, "Clip introuvable.")
    return {"mots": clip.get("mots", []), "texte": " ".join(w["w"] for w in clip.get("mots", []))}


@app.post("/api/projets/{jid}/annuler")
def cancel_job(jid: str):
    if not manager().cancel(jid):
        raise HTTPException(404, "Projet introuvable.")
    return {"ok": True}


@app.post("/api/projets/{jid}/relancer")
def retry_job(jid: str):
    if not manager().retry(jid):
        raise HTTPException(400, "Ce projet est déjà en cours.")
    return {"ok": True}


@app.post("/api/projets/{jid}/regenerer")
async def regenerate_job(jid: str, request: Request):
    job = _job_or_404(jid)
    body = await request.json()
    if not job.get("source", {}).get("chemin") or not Path(job["source"]["chemin"]).exists():
        raise HTTPException(400, "La vidéo source a été supprimée : relance plutôt un nouveau projet.")
    opts = config.clean_options({**job.get("options", {}), **(body.get("options") or {})})
    if not manager().regenerate(jid, opts):
        raise HTTPException(400, "Ce projet est déjà en cours.")
    return {"ok": True}


@app.delete("/api/projets/{jid}")
def delete_job(jid: str):
    if not manager().delete(jid):
        raise HTTPException(404, "Projet introuvable.")
    return {"ok": True}


@app.post("/api/projets/{jid}/liberer")
def free_job_space(jid: str):
    _job_or_404(jid)
    freed = pipeline.free_space(manager(), jid)
    return {"ok": True, "octets": freed}


@app.post("/api/projets/{jid}/dossier")
def open_job_folder(jid: str, request: Request):
    if not is_local(request):
        raise HTTPException(403, "Disponible seulement sur le PC.")
    _job_or_404(jid)
    media.open_folder(manager().dir(jid))
    return {"ok": True}


@app.patch("/api/projets/{jid}/clips/{n}")
async def edit_clip(jid: str, n: int, request: Request):
    _job_or_404(jid)
    body = await request.json()
    ok, msg = pipeline.edit_clip(manager(), jid, n, body)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "message": msg}


@app.post("/api/projets/{jid}/clips/{n}/refaire")
def rerender_clip(jid: str, n: int):
    if not manager().rerender(jid, n):
        raise HTTPException(404, "Clip introuvable.")
    return {"ok": True}


def _clip_file(jid: str, n: int, kind: str) -> tuple[Path, dict, dict]:
    job = manager().jobs.get(jid)
    if not job:
        raise HTTPException(404, "Projet introuvable.")
    clip = next((c for c in job["clips"] if c["n"] == n), None)
    if not clip or not clip.get(kind):
        raise HTTPException(404, "Clip introuvable.")
    path = manager().dir(jid) / clip[kind]
    if not path.exists():
        raise HTTPException(404, "Fichier pas encore prêt.")
    return path, clip, job


@app.get("/api/lien")
async def link_info(url: str):
    """Aperçu d'un lien avant de lancer : titre, vignette, durée."""
    url = download.normalize_url(url)
    if not download.is_url(url):
        raise HTTPException(400, "Ce n'est pas un lien valide.")
    cache = STATE.setdefault("liens", {})
    if url not in cache:
        try:
            cache[url] = await _in_thread(download.quick_info, url)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc)[:300])
    return cache[url]


VIDEO_TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
               ".mkv": "video/x-matroska"}


@app.get("/api/projets/{jid}/source")
def source_video(jid: str, telecharger: int = 0):
    """La vidéo d'origine, pour la regarder dans l'interface (lecture par morceaux)."""
    job = manager().jobs.get(jid)
    if not job:
        raise HTTPException(404, "Projet introuvable.")
    path = job.get("source", {}).get("chemin")
    if not path or not Path(path).exists():
        raise HTTPException(404, "La vidéo n'est pas encore téléchargée.")
    media_type = VIDEO_TYPES.get(Path(path).suffix.lower(), "video/mp4")
    headers = {"Cache-Control": "no-cache"}
    if telecharger:  # enregistrer la vidéo complète sur le téléphone ou le PC
        name = download.safe_name(job.get("titre") or "video", "video") + Path(path).suffix.lower()
        headers["Content-Disposition"] = (f"attachment; filename=\"video{Path(path).suffix.lower()}\"; "
                                          f"filename*=UTF-8''{urllib.parse.quote(name)}")
    return FileResponse(path, media_type=media_type, headers=headers)


@app.get("/api/projets/{jid}/clips/{n}/video")
def clip_video(jid: str, n: int, telecharger: int = 0):
    path, clip, _ = _clip_file(jid, n, "fichier")
    headers = {"Cache-Control": "no-cache"}
    if telecharger:
        name = download.safe_name(clip.get("titre") or f"clip_{n}", f"clip_{n}") + ".mp4"
        quoted = urllib.parse.quote(name)
        headers["Content-Disposition"] = f"attachment; filename=\"clip_{n:02d}.mp4\"; filename*=UTF-8''{quoted}"
    return FileResponse(path, media_type="video/mp4", headers=headers)


@app.get("/api/projets/{jid}/clips/{n}/couverture")
def clip_cover(jid: str, n: int, telecharger: int = 0):
    path, clip, _ = _clip_file(jid, n, "couverture")
    headers = {"Cache-Control": "no-cache"}
    if telecharger:
        headers["Content-Disposition"] = f"attachment; filename=\"clip_{n:02d}_couverture.jpg\""
    return FileResponse(path, media_type="image/jpeg", headers=headers)


# --------------------------------------------------------------------------------------------
# Musique de fond et logo (ajoutés une fois, utilisés sur tous les clips)
# --------------------------------------------------------------------------------------------
def medias_state() -> dict:
    m = config.music_file()
    lg = config.logo_file()
    meta = {}
    try:
        meta = json.loads((config.MEDIAS / "noms.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        meta = {}
    return {
        "musique": {"nom": meta.get("musique", m.name), "taille": m.stat().st_size} if m else None,
        "logo": {"nom": meta.get("logo", lg.name), "v": int(lg.stat().st_mtime)} if lg else None,
    }


def _save_media_name(kind: str, name: str | None) -> None:
    f = config.MEDIAS / "noms.json"
    try:
        meta = json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        meta = {}
    if name:
        meta[kind] = name
    else:
        meta.pop(kind, None)
    f.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


@app.put("/api/medias/{kind}")
async def upload_media(kind: str, request: Request, nom: str = "fichier"):
    if kind not in ("musique", "logo"):
        raise HTTPException(404, "Inconnu.")
    config.MEDIAS.mkdir(parents=True, exist_ok=True)
    ext = Path(nom).suffix.lower()
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > 60_000_000:
            raise HTTPException(400, "Fichier trop gros (60 Mo maximum).")
    if len(data) < 100:
        raise HTTPException(400, "Le fichier reçu est vide.")
    if kind == "logo":
        try:
            from PIL import Image

            img = Image.open(io.BytesIO(data)).convert("RGBA")
            img.thumbnail((600, 600))
            img.save(config.MEDIAS / "logo.png")
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Ce fichier n'est pas une image (PNG ou JPG).")
    else:
        if ext not in config.MUSIC_EXT:
            raise HTTPException(400, "Format non pris en charge. Envoie un MP3, M4A, WAV, OGG ou FLAC.")
        for old in config.MEDIAS.glob("musique.*"):
            old.unlink(missing_ok=True)
        dst = config.MEDIAS / f"musique{ext}"
        dst.write_bytes(data)
        try:
            info_m = await _in_thread(media.probe, dst)
            if not info_m.has_audio:
                raise ValueError
        except Exception:  # noqa: BLE001
            dst.unlink(missing_ok=True)
            raise HTTPException(400, "Ce fichier n'est pas un son lisible.")
    _save_media_name(kind, Path(nom).name)
    return medias_state()


@app.delete("/api/medias/{kind}")
def delete_media(kind: str):
    if kind == "logo":
        (config.MEDIAS / "logo.png").unlink(missing_ok=True)
    elif kind == "musique":
        for old in config.MEDIAS.glob("musique.*"):
            old.unlink(missing_ok=True)
    else:
        raise HTTPException(404, "Inconnu.")
    _save_media_name(kind, None)
    return medias_state()


@app.get("/api/medias/logo.png")
def media_logo():
    lg = config.logo_file()
    if not lg:
        raise HTTPException(404, "Pas de logo.")
    return FileResponse(lg, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/projets/{jid}/clips/{n}/miniature")
def clip_thumb(jid: str, n: int):
    path, _, _ = _clip_file(jid, n, "miniature")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@app.get("/api/projets/{jid}/clips/{n}/srt")
def clip_srt(jid: str, n: int):
    path, _, _ = _clip_file(jid, n, "srt")
    return FileResponse(path, media_type="application/x-subrip",
                        headers={"Content-Disposition": f"attachment; filename=\"clip_{n:02d}.srt\""})


@app.get("/api/projets/{jid}/zip")
async def job_zip(jid: str):
    job = _job_or_404(jid)
    if not any(c.get("etat") == "pret" for c in job["clips"]):
        raise HTTPException(400, "Aucun clip prêt pour l'instant.")
    path = await _in_thread(pipeline.zip_project, manager(), jid)
    name = download.safe_name(job.get("titre") or "clips", "clips") + ".zip"
    return FileResponse(path, media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename=\"kairos.zip\"; "
                                                        f"filename*=UTF-8''{urllib.parse.quote(name)}"})


# --------------------------------------------------------------------------------------------
def warmup() -> None:
    """Détection du matériel en arrière-plan (quelques secondes au démarrage)."""

    def run():
        try:
            STATE["hardware"] = hardware.summary()
        except Exception as exc:  # noqa: BLE001
            STATE["hardware"] = {"transcription": "Processeur (CPU)", "encodage": "Processeur (CPU)",
                                 "erreur": str(exc)[:200]}

    threading.Thread(target=run, daemon=True).start()
    manager()
