"""Recadrage 9:16 : plein écran avec suivi du visage, split-screen avec gameplay, fond flou."""
from __future__ import annotations

import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import config, media

YUNET = "face_detection_yunet_2023mar.onnx"
LANDMARKER = "face_landmarker.task"
MODEL_URLS = {
    YUNET: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
           "face_detection_yunet_2023mar.onnx",
    LANDMARKER: "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/"
                "face_landmarker.task",
}


def ensure_model(name: str) -> Path | None:
    path = config.MODELS / name
    if path.exists() and path.stat().st_size > 10_000:
        return path
    try:
        config.MODELS.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with urllib.request.urlopen(MODEL_URLS[name], timeout=30) as r, open(tmp, "wb") as f:
            f.write(r.read())
        tmp.replace(path)
        return path
    except Exception:
        return None


@dataclass
class Face:
    x: float
    y: float
    w: float
    h: float
    score: float
    mouth: float | None = None

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


class FaceEngine:
    """YuNet pour trouver les visages, MediaPipe pour savoir quelle bouche bouge."""

    def __init__(self, want_mouth: bool = True):
        self.yunet = None
        self.haar = None
        self.landmarker = None
        self.backend = "aucun"
        p = ensure_model(YUNET)
        if p is not None:
            try:
                self.yunet = cv2.FaceDetectorYN_create(str(p), "", (320, 320), 0.6, 0.3, 50)
                self.backend = "yunet"
            except Exception:
                self.yunet = None
        if self.yunet is None:
            cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            self.haar = cv2.CascadeClassifier(str(cascade))
            self.backend = "haar"
        if want_mouth:
            p = ensure_model(LANDMARKER)
            if p is not None:
                try:
                    import mediapipe as mp  # noqa: F401
                    from mediapipe.tasks.python import BaseOptions, vision

                    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(p)),
                                                        num_faces=1, running_mode=vision.RunningMode.IMAGE)
                    self.landmarker = vision.FaceLandmarker.create_from_options(opts)
                except Exception:
                    self.landmarker = None

    def detect(self, bgr: np.ndarray) -> list[Face]:
        h, w = bgr.shape[:2]
        faces: list[Face] = []
        if self.yunet is not None:
            self.yunet.setInputSize((w, h))
            _, res = self.yunet.detect(bgr)
            if res is not None:
                for row in res:
                    faces.append(Face(float(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[-1])))
        elif self.haar is not None:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            for (x, y, fw, fh) in self.haar.detectMultiScale(gray, 1.1, 6, minSize=(max(24, w // 40),) * 2):
                faces.append(Face(float(x), float(y), float(fw), float(fh), 0.8))
        faces = [f for f in faces if f.w >= w * 0.025 and f.score >= 0.6]
        faces.sort(key=lambda f: f.w * f.h, reverse=True)
        return faces[:5]

    def mouth_open(self, bgr: np.ndarray, f: Face) -> float | None:
        if self.landmarker is None:
            return None
        import mediapipe as mp

        h, w = bgr.shape[:2]
        m = 0.45
        x0, y0 = int(max(0, f.x - f.w * m)), int(max(0, f.y - f.h * m))
        x1, y1 = int(min(w, f.x + f.w * (1 + m))), int(min(h, f.y + f.h * (1 + m)))
        crop = bgr[y0:y1, x0:x1]
        if crop.size == 0:
            return None
        if max(crop.shape[:2]) > 256:
            s = 256 / max(crop.shape[:2])
            crop = cv2.resize(crop, (int(crop.shape[1] * s), int(crop.shape[0] * s)))
        try:
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop[:, :, ::-1]))
            res = self.landmarker.detect(img)
        except Exception:
            return None
        if not res.face_landmarks:
            return None
        L = res.face_landmarks[0]
        face_h = abs(L[152].y - L[10].y) or 1e-3
        return abs(L[14].y - L[13].y) / face_h

    def close(self) -> None:
        if self.landmarker is not None:
            try:
                self.landmarker.close()
            except Exception:
                pass
            self.landmarker = None


# --------------------------------------------------------------------------------------------
# Mode « visage qui parle »
# --------------------------------------------------------------------------------------------
def _associate(samples: list[list[Face]], max_tracks: int = 6) -> list[dict]:
    """Relie les visages d'une image à l'autre (pistes)."""
    tracks: list[dict] = []
    for k, faces in enumerate(samples):
        used = set()
        for f in faces:
            best, best_d = None, 1e9
            for ti, tr in enumerate(tracks):
                if ti in used:
                    continue
                last_k, last = tr["last"]
                if k - last_k > 12:
                    continue
                d = abs(f.cx - last.cx) + abs(f.cy - last.cy)
                if d < max(last.w, f.w) * 0.9 and d < best_d:
                    best, best_d = ti, d
            if best is None:
                if len(tracks) >= max_tracks * 3:
                    continue
                tracks.append({"pts": {}, "last": (k, f)})
                best = len(tracks) - 1
            used.add(best)
            tracks[best]["pts"][k] = f
            tracks[best]["last"] = (k, f)
    return tracks


def speaker_path(src: str, start: float, end: float, src_w: int, src_h: int, engine: FaceEngine,
                 cancel=None, sample_fps: float = 5.0, aspect: float = 9 / 16) -> dict:
    """Calcule la trajectoire de la caméra virtuelle (centre x normalisé) pour suivre la personne qui parle."""
    dur = end - start
    dw = 960 if src_w >= src_h else 540
    dh = media.even(src_h * dw / src_w)
    samples: list[list[Face]] = []
    frames_mouth = []
    for frame in media.read_frames(src, start, dur, sample_fps, dw, dh):
        if cancel is not None and cancel.is_set():
            raise media.Cancelled()
        faces = engine.detect(frame)
        for f in faces[:3]:
            f.mouth = engine.mouth_open(frame, f)
        samples.append(faces)
        frames_mouth.append(None)
    n = len(samples)
    if n == 0:
        return {"mode": "centre", "reason": "aucune image"}
    with_face = sum(1 for s in samples if s)
    if with_face < max(2, 0.3 * n):
        return {"mode": "centre", "reason": "pas de visage"}

    tracks = _associate(samples)
    tracks = [t for t in tracks if len(t["pts"]) >= max(2, 0.12 * n)] or tracks
    T = len(tracks)
    # position (x normalisé) et activité de la bouche par piste et par échantillon
    pos = np.full((T, n), np.nan)
    size = np.zeros(T)
    mouth = np.full((T, n), np.nan)
    for ti, tr in enumerate(tracks):
        for k, f in tr["pts"].items():
            pos[ti, k] = f.cx / dw
            if f.mouth is not None:
                mouth[ti, k] = f.mouth
        size[ti] = np.mean([f.w * f.h for f in tr["pts"].values()]) * len(tr["pts"]) / n
    for ti in range(T):  # bouche le trou quand un visage disparaît brièvement
        row = pos[ti]
        ok = ~np.isnan(row)
        if ok.any():
            pos[ti] = np.interp(np.arange(n), np.flatnonzero(ok), row[ok])
    activity = np.zeros((T, n))
    has_mouth = not np.all(np.isnan(mouth))
    if has_mouth:
        for ti in range(T):
            m = mouth[ti]
            for k in range(n):
                win = m[max(0, k - 3):k + 4]
                win = win[~np.isnan(win)]
                activity[ti, k] = float(np.std(win)) if win.size >= 3 else 0.0
    # Choix de la personne qui parle, avec hystérésis (pas de changement de plan trop rapide)
    main = int(np.argmax(size))
    speaker = np.full(n, main)
    if has_mouth and T > 1:
        cur, challenger, streak = main, -1, 0
        first_k = int(np.argmax(activity.max(axis=0) > 0.01)) if (activity.max(axis=0) > 0.01).any() else 0
        if activity[:, first_k].max() > 0.01:
            cur = int(np.argmax(activity[:, first_k]))
        last_switch = -100
        for k in range(n):
            col = activity[:, k]
            best = int(np.argmax(col))
            others = np.delete(col, best)
            dominant = col[best] > 0.012 and col[best] > 1.4 * (others.max() if others.size else 0)
            if best != cur and dominant:
                streak = streak + 1 if best == challenger else 1
                challenger = best
                if streak >= 3 and k - last_switch >= int(1.5 * sample_fps):
                    cur, last_switch, streak = best, k, 0
            else:
                streak = 0
            speaker[k] = cur
    crop_w = min(1.0, (src_h * aspect) / src_w)  # largeur du cadre en fraction de la largeur source
    targets = np.array([pos[speaker[k], k] for k in range(n)])
    # Deux personnes proches : on les cadre ensemble plutôt que de couper
    if T > 1:
        for k in range(n):
            present = [ti for ti in range(T) if k in tracks[ti]["pts"]]
            if len(present) == 2:
                a, b = pos[present[0], k], pos[present[1], k]
                if abs(a - b) < crop_w * 0.55:
                    targets[k] = (a + b) / 2
    # Lissage : plans fixes entre deux changements de personne, mouvement doux sinon
    times = start + (np.arange(n) + 0.5) / sample_fps
    shots = np.flatnonzero(np.diff(speaker) != 0) + 1
    bounds = [0, *shots.tolist(), n]
    keys_t, keys_x = [], []
    for si in range(len(bounds) - 1):
        a, b = bounds[si], bounds[si + 1]
        seg = targets[a:b]
        if seg.size >= 5:
            kernel = np.ones(5) / 5
            seg = np.convolve(np.pad(seg, 2, mode="edge"), kernel, mode="valid")
        cam = float(np.median(seg[: min(len(seg), 6)]))
        dead = crop_w * 0.12
        out = []
        for v in seg:
            if v - cam > dead:
                cam += (v - cam - dead) * 0.5
            elif cam - v > dead:
                cam -= (cam - v - dead) * 0.5
            out.append(cam)
        for j, k in enumerate(range(a, b)):
            t = times[k]
            if j == 0 and si > 0:  # coupe franche au changement de personne
                keys_t.append(t - 0.13)
                keys_x.append(keys_x[-1] if keys_x else out[0])
                keys_t.append(t - 0.12)
                keys_x.append(out[0])
            keys_t.append(t)
            keys_x.append(out[j])
    half = crop_w / 2
    keys_x = [float(np.clip(x, half, 1 - half)) for x in keys_x]
    return {"mode": "visage", "t": [round(t - start, 3) for t in keys_t], "x": [round(x, 4) for x in keys_x],
            "faces": int(T), "detecteur": engine.backend, "bouche": bool(has_mouth)}


def face_center(src: str, times: list[float], info: media.MediaInfo, engine: FaceEngine) -> float:
    """Position horizontale (0 à 1) du plus grand visage sur quelques images : sert aux miniatures
    et à l'aperçu en direct. 0,5 si aucun visage."""
    dw = 640
    dh = media.even(info.height * dw / max(1, info.width))
    xs = []
    for t in times:
        for frame in media.read_frames(src, t, 0.2, 2, dw, dh):
            faces = engine.detect(frame)
            if faces:
                xs.append(faces[0].cx / dw)
            break
    return round(float(np.median(xs)), 3) if xs else 0.5


def pick_gameplay(duration: float, seed: str = "") -> tuple[str, float] | None:
    """Un extrait au hasard d'une vidéo du dossier gameplay/ (début, en secondes)."""
    import random

    files = config.gameplay_files()
    if not files:
        return None
    rnd = random.Random(seed or None)
    path = rnd.choice(files)
    try:
        info = media.probe(path)
    except Exception:
        return None
    if not info.has_video:
        return None
    room = info.duration - duration - 1
    start = rnd.uniform(0, room) if room > 0 else 0.0
    return str(path), round(start, 2)


def build_plan(src: str, start: float, end: float, info: media.MediaInfo, engine: FaceEngine | None,
               opts: dict, cancel=None, seed: str = "") -> dict:
    """Prépare tout ce dont le rendu a besoin pour recadrer ce clip."""
    fmt = opts.get("format", "visage")
    vertical = info.height >= info.width * 1.2
    if fmt == "flou":
        return {"mode": "flou", "zoom": int(opts.get("flou_zoom", 100)) / 100}
    if fmt == "split":
        gp = pick_gameplay(end - start, seed)
        if gp is None:
            return {"mode": "flou", "zoom": 1.0,
                    "note": "Aucune vidéo dans le dossier « gameplay » : fond flou utilisé à la place. "
                            "Mets tes vidéos de gameplay dans le dossier Pepite\\gameplay pour le split-screen."}
        top = 0.5 if opts.get("split_ratio") == "50/50" else 0.6
        aspect = config.OUT_W / (config.OUT_H * top)
        plan = {"mode": "split", "top": top, "ligne": bool(opts.get("split_ligne", True)),
                "gameplay": gp[0], "gp_start": gp[1]}
        if engine is not None and not vertical:
            path = speaker_path(src, start, end, info.width, info.height, engine, cancel, aspect=aspect)
            if path["mode"] == "visage":
                plan.update(t=path["t"], x=path["x"])
        return plan
    if vertical:
        return {"mode": "vertical"}
    if engine is not None:
        plan = speaker_path(src, start, end, info.width, info.height, engine, cancel)
        if plan["mode"] == "visage":
            return plan
    return {"mode": "centre", "note": "Aucun visage net trouvé : image centrée."}


# --------------------------------------------------------------------------------------------
# Composition d'une image 1080x1920
# --------------------------------------------------------------------------------------------
class Framer:
    def __init__(self, plan: dict, dec_w: int, dec_h: int, out_w: int = config.OUT_W, out_h: int = config.OUT_H):
        self.plan = plan
        self.mode = plan["mode"]
        self.W, self.H = out_w, out_h
        self.dw, self.dh = dec_w, dec_h
        self.kt = np.array(plan.get("t") or [0.0], dtype=np.float64)
        self.kx = np.array(plan.get("x") or [0.5], dtype=np.float64)
        self.tracked = bool(plan.get("t"))
        if self.mode == "split":
            self.top_h = media.even(self.H * plan["top"])
            self.bot_h = self.H - self.top_h
            self.crop_w = min(dec_w, int(round(dec_h * self.W / self.top_h)))
        else:
            self.crop_w = min(dec_w, int(round(dec_h * 9 / 16)))
        zoom = float(plan.get("zoom", 1.0))
        self.fg_w = media.even(self.W * zoom)
        self.fg_h = media.even(self.fg_w * dec_h / dec_w)

    def _cover(self, img: np.ndarray, w: int, h: int) -> np.ndarray:
        ih, iw = img.shape[:2]
        s = max(w / iw, h / ih)
        nw, nh = max(w, int(round(iw * s))), max(h, int(round(ih * s)))
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
        r = cv2.resize(img, (nw, nh), interpolation=interp)
        x0, y0 = (nw - w) // 2, (nh - h) // 2
        return r[y0:y0 + h, x0:x0 + w]

    def _crop_x(self, t: float) -> int:
        cx = float(np.interp(t, self.kt, self.kx)) if self.tracked else 0.5
        x0 = int(round(cx * self.dw - self.crop_w / 2))
        return max(0, min(self.dw - self.crop_w, x0))

    def compose(self, frame: np.ndarray, t: float, gameplay: np.ndarray | None = None) -> np.ndarray:
        W, H = self.W, self.H
        if self.mode == "vertical":
            return self._cover(frame, W, H)
        if self.mode in ("visage", "centre"):
            x0 = self._crop_x(t)
            return cv2.resize(frame[:, x0:x0 + self.crop_w], (W, H), interpolation=cv2.INTER_CUBIC)
        if self.mode == "split":
            x0 = self._crop_x(t)
            out = np.empty((H, W, 3), dtype=np.uint8)
            out[:self.top_h] = self._cover(frame[:, x0:x0 + self.crop_w], W, self.top_h)
            if gameplay is not None:
                out[self.top_h:] = self._cover(gameplay, W, self.bot_h)
            else:
                out[self.top_h:] = 0
            if self.plan.get("ligne", True):
                lw = max(2, H // 480)
                out[self.top_h - lw // 2:self.top_h + (lw + 1) // 2] = (245, 245, 245)
            return out
        # fond flou : vidéo entière au centre, la même agrandie, floutée et assombrie derrière
        small = self._cover(frame, max(8, W // 12), max(8, H // 12))
        small = cv2.blur(small, (5, 5))
        small = cv2.blur(small, (5, 5))
        bg = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
        bg = cv2.convertScaleAbs(bg, alpha=0.5, beta=0)
        fg = cv2.resize(frame, (self.fg_w, self.fg_h), interpolation=cv2.INTER_AREA if self.dw > self.fg_w
                        else cv2.INTER_CUBIC)
        x0 = (self.fg_w - W) // 2
        fg = fg[:, x0:x0 + W] if self.fg_w > W else fg
        fh = min(H, fg.shape[0])
        y0 = (H - fh) // 2
        bg[y0:y0 + fh] = fg[(fg.shape[0] - fh) // 2:(fg.shape[0] - fh) // 2 + fh]
        return bg


def decode_size(plan: dict, info: media.MediaInfo) -> tuple[int, int]:
    """Taille à laquelle FFmpeg décode la source (inutile de décoder du 4K pour du 1080x1920)."""
    w, h = info.width, info.height
    mode = plan["mode"]
    if mode == "flou":
        tw = min(w, 1920)
        return media.even(tw), media.even(h * tw / w)
    if mode == "vertical":
        s = min(1.0, max(config.OUT_W / w, config.OUT_H / h))
        return media.even(w * s), media.even(h * s)
    th = min(h, config.OUT_H)
    return media.even(w * th / h), media.even(th)


def gameplay_size(plan: dict, out_w: int = config.OUT_W, out_h: int = config.OUT_H) -> tuple[int, int]:
    """Taille de décodage du gameplay (juste assez pour remplir le bas de l'écran)."""
    try:
        info = media.probe(plan["gameplay"])
        w, h = info.width, info.height
    except Exception:
        w, h = 1920, 1080
    bot_h = out_h - media.even(out_h * plan["top"])
    s = max(out_w / w, bot_h / h)
    return media.even(w * s), media.even(h * s)
