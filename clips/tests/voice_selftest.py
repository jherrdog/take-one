"""Sharp "s" sounds come down, the vowels don't move, and it works on a quiet recording. Run: python tests/voice_selftest.py"""
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import voice as v  # noqa: E402

SR = 48000
t = np.arange(SR * 6) / SR
rng = np.random.default_rng(2)
hiss = rng.normal(0, 1, len(t))
F = np.fft.rfft(hiss)
f = np.fft.rfftfreq(len(t), 1 / SR)
F[(f < 5000) | (f > 9000)] = 0
hiss = np.fft.irfft(F, len(t))
hiss /= hiss.std()
vowel = sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 12))
vowel /= vowel.std()
is_s = (t % 1.0) > 0.85                                       # a 0.15 s "s" at the end of every second
x = np.where(is_s, 0.2 * hiss, 0.1 * vowel).astype(np.float32)  # the "s" 6 dB over the vowel

for gain in (1.0, 0.03):
    q = x * gain
    y = v.soften_s(q, SR)
    assert len(y) == len(q)
    before, after = v.s_level(q, SR), v.s_level(y, SR)
    assert before > 4 and before - after > 4, (gain, before, after)
    mid = (t % 1.0 > 0.1) & (t % 1.0 < 0.75)
    assert np.abs(y[mid] - q[mid]).max() < 0.01 * np.abs(q).max(), "the vowels are untouched"

soft = np.where(is_s, 0.04 * hiss, 0.1 * vowel).astype(np.float32)
assert np.allclose(v.soften_s(soft, SR), soft), "an s that is already soft is left alone"
quiet = np.zeros(SR * 2, np.float32)
assert np.allclose(v.soften_s(quiet, SR), quiet)

with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "a.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.repeat(x[:, None], 2, 1) * 32767 * 0.8).astype(np.int16).tobytes())
    v.soften_file(p)
    with wave.open(str(p)) as r:
        assert (r.getnchannels(), r.getframerate(), r.getnframes()) == (2, SR, len(x))
        z = np.frombuffer(r.readframes(len(x)), np.int16).reshape(-1, 2)[:, 0] / 32768
    assert v.s_level(z, SR) < v.s_level(x, SR) - 4

# a mic recorded low reaches the leveller too: loud and quiet words end up as close as on a good level
low = np.where(t % 2 < 1, vowel, 0.35 * vowel).astype(np.float32) * 0.01
assert abs(v.talk_gain(low, SR) - v.talk_gain(low * 10, SR) - 20) < 0.5
assert v.talk_gain(np.zeros(SR * 2, np.float32), SR) == 0
from clipengine import episode as ep  # noqa: E402
with tempfile.TemporaryDirectory() as d:
    a, b = ep.polished(low, Path(d)), ep.polished(low * 10, Path(d))
    assert len(a) == len(low)
    r = lambda q, s: 20 * np.log10(np.sqrt(np.mean(q[int(s * SR):int((s + 0.5) * SR)] ** 2)))  # noqa: E731
    assert abs((r(a, 2.4) - r(a, 3.4)) - (r(b, 2.4) - r(b, 3.4))) < 0.5
    assert r(a, 2.4) - r(a, 3.4) < r(low, 2.4) - r(low, 3.4) - 1.5, "the leveller is working"

for name in ("shorts", "episode", "coldopen"):
    src = (Path(v.__file__).parent / f"{name}.py").read_text()
    assert "deesser=" not in src and "soften_" in src, f"{name}: ffmpeg's deesser does nothing"
print("sharp s sounds: ok")
