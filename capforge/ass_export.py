"""capforge-ass: burn-in captions in a CapForge look without Resolve, as an .ass subtitle file.

    capforge-ass short.srt --kit "Big Stakes" --size 1080x1920 -o short.ass
    ffmpeg -i short.mp4 -vf "ass=short.ass:fontsdir=$HOME/.local/share/fonts" -c:a copy out.mp4

    capforge-transcribe clip.mov --ass --kit "Big Stakes" --size 1080x1920   # transcribe and style in one go

Input .srt:
  * one word per cue (capforge-transcribe --words 1): exact word times, grouped with --words.
  * several words per cue: each cue stays one caption; word times are spread across the cue.
  * *word* marks a word as ★ Emphasized (CAPS + the look's key-word colour), like the app.

The look is rebuilt with libass from the same rules the Resolve placement uses (motion.word_colors,
key-word picking, ?/! lines in the emphasis colour, timing from captions.timed): font, size, CAPS, colours,
outline, shadow, glow, position and nudge, word-by-word fade-in as each word is said, the slow grow and the
line fade-out. Approximated: Fusion glow/shadow become blurred layers, and entrances that move or scale
single characters (rise, bounce, slam…) become the word fade-in.
"""
from __future__ import annotations

import argparse
import math
import re
import struct
import sys
from pathlib import Path

from . import config, fonts, store
from .captions import Caption, Style, Word, caption_text, group_words, timed
from .motion import (DEFAULT_ADVANCED, DEFAULT_ANIMATION, DEFAULT_HIGHLIGHT, _in_time, clean_plates, normalize_look,
                     word_colors)

BOLD_STYLES = {"bold": True, "regular": False, "": False}


# ---------------------------------------------------------------- font metrics (Qt, offscreen)

_APP = None


def _metrics(family: str, style: str, px: float):
    """QFontMetricsF for the font at `px` pixels, or None when Qt can't start."""
    global _APP
    try:
        import os
        from PySide6.QtGui import QFont, QFontMetricsF
        from PySide6.QtWidgets import QApplication
        if _APP is None:
            _APP = QApplication.instance()
            if _APP is None:  # from the terminal: no window, and the app type the CapForge window uses
                os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
                _APP = QApplication([])
            fonts.load_for_qt()
        f = QFont(family)
        f.setStyleName(style)
        f.setPixelSize(max(6, int(px)))
        return QFontMetricsF(f)
    except Exception:  # noqa: BLE001 - no Qt: fall back to estimates
        return None


def _measure(text: str, family: str, style: str, px: float, tracking: float) -> dict:
    """Width of `text`, and the line height / ascent / descent / cap height, in pixels."""
    fm = _metrics(family, style, px)
    if fm is None:  # rough numbers for a bold sans
        return {"width": len(text) * 0.62 * px * tracking, "height": 1.3 * px, "ascent": 1.0 * px,
                "descent": 0.3 * px, "cap": 0.7 * px}
    return {"width": sum(fm.horizontalAdvance(c) * tracking for c in text), "height": fm.ascent() + fm.descent(),
            "ascent": fm.ascent(), "descent": fm.descent(), "cap": fm.capHeight()}


def _win_line(family: str, style: str) -> tuple[float, float] | None:
    """The font's (ascent, descent) in ems from the OS/2 "win" fields: the line height libass really sizes by."""
    if _metrics(family, style, 100) is None:
        return None
    from PySide6.QtGui import QFont, QRawFont
    f = QFont(family)
    f.setStyleName(style)
    raw = QRawFont.fromFont(f)
    t = bytes(raw.fontTable("OS/2"))
    if len(t) < 78 or not raw.unitsPerEm():
        return None
    up, down = struct.unpack(">HH", t[74:78])
    return (up / raw.unitsPerEm(), down / raw.unitsPerEm()) if up + down else None


# ---------------------------------------------------------------- ASS helpers

def ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def ass_color(hexcol: str) -> str:
    h = (hexcol or "#ffffff").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{b}{g}{r}&".upper()


def ass_alpha(opacity: float) -> str:
    return f"&H{max(0, min(255, int(round(255 * (1 - opacity))))):02X}&"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def _font_name(family: str, style: str) -> tuple[str, bool]:
    s = (style or "").strip()
    if s.lower() in BOLD_STYLES:
        return family, BOLD_STYLES[s.lower()]
    return f"{family} {s}", False  # "Montserrat Black": fontconfig matches the full name


# ---------------------------------------------------------------- the export

def to_ass(rows: list[tuple[float, float, Caption]], style: Style, look: dict, size=(1080, 1920),
           position: str = "middle", fps: float = 60.0, nudge: float = 0.0, entrance: bool = True) -> str:
    """ASS text for caption rows [(start, end, Caption)], times in seconds. `nudge` is added to the look's
    "Nudge up/down" (fraction of the frame height, + = up). entrance=False shows each caption whole from its
    first frame (titles, hook text) instead of word by word."""
    look_name = look.get("name", "")
    look = normalize_look(look)
    W, H = size
    font = look["font"]
    anim = {**DEFAULT_ANIMATION, **(look.get("animation") or {})}
    adv = {**DEFAULT_ADVANCED, **(look.get("advanced") or {})}
    hl = {**DEFAULT_HIGHLIGHT, **(look.get("highlight") or {})}
    fx = look.get("effects") or {}
    fx_on = fx.get("enabled", True)

    family, fstyle = font.get("family", "Montserrat"), font.get("style", "Black")
    name, bold = _font_name(family, fstyle)
    px = W * float(font.get("size", 0.075)) * 1.3          # the same pixel size the app's preview uses
    tracking = float(font.get("tracking", 1.0))
    base_m = _measure("H", family, fstyle, px, 1.0)
    plates, drop = clean_plates(adv.get("plates")), clean_plates((adv.get("box") or {}).get("plates"))
    tilt = float(adv.get("tilt", 0.0) or 0.0)
    comic = bool(plates or drop or tilt)
    if comic:  # the comic looks are sized for what Resolve really draws (a line is 0.8 x Size high)
        px *= 0.8 * W * float(font.get("size", 0.075)) / base_m["height"]
        base_m = _measure("H", family, fstyle, px, 1.0)
    unit = base_m["height"] / 0.8  # what plate offsets are fractions of
    fontsize = base_m["height"]                              # libass sizes a font by its line height
    spacing = (tracking - 1.0) * 0.6 * px
    stroke = float(font.get("stroke", 0.0))
    bord = stroke * 0.25 * px
    win = _win_line(family, fstyle) if comic else None
    if comic:
        fontsize = sum(win) * px if win else fontsize
        bord = stroke * 0.05 * unit
    caps_on = bool(font.get("caps"))
    base_col = font.get("color", "#ffffff")
    cx = W / 2 + float(adv.get("x_offset", 0.0)) * W
    cy = H - (store.POS_Y.get(position, 0.18) + float(font.get("y_offset", 0.0)) + nudge) * H
    wrap = float(adv.get("wrap") or 0.0)
    limit = W * min(0.92, wrap or 0.92)

    in_ms = _in_time(anim, fps) / fps * 1000
    by = anim.get("by", "character") if entrance else "static"
    line_fade_ms = float(anim.get("line_fade", 0.0) or 0.0) * 1000
    grow = float(anim.get("grow", 0.0) or 0.0)
    up_op = float(hl.get("upcoming_opacity", 0.0))
    hmode = "active" if hl["mode"] == "off" and anim.get("preset") == "spoken" else hl["mode"]
    dim = hmode == "karaoke" or (hmode == "keywords" and up_op > 0.01)
    upcoming = hl.get("upcoming", "#999999")
    # the colour the word being said lights up in, like motion.spec (None = this look doesn't do that)
    spoken = ([c for c in hl["colors"] if c] or ["#ffe53b"]) if hmode in ("active", "karaoke") else None

    # layers under the text: shadow, then two glow passes (like the app's preview)
    under = []
    sh = fx.get("shadow", {}) if fx_on else {}
    if float(sh.get("strength", 0)) > 0:
        ang = math.radians(float(sh.get("angle", 45)))
        d = (1 + 10 * float(sh.get("distance", 0.2))) * W / 360
        under.append({"op": min(1.0, float(sh["strength"])), "bord": max(bord, 0.04 * px),
                      "blur": (1.5 + 6 * float(sh.get("blur", 0.5))) * W / 360, "dx": math.cos(ang) * d,
                      "dy": math.sin(ang) * d, "color": "#000000"})
    gl = fx.get("glow", {}) if fx_on else {}
    if float(gl.get("strength", 0)) > 0:
        g, rad = float(gl["strength"]), 0.5 + float(gl.get("radius", 0.5))
        under.append({"op": min(1.0, 0.8 * g), "bord": 0.06 * px * rad, "blur": 10 * rad * W / 360,
                      "dx": 0, "dy": 0})
        under.append({"op": min(1.0, 1.2 * g), "bord": 0.02 * px * rad, "blur": 4 * rad * W / 360,
                      "dx": 0, "dy": 0})
    under += [{"op": 1.0, "bord": 0.0, "blur": 0.0, "dx": p["x"] * unit, "dy": -p["y"] * unit, "color": p["color"]}
              for p in plates]
    box = adv.get("box") or {}
    boxed = bool(box.get("on"))

    head = f"""[Script Info]
; made by capforge-ass from the look "{look_name}"
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, \
Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, \
MarginV, Encoding
Style: Cap,{name},{fontsize:.1f},{ass_color(base_col)},{ass_color(base_col)},\
{ass_color(font.get('stroke_color', '#000000'))},&H00000000,{-1 if bold else 0},0,0,0,100,100,{spacing:.1f},0,\
{3 if boxed else 1},{bord:.1f},0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    n_rows = len(rows)
    for i, (s, e, c) in enumerate(rows):
        text = caption_text(c, style)
        if not text:
            continue
        if caps_on:
            text = text.upper()
        toks = text.split(" ")
        emph = bool(c.words) and c.words[-1].text.rstrip().endswith(("?", "!"))
        if len(toks) == len(c.words):
            wl = [{"text": t, "punch": bool(w.punch), "emph": emph, "color": w.color} for w, t in zip(c.words, toks)]
            starts = [max(0.0, w.start - s) for w in c.words]
        else:
            wl = [{"text": text, "punch": False, "emph": emph, "color": None}]
            starts = [0.0]
        cols, _ = word_colors(wl, look, i)
        followed = i + 1 < n_rows and rows[i + 1][0] - e <= 1 / fps
        dur_ms = (e - s) * 1000

        # fit: shrink to the frame like the app does, or break into two lines for long-video looks
        joined = " ".join(w["text"] for w in wl)
        width = _measure(joined, family, fstyle, px, tracking)["width"]
        scale, breaks = 1.0, set()
        if width > limit:
            if wrap and len(wl) > 2:
                cum, acc = [], 0.0
                for w in wl[:-1]:
                    acc += _measure(w["text"] + " ", family, fstyle, px, tracking)["width"]
                    cum.append(acc)
                best = min(range(len(cum)), key=lambda k: abs(cum[k] - width / 2)) + 1
                breaks.add(best)
                widest = max(_measure(" ".join(x["text"] for x in part), family, fstyle, px, tracking)["width"]
                             for part in (wl[:best], wl[best:]))
                scale = min(1.0, limit / widest) if widest > limit else 1.0
            else:
                scale = limit / width
        m = _measure(joined, family, fstyle, px * scale, tracking)
        # the app centres the capitals on cy; libass \an5 centres the line box
        up, down = [v * px * scale for v in win] if win else (m["ascent"], m["descent"])
        y = cy + m["cap"] / 2 + (down - up) / 2

        fsc = 100 * scale
        line_tags = f"\\an5\\pos({cx:.1f},{y:.1f})\\fscx{fsc:.1f}\\fscy{fsc:.1f}"
        if tilt:
            line_tags += f"\\frz{-tilt if i % 2 else tilt:.1f}"
        if grow:
            line_tags += f"\\t(0,{int(dur_ms)},\\fscx{fsc * (1 + grow):.1f}\\fscy{fsc * (1 + grow):.1f})"
        fade_in = 0 if (by in ("word", "character", "static") or dim) else int(in_ms)
        fade_out = 0 if followed else int(min(line_fade_ms or 0.0, dur_ms / 2))
        if fade_in or fade_out:
            line_tags += f"\\fad({fade_in},{fade_out})"

        lit = spoken[i % len(spoken)] if spoken else None

        def body(layer_op: float, color_of, border_of) -> str:
            parts = []
            for k, (w, col) in enumerate(zip(wl, cols)):
                t0 = int(starts[k] * 1000) if k < len(starts) else 0
                t1 = t0 + int(in_ms)
                full = ass_alpha(layer_op)
                c1, c3 = color_of(col), border_of(col)
                if by in ("word", "character") and not dim:
                    tag = f"\\1c{c1}\\3c{c3}\\alpha&HFF&\\t({t0},{t1},0.6,\\alpha{full})"
                elif dim:  # upcoming words wait in grey (or dimmed), then take their colour when said
                    tag = (f"\\1c{color_of(upcoming)}\\3c{c3}\\alpha{ass_alpha(layer_op * up_op)}"
                           f"\\t({t0},{t0 + 60},\\1c{c1}\\alpha{full})")
                else:
                    tag = f"\\1c{c1}\\3c{c3}\\alpha{full}"
                if lit and color_of(lit) != c1:  # the word being said lights up, then goes back
                    tag += f"\\t({t0},{t0 + 40},\\1c{color_of(lit)}\\3c{border_of(lit)})"
                    if k + 1 < len(starts):
                        nxt = int(starts[k + 1] * 1000)
                        tag += f"\\t({nxt},{nxt + 40},\\1c{c1}\\3c{c3})"
                sep = "\\N" if k in breaks else (" " if k else "")
                parts.append(f"{sep}{{{tag}}}{_escape(w['text'])}")
            return "".join(parts)

        for li, u in enumerate(under if not boxed else []):
            lt = line_tags.replace(f"\\pos({cx:.1f},{y:.1f})", f"\\pos({cx + u['dx']:.1f},{y + u['dy']:.1f})")
            paint = (lambda col, c=ass_color(u["color"]): c) if u.get("color") else ass_color
            txt = body(u["op"], paint, paint)
            events.append(f"Dialogue: {li},{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,"
                          f"{{{lt}\\bord{u['bord']:.1f}\\blur{u['blur']:.1f}\\shad0}}{txt}")
        top = len(under)
        if boxed:
            bcol, bop = ass_color(box.get("color", "#000000")), float(box.get("opacity", 0.6))
            pad = max(0.02, float(box.get("pad_x", 0.3)) * 0.43) * px  # libass draws no box at 0
            for p in drop[:1]:  # the box's hard shadow: the same line in one colour, a layer below
                dcol = ass_color(p["color"])
                at = line_tags.replace(f"\\pos({cx:.1f},{y:.1f})",
                                       f"\\pos({cx + p['x'] * unit:.1f},{y - p['y'] * unit:.1f})")
                txt = body(1.0, lambda col: dcol, lambda col: dcol)
                events.append(f"Dialogue: {top},{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,"
                              f"{{{at}\\bord{pad:.1f}\\shad0}}{txt}")
                top += 1
            txt = body(1.0, ass_color, lambda col: bcol)
            events.append(f"Dialogue: {top},{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,"
                          f"{{{line_tags}\\bord{pad:.1f}\\3a{ass_alpha(bop)}\\shad0}}{txt}")
        else:
            stroke_col = ass_color(font.get("stroke_color", "#000000"))
            txt = body(1.0, ass_color, lambda col: stroke_col)
            events.append(f"Dialogue: {top},{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{{{line_tags}}}{txt}")
    return head + "\n".join(events) + "\n"


# ---------------------------------------------------------------- .srt in

_TS = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)")


def _sec(ts: str) -> float:
    h, m, s, ms = _TS.match(ts.strip()).groups()
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


def read_srt(path: str | Path) -> list[tuple[float, float, str]]:
    cues = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        k = next((j for j, ln in enumerate(lines) if "-->" in ln), None)
        if k is None:
            continue
        a, b = lines[k].split("-->")
        text = " ".join(lines[k + 1:]).strip()
        if text:
            cues.append((_sec(a), _sec(b), text))
    return cues


def _word(tok: str, s: float, e: float) -> Word:
    punch = len(tok) > 2 and tok.startswith("*") and tok.endswith("*")
    return Word(tok.strip("*") if punch else tok, s, e, punch)


def rows_from_srt(cues: list[tuple[float, float, str]], style: Style) -> list[tuple[float, float, Caption]]:
    """Word-level .srt -> regroup with the style; caption-level .srt -> one caption per cue."""
    if cues and all(len(t.split()) == 1 for _, _, t in cues):
        words = [_word(t, s, e) for s, e, t in cues]
        return timed(group_words(words, style), style)
    rows = []
    for s, e, text in cues:
        toks = text.split()
        speak = max(0.05, (e - s) - min(style.hold, (e - s) * 0.3))   # the hold after the last word
        total = sum(len(t) for t in toks) or 1
        t, words = s, []
        for tok in toks:
            d = speak * len(tok) / total
            words.append(_word(tok, t, t + d))
            t += d
        rows.append((s, e, Caption(words)))
    return rows


def get_look(name: str | None) -> tuple[str, dict]:
    kits = store.list_kits()
    name = name or config.load_settings().get("kit") or "Big Stakes"
    if name not in kits:
        raise SystemExit(f"No look called {name!r}. Looks: {', '.join(kits)}")
    look = dict(kits[name])
    look["name"] = name
    return name, look


def parse_size(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="capforge-ass", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("srt")
    ap.add_argument("--kit", help="look name (default: the one chosen in the app)")
    ap.add_argument("--size", default="1080x1920", help="video size, e.g. 1080x1920 or 1920x1080")
    ap.add_argument("--position", choices=list(store.POS_Y), help="default: the look's, else middle")
    ap.add_argument("--nudge", type=float, default=0.0,
                    help="move the captions up (+) or down (-), as a fraction of the frame height, on top of the look's")
    ap.add_argument("--static", action="store_true", help="show each caption whole at once (titles, hook text)")
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--words", type=int, default=3, help="words per caption, for a one-word-per-cue .srt")
    ap.add_argument("--case", default="as_spoken", choices=["as_spoken", "upper", "title", "lower"])
    ap.add_argument("-o", "--out", help="output .ass (default: next to the .srt)")
    a = ap.parse_args(argv)
    name, look = get_look(a.kit)
    fmt = store.kit_format(look)
    position = a.position or fmt.get("position") or "middle"
    style = Style(words_per_caption=a.words, case=a.case)
    rows = rows_from_srt(read_srt(a.srt), style)
    out = Path(a.out) if a.out else Path(a.srt).with_suffix(".ass")
    out.write_text(to_ass(rows, style, look, parse_size(a.size), position, a.fps, a.nudge,
                                 entrance=not a.static), encoding="utf-8")
    print(f"Done: {out}  ({len(rows)} captions, look {name!r}, {a.size}, {position})")
    if look["animation"].get("preset") in ("slam", "jolt"):
        print("This look's hard entrance and colour flash need capforge-render; here it fades in.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
