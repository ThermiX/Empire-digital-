"""Préparation lancée par installer.bat : FFmpeg, modèles de visage, modèle de transcription par défaut."""
from __future__ import annotations

import sys


def main() -> None:
    from . import config, hardware, media, recadrage as reframe

    print("  - FFmpeg…", end=" ", flush=True)
    print(media.ffmpeg_exe())
    for name in (reframe.YUNET, reframe.LANDMARKER):
        print(f"  - Modèle visage {name}…", end=" ", flush=True)
        print("OK" if reframe.ensure_model(name) else "pas disponible (le suivi du visage utilisera un détecteur simple)")
    print("  - Carte graphique…", end=" ", flush=True)
    hw = hardware.summary()
    print(f"transcription : {hw['transcription']} · encodage : {hw['encodage']}")
    skip = "--sans-whisper" in sys.argv
    if not skip:
        print("  - Modèle de transcription « Rapide (small) » (environ 480 Mo, une seule fois)…", flush=True)
        try:
            from faster_whisper import download_model

            download_model("small", output_dir=None, cache_dir=str(config.WHISPER_MODELS))
            print("    OK")
        except Exception as exc:  # noqa: BLE001
            print(f"    Pas maintenant ({str(exc)[:120]}). Il sera téléchargé au premier projet.")


if __name__ == "__main__":
    main()
