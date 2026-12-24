"""Clip layouts: turn one clip into stacked layers (blurred background, gameplay, camera box...) in Resolve.

A layout is drawn in fractions, so it works for any resolution:

    {"name": "...", "target": [1080, 1920],      # the frame it was drawn for (only its shape matters)
     "layers": [layer, ...]}                     # bottom to top

    layer = {"role": "background" | "gameplay" | "camera" | "extra", "name": "Background", "on": True,
             "crop": [x, y, w, h],   # the part of the clip shown, fractions of the clip's frame (top-left origin)
             "fill": False,          # True: cover the whole frame (backgrounds); "box" is ignored
             "zoom": 1.0,            # fill layers: zoom a bit further so blurred edges stay outside the frame
             "box": [cx, cy, w],     # where that part lands: its centre and width, fractions of the output frame
             "blur": 0.0, "dim": 0.0,  # 0..1, done in a Fusion comp on that clip
             "soft": 0.0}            # soft crop edges, 0..1

The bottom layer is the clip itself (it keeps its audio); every other layer is a video-only copy on a track
above it. `layer_props()` turns a layer into the Edit-page Inspector values Resolve takes (Zoom, Position,
Crop); `props_layer()` reads them back, so a layout built by hand in Resolve can be grabbed and reused.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from . import config

ROLES = ("background", "gameplay", "camera", "extra")
ROLE_NAMES = {"background": "Background", "gameplay": "Gameplay", "camera": "Camera", "extra": "Extra"}
ROLE_COLORS = {"background": "#8a8a8a", "gameplay": "#3aa0ff", "camera": "#ff4a1c", "extra": "#2ee6a8"}
TRACK_PREFIX = "Layout · "  # copies go on video tracks named "Layout · Gameplay", "Layout · Camera", ...

# How Resolve's Edit page measures things (measured in Resolve 21.2 with a test card on 16:9, 1:1 and 9:16
# timelines; see docs/ARCHITECTURE.md):
#   * Zoom scales the clip's base size (its Scaling: Fit / Fill / ...) about the frame centre.
#   * Pan / Tilt are NOT plain pixels: Pan / timeline width and Tilt / timeline height are fractions of the clip's
#     own size at Zoom 1 (clip width x base scale, clip height x base scale). Tilt + = up. Zoom doesn't change them.
#   * Crop edges are in units that depend on the timeline's shape, so Connect measures them on each clip
#     (the largest CropLeft / CropTop Resolve accepts is the clip's full width / height) and CapForge sends
#     crop edges as fractions of the clip.

LAYER_DEFAULT = {"role": "extra", "name": "", "on": True, "crop": [0.0, 0.0, 1.0, 1.0], "fill": False,
                 "zoom": 1.0, "box": [0.5, 0.5, 1.0], "blur": 0.0, "dim": 0.0, "soft": 0.0}


def _layer(role, crop, box=None, fill=False, **kw) -> dict:
    d = copy.deepcopy(LAYER_DEFAULT)
    d.update(role=role, name=ROLE_NAMES[role], crop=list(crop), fill=fill, box=list(box or [0.5, 0.5, 1.0]))
    d.update(kw)
    return d


# The facecam region of a 16:9 recording with the camera in its top-right corner.
CAM_TOP_RIGHT = [0.72, 0.0, 0.28, 0.3]

BUILTIN_LAYOUTS = {
    "Facecam top · gameplay below": {
        "target": [1080, 1920],
        "layers": [
            _layer("background", [0, 0, 1, 1], fill=True, zoom=1.1, blur=0.6, dim=0.35),
            _layer("gameplay", [0.2, 0.0, 0.6, 1.0], box=[0.5, 0.62, 1.0]),
            _layer("camera", CAM_TOP_RIGHT, box=[0.5, 0.17, 1.0]),
        ]},
    "Gameplay · blurred background": {
        "target": [1080, 1920],
        "layers": [
            _layer("background", [0, 0, 1, 1], fill=True, zoom=1.1, blur=0.6, dim=0.35),
            _layer("gameplay", [0, 0, 1, 1], box=[0.5, 0.5, 1.0]),
        ]},
    "Gameplay top · facecam below": {
        "target": [1080, 1920],
        "layers": [
            _layer("background", [0, 0, 1, 1], fill=True, zoom=1.1, blur=0.6, dim=0.35),
            _layer("gameplay", [0.2, 0.0, 0.6, 1.0], box=[0.5, 0.38, 1.0]),
            _layer("camera", CAM_TOP_RIGHT, box=[0.5, 0.83, 1.0]),
        ]},
}

CAM_CORNERS = {"top-left": (0.0, 0.0), "top-right": (1.0, 0.0), "bottom-left": (0.0, 1.0),
               "bottom-right": (1.0, 1.0)}


# ---------------------------------------------------------------- model

def _num(v, d: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return d
    return d if f != f else f


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def normalize(layout: dict) -> dict:
    """Fill missing keys and clamp every value into range (also for hand-edited or imported layouts)."""
    out = {"name": str(layout.get("name", "")), "target": [1080, 1920], "layers": []}
    t = layout.get("target") or []
    if isinstance(t, (list, tuple)) and len(t) == 2:
        out["target"] = [max(16, int(_num(t[0], 1080))), max(16, int(_num(t[1], 1920)))]
    for raw in layout.get("layers") or []:
        if not isinstance(raw, dict):
            continue
        d = copy.deepcopy(LAYER_DEFAULT)
        d.update({k: v for k, v in raw.items() if k in LAYER_DEFAULT})
        d["role"] = d["role"] if d["role"] in ROLES else "extra"
        d["name"] = str(d.get("name") or ROLE_NAMES[d["role"]])
        d["on"] = bool(d["on"])
        d["fill"] = bool(d["fill"])
        c = list(d["crop"]) + [0, 0, 1, 1][len(d["crop"]):] if isinstance(d["crop"], (list, tuple)) else [0, 0, 1, 1]
        x, y = _clamp(_num(c[0], 0), 0, 0.98), _clamp(_num(c[1], 0), 0, 0.98)
        w, h = _clamp(_num(c[2], 1), 0.02, 1 - x), _clamp(_num(c[3], 1), 0.02, 1 - y)
        d["crop"] = [round(x, 5), round(y, 5), round(w, 5), round(h, 5)]
        b = list(d["box"]) + [0.5, 0.5, 1.0][len(d["box"]):] if isinstance(d["box"], (list, tuple)) else [0.5, 0.5, 1]
        d["box"] = [round(_clamp(_num(b[0], 0.5), -1, 2), 5), round(_clamp(_num(b[1], 0.5), -1, 2), 5),
                    round(_clamp(_num(b[2], 1), 0.02, 8), 5)]
        d["zoom"] = round(_clamp(_num(d["zoom"], 1), 1, 4), 4)
        for k in ("blur", "dim", "soft"):
            d[k] = round(_clamp(_num(d[k], 0), 0, 1), 4)
        out["layers"].append(d)
    if not out["layers"]:
        out["layers"].append(_layer("background", [0, 0, 1, 1], fill=True))
    return out


def box_rect(layer: dict, tw: float, th: float, sw: float, sh: float) -> tuple[float, float, float, float]:
    """Where a layer's crop lands in the output frame: (left, top, width, height) in output pixels."""
    x, y, w, h = layer["crop"]
    rw, rh = w * sw, h * sh
    if layer.get("fill"):
        k = max(tw / rw, th / rh) * float(layer.get("zoom", 1.0))
        bw, bh = rw * k, rh * k
        return tw / 2 - bw / 2, th / 2 - bh / 2, bw, bh
    cx, cy, bwf = layer["box"]
    bw = bwf * tw
    bh = bw * rh / rw
    return cx * tw - bw / 2, cy * th - bh / 2, bw, bh


def set_box_height(layer: dict, height_frac: float, tw: float, th: float, sw: float, sh: float) -> None:
    """Resize a layer's box so it's `height_frac` of the output frame tall (its width follows the crop's shape)."""
    x, y, w, h = layer["crop"]
    layer["box"][2] = height_frac * th * (w * sw) / (h * sh) / tw


def move_cam(layer: dict, corner: str) -> None:
    """Put a camera layer's crop in a corner of the clip, keeping its size."""
    ax, ay = CAM_CORNERS.get(corner, (1.0, 0.0))
    _, _, w, h = layer["crop"]
    layer["crop"][0] = round(ax * (1 - w), 5)
    layer["crop"][1] = round(ay * (1 - h), 5)


# ---------------------------------------------------------------- Resolve's Inspector values

def base_scale(behavior: str, tw: float, th: float, sw: float, sh: float) -> tuple[float, float]:
    """Timeline pixels per clip pixel at Zoom 1, for the timeline's 'Mismatched resolution files' setting."""
    if behavior == "scaleToCrop":
        s = max(tw / sw, th / sh)
        return s, s
    if behavior == "centerCrop":
        return 1.0, 1.0
    if behavior == "stretch":
        return tw / sw, th / sh
    s = min(tw / sw, th / sh)  # scaleToFit, Resolve's default
    return s, s


def layer_props(layer: dict, tw: float, th: float, sw: float, sh: float, behavior: str = "scaleToFit") -> dict:
    """Edit-page Inspector values that show `layer` of a sw x sh clip in a tw x th timeline. Crop edges are
    fractions of the clip ("CropLeft" etc. are filled in by Connect, which knows the clip's crop units)."""
    bx, by = base_scale(behavior, tw, th, sw, sh)
    x, y, w, h = layer["crop"]
    left, top, bw, bh = box_rect(layer, tw, th, sw, sh)
    k = bw / (w * sw)  # timeline pixels per clip pixel
    # the crop's centre, from the clip's centre, in clip pixels (y down)
    dx, dy = (x + w / 2 - 0.5) * sw, (y + h / 2 - 0.5) * sh
    shift_x = left + bw / 2 - tw / 2 - dx * k  # how far the clip's centre moves, timeline pixels (y down)
    shift_y = top + bh / 2 - th / 2 - dy * k
    props = {"ZoomX": round(k / bx, 5), "ZoomY": round(k / by, 5), "ZoomGang": bx == by,
             "Pan": round(shift_x * tw / (sw * bx), 3), "Tilt": round(-shift_y * th / (sh * by), 3),
             "RotationAngle": 0.0, "AnchorPointX": 0.0, "AnchorPointY": 0.0, "FlipX": False, "FlipY": False,
             "Opacity": 100.0}
    if layer.get("fill"):
        crop = [0.0, 0.0, 0.0, 0.0]
    else:
        crop = [round(x, 6), round(1 - x - w, 6), round(y, 6), round(1 - y - h, 6)]
    return {"props": props, "crop": crop, "soft": round(float(layer.get("soft", 0)) * 50, 3)}


def props_layer(props: dict, tw: float, th: float, sw: float, sh: float, behavior: str = "scaleToFit",
                role: str = "extra", crop_max: tuple[float, float] | None = None) -> dict:
    """The layer a clip shows with these Inspector values (the inverse of layer_props). `crop_max`: the clip's full
    width and height in crop units, as Connect measured them (crop edges given as fractions when it's None)."""
    bx, by = base_scale(behavior, tw, th, sw, sh)
    g = lambda k, d=0.0: _num(props.get(k), d)  # noqa: E731
    u, v = crop_max or (1.0, 1.0)
    x, y = _clamp(g("CropLeft") / u, 0, 0.98), _clamp(g("CropTop") / v, 0, 0.98)
    w = _clamp(1 - x - g("CropRight") / u, 0.02, 1 - x)
    h = _clamp(1 - y - g("CropBottom") / v, 0.02, 1 - y)
    k = g("ZoomX", 1.0) * bx
    dx, dy = (x + w / 2 - 0.5) * sw, (y + h / 2 - 0.5) * sh
    cx = tw / 2 + g("Pan") * sw * bx / tw + dx * k
    cy = th / 2 - g("Tilt") * sh * by / th + dy * k
    layer = _layer(role, [x, y, w, h], box=[cx / tw, cy / th, k * w * sw / tw],
                   soft=_clamp(g("CropSoftness") / 50, 0, 1))
    return normalize({"layers": [layer]})["layers"][0]


def plan(layout: dict, tw: float, th: float, sw: float, sh: float, behavior: str = "scaleToFit") -> list[dict]:
    """What to do to one clip: per enabled layer (bottom first), its Inspector values and Fusion blur/dim."""
    out, seen = [], {}
    for layer in normalize(layout)["layers"]:
        if not layer["on"]:
            continue
        name = layer["name"]
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:  # each copy gets its own "Layout · <name>" track
            name = f"{name} {seen[name]}"
        out.append({"role": layer["role"], "name": name, **layer_props(layer, tw, th, sw, sh, behavior),
                    "blur": layer["blur"], "dim": layer["dim"]})
    return out


def from_grab(res: dict) -> dict:
    """A layout from what 'grab layout' read in Resolve: the clips stacked under the playhead, bottom first."""
    tw, th = float(res.get("width") or 1920), float(res.get("height") or 1080)
    items = [i for i in res.get("items") or [] if i.get("props")]
    layers = []
    for n, it in enumerate(items):
        sw, sh = float(it.get("source_w") or tw), float(it.get("source_h") or th)
        role = "background" if n == 0 else ("camera" if n == len(items) - 1 and n > 1 else "gameplay")
        cm = it.get("crop_max") or res.get("crop_max")
        lay = props_layer(it["props"], tw, th, sw, sh, it.get("behavior") or res.get("behavior") or "scaleToFit", role,
                          (float(cm[0]), float(cm[1])) if cm else (sw * 1.0, sh * 1.0))
        x, y, w, h = lay["crop"]
        bl, bt, bw, bh = box_rect(lay, tw, th, sw, sh)
        if n == 0 and bl <= 1 and bt <= 1 and bl + bw >= tw - 1 and bt + bh >= th - 1:
            cover = max(tw / (w * sw), th / (h * sh))
            lay.update(fill=True, zoom=round(_clamp((bw / (w * sw)) / cover, 1, 4), 3))
        lay["blur"] = _clamp(_num(it.get("blur"), 0) / BLUR_MAX, 0, 1)
        lay["dim"] = _clamp(1 - _num(it.get("gain"), 1), 0, 1)
        layers.append(lay)
    return normalize({"name": "", "target": [int(tw), int(th)], "layers": layers})


# Fusion Blur's Blur Size at blur = 1 (on the clip's own pixels; ~1080p sources)
BLUR_MAX = 60.0


# ---------------------------------------------------------------- storage

def _dir() -> Path:
    return config.DATA / "layouts"


def _safe(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "_", name).strip() or "layout"


def list_layouts() -> dict[str, dict]:
    out = {k: normalize({**v, "name": k}) for k, v in BUILTIN_LAYOUTS.items()}
    for f in sorted(_dir().glob("*.json")):
        d = config.read_json(f) or {}
        if isinstance(d, dict) and d.get("layers"):
            name = str(d.get("name") or f.stem)
            out[name] = normalize({**d, "name": name})
    return out


def is_builtin(name: str) -> bool:
    return name in BUILTIN_LAYOUTS and not (_dir() / f"{_safe(name)}.json").exists()


def save_layout(name: str, layout: dict) -> str:
    name = name.strip() or "My layout"
    config.write_json(_dir() / f"{_safe(name)}.json", normalize({**layout, "name": name}))
    return name


def delete_layout(name: str) -> bool:
    f = _dir() / f"{_safe(name)}.json"
    if not f.exists():
        return False
    f.unlink()
    return True


def export_layout(layout: dict, dest: Path) -> None:
    dest.write_text(json.dumps({"capforge_layout": 1, **normalize(layout)}, indent=1, ensure_ascii=False),
                    encoding="utf-8")


def import_layout(src: Path) -> str:
    d = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get("layers"), list):
        raise ValueError("not a CapForge layout (no \"layers\" list)")
    return save_layout(str(d.get("name") or src.stem.replace(".capforge", "")), d)
