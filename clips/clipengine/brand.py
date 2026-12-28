"""The show's poster brand, read from the studio's settings (studio.json; see studio.py).

Every name here comes from the studio file, so one engine makes any studio's show.
"""
from .studio import CURRENT as STUDIO

CREAM = STUDIO.light          # the light paper color (names kept from the first show's palette)
BLACK = STUDIO.dark
RED = STUDIO.accent           # the accent: the one word that pops


def _neutral(hex_rgb: str) -> bool:
    v = [int(hex_rgb.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return max(v) - min(v) <= 12


# cinema bars stay near-black even when the brand's dark color is, say, navy
LETTERBOX = "#000000"       # true black: a brand's soft black shows as gray bars around a dark room
FONTS_DIR = STUDIO.fonts_for_render()    # every font the renders use, in one folder (libass fontsdir)
DISPLAY_FONT = STUDIO.display_font     # font family name, as libass/ASS styles use it
BODY_FONT = STUDIO.body_font
DISPLAY_FILE = STUDIO.display_file
BODY_FILE = STUDIO.body_file
BADGE = STUDIO.badge_png()             # square corner logo (studio's own, or a drawn monogram)
COVER = STUDIO.cover_jpg()

SHOW = STUDIO.show
SHOW_NAME = STUDIO.show_caps
TITLE_LINES = STUDIO.title_lines
TAGLINE = STUDIO.tagline.upper()
HOST = STUDIO.host
HOST_SHORT = STUDIO.host_short
SITE = STUDIO.site
SITE_LABEL = STUDIO.site_label
YOUTUBE = STUDIO.youtube
HANDLE = STUDIO.handle
APPROVE_APP = STUDIO.approve_app

# optional recurring segment (e.g. "Pitch an App": url + rule). Empty = off.
PITCH_URL = STUDIO.pitch_url
PITCH_RULE = STUDIO.pitch_rule

# Pre-launch promo clips (moments.json "launch": true): end tag.
LAUNCH_KICKER = STUDIO.launch_kicker
LAUNCH_FOLLOW = STUDIO.launch_follow


def badge_overlay(src: str, badge_in: str, out: str, size: int, x: str, y: str, start: float, opacity: float = 0.9,
                  hide: list[tuple[float, float]] = ()) -> str:
    """filter_complex piece: lays the looped badge input over `src`, fading in at `start`. hide: stretches with no
    badge (a shot of the room, where it would sit on something worth seeing)."""
    off = "".join(f"-gte(t,{a - 0.001:.3f})*lt(t,{b - 0.001:.3f})" for a, b in hide)
    return (f"[{badge_in}]scale={size}:{size},format=rgba,colorchannelmixer=aa={opacity},"
            f"fade=t=in:st={start:.2f}:d=0.6:alpha=1[pba];"
            f"[{src}][pba]overlay=x={x}:y={y}:shortest=1" + (f":enable='1{off}'" if off else "") + f"[{out}]")


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H")


def ffmpeg_color(hex_rgb: str) -> str:
    return "0x" + hex_rgb.lstrip("#")


def ass_escape(s: str) -> str:
    """Text safe inside an ASS Dialogue line."""
    return s.replace("{", "(").replace("}", ")").replace("\\", "/")


def fit_pct(text: str, font_px: float, max_w: float, display: bool = True) -> int:
    """ASS \\fscx/\\fscy percent (<=100) that keeps one line of text inside max_w pixels."""
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(str(DISPLAY_FILE if display else BODY_FILE), max(8, int(font_px)))
        w = f.getlength(text)
    except Exception:
        return 100
    return 100 if w <= max_w else max(30, int(100 * max_w / w))
