"""Téléchargement des vidéos avec yt-dlp (YouTube, TikTok, Twitch, Kick, X…)."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Callable

from . import config, media

SUPPORTED_HINT = "YouTube, TikTok, Twitch, Kick, X (Twitter), Instagram, Facebook, Vimeo…"


def _format_for(quality: str) -> tuple[str, list[str]]:
    if quality == "max":
        return "bv*+ba/b", ["res", "fps", "vcodec:h264", "acodec:m4a"]
    h = int(quality)
    # On préfère le H.264 : bien plus rapide à décoder sur un PC sans carte graphique.
    return (f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b",
            [f"res:{h}", "fps", "vcodec:h264", "acodec:m4a"])


def _js_runtimes() -> dict:
    exe_dir = Path(sys.executable).parent
    for name in ("deno.exe", "deno"):
        cand = exe_dir / name
        if cand.exists():
            return {"deno": {"path": str(cand)}}
    return {"deno": {}}


def best_thumbnail(info: dict) -> str:
    """Vignette la plus grande en 16:9 (pour l'afficher dans l'interface)."""
    thumbs = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    wide = [t for t in thumbs if (t.get("width") or 0) >= 480]
    if wide:
        return max(wide, key=lambda t: (t.get("width") or 0)).get("url", "")
    return info.get("thumbnail") or (thumbs[-1]["url"] if thumbs else "")


def quick_info(url: str) -> dict:
    """Titre, vignette et durée d'un lien, sans télécharger la vidéo (aperçu avant de lancer)."""
    import yt_dlp
    from yt_dlp.utils import DownloadError

    settings = config.load_settings()
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True,
            "js_runtimes": _js_runtimes(), "extract_flat": "in_playlist"}
    if settings.get("cookies_navigateur"):
        opts["cookiesfrombrowser"] = (settings["cookies_navigateur"],)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
    except DownloadError as exc:
        raise RuntimeError(explain_error(str(exc))) from exc
    if not info:
        raise RuntimeError("Aucune vidéo trouvée à ce lien.")
    if info.get("_type") == "playlist":
        raise RuntimeError("C'est une playlist : colle le lien d'une seule vidéo.")
    return {
        "titre": info.get("title") or "Vidéo",
        "auteur": info.get("uploader") or info.get("channel") or "",
        "duree": info.get("duration") or 0,
        "miniature": best_thumbnail(info),
        "site": info.get("extractor_key") or "",
        "direct": bool(info.get("is_live")),
    }


def download(url: str, out_dir: Path, quality: str, progress: Callable[[float, str], None],
             cancel: threading.Event, start: float | None = None, end: float | None = None,
             on_info: Callable[[dict], None] | None = None) -> dict:
    """Télécharge la vidéo dans out_dir/source.mp4. Renvoie titre, auteur, chemin."""
    import yt_dlp
    from yt_dlp.utils import DownloadError

    out_dir.mkdir(parents=True, exist_ok=True)
    fmt, sort = _format_for(quality)
    settings = config.load_settings()
    state = {"phase": 0, "phases": 1, "last_file": None}

    def hook(d: dict) -> None:
        if cancel.is_set():
            raise media.Cancelled()
        if d.get("status") == "downloading":
            fname = d.get("filename")
            if state["last_file"] and fname != state["last_file"]:
                state["phase"] = min(state["phase"] + 1, state["phases"] - 1)
            state["last_file"] = fname
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = 0.0
            if total:
                frac = d.get("downloaded_bytes", 0) / total
            elif d.get("fragment_count"):
                frac = (d.get("fragment_index") or 0) / d["fragment_count"]
            overall = (state["phase"] + min(frac, 1.0)) / state["phases"]
            speed = d.get("speed") or 0
            eta = d.get("eta")
            msg = "Téléchargement"
            if speed:
                msg += f" · {speed / 1_048_576:.1f} Mo/s"
            if eta:
                msg += f" · encore {media.fmt_time(eta)}"
            progress(overall * 0.97, msg)
        elif d.get("status") == "finished":
            progress(min(0.97, (state["phase"] + 1) / state["phases"] * 0.97), "Assemblage de la vidéo…")

    opts = {
        "format": fmt,
        "format_sort": sort,
        "outtmpl": str(out_dir / "source.%(ext)s"),
        "merge_output_format": "mp4",
        "ffmpeg_location": media.ffmpeg_exe(),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
        "windowsfilenames": True,
        "js_runtimes": _js_runtimes(),
        "overwrites": True,
    }
    browser = settings.get("cookies_navigateur") or ""
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    if start is not None or end is not None:
        from yt_dlp.utils import download_range_func

        opts["download_ranges"] = download_range_func(None, [(start or 0, end or float("inf"))])
        opts["force_keyframes_at_cuts"] = False

    progress(0.0, "Connexion au site…")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                raise RuntimeError("Aucune vidéo trouvée à ce lien.")
            if info.get("_type") == "playlist":
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    raise RuntimeError("Cette playlist est vide.")
                info = entries[0]
            if info.get("is_live"):
                raise RuntimeError("Ce live est encore en cours. Attends la fin du live (la rediffusion) puis réessaie.")
            state["phases"] = len(info.get("requested_formats") or []) or 1
            if on_info is not None:  # la vidéo s'affiche dans l'interface avant la fin du téléchargement
                on_info({"titre": info.get("title") or "Vidéo",
                         "auteur": info.get("uploader") or info.get("channel") or "",
                         "duree": info.get("duration") or 0, "miniature": best_thumbnail(info)})
            info = ydl.process_ie_result(info, download=True)
    except media.Cancelled:
        raise
    except DownloadError as exc:
        if cancel.is_set():
            raise media.Cancelled() from exc
        raise RuntimeError(explain_error(str(exc))) from exc

    files = sorted(out_dir.glob("source.*"), key=lambda p: p.stat().st_size, reverse=True)
    files = [f for f in files if f.suffix.lower() not in (".part", ".ytdl", ".json") and ".f" not in f.stem[6:]]
    if not files:
        raise RuntimeError("Le téléchargement n'a produit aucun fichier vidéo.")
    progress(1.0, "Vidéo téléchargée")
    return {
        "path": str(files[0]),
        "title": info.get("title") or "Vidéo",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "webpage_url": info.get("webpage_url") or url,
        "extractor": info.get("extractor_key") or "",
        "heatmap": info.get("heatmap") or None,
        "miniature": best_thumbnail(info),
    }


def explain_error(text: str) -> str:
    """Transforme une erreur yt-dlp en message clair en français."""
    low = text.lower()
    if "unsupported url" in low or "no suitable" in low:
        return f"Ce lien n'est pas pris en charge. Sites acceptés : {SUPPORTED_HINT}"
    if "private" in low:
        return "Cette vidéo est privée. Elle doit être publique (ou non répertoriée) pour être téléchargée."
    if "sign in" in low or "bot" in low or "cookies" in low or "login" in low:
        return ("Le site demande une connexion. Dans Réglages, choisis ton navigateur dans « Cookies du navigateur » "
                "(Firefox marche le mieux), puis réessaie.")
    if "members-only" in low or "subscriber" in low or "premium" in low:
        return "Cette vidéo est réservée aux abonnés ou membres : impossible de la télécharger."
    if "age" in low and "restrict" in low:
        return "Vidéo limitée par l'âge. Active les cookies du navigateur dans Réglages, puis réessaie."
    if "429" in low or "too many requests" in low:
        return "Le site bloque temporairement trop de demandes. Patiente quelques minutes puis réessaie."
    if "403" in low or "forbidden" in low:
        return ("Le site a refusé le téléchargement. Ferme Pépite et relance « Lancer_Pepite.bat » "
                "(ça met yt-dlp à jour), puis réessaie.")
    if "404" in low or "not found" in low or "unavailable" in low or "removed" in low:
        return "Vidéo introuvable : le lien est faux ou la vidéo a été supprimée."
    if "geo" in low or "country" in low:
        return "Cette vidéo n'est pas disponible dans ton pays."
    if "timed out" in low or "connection" in low or "network" in low or "resolve" in low:
        return "Problème de connexion Internet. Vérifie ton Wi-Fi puis réessaie."
    if "no space" in low or "errno 28" in low:
        return "Plus assez d'espace sur le disque. Supprime d'anciens projets puis réessaie."
    if "ffmpeg" in low:
        return "Erreur pendant l'assemblage de la vidéo (FFmpeg). Réessaie avec une autre qualité."
    clean = text.replace("ERROR:", "").strip()
    return "Téléchargement impossible : " + (clean[:220] if clean else "erreur inconnue.")


def is_url(text: str) -> bool:
    text = text.strip().lower()
    return text.startswith(("http://", "https://", "www.")) and " " not in text


def normalize_url(text: str) -> str:
    text = text.strip()
    if text.lower().startswith("www."):
        text = "https://" + text
    return text


def safe_name(name: str, fallback: str = "video") -> str:
    keep = "".join(c if c.isalnum() or c in " -_." else "_" for c in name).strip(" ._")
    return (keep or fallback)[:80]


def env_path_setup() -> None:
    """Ajoute le dossier Scripts du venv au PATH (deno pour YouTube, etc.)."""
    exe_dir = str(Path(sys.executable).parent)
    if exe_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = exe_dir + os.pathsep + os.environ.get("PATH", "")
