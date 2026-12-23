"""Speech to text with a timestamp on every word (Whisper, running locally)."""
from __future__ import annotations

import json
import os
import platform
import re
import sys
import time
from pathlib import Path

from .media import fmt_tc, read_wav

FILLERS = {"um", "uh", "erm", "uhm", "hmm", "mm", "ah"}


from .studio import CURRENT as _STUDIO

def device() -> str:
    """The graphics chip on an Apple-silicon Mac: about 4 times faster on a 37-minute recording, with 99.35% the same
    words, and no more often wrong about when a word starts (measured on an M5 Pro, 2026-12-23)."""
    if sys.platform == "darwin" and platform.machine() == "arm64" and not os.environ.get("CLIPENGINE_CPU_SPEECH"):
        return "mps"
    return "auto"


def listen(name: str, on: str, audio, log) -> tuple[list[dict], float]:
    """(words, length in seconds). Raises if this device can't do it, or clearly missed most of what was said."""
    from faster_whisper import WhisperModel

    m = WhisperModel(name, device=on, compute_type="float16" if on == "mps" else "int8")
    segments, info = m.transcribe(
        audio, language="en", word_timestamps=True, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400}, beam_size=5,
        initial_prompt=f"{_STUDIO.show}. {_STUDIO.about[:1].upper()}{_STUDIO.about[1:]}."[:220],
    )
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if not text:
                continue
            words.append({"w": text, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 3)})
        if words:
            log(f"\r  transcribed {fmt_tc(words[-1]['e'])} of {fmt_tc(info.duration)}", end="")
    if on == "mps" and len(words) < info.duration_after_vad / 3:      # people say 2-3 words a second
        raise RuntimeError(f"only {len(words)} words in {info.duration_after_vad:.0f} s of talking")
    return words, info.duration


def transcribe(audio_wav: Path, out_json: Path, model: str = "small.en", log=print) -> dict:
    model_dir = os.environ.get("CLIPENGINE_WHISPER_DIR")
    name = model_dir if model_dir and Path(model_dir).exists() else model
    log(f"  loading speech model ({Path(name).name})")
    t0 = time.time()
    audio, sr = read_wav(audio_wav)  # 16 kHz mono; skips PyAV, whose API keeps changing
    assert sr == 16000, sr
    on = device()
    try:
        words, duration = listen(name, on, audio, log)
    except (RuntimeError, ValueError) as e:
        if on != "mps":
            raise
        log(f"\n  the fast way of transcribing didn't work ({e}): doing it the slower way")
        from .run import notify
        notify("The transcript will take longer", "The fast way didn't work this time, so it's using the slower one. "
               "That's about 8 minutes for a 37-minute recording.")
        on = "cpu"
        words, duration = listen(name, on, audio, log)
    log(f"\n  speech to text took {time.time() - t0:.0f}s")
    words = merge_split_tokens(words)
    data = {"duration": duration, "words": words, "speech_on": on}
    data["sentences"] = sentences(words)
    if out_json.exists():      # plans point at sentence numbers: keep what the old numbers meant (run.py checks)
        os.replace(out_json, out_json.with_name("transcript-before.json"))
    out_json.write_text(json.dumps(data, indent=0))
    write_readable(data, out_json.with_suffix(".txt"))
    return data


def merge_split_tokens(words: list[dict]) -> list[dict]:
    """Whisper splits some words in two: "$7" ",500", "two" "-way", "run" "-ons." Join them,
    so captions don't show "$7 ,500"."""
    out = []
    for w in words:
        if out and re.match(r"^(,\d|-[a-z]|\.\d|%)", w["w"]):
            p = out[-1]
            out[-1] = {**p, "w": p["w"] + w["w"], "e": w["e"], "p": round(min(p.get("p", 1), w.get("p", 1)), 3)}
        else:
            out.append(w)
    return out


def sentences(words: list[dict], max_len: float = 14.0) -> list[dict]:
    """Group words into sentences (ends on . ? ! or a long pause)."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["s"] - w["e"]) if nxt else 99
        ends = bool(re.search(r"[.?!]['\"]?$", w["w"]))
        too_long = words[cur[-1]]["e"] - words[cur[0]]["s"] > max_len and w["w"].endswith(",")
        if ends or gap > 0.9 or too_long or nxt is None:
            text = " ".join(words[j]["w"] for j in cur)
            out.append({"id": len(out), "s": words[cur[0]]["s"], "e": w["e"], "w0": cur[0], "w1": cur[-1], "text": text})
            cur = []
    return out


def write_readable(data: dict, path: Path) -> None:
    lines = [f"S{s['id']:04d} [{fmt_tc(s['s'])}-{fmt_tc(s['e'])}] {s['text']}" for s in data["sentences"]]
    path.write_text("\n".join(lines) + "\n")
