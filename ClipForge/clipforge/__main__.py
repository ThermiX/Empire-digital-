"""Démarrage : python -m clipforge  (lancé par lancer.bat)."""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser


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
    """ClipForge tourne déjà (lancer.bat ouvert deux fois) : on ouvre juste le navigateur."""
    import json
    import urllib.request

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/info", timeout=2) as r:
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
        webbrowser.open(f"http://localhost:{port}/")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="ClipForge")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    parser.add_argument("--setup", action="store_true", help="télécharger les modèles puis quitter")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from . import config, download, hardware, media

    config.ensure_dirs()
    download.env_path_setup()
    hardware.setup_nvidia_dlls()
    media.ffmpeg_exe()

    if args.setup:
        from .setup_assets import main as setup_main

        setup_main()
        return

    import uvicorn

    from . import server

    wanted = args.port or config.DEFAULT_PORT
    if _already_running(wanted):
        print("ClipForge est déjà ouvert : j'ouvre le navigateur.")
        if not args.no_browser:
            webbrowser.open(f"http://localhost:{wanted}/")
        return
    port = _free_port(wanted)
    server.STATE["port"] = port
    server.warmup()
    u = server.urls()
    line = "=" * 62
    print(line)
    print("  ClipForge est lancé !")
    print(f"  Sur ce PC      : {u['local']}")
    if u["telephone"]:
        print(f"  Sur téléphone  : {u['telephone']}")
        print("  (même Wi-Fi que le PC — ou scanne le QR code ci-dessous)")
        try:
            import segno

            segno.make(u["telephone"], error="l").terminal(compact=True)
        except Exception:
            pass
    print("  Pour arrêter ClipForge : ferme cette fenêtre.")
    print(line, flush=True)
    threading.Thread(target=_wait_and_open, args=(port, not args.no_browser), daemon=True).start()
    try:
        uvicorn.run(server.app, host="0.0.0.0", port=port, log_level="warning", access_log=False)
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
