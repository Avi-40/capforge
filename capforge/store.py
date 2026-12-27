"""Per-timeline caption projects and style kits on disk."""
from __future__ import annotations

import copy
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import config
from .captions import CaptionDoc, Style, Word
from .motion import DEFAULT_ADVANCED, DEFAULT_ANIMATION, DEFAULT_HIGHLIGHT, PRESETS

# ---------------------------------------------------------------- kits

DEFAULT_LOOK = {
    "font": {"family": "Montserrat", "style": "Black", "size": 0.075, "tracking": 1.0, "line_spacing": 1.0,
             "color": "#ffffff", "stroke": 0.25, "stroke_color": "#000000", "caps": False, "y_offset": 0.0},
    "animation": dict(DEFAULT_ANIMATION),
    "highlight": copy.deepcopy(DEFAULT_HIGHLIGHT),
    "effects": {"enabled": True, "shadow": {"strength": 0.6, "angle": 45, "distance": 0.2, "blur": 0.5},
                "blur": 0.0, "shake": {"motion": 0.0, "speed": 0.5},
                "glow": {"strength": 0.0, "radius": 0.5}, "stop_motion": 1},
    "advanced": copy.deepcopy(DEFAULT_ADVANCED),
}


def _kit(font=None, animation=None, highlight=None, effects=None, advanced=None, format=None) -> dict:
    k = copy.deepcopy(DEFAULT_LOOK)
    if format:
        k["format"] = dict(format)
    k["advanced"].update(advanced or {})
    k["font"].update(font or {})
    k["animation"].update(animation or {})
    k["highlight"].update(highlight or {})
    for key, v in (effects or {}).items():
        if isinstance(v, dict):
            k["effects"][key].update(v)
        else:
            k["effects"][key] = v
    return k


BUILTIN_KITS = {
    "Shorts Pop": _kit(animation={**PRESETS["rise"][3], "preset": "rise", "by": "word"}),
    # Challenge-video look: heavy geometric caps, tight tracking, white with a soft glow and
    # no outline; each whole word fades in (opacity low -> high) as it's said, key words in neon yellow /
    # cyan / green (taking turns per caption); a line ending in ? or ! goes all red; the whole line fades out
    # together in ~0.18 s.
    "Big Stakes": _kit(
        font={"family": "Poppins", "style": "Bold", "size": 0.07, "caps": True, "stroke": 0.0,
              "tracking": 0.97, "y_offset": 0.1},
        animation={**PRESETS["glowup"][3], "preset": "glowup", "motion_blur": 0.0},  # 0.3 s fades, slow widen
        highlight={"mode": "keywords", "colors": ["#fff000", "#00f0ff", "#22ee55"], "upcoming": "#999999",
                   "upcoming_opacity": 0.0, "emphasis_color": "#ff2a2a"},
        effects={"shadow": {"strength": 0.3, "angle": 90, "distance": 0.0, "blur": 1.0},
                 "glow": {"strength": 0.45, "radius": 0.35}}),
    "Clean Subtitle": _kit(
        font={"family": "Inter", "style": "Bold", "size": 0.05, "stroke": 0.0},
        animation={"preset": "rise", "by": "line", "mode": "inout", "dir_in": "none", "dir_out": "none",
                   "easing": "smooth", "motion_blur": 0.0},
        effects={"shadow": {"strength": 0.8, "angle": 60, "distance": 0.1, "blur": 0.8}}),
    "Hype Glow": _kit(
        font={"family": "Luckiest Guy", "style": "Regular", "size": 0.09, "color": "#ffe14d"},
        animation={**PRESETS["bounce"][3], "preset": "bounce", "mode": "inout"},
        effects={"shake": {"motion": 0.25, "speed": 0.6}, "glow": {"strength": 0.35, "radius": 0.5},
                 "blur": 0.15, "stop_motion": 2}),
}

# ---- long videos (16:9, 10+ minutes): smaller, lower, more words per caption, calmer motion.
# `format` is a hint for the Captions page (words per caption, position), applied when the kit is picked.
_LONG_CLEAN_FONT = {"family": "Inter", "style": "Bold", "size": 0.042, "stroke": 0.15, "caps": False}
_LINE_FADE = {"preset": "rise", "by": "line", "mode": "inout", "dir_in": "none", "dir_out": "none",
              "easing": "smooth", "speed": 1.4, "motion_blur": 0.0}
LONG_KITS = {
    # Big Stakes' look scaled down for a 16:9 frame: same font, glow and key-word colours, 5 words a line,
    # at the bottom, wrapping before it gets too wide. A stronger shadow keeps it readable over gameplay.
    "Big Stakes · Long": _kit(
        font={"family": "Poppins", "style": "Bold", "size": 0.05, "caps": True, "stroke": 0.0, "tracking": 0.97},
        animation={**PRESETS["glowup"][3], "preset": "glowup", "motion_blur": 0.0, "grow": 0.01},
        highlight={"mode": "keywords", "colors": ["#fff000", "#00f0ff", "#22ee55"], "upcoming": "#999999",
                   "upcoming_opacity": 0.0, "emphasis_color": "#ff2a2a"},
        effects={"shadow": {"strength": 0.6, "angle": 90, "distance": 0.05, "blur": 1.0},
                 "glow": {"strength": 0.35, "radius": 0.3}},
        advanced={"wrap": 0.7},
        format={"video": "long", "words": 5, "position": "bottom"}),
    # Plain readable subtitles: white, thin black outline and shadow, the whole line fades in and out.
    "Long · Clean": _kit(
        font=_LONG_CLEAN_FONT, animation=_LINE_FADE,
        effects={"shadow": {"strength": 0.8, "angle": 60, "distance": 0.1, "blur": 0.8}},
        advanced={"wrap": 0.8},
        format={"video": "long", "words": 8, "position": "bottom"}),
    # TV / YouTube-CC look: white on a see-through black box, lines cut straight to the next.
    "Long · Boxed": _kit(
        font={**_LONG_CLEAN_FONT, "stroke": 0.0, "size": 0.04},
        animation={**_LINE_FADE, "mode": "in", "speed": 2.0},
        effects={"shadow": {"strength": 0.0}},
        advanced={"wrap": 0.8, "box": {"on": True, "color": "#000000", "opacity": 0.65, "pad_x": 0.21,
                                       "pad_y": 0.01, "round": 0.15, "per_word": False}},
        format={"video": "long", "words": 8, "position": "bottom"}),
    # Clean subtitles where the word being said lights up yellow: easy to follow fast talking.
    "Long · Spoken Word": _kit(
        font=_LONG_CLEAN_FONT, animation=_LINE_FADE,
        highlight={"mode": "active", "colors": ["#ffe53b", "#ffe53b", "#ffe53b"]},
        effects={"shadow": {"strength": 0.8, "angle": 60, "distance": 0.1, "blur": 0.8}},
        advanced={"wrap": 0.8},
        format={"video": "long", "words": 6, "position": "bottom"}),
}
BUILTIN_KITS.update(LONG_KITS)


# ---- comic looks: lettering measured from animated comic-book films. Flat fills, hard-edged colour plates instead
# of blur, words that cut in at full size, no soft fades. Fonts (all free, Google Fonts): Bangers, Permanent Marker,
# Comic Neue, Knewave, Bowlby One. Plate offsets are fractions of the Text+ Size.
_NO_SHADOW = {"shadow": {"strength": 0.0}}
_HIT_LINE = {**PRESETS["slam"][3], "preset": "slam", "by": "line"}


def _comic_hit(size: float, **kw) -> dict:
    """A sound word: pale yellow, pink and blue plates, key words blink cyan as they land."""
    adv = {"plates": [{"color": "#ff2d8a", "x": -0.06, "y": -0.03}, {"color": "#1f6bff", "x": 0.06, "y": 0.027}],
           "tilt": 3.0, "wrap": 0.9, "flash": "#1ffffb", **kw.pop("advanced", {})}
    return _kit(font={"family": "Bangers", "style": "Regular", "size": size, "caps": True, "color": "#fbee8c",
                      "stroke": 0.5, "stroke_color": "#150d18"},
                animation={**PRESETS["slam"][3], "preset": "slam"},
                highlight={"mode": "keywords", "colors": ["#ff5a36", "#ff5a36", "#ff5a36"], "upcoming_opacity": 0.0,
                           "pair_keywords": False},
                effects=_NO_SHADOW, advanced=adv, **kw)


def _caption_box(size: float, **kw) -> dict:
    """The narrator's box: ink on yellow with a solid black drop, straight in and straight out."""
    return _kit(font={"family": "Comic Neue", "style": "Bold Italic", "size": size, "caps": True, "color": "#120a12",
                      "stroke": 0.0},
                animation={**PRESETS["type"][3], "preset": "type", "by": "line"}, effects=_NO_SHADOW,
                advanced={"wrap": 0.8, "box": {"on": True, "color": "#fbf022", "opacity": 1.0, "pad_x": 0.3,
                                               "pad_y": 0.06, "round": 0.0, "per_word": False,
                                               "plates": [{"color": "#070205", "x": -0.09, "y": -0.09}]}}, **kw)


COMIC_KITS = {
    "Comic Hit": _comic_hit(0.135),
    # A spray-can tag: red paint, a blue plate below and a mint one above, thrown on in three frames.
    "Spray Tag": _kit(
        font={"family": "Permanent Marker", "style": "Regular", "size": 0.15, "caps": True, "color": "#ff3512",
              "stroke": 0.0},
        animation=_HIT_LINE, effects=_NO_SHADOW,
        advanced={"plates": [{"color": "#8af5cf", "x": 0.03, "y": 0.032}, {"color": "#2f5fd0", "x": -0.034, "y": -0.038}],
                  "tilt": 2.0, "wrap": 0.9}),
    "Caption Box": _caption_box(0.085),
    # Two worlds overlapping: red and cyan plates that tear off the letters, snap back and slip once more.
    "Dimension Jolt": _kit(
        font={"family": "Bangers", "style": "Regular", "size": 0.135, "caps": True, "color": "#ffffff", "stroke": 0.5,
              "stroke_color": "#0b0612"},
        animation={**PRESETS["jolt"][3], "preset": "jolt"}, effects=_NO_SHADOW,
        advanced={"plates": [{"color": "#ff1f4b", "x": -0.055, "y": -0.024}, {"color": "#12e6ff", "x": 0.055, "y": 0.024}], "wrap": 0.9}),
    # Wet brush lettering: near-white with magenta and cyan paint showing at the edges, words washing in.
    "Neon Brush": _kit(
        font={"family": "Knewave", "style": "Regular", "size": 0.15, "color": "#f8f0ff", "stroke": 0.0},
        animation={**PRESETS["glowup"][3], "preset": "glowup", "speed": 1.8, "grow": 0.0, "line_fade": 0.2,
                   "motion_blur": 0.0},
        highlight={"mode": "keywords", "colors": ["#ff7be9", "#6be6ff", "#ff7be9"], "upcoming_opacity": 0.0,
                   "pair_keywords": False},
        effects=_NO_SHADOW,
        advanced={"plates": [{"color": "#e010c4", "x": -0.026, "y": 0.026}, {"color": "#14a6d8", "x": 0.026, "y": -0.026}],
                  "tilt": 2.0, "wrap": 0.9}),
    # Words cut out of a zine and stuck down one by one.
    "Punk Cutout": _kit(
        font={"family": "Bowlby One", "style": "Regular", "size": 0.115, "caps": True, "color": "#160a18",
              "stroke": 0.0, "tracking": 1.0},
        animation={**PRESETS["slam"][3], "preset": "slam"},
        highlight={"mode": "keywords", "colors": ["#fff13a", "#fff13a", "#fff13a"], "upcoming_opacity": 0.0,
                   "pair_keywords": False},
        effects=_NO_SHADOW,
        advanced={"tilt": 3.0, "wrap": 0.9, "box": {"on": True, "color": "#e02bc6", "opacity": 1.0, "pad_x": -0.01, "pad_y": -0.12,
                                       "round": 0.0, "per_word": True,
                                       "plates": [{"color": "#120a12", "x": 0.03, "y": -0.035}]}}),
    "Comic Hit · Long": _comic_hit(0.075, advanced={"wrap": 0.75, "tilt": 1.5},
                                   format={"video": "long", "words": 4, "position": "bottom"}),
    "Caption Box · Long": _caption_box(0.045, format={"video": "long", "words": 8, "position": "bottom"}),
}
BUILTIN_KITS.update(COMIC_KITS)


def kit_format(look: dict | None) -> dict:
    """The kit's Captions-page hint: {"video": "long", "words": 6, "position": "bottom"} or {}."""
    f = (look or {}).get("format")
    return dict(f) if isinstance(f, dict) else {}


def _safe(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "_", name).strip() or "kit"


def normalize_look(look: dict) -> dict:
    from .motion import normalize_look as n
    return n(look)


def list_kits() -> dict[str, dict]:
    kits = {k: copy.deepcopy(v) for k, v in BUILTIN_KITS.items()}
    for f in sorted(config.KITS.glob("*.json")):
        d = config.read_json(f)
        if isinstance(d, dict) and "look" in d:
            kits[d.get("name", f.stem)] = normalize_look(d["look"])
    return kits


def save_kit(name: str, look: dict, parts: set[str], base: dict | None = None) -> None:
    """Save only the chosen parts (font/animation/effects/advanced); others come from `base` or defaults."""
    merged = copy.deepcopy(base or DEFAULT_LOOK)
    if "animation" in parts:
        parts = set(parts) | {"highlight"}
    for p in parts:
        if p in look:
            merged[p] = copy.deepcopy(look[p])
    if kit_format(look):  # a kit saved from a long-video kit stays a long-video kit
        merged["format"] = kit_format(look)
    config.write_json(config.KITS / f"{_safe(name)}.json", {"name": name, "look": merged, "parts": sorted(parts)})


def export_kit(name: str, look: dict, dest: Path) -> Path:
    config.write_json(dest, {"name": name, "look": normalize_look(look), "capforge_kit": 1})
    return dest


def import_kit(src: Path) -> str:
    """Add a kit from an exported file (or a bare look). Returns its name."""
    d = config.read_json(src)
    if not isinstance(d, dict):
        raise ValueError("that file isn't a CapForge kit")
    look = d.get("look") if isinstance(d.get("look"), dict) else d
    if not any(k in look for k in ("font", "animation", "effects", "advanced")):
        raise ValueError("that file isn't a CapForge kit")
    name = str(d.get("name") or src.stem.replace(".capforge", ""))
    save_kit(name, normalize_look(look), {"font", "animation", "highlight", "effects", "advanced"})
    return name


def delete_kit(name: str) -> bool:
    f = config.KITS / f"{_safe(name)}.json"
    if f.exists():
        f.unlink()
        return True
    return False


def is_builtin(name: str) -> bool:
    return name in BUILTIN_KITS and not (config.KITS / f"{_safe(name)}.json").exists()


POS_Y = {"top": 0.82, "middle": 0.5, "bottom": 0.18}


def _hex(r, g, b) -> str:
    c = lambda v: max(0, min(255, int(round(float(v) * 255))))  # noqa: E731
    return f"#{c(r):02x}{c(g):02x}{c(b):02x}"


def apply_grab(look: dict, g: dict, position: str = "bottom") -> dict:
    """Turn the Fusion values read by 'CapForge 4 - Grab Style' back into kit settings.
    Only what CapForge sets is read: font, colours, outline, shadow, glow, blur. Animation stays."""
    import math
    out = normalize_look(look)
    f, fx = out["font"], out["effects"]
    t = g.get("text") or {}
    num = lambda v, d: float(v) if isinstance(v, (int, float)) else d  # noqa: E731
    if t.get("Font"):
        f["family"] = t["Font"]
    if t.get("Style"):
        f["style"] = t["Style"]
    f["size"] = round(num(t.get("Size"), f["size"]), 4)
    f["tracking"] = round(num(t.get("CharacterSpacingClone"), f["tracking"]), 3)
    f["line_spacing"] = round(num(t.get("LineSpacingClone"), f["line_spacing"]), 3)
    if all(isinstance(t.get(k), (int, float)) for k in ("Red1", "Green1", "Blue1")):
        f["color"] = _hex(t["Red1"], t["Green1"], t["Blue1"])
    c = t.get("Center")
    if isinstance(c, dict):
        c = [c.get("1", c.get(1)), c.get("2", c.get(2))]
    if isinstance(c, list) and len(c) >= 2 and isinstance(c[1], (int, float)):
        f["y_offset"] = round(c[1] - POS_Y.get(position, 0.18), 3)
    if num(t.get("Enabled2"), 0) > 0:
        f["stroke"] = round(num(t.get("Thickness2"), 0.025) / 0.1, 3)
        if all(isinstance(t.get(k), (int, float)) for k in ("Red2", "Green2", "Blue2")):
            f["stroke_color"] = _hex(t["Red2"], t["Green2"], t["Blue2"])
    elif "Enabled2" in t:
        f["stroke"] = 0.0
    if num(t.get("Enabled3"), 0) > 0:
        off = t.get("Offset3")
        if isinstance(off, dict):
            off = [off.get("1", off.get(1)), off.get("2", off.get(2))]
        sh = fx["shadow"]
        sh["strength"] = round(num(t.get("Opacity3"), sh["strength"]), 3)
        sh["blur"] = round(num(t.get("SoftnessX3"), sh["blur"] * 10) / 10, 3)
        if isinstance(off, list) and len(off) >= 2 and all(isinstance(v, (int, float)) for v in off[:2]):
            sh["distance"] = round(math.hypot(off[0], off[1]) / 0.02, 3)
            if sh["distance"] > 0:
                sh["angle"] = round(math.degrees(math.atan2(-off[1], off[0])) % 360)
    elif "Enabled3" in t:
        fx["shadow"]["strength"] = 0.0
    gl = g.get("glow")
    if isinstance(gl, dict):
        fx["glow"]["strength"] = round(num(gl.get("Gain"), 0) / 3, 3)
        fx["glow"]["radius"] = round(max(0.0, (num(gl.get("XGlowSize"), 17) - 2) / 30), 3)
    elif g.get("glow") is False:
        fx["glow"]["strength"] = 0.0
    if isinstance(g.get("blur"), (int, float)):
        fx["blur"] = round(g["blur"] / 3, 3)
    if g.get("key_color"):
        cols = list(out["highlight"].get("colors") or [])
        kc = g["key_color"]
        out["highlight"]["colors"] = [kc] + [c for c in cols if c.lower() != kc.lower()][:2]
    return out


# ---------------------------------------------------------------- projects

class Project:
    """Everything needed to re-place captions without re-transcribing."""

    def __init__(self, timeline_id: str):
        self.timeline_id = timeline_id
        self.timeline_name = ""
        self.fps = 24.0
        self.mark_in = 0
        self.mark_out = 0
        self.timeline_start: int | None = None  # the timeline's first frame (for .srt files of the whole video)
        self.language = "hinglish"
        self.engine = "groq"
        self.raw_words: list[Word] = []
        self.doc = CaptionDoc()
        self.style = Style()
        self.position = "bottom"
        self.kit = "Shorts Pop"
        self.placed = False
        self.placed_map: list[dict] = []  # payload index -> doc caption, text and frames as placed
        self.updated = 0.0

    @property
    def path(self) -> Path:
        return config.PROJECTS / f"{_safe(self.timeline_id)}.json"

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return {
            "timeline_id": self.timeline_id, "timeline_name": self.timeline_name, "fps": self.fps,
            "mark_in": self.mark_in, "mark_out": self.mark_out, "timeline_start": self.timeline_start,
            "language": self.language,
            "engine": self.engine, "raw_words": [asdict(w) for w in self.raw_words],
            "doc": self.doc.to_dict(), "style": asdict(self.style), "position": self.position,
            "kit": self.kit, "placed": self.placed, "placed_map": self.placed_map, "updated": time.time(),
        }

    def save(self) -> None:
        config.write_json(self.path, self.to_dict())

    @classmethod
    def load(cls, timeline_id: str) -> "Project | None":
        p = cls(timeline_id)
        d = config.read_json(p.path)
        if not d:
            return None
        for k in ("timeline_name", "fps", "mark_in", "mark_out", "timeline_start", "language", "engine", "position", "kit",
                  "placed", "updated", "placed_map"):
            if k in d:
                setattr(p, k, d[k])
        p.raw_words = [Word(**w) for w in d.get("raw_words", [])]
        p.doc = CaptionDoc.from_dict(d.get("doc", {}))
        s = d.get("style", {})
        p.style = Style(**{k: v for k, v in s.items() if k in Style.__dataclass_fields__})
        return p


# ---------------------------------------------------------------- backup

def export_backup(dest: Path) -> Path:
    config.ensure_dirs()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in (config.KITS, config.PROJECTS):
            for f in folder.glob("*.json"):
                z.write(f, f"{folder.name}/{f.name}")
        s = config.CONF / "settings.json"
        if s.exists():
            z.write(s, "settings.json")
    return dest


def import_backup(src: Path) -> int:
    config.ensure_dirs()
    n = 0
    with zipfile.ZipFile(src) as z:
        for name in z.namelist():
            parts = Path(name).parts
            if len(parts) == 2 and parts[0] in ("kits", "projects") and name.endswith(".json"):
                target = (config.KITS if parts[0] == "kits" else config.PROJECTS) / Path(parts[1]).name
                with z.open(name) as fsrc, open(target, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
                n += 1
            elif name == "settings.json":
                with z.open(name) as fsrc, open(config.CONF / "settings.json", "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
    return n
