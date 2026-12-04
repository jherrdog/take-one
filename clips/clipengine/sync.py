"""Line up a second camera with the main one by matching their sound.

The clap at the start makes a sharp spike both phones hear, but this works on
any shared sound (talking included), so a forgotten clap is usually fine too.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import extract_audio, read_wav

HOP = 0.005  # 5 ms envelope resolution, well under one video frame


def _onsets(x: np.ndarray, sr: int) -> np.ndarray:
    hop = int(sr * HOP)
    n = len(x) // hop
    if n < 10:
        return np.zeros(1, dtype=np.float32)
    # simple high-pass so room rumble and handling noise matter less
    x = np.diff(x, prepend=x[:1])
    frames = x[: n * hop].reshape(n, hop)
    energy = np.log1p(1000 * (frames ** 2).mean(axis=1))
    onset = np.maximum(0, np.diff(energy, prepend=energy[:1]))
    onset -= onset.mean()
    return onset / (onset.std() + 1e-9)


def find_offset(main_media: Path, other_media: Path, work: Path, window: float = 240.0,
                max_lag: float = 120.0) -> tuple[float, float]:
    """Seconds to add to a main-camera time to get the same moment in `other_media`.

    Returns (offset, confidence). Confidence above ~6 is a clean match.
    """
    a = extract_audio(main_media, work / "sync_main.wav", sr=8000, dur=window + max_lag)
    b = extract_audio(other_media, work / "sync_other.wav", sr=8000, dur=window + max_lag)
    xa, sr = read_wav(a)
    xb, _ = read_wav(b)
    ea, eb = _onsets(xa, sr), _onsets(xb, sr)
    n = 1
    while n < len(ea) + len(eb):
        n *= 2
    corr = np.fft.irfft(np.fft.rfft(eb, n) * np.conj(np.fft.rfft(ea, n)), n)
    lags = np.arange(n)
    lags[lags > n // 2] -= n
    keep = np.abs(lags) * HOP <= max_lag
    corr, lags = corr[keep], lags[keep]
    best = int(np.argmax(corr))
    peak = corr[best]
    # confidence: how far the best match stands above the typical match
    others = np.delete(corr, slice(max(0, best - 40), best + 40))
    conf = float((peak - others.mean()) / (others.std() + 1e-9)) if len(others) else 0.0
    return float(lags[best] * HOP), conf
