"""One-button problem report: everything support needs to see what went wrong, in one zip file.

    python -m clipengine.report [--episode <folder>] [--out <folder>] [--no-online]

The zip holds: a plain summary (version, computer, health check, recent history, every recent episode's
state and its error in plain words), each recent episode's run-status.json, the end of its run.log and a
list of its raw files (names, sizes, length, format), and the logs of any update that failed here.
It NEVER holds videos, audio, pictures, transcripts, plans, posting keys or passwords: home folder paths
are shortened to ~ and anything that looks like a key or token is blanked out. Nothing is sent anywhere:
the team attaches the file to an email to support.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from .studio import CURRENT as STUDIO, workspace

DATA = Path.home() / ".config" / "take-one-studio"
RECENT_DAYS = 14
LOG_LINES = 1500
SECRET_RE = re.compile(r"(?i)((?:api[_-]?key|apikey|token|authorization|secret|password|bearer|basic)[\"'=:\s]+)"
                       r"([A-Za-z0-9._~+/=-]{12,})")
LONG_RE = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b")


def _secrets() -> list[str]:
    out = []
    for f in ("upload-post.key", "update-token", "upload-post.key.txt"):
        for d in (DATA, Path.home() / "Library/Application Support/Take One", Path.home() / "Library/Application Support"):
            try:
                v = (d / f).read_text().strip()
            except OSError:
                continue
            if len(v) >= 8:
                out.append(v)
    for k, v in os.environ.items():
        if any(w in k.upper() for w in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(v) >= 8:
            out.append(v)
    return out


def scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        text = text.replace(s, "[removed]")
    text = SECRET_RE.sub(lambda m: m.group(1) + "[removed]", text)
    text = LONG_RE.sub("[removed]", text)
    home = str(Path.home())
    return text.replace(home, "~") if home not in ("/", "") else text


def _run(cmd: list[str], timeout: int = 20) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _tail(p: Path, n: int) -> str:
    try:
        lines = p.read_text(errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


def computer() -> list[str]:
    mac = _run(["sw_vers", "-productVersion"]) if sys.platform == "darwin" else ""
    cpu = _run(["sysctl", "-n", "machdep.cpu.brand_string"]) if sys.platform == "darwin" else platform.processor()
    mem = ""
    try:
        if sys.platform == "darwin":
            mem = f"{int(_run(['sysctl', '-n', 'hw.memsize'])) / 2**30:.0f} GB"
        else:
            kb = int(next(l for l in open("/proc/meminfo") if l.startswith("MemTotal")).split()[1])
            mem = f"{kb / 2**20:.0f} GB"
    except (OSError, ValueError, StopIteration):
        pass
    free = shutil.disk_usage(STUDIO.show_folder if STUDIO.show_folder.exists() else Path.home()).free / 1e9
    return [f"- System: {'macOS ' + mac if mac else platform.platform()} ({platform.machine()})",
            f"- Processor: {cpu or 'unknown'}; memory: {mem or 'unknown'}; free disk: {free:.0f} GB",
            f"- ffmpeg: {_run(['ffmpeg', '-version']).splitlines()[0][:70] if shutil.which('ffmpeg') else 'missing'}",
            f"- Python: {sys.version.split()[0]}; Claude Code: {_run(['claude', '--version']) or 'not found'}"]


def episodes(only: Path | None) -> list[Path]:
    folder = STUDIO.show_folder
    if only:
        return [only]
    if not folder.is_dir():
        return []
    cut = time.time() - RECENT_DAYS * 86400
    eps = [p for p in folder.iterdir() if p.is_dir() and (p / "Raw").is_dir()]
    return sorted((p for p in eps if p.stat().st_mtime >= cut or (p / "run-status.json").exists()
                   and (p / "run-status.json").stat().st_mtime >= cut), key=lambda p: p.name)


def raw_list(ep: Path) -> str:
    lines = []
    raw = ep / "Raw"
    for p in sorted(raw.rglob("*")) if raw.is_dir() else []:
        if not p.is_file():
            continue
        info = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration,format_name:stream=codec_name,width,height,"
                     "avg_frame_rate,color_transfer,sample_rate,channels", "-of", "compact", str(p)], 60)
        lines.append(f"{p.relative_to(raw)}  {p.stat().st_size / 1e6:.1f} MB\n    " + info.replace("\n", "\n    "))
    return "\n".join(lines) or "(Raw is empty)"


def make(out_dir: Path, only: Path | None = None, online: bool = True) -> Path:
    from . import doctor
    secrets = _secrets()
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H.%M")
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / f"Problem report {stamp}.zip"
    app = Path(__file__).resolve().parents[2]
    version = (app / "VERSION").read_text().strip() if (app / "VERSION").exists() else (
        _run(["git", "-C", str(app), "rev-parse", "--short=12", "HEAD"]) or "unknown")
    try:
        health = doctor.checks(offline=not online, quick=False)
    except Exception as e:                                   # the report must work even when the check can't
        health = [{"area": "doctor", "name": "health check crashed", "ok": False, "detail": repr(e), "fix": "", "must": True}]
    md = [f"# Take One Studio problem report", "", f"Made {dt.datetime.now().isoformat(timespec='seconds')}.",
          "Holds no videos, audio, pictures, transcripts, plans, keys or passwords.", "",
          "## This computer", f"- Version: {version}", *computer(), "", "## Health check"]
    bad = [c for c in health if not c["ok"]]
    md += [f"- {'FIX' if c['must'] else 'note'}: {c['name']} ({c['detail']}) -> {c['fix']}" for c in bad] or ["- all ok"]
    files: dict[str, str] = {"health.json": json.dumps(health, indent=1)}
    hist = _tail(DATA / "history.log", 60)
    if hist:
        md += ["", "## Installs, updates and rollbacks (newest last)", "```", hist, "```"]
        files["history.log"] = _tail(DATA / "history.log", 2000)
    if (DATA / "bad-versions").exists():
        md += ["", "Versions rolled back here: " + ", ".join((DATA / "bad-versions").read_text().split())]
    md += ["", "## Episodes (last %d days)" % RECENT_DAYS]
    for ep in episodes(only):
        try:
            st = json.loads((ep / "run-status.json").read_text())
        except (OSError, ValueError):
            st = {}
        state = st.get("state") or "not started"
        md += ["", f"### {ep.name}", f"- State: {state}" + (f" at step \"{st.get('step')}\"" if st.get("step") else "")]
        if st.get("error"):
            md += [f"- What happened: {st['error']}", f"- Suggested fix: {st.get('error_fix', '')}",
                   f"- Kind: {st.get('error_kind', '')}"]
        for name, s in (st.get("steps") or {}).items():
            md.append(f"- step {name}: " + ("interrupted" if s.get("running") else ("ok" if s.get("ok") else "FAILED"))
                      + (f", {s.get('minutes')} min" if s.get("minutes") is not None else "") + f" ({s.get('at', '')})")
        base = f"episodes/{ep.name}/"
        if st:
            files[base + "run-status.json"] = json.dumps(st, indent=1)
        if (ep / "run.log").exists():
            files[base + "run.log (end).txt"] = _tail(ep / "run.log", LOG_LINES)
        files[base + "raw files.txt"] = raw_list(ep)
        made = sorted(str(p.relative_to(ep)) + f"  {p.stat().st_size / 1e6:.1f} MB" for d in ("Clips", "Episode", "Publish")
                      for p in (ep / d).rglob("*") if p.is_file()) if ep.exists() else []
        files[base + "made files.txt"] = "\n".join(made) or "(nothing made yet)"
        for qa in ("Clips/READ ME FIRST.md", "Publish/APPROVE AND POST.md"):
            if (ep / qa).exists():
                files[base + Path(qa).name] = _tail(ep / qa, 400)
    vdir = app.parent if app.parent.name == "versions" else None
    if vdir:
        for d in sorted(vdir.glob(".failed-*"))[-3:]:
            for lg in ("setup.log", "selftest.log"):
                if (d / lg).exists():
                    files[f"failed updates/{d.name}/{lg}"] = _tail(d / lg, 400)
    files["report.md"] = "\n".join(md) + "\n"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(f"Problem report {stamp}/{name}", scrub(text, secrets))
    return zpath


def support() -> tuple[str, str] | None:
    """Who this studio's problem reports go to: ~/.config/take-one-studio/support (name, then email),
    written by the installer from the seller's handoff."""
    try:
        lines = [x.strip() for x in (DATA / "support").read_text().splitlines() if x.strip()]
    except OSError:
        return None
    email = next((x for x in lines if "@" in x), "")
    name = next((x for x in lines if "@" not in x), "") or email
    return (name, email) if email else None


def mailto(z: Path) -> str | None:
    """A mailto: link that opens a ready email to support in this computer's own mail app."""
    who = support()
    if not who:
        return None
    from urllib.parse import quote
    body = (f"Hi {who[0].split()[0]},\n\nSomething went wrong in Take One Studio. The problem report is attached "
            f"(\"{z.name}\", in {z.parent}).\n\nWhat I was doing:\n\n")
    return f"mailto:{who[1]}?subject={quote('Take One Studio problem report ' + z.stem[-10:])}&body={quote(body)}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clipengine.report", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--episode")
    ap.add_argument("--out")
    ap.add_argument("--no-online", action="store_true", help="don't ask the posting service in the health check")
    a = ap.parse_args(argv)
    ws = workspace()
    out = Path(a.out) if a.out else (ws / "Reports" if ws.is_dir() else Path.home() / "Desktop"
                                     if (Path.home() / "Desktop").is_dir() else Path.cwd())
    z = make(out, Path(a.episode) if a.episode else None, online=not a.no_online)
    print(f"Problem report: {z}")
    who, link = support(), mailto(z)
    print(f"Send it to {who[0]} <{who[1]}>: " if who else "Attach this file to an email to support. ",
          end="")
    print("it has no videos, keys or passwords in it." if who else "It has no videos, keys or passwords in it.")
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(z)], capture_output=True)
        if link:                     # a ready email in their own Mail app: they attach the file and press Send
            subprocess.run(["open", link], capture_output=True)
            print("An email to support is open in Mail: drag the report into it and press Send.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
