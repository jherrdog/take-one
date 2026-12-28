"""Who's on screen in a two-person (or more) episode: cut to whoever is talking, the way a calm human editor would.

Input is who talks when (speaker turns), from one microphone per person (`turns_from_levels`) or any other
source. Output is a camera plan: [{"s", "e", "cam", "why"}]. Rules (playbook LF-SWITCH, LF-MAX-HOLD):

- cut to the person who starts talking, on the change (no delay; FireCut's default offset is 0)
- a short "yeah" / "mm-hmm" from the listener never cuts (Descript users' top complaint about auto-switching)
- no shot shorter than the minimum (FireCut default 2 s)
- one person talking a long time: a short cutaway to the listener (or the wide) at a pause, so no angle is
  held past LF-MAX-HOLD (FireCut adds 2-4 s cutaways; DaVinci Resolve's SmartSwitch has a wide-shot frequency)
- both talking at once, or a long silence: the wide shot, if there is one (Resolve offers wide on silences)

Try it on real audio: python -m clipengine.switcher host.wav guest.wav [--wide]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from .playbook import rule

RATE = 20                      # level frames per second


def levels_db(audio: np.ndarray, sr: int, rate: int = RATE) -> np.ndarray:
    """RMS level in dBFS, `rate` frames a second."""
    hop = sr // rate
    n = len(audio) // hop
    x = audio[: n * hop].astype(np.float64).reshape(n, hop)
    return 20 * np.log10(np.sqrt((x ** 2).mean(axis=1)) + 1e-9)


def turns_from_levels(levels: dict[str, np.ndarray], rate: int = RATE, lead_db: float = 6.0,
                      floor_db: float = -45.0) -> list[tuple[float, float, str]]:
    """Speaker turns from one mic per person: a person talks when their mic is over the floor and louder
    than every other mic by `lead_db` (the other mics hear them too, quieter). Both loud = "both".
    Gaps under 0.6 s inside one person's talk are bridged (breaths)."""
    names = list(levels)
    n = min(len(v) for v in levels.values())
    m = np.stack([levels[k][:n] for k in names])
    k = max(1, rate // 4)                                   # 0.25 s smoothing
    m = np.stack([np.convolve(r, np.ones(k) / k, mode="same") for r in m])
    who = []
    for i in range(n):
        col = m[:, i]
        order = np.argsort(col)[::-1]
        top = col[order[0]]
        if top < floor_db:
            who.append(None)
        elif len(names) > 1 and top - col[order[1]] < lead_db and col[order[1]] > floor_db:
            who.append("both")
        else:
            who.append(names[order[0]])
    turns, start = [], 0
    for i in range(1, n + 1):
        if i == n or who[i] != who[start]:
            if who[start] is not None:
                turns.append([start / rate, i / rate, who[start]])
            start = i
    out = []                                                # bridge short gaps within one speaker
    for t in turns:
        if out and out[-1][2] == t[2] and t[0] - out[-1][1] < 0.6:
            out[-1][1] = t[1]
        else:
            out.append(t)
    return [(round(a, 2), round(b, 2), w) for a, b, w in out]


def plan(turns: list[tuple[float, float, str]], total: float, cams: dict[str, str], wide: str | None = None,
         pauses: list[float] | None = None) -> list[dict]:
    """Camera plan for the whole length. cams maps each speaker to their camera; wide is the two-shot
    camera (optional). pauses (seconds) are good places for a cutaway inside a long turn."""
    r = rule("LF-SWITCH")
    max_hold = rule("LF-MAX-HOLD")
    speakers = list(cams)
    # 1. who owns each stretch: short interjections don't take the screen
    owned = []
    for s, e, w in sorted(turns):
        if w in cams and e - s < r["min_turn"]:
            continue
        if w == "both" and (e - s < r["min_turn"] or not wide):
            continue
        owned.append((s, e, w))
    shots, t, cur = [], 0.0, None
    for s, e, w in owned:
        cam = wide if w == "both" else cams[w]
        why = "both talking" if w == "both" else f"{w} talking"
        if cur and s - cur["e"] > r["silence_wide"] and wide and cur["cam"] != wide:
            cur["e"] = cur["e"] + 0.3                      # a long silence: settle on the wide
            shots.append({"s": cur["e"], "e": s, "cam": wide, "why": "silence"})
            cur = shots[-1]
        if cur is None:
            cur = {"s": 0.0, "e": e, "cam": cam, "why": why}
            shots.append(cur)
        elif cam == cur["cam"]:
            cur["e"] = e
        else:
            cur["e"] = s                                    # cut on the change
            cur = {"s": s, "e": e, "cam": cam, "why": why}
            shots.append(cur)
    if not shots:
        return [{"s": 0.0, "e": total, "cam": wide or cams[speakers[0]], "why": "no talk found"}]
    shots[-1]["e"] = total
    # 2. no shot under the minimum: fold it into the one before (or after, for the first)
    out = []
    for sh in shots:
        if out and (sh["e"] - sh["s"] < r["min_shot"] or sh["cam"] == out[-1]["cam"]):
            out[-1]["e"] = sh["e"]
        else:
            out.append(dict(sh))
    if len(out) > 1 and out[0]["e"] - out[0]["s"] < r["min_shot"]:
        out[1]["s"] = 0.0
        out.pop(0)
    # 3. long holds: a short cutaway at a pause near each max_hold mark
    final = []
    for sh in out:
        listener = wide or next((c for k, c in cams.items() if c != sh["cam"]), None)
        a = sh["s"]
        while listener and sh["e"] - a > max_hold + r["cutaway"]:
            mark = a + max_hold * 0.8
            near = [p for p in (pauses or []) if a + max_hold * 0.5 <= p <= a + max_hold - r["cutaway"]]
            c0 = min(near, key=lambda p: abs(p - mark)) if near else mark
            final.append({**sh, "s": a, "e": c0})
            final.append({"s": c0, "e": c0 + r["cutaway"], "cam": listener, "why": "cutaway (long hold)"})
            a = c0 + r["cutaway"]
        final.append({**sh, "s": a})
    return [{**sh, "s": round(sh["s"], 2), "e": round(sh["e"], 2)} for sh in final]


def holds(shots: list[dict]) -> list[float]:
    return [round(sh["e"] - sh["s"], 2) for sh in shots]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.switcher", description=__doc__.split("\n")[0])
    ap.add_argument("mics", nargs="+", help="one audio file per person, in order (host first)")
    ap.add_argument("--wide", action="store_true", help="there is also a wide two-shot camera")
    a = ap.parse_args(argv)
    from .media import extract_audio, read_wav
    import tempfile
    levels = {}
    with tempfile.TemporaryDirectory() as tmp:
        for i, f in enumerate(a.mics):
            wav = extract_audio(Path(f), Path(tmp) / f"{i}.wav")
            x, sr = read_wav(wav)
            levels[f"person{i + 1}"] = levels_db(x if x.ndim == 1 else x.mean(axis=1), sr)
    total = min(len(v) for v in levels.values()) / RATE
    turns = turns_from_levels(levels)
    shots = plan(turns, total, {k: f"cam{i + 1}" for i, k in enumerate(levels)}, "wide" if a.wide else None)
    json.dump({"turns": len(turns), "shots": shots}, sys.stdout, indent=1)
    print(f"\n{len(shots)} shots over {total / 60:.1f} min, longest {max(holds(shots)):.0f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
