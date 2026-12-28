"""Guest-episode camera switching (clipengine.switcher): synthetic two-mic talk, checked against LF-SWITCH."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipengine import playbook, switcher  # noqa: E402

SR = 16000
rng = np.random.default_rng(1)


def talk(n):        # speech-like: noise with a syllable-rate wobble
    t = np.arange(n) / SR
    return rng.normal(0, 0.1, n) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t) ** 2)


total = 90.0
host, guest = np.zeros(int(total * SR)), np.zeros(int(total * SR))
for who, a, b in [(host, 0, 40), (guest, 10, 10.5), (guest, 42, 60), (host, 59, 61.5), (guest, 59, 61.5),
                  (host, 65, 90), (guest, 70, 70.6)]:
    i, j = int(a * SR), int(b * SR)
    who[i:j] += talk(j - i)
mic_h = host + 0.18 * guest          # each mic hears the other person ~15 dB down
mic_g = guest + 0.18 * host
lv = {"host": switcher.levels_db(mic_h, SR), "guest": switcher.levels_db(mic_g, SR)}
turns = switcher.turns_from_levels(lv)
spk = {w for _, _, w in turns}
assert {"host", "guest"} <= spk, turns
assert any(w in ("guest", "both") and a < 10.2 < b and b - a < 1.0 for a, b, w in turns), turns  # "yeah" heard...
print("turns: ok", len(turns))

r = playbook.rule("LF-SWITCH")
for wide in (None, "wide"):
    shots = switcher.plan(turns, total, {"host": "camA", "guest": "camB"}, wide)
    assert shots[0]["s"] == 0 and shots[-1]["e"] == total
    assert all(abs(a["e"] - b["s"]) < 1e-6 for a, b in zip(shots, shots[1:])), shots
    assert all(sh["e"] - sh["s"] >= r["min_shot"] - 1e-6 for sh in shots), shots
    assert all(a["cam"] != b["cam"] for a, b in zip(shots, shots[1:])), shots
    assert max(switcher.holds(shots)) <= playbook.rule("LF-MAX-HOLD") + r["cutaway"] + 0.01, shots
    # ...but never cuts: no guest shot around 10 s (outside a cutaway)
    at10 = [sh for sh in shots if sh["s"] <= 10.2 < sh["e"]][0]
    assert at10["cam"] == "camA" or "cutaway" in at10["why"], at10
    # the guest's answer is on the guest's camera
    at50 = [sh for sh in shots if sh["s"] <= 50 < sh["e"]][0]
    assert at50["cam"] == "camB", shots
    if wide:
        assert any(sh["cam"] == "wide" and sh["why"] in ("both talking", "silence") for sh in shots), shots
print("plan: ok")
