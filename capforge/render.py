"""capforge-render: captions in any CapForge look as video, without Resolve.

    capforge-render short.srt --kit "Comic Hit" --size 1080x1920 -o caps.mov      # see-through layer (ProRes 4444)
    capforge-render short.srt --kit "Comic Hit" --over short.mp4 -o out.mp4        # burned into the video

Reads the same .srt files as capforge-ass (one word per cue = exact word times; *word* = Emphasize). Every frame
is drawn by the app's own preview from the same build Resolve gets, so entrances, colour plates, tilt and flashes
are all there. capforge-ass is quicker, but turns every entrance into a fade.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import motion, store
from .ass_export import get_look, parse_size, read_srt, rows_from_srt
from .captions import Style


def probe(video: str) -> tuple[tuple[int, int], str, float]:
    """((width, height), frame rate as ffmpeg writes it, seconds) of a video."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate:format=duration", "-of", "json", video],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"Can't read {video}: {r.stderr.strip()}")
    d = json.loads(r.stdout)
    st = d["streams"][0]
    return (int(st["width"]), int(st["height"])), st["r_frame_rate"], float(d["format"]["duration"])


def build(cues, look: dict, words: int, case: str, position: str, fps: float) -> list[dict]:
    """The captions Resolve would get: [{"start_frame", "end_frame", "spec" or "recipe"}]."""
    from .pipeline import placement_payload
    from .captions import CaptionDoc
    one_word = bool(cues) and all(len(t.split()) == 1 for _, _, t in cues)
    style = Style(words_per_caption=words, case=case)
    rows = rows_from_srt(cues, style)
    if not one_word:  # each cue is one caption: keep its own start and end
        style.hold = style.min_duration = style.bridge_gap = 0.0
        for _, e, c in rows:
            c.words[-1].end = e
    proj = store.Project("render")
    proj.fps, proj.style, proj.position = fps, style, position
    proj.doc = CaptionDoc([c for _, _, c in rows])
    return placement_payload(proj, look)["captions"]


def frames(caps: list[dict], look: dict, size: tuple[int, int], position: str, total: int):
    """RGBA bytes of every frame, 0..total-1. Frames where nothing changed are reused, not drawn again."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    frames.app = QApplication.instance() or QApplication([])  # kept, or Qt would shut down
    from .ui.style_page import Preview
    W, H = size
    pv = Preview(animate=False)
    pv.look, pv.position = motion.normalize_look(look), position
    pv.zoom, pv.wrap_lines = W / 360 if H > W else W / 640, True
    fx = pv.look["effects"]
    busy = fx.get("enabled", True) and float(fx["shake"].get("motion", 0)) > 0
    blank = bytes(W * H * 4)
    rect = QRectF(0, 0, W, H)
    k, rec, last_key, last = -1, None, None, blank
    for n in range(total):
        i = k
        while i + 1 < len(caps) and caps[i + 1]["start_frame"] <= n:
            i += 1
        if i != k:
            k, last_key = i, None
            rec = pv.single_recipe(caps[k]["spec"]) if caps[k].get("spec") else caps[k]["recipe"]
        if k < 0 or n >= caps[k]["end_frame"]:
            yield blank
            continue
        f = n - caps[k]["start_frame"]
        key = None if busy or not rec.get("spec") else _state(rec["spec"], f)
        if key is None or key != last_key:
            img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            pv._recipe = rec
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            pv._draw_caption(p, rect, rect, f, False)
            p.end()
            rgba = img.convertToFormat(QImage.Format_RGBA8888)  # keep it: constBits() only borrows its memory
            last, last_key = bytes(rgba.constBits()), key
        yield last


def _state(sp: dict, f: float) -> str:
    """Everything that can change from frame to frame in a caption, as text."""
    chars = range(len(sp["text"]))
    at = lambda keys: motion.value_at(keys, f) if keys else None  # noqa: E731
    return repr(([motion.spec_char_state(sp, i, f) for i in chars], [motion.spec_char_color(sp, i, f, "") for i in chars],
                 [at(p["keys"]) for p in sp["plates"] + sp["box_plates"]], at((sp["drift"] or {}).get("size")),
                 at(sp["fade"]), at(sp["blur"])))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="capforge-render", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("srt")
    ap.add_argument("--kit", help="look name (default: the one chosen in the app)")
    ap.add_argument("--over", metavar="VIDEO", help="burn the captions into this video (sets --size and --fps)")
    ap.add_argument("--size", default="1080x1920", help="e.g. 1080x1920 or 1920x1080")
    ap.add_argument("--fps", default="30", help="e.g. 24, 30, 60 or 24000/1001")
    ap.add_argument("--position", choices=list(store.POS_Y), help="default: the look's, else middle")
    ap.add_argument("--nudge", type=float, default=0.0, help="move up (+) or down (-), in frame heights")
    ap.add_argument("--words", type=int, help="words per caption for a one-word-per-cue .srt (default: the look's, else 3)")
    ap.add_argument("--case", default="as_spoken", choices=["as_spoken", "upper", "title", "lower"])
    ap.add_argument("-o", "--out", help="output file (default: next to the .srt)")
    a = ap.parse_args(argv)
    name, look = get_look(a.kit)
    look = motion.normalize_look(look)
    look["font"]["y_offset"] = float(look["font"].get("y_offset", 0.0)) + a.nudge
    fmt = store.kit_format(look)
    position = a.position or fmt.get("position") or "middle"
    cues = read_srt(a.srt)
    if not cues:
        raise SystemExit(f"No captions in {a.srt}")
    size, rate, length = probe(a.over) if a.over else (parse_size(a.size), a.fps, None)
    num, _, den = rate.partition("/")
    fps = float(num) / float(den or 1)
    caps = build(cues, look, a.words or int(fmt.get("words", 3)), a.case, position, fps)
    total = max(1, round(length * fps)) if length else caps[-1]["end_frame"] + 1
    out = Path(a.out) if a.out else Path(a.srt).with_suffix(".captions.mp4" if a.over else ".mov")
    pipe = ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{size[0]}x{size[1]}", "-r", rate, "-i", "-"]
    if a.over:
        cmd = ["-i", a.over, *pipe, "-filter_complex", "[0:v][1:v]overlay=format=auto[v]", "-map", "[v]", "-map", "0:a?",
               "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "copy"]
    else:
        cmd = [*pipe, "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-vendor", "apl0"]
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", *cmd, str(out)], stdin=subprocess.PIPE)
    try:
        for i, buf in enumerate(frames(caps, look, size, position, total)):
            ff.stdin.write(buf)
            if i % 60 == 0:
                print(f"\r[{i * 100 // total:3d}%]", end="", file=sys.stderr, flush=True)
        ff.stdin.close()
    except BrokenPipeError:
        pass  # ffmpeg stopped: its own message is on screen
    print(file=sys.stderr)
    if ff.wait():
        raise SystemExit("ffmpeg could not write the video")
    print(f"Done: {out}  ({len(caps)} captions, look {name!r}, {size[0]}x{size[1]}, {position})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
