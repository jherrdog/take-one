"""The show's poster brand."""
from pathlib import Path

CREAM = "#F5F0E6"
BLACK = "#1a1a1a"
RED = "#D72638"
FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"


def ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper().replace("&H", "&H")


def ffmpeg_color(hex_rgb: str) -> str:
    return "0x" + hex_rgb.lstrip("#")
