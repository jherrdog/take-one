"""Sharp "s" sounds, softened.

ffmpeg's own `deesser` was in every voice chain and changed nothing at any setting (measured), so this does the job.
It compares each "s" with the same voice's vowels, so it works on a quiet recording as well as a loud one."""
from __future__ import annotations

import numpy as np

N, HOP = 1024, 256
CEILING = -3.0      # an "s" this many dB against the usual vowel is left alone (a listener's ear is keenest right there)
KEEP = 0.35         # of what is over the ceiling, this share stays: softer, never a lisp
MOST = 7.0          # and never more than this off


def _frames(x: np.ndarray, sr: int):
    w = np.hanning(N + 1)[:N].astype(np.float32)
    pad = np.concatenate([np.zeros(N, np.float32), x.astype(np.float32), np.zeros(N + HOP, np.float32)])
    f = np.fft.rfftfreq(N, 1 / sr)
    return pad, w, f, (len(pad) - N) // HOP + 1


def _bands(pad, w, f, n):
    hi, lo = np.zeros(n), np.zeros(n)
    h, m = (f > 4000) & (f < 11000), (f > 100) & (f < 3000)
    for i in range(0, n, 4000):
        idx = np.arange(i, min(n, i + 4000))[:, None] * HOP + np.arange(N)
        p = np.abs(np.fft.rfft(pad[idx] * w, axis=1)) ** 2
        hi[i:i + len(p)], lo[i:i + len(p)] = p[:, h].sum(1), p[:, m].sum(1)
    return hi, lo


def _over(hi, lo):
    """dB of each frame's hiss against the usual vowel, and which frames are an "s"."""
    e = hi + lo
    on = e > np.percentile(e, 90) / 1000
    vowels = e[on & (lo > 10 * hi)]
    if len(vowels) < 20:
        return None, None
    return 10 * np.log10(hi + 1e-15) - 10 * np.log10(np.median(vowels) + 1e-15), on & (hi > lo)


def s_level(x: np.ndarray, sr: int) -> float | None:
    """How loud the loudest "s" sounds are against the usual vowel, in dB (None: too little talk to say)."""
    pad, w, f, n = _frames(x, sr)
    over, s = _over(*_bands(pad, w, f, n))
    return None if over is None or s.sum() < 5 else float(np.percentile(over[s], 95))


def soften_s(x: np.ndarray, sr: int, ceiling: float = CEILING) -> np.ndarray:
    """The same sound with its sharp "s" sounds turned down. Only the hiss band, only while the "s" lasts."""
    if len(x) < sr:
        return x
    pad, w, f, n = _frames(x, sr)
    over, s = _over(*_bands(pad, w, f, n))
    if over is None:
        return x
    cut = np.where(s, np.clip((over - ceiling) * (1 - KEEP), 0, MOST), 0.0)
    if not cut.any():
        return x
    cut = np.maximum(cut, np.maximum(np.r_[0, cut[:-1]], np.r_[cut[1:], 0]))      # in just before, out just after
    cut = np.convolve(cut, np.ones(3) / 3, "same")
    shape = np.clip((f - 3200) / 1200, 0, 1)                                       # nothing under 3.2 kHz moves
    out, norm = np.zeros(len(pad), np.float64), np.zeros(len(pad), np.float64)
    for i in range(0, n, 4000):
        k = np.arange(i, min(n, i + 4000))
        y = np.fft.irfft(np.fft.rfft(pad[k[:, None] * HOP + np.arange(N)] * w, axis=1)
                         * 10 ** (-cut[k][:, None] * shape / 20), N, axis=1) * w
        for j, q in zip(k * HOP, y):
            out[j:j + N] += q
            norm[j:j + N] += w * w
    return (out / np.maximum(norm, 1e-6))[N:N + len(x)].astype(np.float32)


TALK_DB = -19.0     # where the voice chains expect talk to sit: their levellers start working at -20 to -22 dB


def talk_gain(x: np.ndarray, sr: int) -> float:
    """dB to add so talk sits at TALK_DB. A mic recorded low never reached the leveller, so loud and quiet words
    stayed as far apart as they were said."""
    k = sr // 20
    n = len(x) // k
    if n < 10:
        return 0.0
    r = 20 * np.log10(np.sqrt((x[:n * k].reshape(n, k) ** 2).mean(1)) + 1e-9)
    talk = r[r > np.percentile(r, 95) - 20]
    if np.percentile(r, 95) < -70:
        return 0.0                                     # nothing but room
    return float(np.clip(TALK_DB - 10 * np.log10(np.mean(10 ** (talk / 10))), -20, 24))


def talk_gain_file(path, t0: float, t1: float) -> float:
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{max(0.5, t1 - t0):.3f}", "-i", str(path),
                          "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-af", "highpass=f=80", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return talk_gain(np.frombuffer(raw[:len(raw) // 4 * 4], np.float32), 16000)


def soften_file(path) -> None:
    """soften_s on a 16-bit wav, in place (each channel the same, so the picture of the sound stays centred)."""
    import wave
    with wave.open(str(path), "rb") as r:
        ch, width, sr, raw = r.getnchannels(), r.getsampwidth(), r.getframerate(), r.readframes(r.getnframes())
    if width != 2:
        return
    x = np.frombuffer(raw, np.int16).reshape(-1, ch).astype(np.float32) / 32768
    y = np.stack([soften_s(x[:, c], sr) for c in range(ch)], 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
