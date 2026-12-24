"""capforge-transcribe: make a word-timed .srt from any clip, without Resolve.

    capforge-transcribe day3/exports/short_3.mov                 # Hinglish (Roman), Groq
    capforge-transcribe clip.mov --lang english --engine parakeet  # offline English
    capforge-transcribe clip.mov --words 2 --case upper --no-punct
    capforge-transcribe long_video.mov --cc                        # closed captions for YouTube's CC button
    capforge-transcribe short.mp4 --ass --kit "Big Stakes"        # + a styled .ass to burn in with ffmpeg
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import config
from .captions import CCStyle, Style, apply_fixes, group_words, to_cc_srt, to_srt
from .engines import ENGINES, LANGUAGES, EngineError, transcribe


def main(argv=None) -> int:
    s = config.load_settings()
    ap = argparse.ArgumentParser(prog="capforge-transcribe", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("media")
    ap.add_argument("--lang", default=s["language"], choices=list(LANGUAGES))
    ap.add_argument("--engine", default=s["engine"], choices=list(ENGINES))
    ap.add_argument("--words", type=int, default=3, choices=[1, 2, 3, 4, 5, 6, 8], help="words per caption")
    ap.add_argument("--case", default="as_spoken", choices=["as_spoken", "upper", "title", "lower"])
    ap.add_argument("--no-punct", action="store_true", help="remove punctuation")
    ap.add_argument("--cc", action="store_true",
                    help="closed captions: normal 2-line subtitles viewers can turn on/off (ignores --words/--case)")
    ap.add_argument("-o", "--out", help="output .srt (default: next to the media)")
    ap.add_argument("--ass", action="store_true",
                    help="also write a .ass in a CapForge look, to burn in with ffmpeg (no Resolve needed)")
    ap.add_argument("--kit", help="look for --ass (default: the one chosen in the app)")
    ap.add_argument("--size", default="1080x1920", help="video size for --ass")
    ap.add_argument("--position", choices=["top", "middle", "bottom"], help="caption position for --ass")
    ap.add_argument("--fps", type=float, default=60.0, help="frame rate for --ass")
    ap.add_argument("--nudge", type=float, default=0.0, help="--ass: move captions up (+) / down (-), frame heights")
    a = ap.parse_args(argv)

    def progress(msg, frac):
        print(f"\r[{int(frac * 100):3d}%] {msg:<60}", end="", file=sys.stderr, flush=True)

    t0 = time.time()
    try:
        words = transcribe(a.engine, a.media, a.lang, s.get("glossary") or [], progress)
    except EngineError as e:
        print(f"\nError: {e}", file=sys.stderr)
        return 1
    print(file=sys.stderr)
    style = Style(words_per_caption=a.words, punctuation=not a.no_punct, case=a.case)
    words = apply_fixes(words, {})
    out = Path(a.out) if a.out else Path(a.media).with_suffix(".cc.srt" if a.cc else ".srt")
    if a.cc:
        text = to_cc_srt(words, CCStyle(punctuation=not a.no_punct))
        n = text.count(" --> ")
    else:
        caps = group_words(words, style)
        text, n = to_srt(caps, style), len(caps)
    out.write_text(text, encoding="utf-8")
    print(f"Done: {out}  ({n} captions, {len(words)} words, {time.time() - t0:.1f}s)")
    if a.ass and not a.cc:
        from . import store
        from .ass_export import get_look, parse_size, to_ass
        from .captions import timed
        name, look = get_look(a.kit)
        position = a.position or store.kit_format(look).get("position") or "middle"
        ass = out.with_suffix(".ass")
        ass.write_text(to_ass(timed(caps, style), style, look, parse_size(a.size), position, a.fps, a.nudge), encoding="utf-8")
        print(f"Done: {ass}  (look {name!r}, {a.size}, {position})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
