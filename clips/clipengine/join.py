"""Join an episode made in parts into one finished episode.

Episode 1 is filmed in two parts: part A (the build, the cold open's material) and part B (the reveal
that AI made the edit, recorded after he watches the cut). Make each part with the episode maker,
the first without its outro and the later ones without a cold open or title card:

    python -m clipengine.episode <part A camera> --clips <A Clips> --plan episode.json --no-outro
    python -m clipengine.episode <part B camera> --clips <B Clips> --plan episode-b.json --no-open
    python -m clipengine.join <A Clips> <B Clips> --title "..."

The join puts the pictures end to end (no re-encode), shifts the subtitles and chapters, and copies
the finished episode to <Episode>/Episode/ like a one-part episode. Each part keeps its own Final Cut
timeline (Part A, Part B) next to it.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from pathlib import Path

from .media import probe


def _srt_shift(text: str, by: float, start_n: int) -> tuple[str, int]:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    def parse(x: str) -> float:
        h, m, rest = x.split(":")
        sec, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000

    out, n = [], start_n
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.splitlines()
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        a, b = (parse(x.strip()) for x in lines[1].split("-->"))
        n += 1
        out.append(f"{n}\n{ts(a + by)} --> {ts(b + by)}\n" + "\n".join(lines[2:]))
    return "\n\n".join(out), n


def _chapter_t(line: str) -> tuple[float, str] | None:
    m = re.match(r"^(\d+):(\d\d)(?::(\d\d))?\s+(.*)$", line.strip())
    if not m:
        return None
    a, b, c, name = m.groups()
    t = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
    return float(t), name


def fmt(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def join(parts: list[Path], out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    vids = [p / "episode.mp4" for p in parts]
    for v in vids:
        if not v.exists():
            raise SystemExit(f"No episode.mp4 in {v.parent}: make that part first")
    lst = out / ".join.txt"
    esc = lambda v: str(v.resolve()).replace("'", "'\\''")  # noqa: E731
    lst.write_text("".join(f"file '{esc(v)}'\n" for v in vids))
    mp4 = out / "episode.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(mp4)], capture_output=True, text=True)
    if r.returncode != 0:   # different encodes: one re-encode
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(mp4)], check=True)
    lst.unlink()
    at, srt_parts, n, chapters = 0.0, [], 0, []
    for p, v in zip(parts, vids):
        if (p / "episode.srt").exists():
            txt, n = _srt_shift((p / "episode.srt").read_text(), at, n)
            srt_parts.append(txt)
        if (p / "episode-chapters.txt").exists():
            for line in (p / "episode-chapters.txt").read_text().splitlines():
                c = _chapter_t(line)
                if c and not (chapters and chapters[-1][1] == c[1]):
                    chapters.append((c[0] + at, c[1]))
        at += probe(v).duration
    (out / "episode.srt").write_text("\n\n".join(srt_parts) + "\n")
    if chapters and chapters[0][0] > 0:
        chapters.insert(0, (0.0, "Intro"))
    (out / "episode-chapters.txt").write_text("\n".join(f"{fmt(t)} {name}" for t, name in chapters) + "\n")
    return {"file": str(mp4), "length": round(at, 2), "chapters": [f"{fmt(t)} {nm}" for t, nm in chapters]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.join", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parts", nargs="+", help="each part's Clips folder, in order")
    ap.add_argument("--title", required=True, help="the episode's title (the file names)")
    ap.add_argument("--out", help="where to write the joined files (default: the first part's Clips/joined)")
    a = ap.parse_args(argv)
    parts = [Path(p) for p in a.parts]
    out = Path(a.out) if a.out else parts[0] / "joined"
    info = join(parts, out)
    from .episode import deliver
    for i, p in enumerate(parts):   # each part's timeline goes along, named by part
        for fx in p.glob("* - Final Cut episode.fcpxml"):
            shutil.copy2(fx, out / f"{a.title} - Final Cut part {chr(65 + i)}.fcpxml")
    deliver(out, a.title)
    root = next((d for d in [out, *out.resolve().parents][:5] if (d / "Raw").is_dir()), None)
    if root:
        for fx in out.glob("* - Final Cut part *.fcpxml"):
            shutil.copy2(fx, root / "Episode" / fx.name)
    print(info)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
