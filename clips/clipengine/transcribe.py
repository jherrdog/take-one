"""Speech to text with a timestamp on every word (Whisper, running locally)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .media import fmt_tc, read_wav

FILLERS = {"um", "uh", "erm", "uhm", "hmm", "mm", "ah"}


from .studio import CURRENT as _STUDIO

def transcribe(audio_wav: Path, out_json: Path, model: str = "small.en", log=print) -> dict:
    from faster_whisper import WhisperModel

    model_dir = os.environ.get("CLIPENGINE_WHISPER_DIR")
    name = model_dir if model_dir and Path(model_dir).exists() else model
    log(f"  loading speech model ({Path(name).name})")
    m = WhisperModel(name, device="auto", compute_type="int8")
    t0 = time.time()
    audio, sr = read_wav(audio_wav)  # 16 kHz mono; skips PyAV, whose API keeps changing
    assert sr == 16000, sr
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
    log(f"\n  speech to text took {time.time() - t0:.0f}s")
    words = snap_onsets(merge_split_tokens(words), audio, sr)
    data = {"duration": info.duration, "words": words}
    data["sentences"] = sentences(words)
    out_json.write_text(json.dumps(data, indent=0))
    write_readable(data, out_json.with_suffix(".txt"))
    return data


def snap_onsets(words: list[dict], audio, sr: int, gap: float = 0.4) -> list[dict]:
    """Start each word that follows a pause where the voice really starts.

    Whisper often puts the first word after a silence too early (on the first studio test "My" sat ~1 s
    before he said it), so a short cut there opened on a second of nothing. For those words only, find
    where the sound rises 12 dB over the pause's own noise and start there (only ever later than Whisper
    said, and still inside the word)."""
    import numpy as np
    hop = int(sr * 0.01)
    x = np.asarray(audio, dtype=np.float32)
    if hop < 1 or len(x) < hop * 10:
        return words
    n = len(x) // hop
    rms = 20 * np.log10(np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-9)
    out, prev_e = [], 0.0
    for i, w in enumerate(words):
        w = dict(w)
        if i == 0 or w["s"] - prev_e >= gap:
            a, b = int(w["s"] * 100), int(min(w["e"], w["s"] + 3.0) * 100)
            quiet = rms[max(0, int(prev_e * 100) + 5): a] if i else rms[max(0, a - 50): a]
            floor = float(np.percentile(quiet, 30)) if len(quiet) >= 5 else float(np.percentile(rms[a:b], 10)) if b > a else -90.0
            loud = np.nonzero(rms[a:b] > max(floor + 12, -55))[0] if b > a else []
            if len(loud):
                onset = (a + int(loud[0])) / 100
                if w["s"] + 0.15 < onset < w["e"] - 0.08:
                    w["s"] = round(onset - 0.05, 3)
        out.append(w)
        prev_e = w["e"]
    # a word Whisper placed before a long pause, though it's really said after it: no voice in its own
    # window, and a long gap to the next word. Move it to where the voice starts again (never a word that
    # ends a sentence or a clause: "do?" "it." are said before the pause).
    voice = max(-55.0, float(np.percentile(rms, 10)) + 12)
    for i in range(1, len(out) - 1):
        w, p, nx = out[i], out[i - 1], out[i + 1]
        if nx["s"] - w["e"] < 1.0 or w["w"][-1:] in ".?!,;:":
            continue
        tail = 0.12 if w["s"] - p["e"] < 0.15 else 0.0      # the end of the word before
        if (rms[int((w["s"] + tail) * 100):int(w["e"] * 100)] > voice).sum() >= 5:
            continue                                         # the voice really is there
        a, b = int((w["e"] + 0.2) * 100), int(min(nx["e"], nx["s"] + 0.4) * 100)
        loud = np.nonzero(rms[a:b] > voice)[0] if b > a else []
        on = (a + int(loud[0])) / 100 if len(loud) else nx["s"]
        w["s"], w["e"] = round(min(on - 0.05, nx["s"] - 0.12), 3), round(nx["s"], 3)
    return out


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
