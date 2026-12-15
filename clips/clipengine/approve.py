"""The approval page: one screen to watch everything, fix the words, tick what goes out, and post.

    python -m clipengine.approve "<Episode folder>" [--port 8765] [--no-open]

Opens a private page in the browser (only this computer can reach it: 127.0.0.1). It reads
<Episode>/Publish/publish.json (made by clipengine.publish), shows the episode, the podcast audio
and every short with its words for each platform, and the quality checks.

  Approve      writes <Episode>/Publish/approval.json: exactly what was ticked, with the edited words.
               Nothing is posted by this button.
  Post now     appears only after approving, asks once more, then runs clipengine.post, which posts
               only what approval.json lists and writes each link (or error) back into "posted".
               Running it again never posts the same thing twice.

The page is plain HTML with no outside scripts, fonts or trackers.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import mimetypes
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .studio import CURRENT as STUDIO

POSTING: dict = {}     # episode folder -> {"running": bool, "log": str}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def media_url(p: str | None) -> str:
    return "/media?p=" + quote(p) if p else ""


def page(root: Path) -> str:
    pub = root / "Publish"
    kit = json.loads((pub / "publish.json").read_text())
    prev = {}
    if (pub / "approval.json").exists():
        try:
            prev = json.loads((pub / "approval.json").read_text())
        except ValueError:
            prev = {}
    was = lambda k: k in (prev.get("items") or {})      # noqa: E731
    posted = prev.get("posted") or {}
    checks = kit.get("checks") or []
    bad = [c for c in checks if c["must"] and not c["ok"]]
    names = kit.get("platforms") or {}

    def card(key, label, media, body, issues, disabled=False):
        done = posted.get(key)
        state = (f'<p class="done">Posted: {link(done)}</p>' if done else "")
        return (f'<div class="card{" on" if was(key) else ""}" data-key="{esc(key)}"><div class="row">{media}'
                f'<div class="grow">{body}{"".join(f"<p class=iss>{esc(i)}</p>" for i in issues or [])}{state}</div></div>'
                f'<label class="ok"><input type="checkbox" data-ok="{esc(key)}"{" checked" if was(key) else ""}'
                f'{" disabled" if disabled or done else ""}> Approve {esc(label)}</label></div>')

    def link(v):
        if isinstance(v, dict):
            v = " ".join(str(x) for x in v.values())
        s = str(v)
        return " ".join(f'<a href="{esc(w)}" target="_blank">{esc(w)}</a>' if w.startswith("http") else esc(w)
                        for w in s.split())

    h = [f"<h1>{esc(kit.get('episode'))}</h1>",
         f'<p><span class="pill {"bad" if bad else "good"}">'
         f'{f"{len(bad)} thing(s) to fix first" if bad else "Passed every check"}</span>'
         + (f' <span class="pill">Approved {esc(prev.get("approved_at", "")[:16].replace("T", " "))}</span>' if prev else "")
         + "</p>",
         '<ul class="checks">' + "".join(
             f'<li><b class="{"y" if c["ok"] else "n" if c["must"] else "m"}">{"✓" if c["ok"] else "✕" if c["must"] else "•"}</b>'
             f' {esc(c["name"])} <span class="muted">{esc(c.get("detail"))}</span></li>' for c in checks) + "</ul>"]
    ep = kit.get("episode_posts") or {}
    video = (kit.get("video") or {}).get("file")
    h.append("<h2>The full episode</h2>")
    if "youtube" in ep:
        y = ep["youtube"]
        h.append(card("youtube", "YouTube",
                      f'<video controls preload="none" poster="{media_url(kit.get("thumbnail"))}" src="{media_url(video)}"></video>',
                      f'<b>{esc(names.get("youtube", "YouTube"))}</b>'
                      f'<label>Title<input type="text" data-f="youtube.title" maxlength="100" value="{esc(y["title"])}"></label>'
                      f'<label>Description<textarea data-f="youtube.text" rows="7">{esc(y["text"])}</textarea></label>'
                      f'<label>Tags<input type="text" data-f="youtube.tags" value="{esc(", ".join(y.get("tags") or []))}"></label>',
                      y.get("issues"), bool(bad)))
    if "spotify" in ep:
        s = ep["spotify"]
        a = kit.get("audio") or {}
        h.append(card("spotify", "Spotify and the podcast apps",
                      f'<audio controls preload="none" src="{media_url(a.get("file"))}"></audio>' if a else "",
                      f'<b>{esc(names.get("spotify", "Spotify"))}</b><p class="muted">Spotify has no upload API: after '
                      f'approving, the episode file is dropped into Spotify for Creators once by hand (one drag), and it '
                      f'sends the audio on to Apple Podcasts, Amazon and the rest by RSS.</p>'
                      f'<label>Title<input type="text" data-f="spotify.title" value="{esc(s["title"])}"></label>'
                      f'<label>Show notes<textarea data-f="spotify.text" rows="5">{esc(s["text"])}</textarea></label>',
                      s.get("issues"), bool(bad)))
    clips = [c for c in kit.get("clips") or [] if not c.get("skip")]
    if clips:
        h.append("<h2>Short clips</h2>")
    for c in clips:
        posts = []
        for p, post in (c.get("posts") or {}).items():
            key = f"clip{c['n']}.{p}"
            needs = [i for i in post.get("issues") or [] if i.startswith("needs words")]
            done = posted.get(key)
            posts.append(
                f'<div class="card sub{" on" if was(key) else ""}" data-key="{esc(key)}"><b>{esc(names.get(p, p))}</b>'
                + (f'<input type="text" data-f="{esc(key)}.title" maxlength="100" value="{esc(post["title"])}">'
                   if post.get("title") is not None else "")
                + f'<textarea data-f="{esc(key)}.text" rows="4">{esc(post["text"])}</textarea>'
                + "".join(f"<p class=iss>{esc(i)}</p>" for i in post.get("issues") or [])
                + (f'<p class="done">Posted: {link(done)}</p>' if done else "")
                + f'<label class="ok"><input type="checkbox" data-ok="{esc(key)}"{" checked" if was(key) else ""}'
                  f'{" disabled" if needs or done else ""}> Approve</label></div>')
        h.append(f'<div class="card clip" data-clip="{c["n"]}"><div class="row">'
                 f'<video class="tall" controls preload="none" poster="{media_url(c.get("cover"))}" src="{media_url(c["file"])}"></video>'
                 f'<div class="grow"><b>{c["n"]}. {esc(c.get("title") or "Clip")}</b> '
                 f'<span class="muted">{round(c.get("length") or 0)} s, from {esc(c.get("from"))}</span>'
                 + "".join(f"<p class=iss>{esc(i)}</p>" for i in c.get("issues") or [])
                 + f'<div class="grid">{"".join(posts)}</div></div></div></div>')
    sched = prev.get("schedule") or ""
    h.append(f'''<h2>When</h2>
<label class="ok plain"><input type="radio" name="when" value="now"{"" if sched else " checked"}> As soon as it's posted</label>
<label class="ok plain"><input type="radio" name="when" value="at"{" checked" if sched else ""}> Go live at <input type="datetime-local" id="at" value="{esc(sched)}"></label>
<div class="foot"><span class="muted">Approve saves your OK next to the files. Nothing goes out until you press Post now and confirm.</span>
<button class="line" id="all">Tick everything that's ready</button><button class="go" id="save">Approve</button>
<button class="go post" id="post"{"" if prev.get("items") else " hidden"}>Post now</button></div>
<pre id="log" hidden></pre>''')
    data = json.dumps({"kit": kit, "folder": str(root)})
    accent = STUDIO.accent
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Approve · {esc(kit.get("episode"))} · {esc(STUDIO.show)}</title>
<style>
:root{{--a:{accent};--ink:#1b1b1b;--paper:#faf8f4;--line:#e2ddd3}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--paper)}}
header{{position:sticky;top:0;z-index:2;background:#fff;border-bottom:1px solid var(--line);padding:10px 24px;display:flex;gap:12px;align-items:center}}
header img{{width:34px;height:34px}}header b{{font-size:16px}}main{{max-width:1100px;margin:0 auto;padding:12px 24px 80px}}
h1{{font-size:26px;margin:14px 0 6px}}h2{{font-size:18px;margin:28px 0 10px}}.muted{{color:#777;font-size:13px}}
.pill{{display:inline-block;border-radius:99px;padding:2px 10px;font-size:13px;background:#eee}}.pill.good{{background:#dff3e4;color:#14602b}}.pill.bad{{background:#fde2e0;color:#9c1c12}}
.checks{{list-style:none;padding:0;columns:2;font-size:14px}}.checks li{{margin:2px 0;break-inside:avoid}}.y{{color:#1a7f37}}.n{{color:#c62828}}.m{{color:#999}}
.card{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin:10px 0}}.card.on{{border-color:var(--a);box-shadow:0 0 0 2px color-mix(in srgb,var(--a) 25%,transparent)}}
.row{{display:flex;gap:16px;align-items:flex-start}}.grow{{flex:1;min-width:0}}
video{{width:360px;max-width:40vw;border-radius:8px;background:#000}}video.tall{{width:200px;aspect-ratio:9/16}}audio{{width:300px}}
label{{display:block;margin:8px 0;font-size:13px;color:#555}}input[type=text],textarea{{width:100%;font:inherit;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:7px 9px;margin-top:3px;background:#fff}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}}.card.sub{{margin:6px 0;padding:10px}}
.ok{{display:flex;gap:8px;align-items:center;font-weight:600;color:var(--ink);font-size:14px}}.ok.plain{{font-weight:400}}
.iss{{color:#9c1c12;font-size:13px;margin:4px 0}}.done{{color:#14602b;font-size:13px;word-break:break-all}}
.foot{{position:sticky;bottom:0;background:#fff;border-top:1px solid var(--line);margin:24px -24px 0;padding:12px 24px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}}
.foot .muted{{flex:1;min-width:240px}}button{{font:inherit;font-weight:600;border-radius:99px;padding:9px 18px;cursor:pointer;border:1px solid var(--ink);background:#fff}}
button.go{{background:var(--a);border-color:var(--a);color:#fff}}button.post{{background:var(--ink);border-color:var(--ink)}}
#log{{background:#111;color:#ddd;border-radius:8px;padding:12px;white-space:pre-wrap;max-height:320px;overflow:auto;font-size:12px}}
#toast{{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);background:var(--ink);color:#fff;padding:10px 16px;border-radius:10px;display:none;z-index:9}}
@media (max-width:760px){{.row{{flex-direction:column}}video,video.tall{{width:100%;max-width:none}}.checks{{columns:1}}}}
</style></head><body>
<header><img src="/badge" alt=""><b>{esc(STUDIO.show)}</b><span class="muted">Approve &amp; post</span></header>
<main>{"".join(h)}</main><div id="toast"></div>
<script>
const D={data};
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const toast=t=>{{const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(e._t);e._t=setTimeout(()=>e.style.display="none",4000)}};
const val=f=>{{const e=document.querySelector(`[data-f="${{CSS.escape(f)}}"]`);return e?e.value.trim():null}};
const on=k=>document.querySelector(`[data-ok="${{CSS.escape(k)}}"]`)?.checked;
const sync=()=>$$("[data-key]").forEach(c=>{{const b=c.querySelector(":scope>label.ok input");if(b)c.classList.toggle("on",b.checked)}});
document.addEventListener("change",sync);
$("#all").onclick=()=>{{$$("input[data-ok]").forEach(b=>{{if(!b.disabled)b.checked=true}});sync()}};
$("#save").onclick=async()=>{{
  const k=D.kit,items={{}};
  for(const p of ["youtube","spotify"])if(on(p)){{const x={{title:val(p+".title"),text:val(p+".text")}};
    if(!x.text){{toast(`Write the ${{p==="youtube"?"YouTube description":"show notes"}} first`);return}}
    if(p==="youtube"){{x.tags=(val("youtube.tags")||"").split(",").map(s=>s.trim()).filter(Boolean);x.video=k.video?.file;x.thumbnail=k.thumbnail;x.subtitles=k.subtitles}}
    else{{x.video=k.video?.file;x.audio=k.audio?.file}}
    items[p]=x}}
  for(const c of k.clips||[])for(const p of Object.keys(c.posts||{{}})){{const key=`clip${{c.n}}.${{p}}`;if(on(key)){{const t=val(key+".text");
    if(!t){{toast(`Clip ${{c.n}} needs words for ${{p}}`);return}}
    items[key]={{clip:c.n,platform:p,file:c.file,cover:c.cover,title:val(key+".title")||undefined,text:t}}}}}}
  if(!Object.keys(items).length){{toast("Tick what you want posted first");return}}
  const when=document.querySelector("input[name=when]:checked")?.value==="at"?($("#at").value||null):null;
  const r=await fetch("/approve",{{method:"POST",headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{items,schedule:when}})}});
  if(!r.ok){{toast("Couldn't save the approval: "+await r.text());return}}
  const n=Object.keys(items).length;toast(`${{n}} post${{n>1?"s":""}} approved. Nothing has gone out yet.`);$("#post").hidden=false;
}};
$("#post").onclick=async()=>{{
  if(!confirm("Post everything you approved now? (Items already posted are skipped.)"))return;
  const r=await fetch("/post",{{method:"POST"}});if(!r.ok){{toast(await r.text());return}}
  $("#log").hidden=false;poll();
}};
async function poll(){{const r=await fetch("/post-status");const s=await r.json();$("#log").textContent=s.log||"Starting…";
  $("#log").scrollTop=1e9;if(s.running)setTimeout(poll,3000);else{{toast("Posting finished. Links are in the list.");setTimeout(()=>location.reload(),2500)}}}}
</script></body></html>"""


def make_handler(root: Path):
    root = root.resolve()
    allowed = [root.resolve()]

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, p: Path):
            size = p.stat().st_size
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].split(",")[0].partition("-")
                if a:
                    start = int(a)
                    end = int(b) if b else size - 1
                else:
                    start = max(0, size - int(b))
                end = min(end, size - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with p.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                try:
                    while left > 0:
                        chunk = f.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                try:
                    return self._send(200, page(root).encode(), "text/html; charset=utf-8")
                except FileNotFoundError:
                    return self._send(404, b"No Publish/publish.json yet: run clipengine.publish on this episode first.")
            if u.path == "/badge":
                return self._file(STUDIO.badge_png())
            if u.path == "/media":
                p = Path((parse_qs(u.query).get("p") or [""])[0])
                from .post import relocate
                p = Path(relocate(str(p), root))
                rp = p.resolve()
                if not any(str(rp).startswith(str(a) + os.sep) for a in allowed) or not rp.is_file():
                    return self._send(404, b"not here")
                return self._file(rp)
            if u.path == "/post-status":
                s = POSTING.get(str(root), {"running": False, "log": ""})
                return self._send(200, json.dumps(s).encode(), "application/json")
            return self._send(404, b"not found")

        def do_POST(self):
            if self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}"):
                return self._send(403, b"wrong origin")
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b""
            if u.path == "/approve":
                try:
                    want = json.loads(body)
                except ValueError:
                    return self._send(400, b"bad request")
                kit = json.loads((root / "Publish" / "publish.json").read_text())
                apf = root / "Publish" / "approval.json"
                old = json.loads(apf.read_text()) if apf.exists() else {}
                ap = {"version": 1, "episode": kit.get("episode"), "approved_by": STUDIO.host,
                      "approved_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                      "schedule": want.get("schedule"), "items": want.get("items") or {},
                      "posted": old.get("posted") or {}}
                if old.get("drip"):
                    ap["drip"] = old["drip"]
                tmp = apf.with_suffix(".tmp")
                tmp.write_text(json.dumps(ap, indent=1))
                tmp.replace(apf)
                return self._send(200, b"ok")
            if u.path == "/post":
                st = POSTING.get(str(root))
                if st and st.get("running"):
                    return self._send(409, b"Already posting")
                if not (root / "Publish" / "approval.json").exists():
                    return self._send(400, b"Approve first: nothing is approved, so nothing goes out.")
                st = POSTING[str(root)] = {"running": True, "log": ""}

                def go():
                    pr = subprocess.Popen([sys.executable, "-m", "clipengine.post", str(root)],
                                          cwd=str(Path(__file__).resolve().parent.parent),
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                    for line in pr.stdout:
                        st["log"] += line
                    pr.wait()
                    st["log"] += f"\n(finished, exit {pr.returncode})\n"
                    st["running"] = False
                threading.Thread(target=go, daemon=True).start()
                return self._send(200, b"started")
            return self._send(404, b"not found")

    return H


def serve(root: Path, port: int = 8765, open_browser: bool = True):
    srv = None
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(root))
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("No free port for the approval page")
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Approval page: {url}  (Ctrl+C to close)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.approve", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode_folder")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    a = ap.parse_args(argv)
    root = Path(a.episode_folder).expanduser()
    if not (root / "Publish" / "publish.json").exists():
        raise SystemExit(f"No {root / 'Publish' / 'publish.json'}: run  python -m clipengine.publish \"{root}\"  first.")
    serve(root, a.port, not a.no_open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
