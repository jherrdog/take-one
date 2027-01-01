"""The studio's settings: one file holds everything that makes the output look and sound like
one particular show (name, host, colors, fonts, logo badge, handles, links, posting profile).

Nothing in the engine is written for one show. Each studio keeps a `studio.json`; the engine
finds it in this order:

  1. the file named by $CLIPENGINE_STUDIO
     then Settings/studio.json in an installed studio's folder (~/Take One Studio)
  2. ~/Library/Application Support/Take One/studio.json   (a Mac with Take One)
  3. ~/.config/take-one-studio/studio.json                 (any computer)
  4. studio.json at the top of the engine's folder, or clips/studio.json   (a studio's own copy)
  5. clips/studios/*/studio.json, if there is exactly one   (a studio folder shipped with the engine)
  6. clips/studios/example/studio.json                      (the neutral demo studio)

Paths inside studio.json (badge, cover, fonts) are relative to the studio.json file.
Every key is optional: a missing key falls back to the neutral defaults below.
`python -m clipengine.studio` prints which file is in use and checks it.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent          # clips/clipengine
CLIPS = ENGINE.parent                             # clips

# How people run the engine on this computer: the Take One Studio `studio` command (it sets
# CLIPENGINE_CLI=studio) or the plain modules, as in Take One's own copy. Hints that name a command use
# this, so one engine serves both.
PRODUCT = os.environ.get("CLIPENGINE_CLI") == "studio"


def command(name: str) -> str:
    """The command a person types for one engine tool, e.g. command("backup")."""
    return f"studio {name}" if PRODUCT else f"python -m clipengine.{name}"


DEFAULTS: dict = {
    "show": "My Show",                 # name as written in sentences
    "show_caps": None,                 # name as it appears on cards (default: show upper-cased)
    "title_lines": None,               # the show name split for the big stacked lockup; last line in accent
    "tagline": "",
    "host": "Host",                    # full name, as credited
    "host_short": None,                # first name for on-screen labels (default: host's first word)
    "host_role": "",                   # line under the host's name in the episode's lower third
    "about": "a video podcast",        # one line, used to brief the clip picker and speech model
    "topic_words": [],                 # extra words that make a moment more likely to be picked
    "pick_hints": [],                  # extra one-line rules for the clip picker
    "hashtags": ["#podcast"],
    "site": "",                        # https://...
    "site_label": None,                # how the site is written on cards (default: host part, upper-cased)
    "youtube": "",                     # https://www.youtube.com/@handle
    "handle": "",                      # @handle used on socials
    "colors": {"light": "#F5F0E6", "dark": "#1a1a1a", "accent": "#FF4F00"},
    "fonts": {"display": "Anton", "display_file": "Anton-Regular.ttf",
              "body": "Oswald", "body_file": "Oswald-Variable.ttf", "dir": None},
    "badge": None,                     # square PNG logo for the corner bug; None = a monogram is drawn
    "badge_initials": None,            # letters for the drawn monogram (default: initials of show)
    "cover": None,                     # 1400-3000 px square podcast cover; None = drawn from the brand
    "show_folder": None,               # where episodes live (default: the installed studio's Episodes, else ~/Movies/<show>)
    "approve_app": "the approval screen",   # what the host opens to approve
    "segments": {"pitch": None},       # optional recurring segment: {"url": "...", "rule": "..."}
    "launch": {"kicker": "NEW SHOW  ·  LAUNCHING SOON", "follow": None},
    # publish_to: youtube, spotify (episode); shorts, tiktok, instagram (+Facebook), x, linkedin, threads, bluesky (clips)
    # words that must never appear on anything this studio makes (captions, titles, posts, what's said):
    # matched case-insensitively and inside longer words too ("woke" also catches "WokeWarrior", "awoke")
    "banned_words": [],
    "posting": {"service": "upload-post", "profile": None,
                "publish_to": ["youtube", "spotify", "shorts", "tiktok", "instagram", "x"]},
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def workspace() -> Path:
    """The studio's own folder of an installed Take One Studio (Settings/, Episodes/, Reports/)."""
    if os.environ.get("TOS_WORKSPACE"):
        return Path(os.environ["TOS_WORKSPACE"]).expanduser()
    f = Path.home() / ".config" / "take-one-studio" / "workspace"
    try:
        return Path(f.read_text().strip()).expanduser()
    except OSError:
        return Path.home() / "Take One Studio"


def candidates() -> list[Path]:
    c: list[Path] = []
    if os.environ.get("CLIPENGINE_STUDIO"):
        c.append(Path(os.environ["CLIPENGINE_STUDIO"]).expanduser())
    home = Path.home()
    c.append(workspace() / "Settings" / "studio.json")          # an installed Take One Studio
    c += [home / "Library" / "Application Support" / "Take One" / "studio.json",
          home / ".config" / "take-one-studio" / "studio.json",
          CLIPS.parent / "studio.json", CLIPS / "studio.json"]
    shipped = sorted(p for p in (CLIPS / "studios").glob("*/studio.json") if p.parent.name != "example")
    if len(shipped) == 1:
        c.append(shipped[0])
    c.append(CLIPS / "studios" / "example" / "studio.json")
    return c


def find() -> Path | None:
    for p in candidates():
        if p.is_file():
            return p
    return None


DRAWING_VERSION = 2   # bump when the drawn badge/cover/fonts change, so cached pictures are redrawn

_PLAIN = {"regular", "book", "normal", "roman", "medium"}


def _face_name(file: Path, family: str) -> str:
    """The name libass should ask for: the family, or "Family Style" for a bold/black/etc. face."""
    try:
        from PIL import ImageFont
        fam, style = ImageFont.truetype(str(file), 20).getname()
    except Exception:
        return family
    if not style or style.lower() in _PLAIN or fam.lower() != family.lower():
        return family
    return f"{fam} {style}"


class Studio:
    def __init__(self, data: dict, path: Path | None):
        self.path = path
        self.root = path.parent if path else CLIPS
        d = _merge(DEFAULTS, data)
        self.raw = d
        self.show = d["show"]
        self.show_caps = d["show_caps"] or self.show.upper()
        words = self.show_caps.split()
        self.title_lines = d["title_lines"] or (words if len(words) <= 3 else
                                                [" ".join(words[:len(words) // 2]), " ".join(words[len(words) // 2:])])
        self.tagline = d["tagline"]
        self.host = d["host"]
        self.host_short = d["host_short"] or self.host.split()[0]
        self.about = d["about"]
        self.topic_words = [w.lower() for w in d["topic_words"]]
        self.hashtags = d["hashtags"]
        self.site = d["site"].rstrip("/")
        self.site_label = d["site_label"] or (self.site.split("://")[-1].split("/")[0].upper() if self.site else "")
        self.youtube = d["youtube"]
        self.handle = d["handle"]
        c = d["colors"]
        self.light, self.dark, self.accent = c["light"], c["dark"], c["accent"]
        f = d["fonts"]
        self.fonts_dir = self._path(f["dir"]) if f.get("dir") else CLIPS / "fonts"
        self.display_font, self.body_font = f["display"], f["body"]
        self.display_file = self._font(f["display_file"])
        self.body_file = self._font(f["body_file"])
        # libass picks a face by name. A studio that hands us "Carlito-Bold.ttf" with family "Carlito"
        # would get the system's regular Carlito instead: name the exact face when it isn't the plain one.
        self.display_font = _face_name(self.display_file, self.display_font)
        self.body_font = _face_name(self.body_file, self.body_font)
        self.badge_initials = d["badge_initials"] or "".join(w[0] for w in self.show.split()[:3]).upper()
        self.badge = self._path(d["badge"]) if d["badge"] else None
        self.cover = self._path(d["cover"]) if d["cover"] else None
        installed = self.root == workspace() / "Settings"
        self.show_folder = (Path(d["show_folder"]).expanduser() if d["show_folder"]
                            else workspace() / "Episodes" if installed else Path.home() / "Movies" / self.show)
        self.approve_app = d["approve_app"]
        pitch = (d.get("segments") or {}).get("pitch")
        self.pitch_url = (pitch or {}).get("url", "")
        self.pitch_rule = (pitch or {}).get("rule", "")
        self.launch_kicker = d["launch"]["kicker"]
        self.launch_follow = d["launch"]["follow"] or (f"FOLLOW {self.handle.upper()}" if self.handle else "")
        self.posting = d["posting"]
        self.banned_words = [str(w).lower() for w in d.get("banned_words") or [] if str(w).strip()]

    def _path(self, p: str) -> Path:
        q = Path(p).expanduser()
        return q if q.is_absolute() else (self.root / q)

    def _font(self, name: str) -> Path:
        for d in (self.fonts_dir, self.root, CLIPS / "fonts"):
            if (d / name).is_file():
                return d / name
        return self.fonts_dir / name

    def fonts_for_render(self) -> Path:
        """The bundled fonts plus the studio's own, in one folder (ffmpeg's subtitle renderer takes one)."""
        base = CLIPS / "fonts"
        own = {self.display_file.parent, self.body_file.parent} - {base}
        own = {d for d in own if d.is_dir()}
        if not own:
            return base
        out = self._cache() / f"fonts-{self._key()}"
        out.mkdir(parents=True, exist_ok=True)
        for d in [base, *sorted(own)]:
            for f in d.iterdir():
                if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                    link = out / f.name
                    if link.is_symlink() or link.exists():
                        link.unlink()
                    try:
                        link.symlink_to(f)
                    except OSError:
                        import shutil as sh
                        sh.copy(f, link)
        return out

    # ---- generated assets -------------------------------------------------------------------
    def _cache(self) -> Path:
        d = Path(os.environ.get("CLIPENGINE_CACHE", Path.home() / ".cache" / "take-one-studio"))
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _key(self) -> str:
        import hashlib
        fonts = [(f.stat().st_size, int(f.stat().st_mtime)) for f in (Path(str(self.body_file)), Path(str(self.display_file)))
                 if f.is_file()]                                  # a font swapped under the same name is a new drawing
        return hashlib.sha1(json.dumps([DRAWING_VERSION, fonts, self.title_lines, str(self.body_file), self.badge_initials, self.light, self.dark, self.accent,
                                        str(self.display_file), self.show_caps, self.tagline]).encode()).hexdigest()[:10]

    def badge_png(self) -> Path:
        """The corner logo: the studio's own file, or a clean monogram drawn in its colors."""
        if self.badge and self.badge.is_file():
            return self.badge
        out = self._cache() / f"badge-{self._key()}.png"
        if not out.exists():
            from PIL import Image, ImageDraw, ImageFont
            S = 800
            im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.ellipse((8, 8, S - 8, S - 8), fill=self.accent)
            d.ellipse((52, 52, S - 52, S - 52), fill=self.light)
            txt = self.badge_initials[:3]
            size = 400 if len(txt) <= 2 else 300
            font = ImageFont.truetype(str(self.display_file), size)
            while font.getlength(txt) > S * 0.66 and size > 80:
                size -= 10
                font = ImageFont.truetype(str(self.display_file), size)
            d.text((S / 2, S / 2), txt, font=font, fill=self.dark, anchor="mm")
            im.save(out)
        return out

    def cover_jpg(self) -> Path:
        """Square podcast cover (1400 px): the studio's own file, or the show name drawn in its colors."""
        if self.cover and self.cover.is_file():
            return self.cover
        out = self._cache() / f"cover-{self._key()}.jpg"
        if not out.exists():
            from PIL import Image, ImageDraw, ImageFont
            S = 1400
            im = Image.new("RGB", (S, S), self.light)
            d = ImageDraw.Draw(im)
            lines = self.title_lines
            size = 330
            while size > 60:
                font = ImageFont.truetype(str(self.display_file), size)
                if max(font.getlength(x) for x in lines) <= S * 0.76 and size * 1.05 * len(lines) <= S * 0.62:
                    break
                size -= 10
            y = S * 0.42 - size * 1.05 * len(lines) / 2
            for i, line in enumerate(lines):
                d.text((S / 2, y + i * size * 1.05), line, font=font, anchor="mt",
                       fill=self.accent if i == len(lines) - 1 else self.dark)
            if self.tagline:
                tag = self.tagline.upper()
                ts = 54
                tf = ImageFont.truetype(str(self.body_file), ts)
                while tf.getlength(tag) > S * 0.9 and ts > 24:      # long taglines shrink to fit
                    ts -= 2
                    tf = ImageFont.truetype(str(self.body_file), ts)
                d.rectangle((0, S - 190, S, S - 80), fill=self.dark)
                d.text((S / 2, S - 135), tag, font=tf, fill=self.light, anchor="mm")
            b = Image.open(self.badge_png()).convert("RGBA").resize((170, 170))
            im.paste(b, (S - 210, 40), b)
            im.save(out, quality=92)
        return out

    def check(self) -> list[str]:
        """Problems that would make the output wrong. Empty list = ready."""
        bad = []
        for name, p in (("display font", self.display_file), ("body font", self.body_file)):
            if not p.is_file():
                bad.append(f"{name} file not found: {p}")
        if self.badge and not self.badge.is_file():
            bad.append(f"badge not found: {self.badge}")
        if self.cover and not self.cover.is_file():
            bad.append(f"cover not found: {self.cover}")
        for k in ("light", "dark", "accent"):
            v = getattr(self, k)
            if not (isinstance(v, str) and v.startswith("#") and len(v) == 7):
                bad.append(f"color {k} must look like #RRGGBB (got {v!r})")
        if self.show == DEFAULTS["show"]:
            bad.append("show name is still the default 'My Show'")
        return bad


def load(path: str | Path | None = None) -> Studio:
    p = Path(path) if path else find()
    data = json.loads(p.read_text()) if p and p.is_file() else {}
    return Studio(data, p if p and p.is_file() else None)


CURRENT = load()


def preview(out: Path) -> list[Path]:
    """Pictures to check a studio's look before the first episode: badge, cover, cold-open end card,
    outro card, a thumbnail-style card. Uses the real renderers."""
    import subprocess
    import shutil as sh
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for src, name in ((CURRENT.badge_png(), "badge.png"), (CURRENT.cover_jpg(), "cover.jpg")):
        sh.copy(src, out / name)
        made.append(out / name)
    from . import captions, episode
    from .brand import FONTS_DIR, CREAM, ffmpeg_color
    for name, ass in (("end-card.png", captions.title_card_ass(1920, 1080, 3.0)),
                      ("outro-card.png", episode.card_ass("outro", "", 5.0)),
                      ("title-card.png", episode.card_ass("title", ["How we built", "our first episode"], 5.0))):
        a = out / (name + ".ass")
        a.write_text(ass)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={ffmpeg_color(CREAM)}:s=1920x1080:d=3",
                        "-vf", f"ass={a}:fontsdir={FONTS_DIR}", "-ss", "2.5", "-frames:v", "1", str(out / name)], check=True)
        a.unlink()
        made.append(out / name)
    return made


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":
        for p in preview(Path(sys.argv[2])):
            print(p)
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "--folder":
        print(CURRENT.show_folder)
        return 0
    s = CURRENT
    print(f"studio file: {s.path or '(none: neutral defaults)'}")
    print(f"show: {s.show}   host: {s.host}   colors: {s.light} {s.dark} {s.accent}")
    print(f"fonts: {s.display_font} ({s.display_file}), {s.body_font} ({s.body_file})")
    print(f"badge: {s.badge_png()}   cover: {s.cover_jpg()}")
    print(f"episodes folder: {s.show_folder}")
    bad = s.check()
    for b in bad:
        print("PROBLEM:", b)
    print("ready" if not bad else f"{len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
