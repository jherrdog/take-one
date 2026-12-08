"""The show's poster brand."""
from pathlib import Path

CREAM = "#F5F0E6"
BLACK = "#1a1a1a"
RED = "#FF4F00"  # International Orange, matches the site and YouTube
FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H")


def ffmpeg_color(hex_rgb: str) -> str:
    return "0x" + hex_rgb.lstrip("#")


# Pitch an App (Jeremy, 2026-12-08): every pitch must be 3 sentences or less.
PITCH_URL = "PASTORWHOBUILDSAPPS.COM/PITCH"
PITCH_RULE = "3 SENTENCES OR LESS"
