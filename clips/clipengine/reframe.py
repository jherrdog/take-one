"""Find the speaker's face and decide where a 9:16 window sits in each shot."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import gray_frames

_DETECTORS = None


def _detectors():
    global _DETECTORS
    if _DETECTORS is None:
        import cv2
        base = Path(cv2.data.haarcascades)
        _DETECTORS = (cv2.CascadeClassifier(str(base / "haarcascade_frontalface_default.xml")),
                      cv2.CascadeClassifier(str(base / "haarcascade_profileface.xml")))
    return _DETECTORS


YUNET = Path(__file__).resolve().parent / "assets" / "face_detection_yunet_2023mar.onnx"   # OpenCV Zoo, MIT
_YUNET = {}


def _yunet(w: int, h: int):
    """OpenCV's small neural face detector. Haar missed the host's face under a cap in 90% of
    frames (2026-12-10 test); YuNet found it in all of them. None if unavailable."""
    import cv2
    if not YUNET.exists() or not hasattr(cv2, "FaceDetectorYN"):
        return None
    d = _YUNET.get("d")
    if d is None:
        try:
            d = _YUNET["d"] = cv2.FaceDetectorYN.create(str(YUNET), "", (w, h), 0.6)
        except Exception:
            _YUNET["d"] = False
            return None
    if d is False:
        return None
    if _YUNET.get("size") != (w, h):
        d.setInputSize((w, h))
        _YUNET["size"] = (w, h)
    return d


def detect(gray: np.ndarray, prev_x: float | None) -> tuple[float, float, float] | None:
    """Return (center x, center y, face height) as fractions of the frame, or None."""
    import cv2
    h0, w0 = gray.shape
    yn = _yunet(w0, h0)
    if yn is not None:
        _, found = yn.detect(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
        if found is not None and len(found):
            def yscore(f):
                s = f[2] * f[3] * f[-1]
                if prev_x is not None:
                    s *= 1.0 - min(0.8, abs((f[0] + f[2] / 2) / w0 - prev_x) * 2)
                return s
            x, y, fw, fh = max(found, key=yscore)[:4]
            return float((x + fw / 2) / w0), float((y + fh / 2) / h0), float(fh / h0)
    frontal, profile = _detectors()
    h, w = gray.shape
    gray = cv2.equalizeHist(gray)
    min_size = (int(h * 0.08), int(h * 0.08))
    faces = list(frontal.detectMultiScale(gray, 1.1, 6, minSize=min_size))
    if not faces:
        faces = list(profile.detectMultiScale(gray, 1.1, 5, minSize=min_size))
        flipped = profile.detectMultiScale(cv2.flip(gray, 1), 1.1, 5, minSize=min_size)
        faces += [(w - x - fw, y, fw, fh) for (x, y, fw, fh) in flipped]
    if not faces:
        return None

    def score(f):
        x, y, fw, fh = f
        s = fw * fh
        if prev_x is not None:  # stick with the person we were already on
            s *= 1.0 - min(0.8, abs((x + fw / 2) / w - prev_x) * 2)
        return s

    x, y, fw, fh = max(faces, key=score)
    return (x + fw / 2) / w, (y + fh / 2) / h, fh / h


def track(video: Path, start: float, end: float, fps: float = 4.0) -> list[tuple[float, tuple | None]]:
    out, prev = [], None
    for t, g in gray_frames(video, start, end - start, fps, width=640):
        d = detect(g, prev)
        if d:
            prev = d[0]
        out.append((t, d))
    return out


def shot_window(samples: list[tuple[float, tuple | None]], t0: float, t1: float, src_w: int, src_h: int,
                zoom: float = 1.0, out_aspect: float = 9 / 16) -> dict:
    """Crop window (in source pixels) for one shot: static, or a slow pan if the person moved."""
    crop_h = src_h / zoom
    crop_w = crop_h * out_aspect
    if crop_w > src_w:              # source is already narrow (e.g. a phone held upright)
        crop_w = src_w / zoom
        crop_h = crop_w / out_aspect
    crop_w, crop_h = int(crop_w) // 2 * 2, int(min(crop_h, src_h)) // 2 * 2

    pts = [(t, d) for t, d in samples if t0 - 0.3 <= t <= t1 + 0.3 and d]
    allx = [d[0] for _, d in samples if d]
    if len(allx) >= 5:   # drop stray detections (a mic, a poster) far from where the face usually is
        mx = float(np.median(allx))
        pts = [(t, d) for t, d in pts if abs(d[0] - mx) < 0.15]
    if not pts:  # nobody found in this shot: use where the face usually is in this clip
        good = [d for _, d in samples if d]
        if good:
            pts = [(0, tuple(float(np.median([d[i] for d in good])) for i in range(3)))]
    if pts:
        xs = np.array([d[0] for _, d in pts]) * src_w
        ys = np.array([d[1] for _, d in pts]) * src_h
        fh = float(np.median([d[2] for _, d in pts])) * src_h
    else:
        xs, ys, fh = np.array([src_w / 2]), np.array([src_h * 0.4]), src_h * 0.2

    def clamp_x(cx):
        return float(np.clip(cx - crop_w / 2, 0, src_w - crop_w))

    def clamp_y(cy):
        # put the eyes a bit above the middle of the frame
        return float(np.clip(cy - crop_h * 0.40, 0, src_h - crop_h))

    n = len(xs)
    if n >= 4:
        a = float(np.median(xs[: max(2, n // 3)]))
        b = float(np.median(xs[-max(2, n // 3):]))
    else:
        a = b = float(np.median(xs))
    y = clamp_y(float(np.median(ys)) + fh * 0.1)
    if abs(b - a) < crop_w * 0.12:   # small drift: keep the shot locked off, like a real camera op
        x0 = x1 = clamp_x(float(np.median(xs)))
    else:
        x0, x1 = clamp_x(a), clamp_x(b)
    return {"w": crop_w, "h": crop_h, "x0": x0, "x1": x1, "y": y}
