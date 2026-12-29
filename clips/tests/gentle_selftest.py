"""CLIPENGINE_GENTLE: few threads, low priority, the same picture.

    python3 clips/tests/gentle_selftest.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
code = ("import os,sys;sys.path.insert(0,%r);from clipengine import media;import shutil;"
        "print(shutil.which('ffmpeg'));print(os.nice(0));print(os.environ.get('CLIPENGINE_AT_ONCE'));"
        "media.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc=s=320x180:d=1','-vf','hue=s=0',sys.argv[1]])"
        % str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as d:
    def go(**env):
        out = Path(d) / f"it's {len(env)}.mp4"
        e = {k: v for k, v in os.environ.items() if not k.startswith("CLIPENGINE_GENTLE") and k != "CLIPENGINE_AT_ONCE"}
        r = subprocess.run([sys.executable, "-c", code, str(out)], env={**e, **env}, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-800:]
        assert out.stat().st_size > 1000, "the video was made, spaces and quotes in its name and all"
        return r.stdout.split("\n")
    base = os.nice(0)
    plain, soft = go(), go(CLIPENGINE_GENTLE="1")
    assert "clipengine-gentle" not in plain[0] and int(plain[1]) == base and plain[2] == "None", plain
    assert "clipengine-gentle" in soft[0] and int(soft[1]) >= min(19, base + 10) and soft[2] == "1", soft
    assert "-threads 4" in Path(soft[0]).read_text()
    assert "-threads 2" in Path(go(CLIPENGINE_GENTLE="2")[0]).read_text()
print("gentle selftest ok")
