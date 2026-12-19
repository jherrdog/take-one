"""Bold, word-by-word animated captions in the show's poster brand (ASS subtitles)."""
from __future__ import annotations

import re

from .brand import fit_pct, DISPLAY_FONT, BODY_FONT, TITLE_LINES, TAGLINE, ass_color, BLACK, CREAM, RED, PITCH_RULE, PITCH_URL, SHOW_NAME, LAUNCH_KICKER, LAUNCH_FOLLOW
from .transcribe import FILLERS

W, H = 1080, 1920


def _ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _clean(word: str) -> str:
    word = word.replace("{", "(").replace("}", ")").replace("\\", "/")
    word = re.sub(r"[,;:]+$", "", word)
    return word.upper()


def pages(words: list[dict], max_words: int = 3, max_chars: int = 16) -> list[list[dict]]:
    out, cur = [], []
    for i, w in enumerate(words):
        if w["w"].lower().strip(",.?!") in FILLERS:
            continue
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x["w"]) + 1 for x in cur)
        brk = (len(cur) >= max_words or chars >= max_chars or re.search(r"[.?!,;:]$", w["w"])
               or (nxt is not None and nxt["s"] - w["e"] > 0.3))
        if brk:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def header(title_size: int = 84) -> str:
    cream, black, red = ass_color(CREAM), ass_color(BLACK), ass_color(RED)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{DISPLAY_FONT},132,{cream},{red},{black},&H64000000,0,0,0,0,100,100,1,0,1,9,4,5,70,70,0,1
Style: Title,{DISPLAY_FONT},{title_size},{cream},{cream},{black},{black},0,0,0,0,100,100,1,0,3,20,0,8,90,90,300,1
Style: Kicker,{BODY_FONT},40,{cream},{cream},{red},{red},1,0,0,0,100,100,3,0,3,12,0,8,90,90,215,1
Style: Bug,{BODY_FONT},32,{cream},{cream},{red},{red},1,0,0,0,100,100,3,0,3,9,0,8,90,90,140,1
Style: Rule,{BODY_FONT},36,{cream},{cream},{black},{black},1,0,0,0,100,100,3,0,3,10,0,8,60,60,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


# end tags (launch, pitch) sit on his chest, just above the captions: up top (and at y 880) they
# covered his face in a punched-in 9:16 crop (2026-12-10)
CARD_Y = 1030


def build_ass(words: list[dict], clip_start: float, clip_len: float, title: str | None,
              caption_y: int = 1290, show_brand: bool = True, pitch_reminder: bool | None = None,
              launch: bool = False) -> str:
    """Captions for one vertical clip. A clip that talks about pitching (or pitch_reminder=True)
    ends on the Pitch an App rule card: 3 sentences or less, and where to pitch."""
    red = ass_color(RED)
    lines = [header()]
    title_end = 0.0
    if title:
        title_end = min(3.6, clip_len)
        t = _clean(title)
        lines.append(f"Dialogue: 2,{_ts(0)},{_ts(title_end)},Kicker,,0,0,0,,"
                     r"{\fad(120,150)}" + SHOW_NAME)
        lines.append(f"Dialogue: 2,{_ts(0)},{_ts(title_end)},Title,,0,0,0,,"
                     r"{\fad(120,150)\fscx85\fscy85\t(0,140,\fscx100\fscy100)}" + t)
    if show_brand and clip_len > title_end + 1:
        lines.append(f"Dialogue: 1,{_ts(title_end)},{_ts(clip_len)},Bug,,0,0,0,,"
                     r"{\fad(250,0)\alpha&H30&}" + SHOW_NAME)

    rel = [{**w, "s": w["s"] - clip_start, "e": w["e"] - clip_start} for w in words
           if w["e"] > clip_start and w["s"] < clip_start + clip_len]
    if pitch_reminder is None:
        pitch_reminder = any(re.sub(r"[^a-z]", "", w["w"].lower()).startswith("pitch") for w in rel)
    if launch and clip_len > 8:
        # promo clips before launch: the show tag rides the last 4.5 s (no date: none is set)
        a = max(title_end + 0.5, clip_len - 4.5)
        lines.append(f"Dialogue: 3,{_ts(a)},{_ts(clip_len)},Kicker,,0,0,0,,{{\\an8\\pos({W // 2},{CARD_Y})\\fad(200,0)}}{LAUNCH_KICKER}")
        lines.append(f"Dialogue: 3,{_ts(a + 0.1)},{_ts(clip_len)},Title,,0,0,0,,"
                     f"{{\\an8\\pos({W // 2},{CARD_Y + 66})}}" r"{\fad(200,0)\fscx85\fscy85\t(0,140,\fscx100\fscy100)}" + SHOW_NAME)
        lines.append(f"Dialogue: 3,{_ts(a + 0.3)},{_ts(clip_len)},Rule,,0,0,0,,{{\\an8\\pos({W // 2},{CARD_Y + 150})\\fad(200,0)}}{LAUNCH_FOLLOW}")
        pitch_reminder = False
    if pitch_reminder and PITCH_URL and clip_len > 8:
        # Pitch an App rule (the host): every pitch must be 3 sentences or less. Last 4 s of the clip.
        a = max(title_end + 0.5, clip_len - 4.0)
        lines.append(f"Dialogue: 3,{_ts(a)},{_ts(clip_len)},Kicker,,0,0,0,,{{\\an8\\pos({W // 2},{CARD_Y})\\fad(200,0)}}PITCH AN APP")
        lines.append(f"Dialogue: 3,{_ts(a + 0.1)},{_ts(clip_len)},Title,,0,0,0,,"
                     f"{{\\an8\\pos({W // 2},{CARD_Y + 66})}}" r"{\fad(200,0)\fscx85\fscy85\t(0,140,\fscx100\fscy100)}" + PITCH_RULE)
        lines.append(f"Dialogue: 3,{_ts(a + 0.3)},{_ts(clip_len)},Rule,,0,0,0,,{{\\an8\\pos({W // 2},{CARD_Y + 150})\\fad(200,0)}}{PITCH_URL}")
    pg = pages(rel)
    for k, page in enumerate(pg):
        p_start = max(0.0, page[0]["s"])
        nxt_start = pg[k + 1][0]["s"] if k + 1 < len(pg) else clip_len
        p_end = min(clip_len, nxt_start, page[-1]["e"] + 0.5)
        for i, w in enumerate(page):
            s = p_start if i == 0 else max(p_start, w["s"])
            e = p_end if i == len(page) - 1 else max(s + 0.04, page[i + 1]["s"])
            if e <= s:
                continue
            parts = []
            for j, x in enumerate(page):
                txt = _clean(x["w"])
                if j == i:
                    parts.append(r"{\c" + red + r"&\fscx112\fscy112}" + txt + r"{\r}")
                else:
                    parts.append(txt)
            pop = r"{\fscx86\fscy86\t(0,90,\fscx100\fscy100)}" if i == 0 else ""
            lines.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Cap,,0,0,0,,{{\\pos({W // 2},{caption_y})}}{pop}" + " ".join(parts))
    return "\n".join(lines) + "\n"


def title_card_ass(w: int, h: int, length: float) -> str:
    """End card of the hook: the show's poster lockup on cream."""
    from .brand import BLACK, CREAM, RED
    black, red, cream = ass_color(BLACK), ass_color(RED), ass_color(CREAM)
    s = h / 1080
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Big,{DISPLAY_FONT},{int(300 * s)},{black},{black},{black},{black},0,0,0,0,100,100,2,0,1,0,0,5,0,0,0,1
Style: Bar,{BODY_FONT},{int(46 * s)},{cream},{cream},{red},{red},1,0,0,0,100,100,4,0,3,{int(14 * s)},0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    n = len(TITLE_LINES)
    step = 190 if n <= 3 else int(570 / n)
    L = []
    for i, line in enumerate(TITLE_LINES):
        col = f"{{\\c{red}&}}" if i == n - 1 else ""
        k = fit_pct(line, 300 * s, w * 0.9)
        L.append(f"Dialogue: 0,{_ts(0.06 * i)},{_ts(length)},Big,,0,0,0,,{{\\pos({w // 2},{int(h * 0.17 + step * i * s)})"
                 f"\\fscx{int(k * .8)}\\fscy{int(k * .8)}\\t(0,160,\\fscx{k}\\fscy{k})}}{col}{line}")
    if TAGLINE:
        L.append(f"Dialogue: 0,{_ts(0.35)},{_ts(length)},Bar,,0,0,0,,{{\\pos({w // 2},{int(h * 0.72)})\\fad(200,0)}}{TAGLINE}")
    return head + "\n".join(L) + "\n"


def hook_ass(words: list[dict], timeline: list[tuple[float, dict]], w: int, h: int) -> str:
    """Big centered-low captions for the 16:9 cold open; whole lines, active word in red."""
    red = ass_color(RED)
    cream, black = ass_color(CREAM), ass_color(BLACK)
    s = h / 1080
    lines = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{DISPLAY_FONT},{int(92 * s)},{cream},{red},{black},&H64000000,0,0,0,0,100,100,1,0,1,{int(7 * s)},3,2,120,120,{int(90 * s)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""]
    for pos, b in timeline:
        rel = [{**x, "s": x["s"] - b["start"] + pos, "e": x["e"] - b["start"] + pos} for x in words
               if x["s"] >= b["start"] - 0.01 and x["e"] <= b["end"] + 0.01]
        end_t = pos + (b["end"] - b["start"])
        pg = pages(rel, max_words=5, max_chars=28)
        for page_i, page in enumerate(pg):
            p_start = max(pos, page[0]["s"])
            stop = pg[page_i + 1][0]["s"] if page_i + 1 < len(pg) else end_t
            for i, x in enumerate(page):
                st = p_start if i == 0 else x["s"]
                en = page[i + 1]["s"] if i + 1 < len(page) else min(stop, page[-1]["e"] + 0.35)
                if en <= st:
                    continue
                txt = " ".join((r"{\c" + red + "&}" + _clean(y["w"]) + r"{\r}") if j == i else _clean(y["w"])
                               for j, y in enumerate(page))
                lines.append(f"Dialogue: 0,{_ts(st)},{_ts(en)},Cap,,0,0,0,,{txt}")
    return "\n".join(lines) + "\n"
