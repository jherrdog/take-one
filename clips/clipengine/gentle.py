"""Rendering that leaves the computer cool and free: CLIPENGINE_GENTLE=1.

The step runs at low priority, one job at a time, and every ffmpeg it starts (its own or a child's) keeps to a few
threads. It takes longer, and the finished files are the same quality. Any number over 1 is the thread count (default 4).
"""
import os
import shutil
import stat
import tempfile
from pathlib import Path

THREADS = 4


def threads() -> int:
    """How many threads each ffmpeg may use; 0 when gentle is off."""
    v = (os.environ.get("CLIPENGINE_GENTLE") or "").strip().lower()
    if v in ("", "0", "no", "off", "false"):
        return 0
    return int(v) if v.isdigit() and int(v) > 1 else THREADS


def start() -> bool:
    """Turn it on for this process and everything it starts. Safe to call again."""
    n = threads()
    if not n or os.name != "posix":
        return False
    # the real tool, whatever a parent process put in front of it
    path = [p for p in os.environ.get("PATH", "").split(os.pathsep) if "clipengine-gentle-" not in p]
    real = shutil.which("ffmpeg", path=os.pathsep.join(path))
    if not real:
        return False
    os.environ.setdefault("CLIPENGINE_AT_ONCE", "1")
    folder = Path(tempfile.gettempdir()) / f"clipengine-gentle-{os.getuid()}-{n}"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.stat().st_uid != os.getuid():
        return False                                 # someone else's folder is never run from
    # the encoder's own limit goes just before the output, which is always the last word of our commands
    script = ("#!/bin/bash\n# made by clipengine/gentle.py\n"
              f"if [ $# -lt 3 ]; then exec {_q(real)} \"$@\"; fi\n"
              "out=\"${@: -1}\"\nset -- \"${@:1:$#-1}\"\n"
              f"exec {_q(real)} -threads {n} -filter_threads {n} -filter_complex_threads {n} \"$@\" -threads {n} \"$out\"\n")
    tool = folder / "ffmpeg"
    if not tool.exists() or tool.read_text() != script:
        new = folder / f"ffmpeg.{os.getpid()}"
        new.write_text(script)
        new.chmod(stat.S_IRWXU)
        new.replace(tool)
    os.environ["PATH"] = os.pathsep.join([str(folder), *path])
    if not os.environ.get("CLIPENGINE_GENTLE_ON"):   # a child is already at its parent's priority
        os.environ["CLIPENGINE_GENTLE_ON"] = "1"
        try:
            os.nice(10)
        except OSError:
            pass
    return True


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"
