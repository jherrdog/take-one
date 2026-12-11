"""The show's poster brand."""
from pathlib import Path

CREAM = "#F5F0E6"
BLACK = "#1a1a1a"
RED = "#FF4F00"  # International Orange, matches the site and YouTube
FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"
# The PBA badge (Alfa Slab PB, orange A, cream disc, pink ring). Source: podcast/brand/pba-mark.
BADGE = Path(__file__).resolve().parent.parent / "assets" / "pba-badge.png"


def badge_overlay(src: str, badge_in: str, out: str, size: int, x: str, y: str, start: float, opacity: float = 0.9) -> str:
    """filter_complex piece: lays the looped badge input over `src`, fading in at `start`."""
    return (f"[{badge_in}]scale={size}:{size},format=rgba,colorchannelmixer=aa={opacity},"
            f"fade=t=in:st={start:.2f}:d=0.6:alpha=1[pba];"
            f"[{src}][pba]overlay=x={x}:y={y}:shortest=1[{out}]")


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H")


def ffmpeg_color(hex_rgb: str) -> str:
    return "0x" + hex_rgb.lstrip("#")


# Pitch an App (Jeremy, 2026-12-08): every pitch must be 3 sentences or less.
PITCH_URL = "PASTORBUILDSAPPS.COM/PITCH"
PITCH_RULE = "3 SENTENCES OR LESS"

# Pre-launch promo clips (moments.json "launch": true): end tag. No date until Jeremy sets one.
SHOW_NAME = "PASTOR BUILDS APPS"
LAUNCH_KICKER = "NEW SHOW  ·  LAUNCHING SOON"
LAUNCH_FOLLOW = "FOLLOW @PASTORBUILDSAPPS"
