"""Démarrage : python -m pepite  (lancé par Lancer_Pepite.bat)."""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import webbrowser


def setup_logs() -> None:
    """Toutes les erreurs vont dans logs/pepite.log (le fichier garde les 3 dernières tailles de 2 Mo)."""
    from . import config

    config.LOGS.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(config.LOGS / "pepite.log", maxBytes=2_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s : %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    def hook(exc_type, exc, tb):
        logging.getLogger("pepite").critical("Erreur non prévue", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook
    threading.excepthook = lambda a: logging.getLogger("pepite").error(
        "Erreur dans %s", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def _free_port(start: int) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if not sys.platform.startswith("win"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return start


def _already_running(port: int) -> bool:
    import json
    import urllib.request

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/info", timeout=3) as r:
            return "version" in json.loads(r.read().decode("utf-8"))
    except Exception:
        return False


def _wait_and_open(port: int, open_browser: bool) -> None:
    for _ in range(120):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.25)
    if open_browser:
        webbrowser.open(f"http://127.0.0.1:{port}/")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Pépite")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    parser.add_argument("--setup", action="store_true", help="télécharger les modèles puis quitter")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from . import config, download, hardware, media

    config.ensure_dirs()
    setup_logs()
    download.env_path_setup()
    hardware.setup_nvidia_dlls()
    line = "=" * 62
    # 1. FFmpeg obligatoire : message clair s'il manque
    try:
        ff = media.ffmpeg_exe()
        logging.getLogger("pepite").info("FFmpeg : %s", ff)
    except media.FFmpegMissing as exc:
        print(line)
        print("  PROBLÈME : " + str(exc))
        print(line, flush=True)
        logging.getLogger("pepite").error(str(exc))
        if args.setup:
            sys.exit(1)
        # on lance quand même l'interface : elle affiche le même message avec la solution

    if args.setup:
        from .setup_assets import main as setup_main

        setup_main()
        return

    import uvicorn

    from . import server

    wanted = args.port or config.DEFAULT_PORT
    if _already_running(wanted):
        print("Pépite est déjà ouvert : j'ouvre le navigateur.")
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{wanted}/")
        return
    port = _free_port(wanted)
    server.STATE["port"] = port
    server.warmup()
    print(line)
    u = server.urls()
    print("  Pépite est lancé !")
    print(f"  Sur ce PC      : {u['local']}")
    if u["telephone"]:
        print(f"  Sur téléphone  : {u['telephone']}")
        print("  (même Wi-Fi que le PC, ou scanne le QR code sur la page d'accueil)")
    print("  Laisse cette fenêtre ouverte. Pour arrêter Pépite : ferme-la.")
    print(line, flush=True)
    threading.Thread(target=_wait_and_open, args=(port, not args.no_browser), daemon=True).start()
    try:
        uvicorn.run(server.app, host="0.0.0.0", port=port, log_level="warning", access_log=False)
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
