"""The approval page: serves the kit, plays media with byte ranges, refuses files outside the episode,
writes approval.json only with what was ticked, and posts (dry run) only after approval."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
tmp = Path(tempfile.mkdtemp())
subprocess.run([sys.executable, str(HERE / "tests" / "publish_selftest.py")], check=True,
               env={**os.environ, "PUBLISH_TEST_DIR": str(tmp)}, stdout=subprocess.DEVNULL)
root = tmp / "Episode 9"
sys.path.insert(0, str(HERE))
os.environ["CLIPENGINE_POST_DRY"] = "1"
from clipengine import approve  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), approve.make_handler(root))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def get(path, headers=None):
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post(path, body=b"", origin=None):
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = origin
    req = urllib.request.Request(base + path, data=body, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


s, html = get("/")
assert s == 200 and b"Approve" in html and b"Test Episode" in html, s
kit = json.loads((root / "Publish" / "publish.json").read_text())
clip = kit["clips"][0]["file"]
from urllib.parse import quote  # noqa: E402
s, b = get("/media?p=" + quote(clip), {"Range": "bytes=0-99"})
assert s == 206 and len(b) == 100, (s, len(b))
assert get("/media?p=/etc/passwd")[0] == 404
assert get("/media?p=" + quote(str(root / ".." / ".." / "x")))[0] == 404
assert post("/post")[0] == 400, "posting before approval must be refused"
assert post("/approve", b"{}", origin="http://evil.example")[0] == 403
items = {"clip1.tiktok": {"clip": 1, "platform": "tiktok", "file": clip, "text": "hello #x"}}
assert post("/approve", json.dumps({"items": items, "schedule": None}).encode())[0] == 200
ap = json.loads((root / "Publish" / "approval.json").read_text())
assert list(ap["items"]) == ["clip1.tiktok"] and ap["posted"] == {}, ap
assert post("/post")[0] == 200
for _ in range(60):
    st = json.loads(get("/post-status")[1])
    if not st["running"]:
        break
    time.sleep(0.5)
assert "dry_run" in st["log"] and "clip1.tiktok" in st["log"] and "youtube" not in st["log"].split("clip1.tiktok")[0], st["log"][-400:]
srv.shutdown()
print("approve selftest ok")
