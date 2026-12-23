"""Self-test for the choice of chip in speech to text (a stand-in speech model, nothing is downloaded).

    python tests/transcribe_selftest.py
Checks: an Apple-silicon Mac uses the graphics chip; if that fails or misses most of the talking, the transcript is
made the slower way and it says so; elsewhere nothing changes and a real error isn't hidden.
"""
import json, os, sys, tempfile, types, wave
from pathlib import Path

os.environ["CLIPENGINE_NO_NOTIFY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clipengine import run as R, transcribe as T   # noqa: E402

tmp, asked, pings, broken = Path(tempfile.mkdtemp()), [], [], {}
with wave.open(str(tmp / "a.wav"), "wb") as f:
    f.setparams((1, 2, 16000, 0, "NONE", ""))
    f.writeframes(bytes(16000 * 4 * 2))
R.notify = lambda *a: pings.append(a)


class Model:
    def __init__(self, name, device, compute_type):
        asked.append((device, compute_type))
        self.wrong = broken.get(device)
        if self.wrong == "missing":
            raise ValueError("unsupported device mps")

    def transcribe(self, audio, **kw):
        said = [] if self.wrong == "deaf" else "This is what was said today.".split()
        words = [types.SimpleNamespace(word=f" {w}", start=i * 0.5, end=i * 0.5 + 0.4, probability=0.9)
                 for i, w in enumerate(said)]
        return iter([types.SimpleNamespace(words=words)]), types.SimpleNamespace(duration=4.0, duration_after_vad=3.0)


sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=Model)


def go(system, machine, wrong=None):
    asked.clear(), pings.clear(), broken.clear()
    broken.update(wrong or {})
    T.sys, T.platform = types.SimpleNamespace(platform=system), types.SimpleNamespace(machine=lambda: machine)
    lines = []
    out = T.transcribe(tmp / "a.wav", tmp / "t.json", log=lambda s, **k: lines.append(s))
    assert json.loads((tmp / "t.json").read_text())["words"] == out["words"]
    return out, "".join(lines)


out, _ = go("darwin", "arm64")
assert asked == [("mps", "float16")] and out["speech_on"] == "mps" and len(out["words"]) == 6 and not pings
for wrong in ("missing", "deaf"):
    out, said = go("darwin", "arm64", {"mps": wrong})
    assert [d for d, _ in asked] == ["mps", "cpu"] and out["speech_on"] == "cpu" and len(out["words"]) == 6
    assert "slower way" in said and len(pings) == 1
print("graphics chip on Apple silicon; the slower way, said out loud, when it can't")
for where in (("linux", "x86_64"), ("darwin", "x86_64")):
    out, _ = go(*where)
    assert asked == [("auto", "int8")] and not pings
try:
    go("linux", "x86_64", {"auto": "missing"})
    raise SystemExit("a real error was hidden")
except ValueError:
    pass
print("ALL OK")
