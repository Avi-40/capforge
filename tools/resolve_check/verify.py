"""Live check on a scratch timeline in a real Resolve (development only; see tools/resolve_check/README.md).

    python verify.py layout              starter layout on the test card: measured boxes vs layout.box_rect()
    python verify.py caption <tl_id>     a known Text+ caption measured on 9:16, 16:9 and 1:1 timelines
"""
import copy
import json
import subprocess
import sys
import time

from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from capforge import config, layout as L, pipeline, resolve_link as rl  # noqa: E402
from capforge.captions import CaptionDoc, Style, Word, group_words  # noqa: E402
from capforge.store import DEFAULT_LOOK, Project  # noqa: E402

C = str(config.CACHE)  # Resolve writes the frames here (it can't see private /tmp folders)
PY = sys.executable
_raw = rl.bridge_call


def call(*a, **k):
    for _ in range(6):
        try:
            return _raw(*a, **k)
        except rl.LinkError as e:
            last = e
            time.sleep(0.8)
    raise last


rl.bridge_call = call  # pipeline uses it too


def analyze(path, tw, th):
    return subprocess.run([PY, str(HERE / "analyze.py"), path, str(tw), str(th)], capture_output=True, text=True).stdout


def export(name, tw, th, hide=True):
    call("frame", {"kind": "timeline", "path": f"{C}/{name}", "max": max(tw, th), "hide_captions": hide}, timeout=30)
    return analyze(f"{C}/{name}", tw, th)


step = sys.argv[1]
if step == "layout":
    print(rl.bridge_state())
    call("dev", {"op": "res", "w": 1080, "h": 1920})
    call("dev", {"op": "set", "props": {"ZoomX": 1, "ZoomY": 1, "Pan": 0, "Tilt": 0, "CropLeft": 0, "CropRight": 0,
                                        "CropTop": 0, "CropBottom": 0, "Opacity": 100}})
    call("jump", {"frame": 216090})
    d = L.list_layouts()["Facecam top · gameplay below"]
    for only in ("camera", "gameplay"):
        one = {"layers": [x for x in d["layers"] if x["role"] == only]}
        print(only, "alone:", json.dumps(pipeline.apply_layout(one, "playhead", 1)))
        print(export(f"cf_v_{only}.jpg", 1080, 1920))
        for x in one["layers"]:
            print("  expected box (l, t, w, h):", [round(v, 1) for v in L.box_rect(x, 1080, 1920, 1920, 1080)])
    print("full:", json.dumps(pipeline.apply_layout(d, "playhead", 1)))
    print(export("cf_v_full.jpg", 1080, 1920))
elif step == "caption":
    tl_id = sys.argv[2]
    # black background: hide the test-card layers
    for t in (1, 2, 3):
        call("dev", {"op": "set", "track": t, "index": 1, "props": {"Opacity": 0}})
    look = copy.deepcopy(DEFAULT_LOOK)
    look["font"].update(family="Poppins", style="Bold", size=0.1, caps=True, stroke=0.0, color="#ffffff",
                        tracking=1.0, y_offset=0.0)
    look["effects"].update(enabled=False)
    look["animation"].update(preset="rise", by="line", mode="in", dir_in="none", speed=3.0, line_fade=0.0,
                             grow=0.0, grow_from=1.0, motion_blur=0.0)
    p = Project(tl_id)
    p.timeline_name = "CapForge Layout Test"
    p.fps, p.mark_in, p.position = 60.0, 216000, "middle"
    p.style = Style(words_per_caption=2, min_duration=2.0)
    p.doc = CaptionDoc(group_words([Word("HHHH", 0.2, 0.5), Word("HHHH", 0.5, 0.8)], p.style))
    payload = pipeline.placement_payload(p, look)
    payload.pop("placed_map")
    res = call("place", payload, timeout=60)
    print("place:", res.get("placed"), res.get("warnings"), res.get("diag", {}).get("size"))
    call("jump", {"frame": 216090})
    for tw, th in ((1080, 1920), (1920, 1080), (1080, 1080)):
        call("dev", {"op": "res", "w": tw, "h": th})
        time.sleep(0.4)
        out = export(f"cf_t_{tw}x{th}.jpg", tw, th, hide=False)
        print(f"{tw}x{th}:", [l for l in out.splitlines() if l.startswith("white")])
