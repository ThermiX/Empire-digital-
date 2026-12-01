"""Outils FFmpeg : binaire fourni par imageio-ffmpeg, analyse des fichiers, audio."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import config

_ffmpeg_path: str | None = None
_lock = threading.Lock()

# Sous Windows, on évite qu'une fenêtre noire s'ouvre pour chaque appel FFmpeg.
CREATE_FLAGS = 0x08000000 if config.IS_WINDOWS else 0


class Cancelled(Exception):
    """Levée quand l'utilisateur annule un projet."""


class FFmpegMissing(RuntimeError):
    """FFmpeg introuvable ou sans les sous-titres (libass)."""


FFMPEG_HELP = ("FFmpeg est introuvable. Solution : télécharge « ffmpeg-release-essentials.zip » sur "
               "https://www.gyan.dev/ffmpeg/builds/, ouvre le dossier « bin » du zip et copie ffmpeg.exe "
               "dans le dossier « ffmpeg » de Pépite, puis relance Pépite.")


def _candidates() -> list[str]:
    exe = "ffmpeg.exe" if config.IS_WINDOWS else "ffmpeg"
    out = [str(config.ROOT / "ffmpeg" / exe), str(config.ROOT / "ffmpeg" / "bin" / exe), str(config.BIN / exe)]
    found = shutil.which("ffmpeg")
    if found:
        out.append(found)
    try:
        import imageio_ffmpeg

        out.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    return [p for p in dict.fromkeys(out) if Path(p).is_file()]


def _has_libass(path: str) -> bool:
    try:
        res = subprocess.run([path, "-hide_banner", "-filters"], capture_output=True, timeout=20,
                             creationflags=CREATE_FLAGS)
        return b" subtitles " in res.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def ffmpeg_exe() -> str:
    """FFmpeg du dossier de Pépite, sinon du PATH, sinon celui installé avec Python (imageio-ffmpeg)."""
    global _ffmpeg_path
    with _lock:
        if _ffmpeg_path:
            return _ffmpeg_path
        cands = _candidates()
        if not cands:
            raise FFmpegMissing(FFMPEG_HELP)
        chosen = next((c for c in cands if _has_libass(c)), None)
        if chosen is None:
            raise FFmpegMissing("Ton FFmpeg ne sait pas écrire les sous-titres (libass manquant). Solution : "
                                "prends la version « essentials » sur https://www.gyan.dev/ffmpeg/builds/ et "
                                "mets ffmpeg.exe dans le dossier « ffmpeg » de Pépite.")
        _ffmpeg_path = chosen
        return chosen


def popen(args: list[str], **kw) -> subprocess.Popen:
    return subprocess.Popen(args, creationflags=CREATE_FLAGS, **kw)


def run(args: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, creationflags=CREATE_FLAGS, timeout=timeout)


@dataclass
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float
    has_video: bool
    has_audio: bool


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_RE = re.compile(r"Stream #.*?Video:.*?(\d{2,5})x(\d{2,5})")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps")
_TBR_RE = re.compile(r"(\d+(?:\.\d+)?)k?\s*tbr")
_ROT_RE = re.compile(r"rotation of\s*(-?\d+(?:\.\d+)?)")


def probe(path: str | Path) -> MediaInfo:
    """Lit durée, taille et cadence d'une vidéo (FFmpeg seul, sans ffprobe)."""
    res = run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], timeout=60)
    text = res.stderr.decode("utf-8", "replace")
    duration = 0.0
    m = _DURATION_RE.search(text)
    if m:
        duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    width = height = 0
    fps = 30.0
    has_video = False
    for line in text.splitlines():
        if "Video:" in line and "attached pic" not in line and not has_video:
            mv = _VIDEO_RE.search(line)
            if mv:
                has_video = True
                width, height = int(mv.group(1)), int(mv.group(2))
                mf = _FPS_RE.search(line) or _TBR_RE.search(line)
                if mf:
                    fps = float(mf.group(1))
    rot = _ROT_RE.search(text)
    if rot and abs(abs(float(rot.group(1))) - 90) < 1:
        width, height = height, width
    has_audio = bool(re.search(r"Stream #.*?Audio:", text))
    if duration <= 0 and not has_video and not has_audio:
        raise ValueError("Fichier vidéo illisible ou endommagé.")
    if not 1 <= fps <= 240:
        fps = 30.0
    return MediaInfo(duration, width, height, fps, has_video, has_audio)


def extract_audio(src: str | Path, dst: str | Path, start: float | None = None,
                  end: float | None = None, cancel: threading.Event | None = None) -> None:
    """Extrait la piste audio en WAV mono 16 kHz (format attendu par Whisper)."""
    args = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(src)]
    if end and end > (start or 0):
        args += ["-t", f"{end - (start or 0):.3f}"]
    args += ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    proc = popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = _wait(proc, cancel)
    if proc.returncode != 0 or not Path(dst).exists():
        raise RuntimeError("Impossible d'extraire le son de la vidéo. " + err[-300:])


def cut_copy(src: str | Path, dst: str | Path, start: float, end: float | None,
             cancel: threading.Event | None = None) -> None:
    """Garde seulement une plage de la vidéo (sans réencoder)."""
    args = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-i", str(src)]
    if end:
        args += ["-t", f"{end - start:.3f}"]
    args += ["-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero", str(dst)]
    proc = popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err = _wait(proc, cancel)
    if proc.returncode != 0:
        raise RuntimeError("Impossible de couper la vidéo. " + err[-300:])


def _wait(proc: subprocess.Popen, cancel: threading.Event | None) -> str:
    chunks: list[bytes] = []

    def drain():
        assert proc.stderr is not None
        for line in proc.stderr:
            chunks.append(line)

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    while True:
        try:
            proc.wait(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.is_set():
                proc.kill()
                proc.wait()
                raise Cancelled()
    t.join(timeout=2)
    return b"".join(chunks).decode("utf-8", "replace")


def iter_wav_chunks(path: str | Path, seconds: float = 60.0):
    """Lit un WAV 16 bits mono par blocs (évite de charger 2 h d'audio en mémoire)."""
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        n = int(sr * seconds)
        while True:
            raw = wf.readframes(n)
            if not raw:
                break
            yield sr, np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def read_frames(src: str | Path, start: float, duration: float, fps: float, width: int, height: int,
                gray: bool = False, extra_args: list[str] | None = None):
    """Générateur de frames (numpy) décodées par FFmpeg, redimensionnées à width x height."""
    pix = "gray" if gray else "bgr24"
    ch = 1 if gray else 3
    args = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error"]
    args += extra_args or []
    args += ["-ss", f"{max(0.0, start):.3f}", "-i", str(src), "-t", f"{duration:.3f}",
             "-an", "-sn", "-vf", f"fps={fps},scale={width}:{height}:flags=bilinear",
             "-f", "rawvideo", "-pix_fmt", pix, "-"]
    proc = popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**7)
    size = width * height * ch
    try:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            frame = np.frombuffer(buf, dtype=np.uint8)
            yield frame.reshape((height, width)) if gray else frame.reshape((height, width, 3))
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        proc.wait()


def thumbnail(src: str | Path, t: float, dst: str | Path, width: int = 320) -> bool:
    """Petite image JPG de la vidéo à l'instant t."""
    args = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t):.2f}", "-i", str(src),
            "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(dst)]
    try:
        return run(args, timeout=60).returncode == 0 and Path(dst).exists()
    except (OSError, subprocess.SubprocessError):
        return False


def even(v: float) -> int:
    v = int(round(v))
    return v - (v % 2)


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def open_folder(path: str | Path) -> None:
    path = str(path)
    if config.IS_WINDOWS:
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
