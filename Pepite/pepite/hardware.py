"""Détection de la carte graphique : transcription (CUDA) et encodage vidéo (NVENC, QSV, AMF)."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from . import config, media

_lock = threading.Lock()
_cache: dict = {}


def setup_nvidia_dlls() -> None:
    """Rend visibles les DLL CUDA installées par pip (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    if not config.IS_WINDOWS:
        return
    for base in sys.path:
        nv = Path(base) / "nvidia"
        if not nv.is_dir():
            continue
        for bin_dir in nv.glob("*/bin"):
            try:
                os.add_dll_directory(str(bin_dir))  # type: ignore[attr-defined]
            except (OSError, AttributeError):
                pass
            if str(bin_dir) not in os.environ.get("PATH", ""):
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


def gpu_name() -> str:
    try:
        res = media.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], timeout=10)
        if res.returncode == 0:
            return res.stdout.decode("utf-8", "replace").strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        pass
    return ""


def cuda_for_whisper() -> bool:
    if os.environ.get("PEPITE_CPU") == "1":
        return False
    with _lock:
        if "cuda" in _cache:
            return _cache["cuda"]
    ok = False
    try:
        setup_nvidia_dlls()
        import ctranslate2

        ok = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        ok = False
    with _lock:
        _cache["cuda"] = ok
    return ok


def disable_cuda() -> None:
    with _lock:
        _cache["cuda"] = False


ENCODERS = ["h264_nvenc"]  # carte NVIDIA ; sinon libx264 sur le processeur


def video_encoder() -> str:
    """Premier encodeur matériel qui fonctionne vraiment, sinon libx264 (CPU)."""
    with _lock:
        if "encoder" in _cache:
            return _cache["encoder"]
    chosen = "libx264"
    if os.environ.get("PEPITE_CPU") != "1":
        ff = media.ffmpeg_exe()
        for enc in ENCODERS:
            args = [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=1080x1920:r=30:d=0.2", "-c:v", enc, "-pix_fmt", "yuv420p", "-f", "null", "-"]
            try:
                if media.run(args, timeout=20).returncode == 0:
                    chosen = enc
                    break
            except (OSError, subprocess.SubprocessError):
                continue
    with _lock:
        _cache["encoder"] = chosen
    return chosen


def fallback_to_cpu_encoder() -> None:
    with _lock:
        _cache["encoder"] = "libx264"


def encoder_args(enc: str) -> list[str]:
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0", "-maxrate", "16M",
                "-bufsize", "24M", "-profile:v", "high"]
    if enc == "h264_qsv":
        return ["-c:v", enc, "-preset", "medium", "-global_quality", "21", "-look_ahead", "0"]
    if enc == "h264_amf":
        return ["-c:v", enc, "-quality", "balanced", "-rc", "cqp", "-qp_i", "19", "-qp_p", "21", "-qp_b", "23"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high"]


def preview_args() -> list[str]:
    """Aperçu rapide : basse qualité, prêt en quelques secondes."""
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-tune", "fastdecode"]


def summary() -> dict:
    enc = video_encoder()
    cuda = cuda_for_whisper()
    labels = {"h264_nvenc": "NVIDIA (NVENC)", "h264_qsv": "Intel (Quick Sync)", "h264_amf": "AMD (AMF)",
              "libx264": "Processeur (CPU)"}
    return {
        "transcription": "Carte graphique NVIDIA (CUDA)" if cuda else "Processeur (CPU)",
        "encodage": labels.get(enc, enc),
        "gpu": gpu_name() if cuda or enc == "h264_nvenc" else "",
        "cuda": cuda,
        "encoder": enc,
        "threads": os.cpu_count() or 4,
    }
