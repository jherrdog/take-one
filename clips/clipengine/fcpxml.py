"""A Final Cut Pro / DaVinci Resolve timeline for the episode (FCPXML 1.9).

Project "<episode> - edit":
  - the cold-open hook first, then the full episode on the main camera
  - the second camera on the lane above, lined up to the clap (switched off; turn it on
    or blade between the two to cut angles)
  - the separate mic (if there is one) underneath
  - markers: every picked clip (red to-do), every hook soundbite (blue), Take One markers
The finished vertical clips sit in the same event, ready to drag anywhere.
"""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from xml.sax.saxutils import quoteattr

from .media import VideoInfo


def _rate(fps: float) -> tuple[int, int]:
    """frameDuration as (num, den) seconds."""
    known = {23.976: (1001, 24000), 24: (100, 2400), 25: (100, 2500), 29.97: (1001, 30000), 30: (100, 3000),
             50: (100, 5000), 59.94: (1001, 60000), 60: (100, 6000)}
    best = min(known, key=lambda k: abs(k - fps))
    return known[best]


class Timeline:
    def __init__(self, fps: float):
        self.num, self.den = _rate(fps)

    def frames(self, seconds: float) -> int:
        return int(Fraction(max(0.0, seconds)).limit_denominator(100000) * self.den / self.num)

    def t(self, seconds: float | None = None, frames: int | None = None) -> str:
        f = self.frames(seconds) if frames is None else frames
        return "0s" if f == 0 else f"{f * self.num}/{self.den}s"


def _fmt_name(w: int, h: int, fps: float) -> str:
    rate = {23.976: "2398", 24: "24", 25: "25", 29.97: "2997", 30: "30", 50: "50", 59.94: "5994", 60: "60"}
    r = rate[min(rate, key=lambda k: abs(k - fps))]
    if (w, h) == (3840, 2160):
        return f"FFVideoFormat3840x2160p{r}"
    if (w, h) == (1920, 1080):
        return f"FFVideoFormat1080p{r}"
    return "FFVideoFormatRateUndefined"


def build(title: str, main: VideoInfo, angle2: VideoInfo | None, angle2_offset: float,
          mic: Path | None, hook: dict | None, hook_path: Path | None, clips: list[dict], clips_dir: Path,
          bites: list[dict], markers: list[dict], url_for=lambda p: Path(p).resolve().as_uri()) -> str:
    tl = Timeline(main.fps)
    seq_w, seq_h = (3840, 2160) if main.width >= 3000 else (1920, 1080)
    res, assets = [], []
    res.append(f'<format id="r1" name="{_fmt_name(seq_w, seq_h, main.fps)}" frameDuration="{tl.t(frames=1)}" '
               f'width="{seq_w}" height="{seq_h}" colorSpace="1-1-1 (Rec. 709)"/>')
    res.append(f'<format id="r2" name="FFVideoFormatRateUndefined" frameDuration="{tl.t(frames=1)}" '
               f'width="{main.width}" height="{main.height}" colorSpace="1-1-1 (Rec. 709)"/>')
    res.append(f'<format id="r3" name="FFVideoFormatRateUndefined" frameDuration="100/3000s" '
               f'width="1080" height="1920" colorSpace="1-1-1 (Rec. 709)"/>')
    res.append(f'<format id="r4" name="FFVideoFormat1080p30" frameDuration="100/3000s" '
               f'width="1920" height="1080" colorSpace="1-1-1 (Rec. 709)"/>')

    def asset(aid, name, path, dur, fmt=None, video=True, audio=True):
        attrs = f'id="{aid}" name={quoteattr(name)} start="0s" duration="{tl.t(dur)}"'
        if video:
            attrs += f' hasVideo="1" format="{fmt}" videoSources="1"'
        if audio:
            attrs += ' hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"'
        res.append(f'<asset {attrs}>\n      <media-rep kind="original-media" src={quoteattr(url_for(path))}/>\n    </asset>')

    asset("a1", "Main camera", main.path, main.duration, "r2", audio=main.has_audio)
    if angle2:
        res.append(f'<format id="r5" name="FFVideoFormatRateUndefined" frameDuration="{tl.t(frames=1)}" '
                   f'width="{angle2.width}" height="{angle2.height}" colorSpace="1-1-1 (Rec. 709)"/>')
        asset("a2", "Second angle", angle2.path, angle2.duration, "r5", audio=angle2.has_audio)
    if mic:
        asset("a3", "Mic", mic, main.duration, video=False)
    if hook and hook_path:
        asset("a4", "Cold open hook", hook_path, hook["length"], "r4")
    for i, c in enumerate(clips):
        asset(f"c{i + 1}", f"Clip {i + 1}: {c.get('title', '')}", clips_dir / c["file"], c["length"], "r3")

    # ----- spine -----
    spine, pos = [], 0
    if hook and hook_path:
        hf = tl.frames(hook["length"])
        spine.append(f'<asset-clip ref="a4" offset="0s" name="Cold open hook" start="0s" duration="{tl.t(frames=hf)}" format="r4" tcFormat="NDF"/>')
        pos = hf
    total_main = tl.frames(main.duration)
    inner = []
    if angle2:
        # angle-2 time = main time + offset
        if angle2_offset >= 0:
            off, start = 0.0, angle2_offset
        else:
            off, start = -angle2_offset, 0.0
        dur = min(angle2.duration - start, main.duration - off)
        if dur > 0:
            inner.append(f'<asset-clip ref="a2" lane="1" offset="{tl.t(off)}" name="Second angle" start="{tl.t(start)}" '
                         f'duration="{tl.t(dur)}" format="r5" tcFormat="NDF" enabled="0"/>')
    if mic:
        inner.append(f'<asset-clip ref="a3" lane="-1" offset="0s" name="Mic" start="0s" duration="{tl.t(frames=total_main)}" audioRole="dialogue"/>')
    marks = []
    for i, c in enumerate(clips):
        marks.append((c["start"], f'<marker start="{tl.t(c["start"])}" duration="{tl.t(c["end"] - c["start"])}" '
                                  f'value={quoteattr("Clip " + str(i + 1) + ": " + c.get("title", ""))} completed="0"/>'))
    for i, b in enumerate(bites):
        marks.append((b["start"], f'<marker start="{tl.t(b["start"])}" duration="{tl.t(b["end"] - b["start"])}" '
                                  f'value={quoteattr("Hook bite " + str(i + 1))}/>'))
    for m in markers:
        extra = ' completed="1"' if m["kind"] == "good" else (' completed="0"' if m["kind"] == "cut" else "")
        marks.append((m["t"], f'<marker start="{tl.t(m["t"])}" duration="{tl.t(frames=1)}" value={quoteattr(m["label"])}{extra}/>'))
    inner += [x for _, x in sorted(marks, key=lambda x: x[0])]
    mute = ' audioRole="dialogue"' if not mic else ""
    body = "\n            ".join(inner)
    spine.append(f'<asset-clip ref="a1" offset="{tl.t(frames=pos)}" name="Main camera" start="0s" '
                 f'duration="{tl.t(frames=total_main)}" format="r2" tcFormat="NDF"{mute}>\n            {body}\n          </asset-clip>')
    seq_dur = tl.t(frames=pos + total_main)

    event_clips = "\n      ".join(
        f'<asset-clip ref="c{i + 1}" name={quoteattr("Clip " + str(i + 1) + ": " + c.get("title", ""))} '
        f'start="0s" duration="{tl.t(c["length"])}" format="r3" tcFormat="NDF"/>' for i, c in enumerate(clips))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    {chr(10).join('    ' + r for r in res).strip()}
  </resources>
  <library>
    <event name={quoteattr(title)}>
      {event_clips}
      <project name={quoteattr(title + " - edit")}>
        <sequence format="r1" duration="{seq_dur}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">
          <spine>
          {chr(10).join('          ' + s for s in spine).strip()}
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""
