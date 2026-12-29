"""Find the speaker's face and decide where a 9:16 window sits in each shot."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import file_key, gray_frames, text_key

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


def all_faces(gray: np.ndarray) -> list[tuple]:
    """Every face YuNet finds: (cx, cy, h, x0, y0, w, mouth corner R x,y, mouth corner L x,y) in frame
    fractions/pixels. Empty if YuNet isn't available."""
    import cv2
    h0, w0 = gray.shape
    yn = _yunet(w0, h0)
    if yn is None:
        return []
    _, found = yn.detect(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
    out = []
    for f in (found if found is not None else []):
        x, y, fw, fh = f[:4]
        out.append(((x + fw / 2) / w0, (y + fh / 2) / h0, fh / h0, x, y, fw, f[10], f[11], f[12], f[13]))
    return out


def _mouth(gray: np.ndarray, f: tuple) -> np.ndarray | None:
    """The mouth region, normalised to 32x16, for frame-to-frame motion."""
    import cv2
    _, _, _, x, y, fw, rx, ry, lx, ly = f
    cx, cy = (rx + lx) / 2, (ry + ly) / 2
    half_w, half_h = max(6, abs(lx - rx) * 0.8), max(4, fw * 0.18)
    a, b = int(max(0, cy - half_h)), int(min(gray.shape[0], cy + half_h))
    c, d = int(max(0, cx - half_w)), int(min(gray.shape[1], cx + half_w))
    if b - a < 4 or d - c < 6:
        return None
    return cv2.resize(gray[a:b, c:d], (32, 16)).astype(np.float32)


def track_people(video: Path, start: float, end: float, fps: float = 8.0, frames=None) -> dict:
    """Who's in the shot and who's talking. People sitting at a table stay roughly in place, so faces
    are grouped by their position across the frame. Talking = the mouth region changing from frame to
    frame (lips, jaw), measured per person and smoothed over about half a second.

    Returns {"people": [cx of each person, left to right], "samples": [(t, [(person, cx, cy, h, motion), ...]), ...]}."""
    raw = []
    for t, g in (frames if frames is not None else gray_frames(video, start, end - start, fps, width=640)):
        raw.append((t, g, all_faces(g)))
    counts = [len(fs) for _, _, fs in raw]
    if not raw or not counts or np.median(counts) < 2:
        return {"people": [], "samples": []}
    # positions of every face, clustered into people (1-D on cx; people are well apart at a table)
    xs = sorted(f[0] for _, _, fs in raw for f in fs)
    people, group = [], [xs[0]]
    for x in xs[1:]:
        if x - group[-1] > 0.08:
            people.append(group)
            group = []
        group.append(x)
    people.append(group)
    people = [float(np.median(g)) for g in people if len(g) >= 0.2 * len(raw)]
    if len(people) < 2:
        return {"people": [], "samples": []}
    prev_mouth: dict[int, np.ndarray] = {}
    samples = []
    for t, g, fs in raw:
        row = []
        for f in fs:
            pid = int(np.argmin([abs(f[0] - p) for p in people]))
            if abs(f[0] - people[pid]) > 0.12:
                continue
            m = _mouth(g, f)
            motion = 0.0
            if m is not None and pid in prev_mouth:
                motion = float(np.mean(np.abs(m - prev_mouth[pid])) / (np.std(m) + 8.0))
            if m is not None:
                prev_mouth[pid] = m
            row.append((pid, float(f[0]), float(f[1]), float(f[2]), motion))
        samples.append((t, row))
    return {"people": people, "samples": samples}


def speaker_samples(tp: dict, words: list[dict] | None = None, hold: float = 1.2) -> list[tuple[float, tuple | None]]:
    """track()-style samples that follow whoever is talking: (t, (cx, cy, h, person)).
    A switch needs the other person to be clearly more active for `hold` seconds (no ping-pong);
    while nobody talks (no words), the frame stays on the last speaker."""
    smp = tp["samples"]
    n = len(tp["people"])
    if not smp:
        return []
    ts = np.array([t for t, _ in smp])
    act = np.zeros((len(smp), n))
    for i, (_, row) in enumerate(smp):
        for pid, *_rest, mo in row:
            act[i, pid] = max(act[i, pid], mo)
    k = max(1, int(round(0.6 / max(1e-3, np.median(np.diff(ts)) if len(ts) > 1 else 0.125))))
    ker = np.ones(k) / k
    sm = np.stack([np.convolve(act[:, j], ker, mode="same") for j in range(n)], axis=1)
    talking = np.ones(len(smp), bool)
    if words:
        talking = np.array([any(w["s"] - 0.2 <= t <= w["e"] + 0.2 for w in words) for t in ts])
    cur, since, out = int(np.argmax(sm[0])), None, []
    for i, (t, row) in enumerate(smp):
        best = int(np.argmax(sm[i]))
        if talking[i] and best != cur and sm[i, best] > 1.3 * sm[i, cur] + 0.01:
            since = t if since is None else since
            if t - since >= hold * 0.5:
                cur = best
                # the switch really happened when the new talker started: re-point those samples too
                for j in range(len(out) - 1, -1, -1):
                    if out[j][0] < since - 0.15:
                        break
                    f = next(((cx, cy, h, pid) for pid, cx, cy, h, _ in smp[j][1] if pid == cur), None)
                    if f:
                        out[j] = (out[j][0], f)
                since = None
        else:
            since = None
        face = next(((cx, cy, h, pid) for pid, cx, cy, h, _ in row if pid == cur), None)
        out.append((float(t), face))
    return out


def whole_track(video: Path, dur: float, fps: float, keep: Path) -> list[tuple[float, tuple | None]]:
    """track() over a whole recording, a sparse look, and the answer kept in `keep`: the recording doesn't change
    between two edits of it. (Measured: this was over a third of an episode's time, every time.)"""
    import json
    f = Path(keep) / f"{file_key(video)}-{fps:g}-{text_key('faces')}.json"
    try:
        return [(t, tuple(d) if d else None) for t, d in json.loads(f.read_text())]
    except (OSError, ValueError):
        pass
    out = track(video, 0, dur, fps, fast=True)
    if out:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        tmp.write_text(json.dumps([(t, [float(v) for v in d] if d else None) for t, d in out]))
        tmp.replace(f)
    return out


def track(video: Path, start: float, end: float, fps: float = 4.0, fast: bool = False) -> list[tuple[float, tuple | None]]:
    out, prev = [], None
    for t, g in gray_frames(video, start, end - start, fps, width=640, fast=fast):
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
