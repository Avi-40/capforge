"""Caption animation: presets, and the per-caption Fusion build the Resolve script executes.

All timing maths lives here (tested, and shared with the preview) so the Lua side only has to
create tools and set the values it is given. There are two builds:

* **single** (default, `spec()`): ONE Text+ per caption. A Follower modifier animates the letters; its
  "manual curve" delay (DelayByCharacterPosition) holds each word's spoken frame, so every word plays its
  entrance exactly when it's said. Word colours (key words, the spoken-word highlight) come from a
  Character Level Styling modifier. At the line's exit the Follower order switches to "all at once", so
  the whole line fades out together. In Resolve that's one Text+ node you can open and edit.
* **layered** (`recipe()`, kept for the presets that need ghost copies, bars or scrambles): a stack of
  Text+ layers, bottom to top.

A recipe is a stack of Text+ layers, bottom to top.
Every layer shows the whole caption text laid out identically and uses Write-On (Start/End) to show
only some of the characters, so layers line up exactly. That gives, without per-character styling
(which Fusion can't script):
  * word-by-word reveals with a full animation per word (one layer per word),
  * the spoken-word highlight (a coloured layer whose Write-On range steps from word to word),
  * dimmed upcoming words (a grey layer under the spoken text), punch-word colours, underlines.
Per-character motion comes from a Follower on each layer (its documented inputs only).
"""
from __future__ import annotations

import copy
import math
import random

# ---------------------------------------------------------------- presets

# key: (category, name, description, animation overrides)
PRESETS: dict[str, tuple[str, str, str, dict]] = {
    "rise": ("Reveal", "Rise", "Letters float up into place.",
             {"by": "character", "dir_in": "up", "dir_out": "down", "delay": 1.0, "easing": "snappy"}),
    "burst": ("Reveal", "Burst", "Grows out from the middle letter.",
              {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 1.5, "easing": "snappy"}),
    "type": ("Reveal", "Typewriter", "Typed out one letter at a time.",
             {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 2.0, "easing": "linear",
              "mode": "in"}),
    "close": ("Reveal", "Close In", "Wide-spaced letters pull together.",
              {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "smooth"}),
    "sweep": ("Reveal", "Colour Sweep", "A flash of colour runs across and fades.",
              {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 1.0, "easing": "smooth"}),
    "decode": ("Reveal", "Decode", "Random characters resolve into the words.",
               {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "linear", "speed": 0.8}),
    "smear": ("Motion", "Smear Slide", "Words shoot in sideways, stretched and blurred.",
              {"by": "word", "dir_in": "left", "dir_out": "right", "easing": "snappy", "motion_blur": 1.0,
               "speed": 1.3}),
    "tilt": ("Motion", "Tilt Drop", "Letters drop in tilted and straighten.",
             {"by": "character", "dir_in": "up", "dir_out": "down", "delay": 1.0, "easing": "snappy"}),
    "ripple": ("Motion", "Ripple", "Letters keep bobbing on a wave.",
               {"by": "character", "dir_in": "up", "dir_out": "none", "delay": 2.0, "easing": "smooth"}),
    "bounce": ("Motion", "Bounce", "Letters pop up and bounce to rest.",
               {"by": "character", "dir_in": "up", "dir_out": "none", "delay": 1.0, "easing": "snappy"}),
    "slam": ("Motion", "Comic Slam", "Small, too big, then right: three hard frames, no easing.",
             {"by": "word", "dir_in": "none", "dir_out": "none", "delay": 0.0, "easing": "linear",
              "speed": 2.4, "mode": "in", "motion_blur": 0.0}),
    "flip": ("Motion", "Card Flip", "Each letter flips over like a card.",
             {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 1.5, "easing": "smooth"}),
    "neon": ("Light", "Neon Sign", "Letters buzz on one by one, glowing.",
             {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 2.0, "easing": "linear"}),
    "flicker": ("Light", "Flicker On", "The line stutters, then holds steady.",
                {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "linear"}),
    "glitch": ("Light", "Glitch", "Jittery broken letters snap clean.",
               {"by": "character", "dir_in": "none", "dir_out": "none", "delay": 0.5, "easing": "linear"}),
    "jolt": ("Light", "Dimension Jolt", "Letters and colour plates tear apart, snap back, and slip once more.",
             {"by": "line", "dir_in": "none", "dir_out": "none", "delay": 0.0, "easing": "linear",
              "speed": 1.0, "mode": "in", "motion_blur": 0.0}),
    "pop": ("Captions", "Chunk Pop", "Each caption punches in, fast.",
            {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "snappy", "speed": 1.6, "mode": "in"}),
    "focus": ("Captions", "Focus Snap", "Big and blurry, then sharp.",
              {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "snappy", "speed": 1.3,
               "mode": "in"}),
    "echo": ("Captions", "Echo Stack", "Ghost copies collapse into one.",
             {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "snappy", "speed": 1.2, "mode": "in"}),
    "glowup": ("Captions", "Glow Up", "Words ease in as they're said, the line slowly widens, then fades away.",
               {"by": "word", "dir_in": "none", "dir_out": "none", "delay": 0.0, "easing": "smooth",
                "speed": 0.8, "mode": "in", "line_fade": 0.3, "grow": 0.02, "spread": 0.0}),
    "spoken": ("Captions", "Spoken Highlight", "The word being said lights up.",
               {"by": "line", "dir_in": "none", "dir_out": "none", "easing": "snappy", "speed": 1.6,
                "mode": "in"}),
    "number": ("Accents", "Number Roll", "Numbers spin through digits and land.",
               {"by": "line", "dir_in": "up", "dir_out": "none", "easing": "snappy", "mode": "in"}),
    "rollup": ("Accents", "Roll Up", "Words roll up from below, one by one.",
               {"by": "word", "dir_in": "up", "dir_out": "up", "easing": "snappy", "motion_blur": 0.8}),
    "underline": ("Accents", "Underline", "A bar swipes in under the key word.",
                  {"by": "line", "dir_in": "up", "dir_out": "none", "easing": "snappy", "mode": "in"}),
}
CATEGORIES = ["Reveal", "Motion", "Light", "Captions", "Accents"]

# Speech is the clock for these; "by" is a starting point the user can change.
DEFAULT_ANIMATION = {"preset": "rise", "by": "character", "mode": "inout", "dir_in": "up", "dir_out": "down",
                     "speed": 1.0, "delay": 1.0, "easing": "snappy", "reverse": False, "motion_blur": 0.5,
                     "opacity": 1.0, "motion": 1.0, "line_fade": 0.0,
                     "grow": 0.0, "spread": 0.0, "grow_from": 1.0, "grow_time": 0.0}
# Words that never get the keyword colour (English + Hinglish fillers).
FILLER = set("""a an the and or but so to of in on at is are was were be been am i you he she it we they me my your
his her its our their this that these those with for from as by not no yes do does did have has had will would can
could just very really like okay ok oh hey hai hain ho tha thi the ka ki ke ko se mein me main mai tu tum aap ye yeh
wo woh vo bhai bro toh na nahi nahin kya jo aur ya bhi hi ab par pe ek kuch sab yaar re haan han""".split())


def pick_keywords(words: list[dict], auto: bool = True, pair: bool = True) -> set[int]:
    """Words to colour: the ones marked PUNCH, else (auto) the strongest word (longest non-filler), plus
    (pair) its neighbour when that is a real word too ("HIGH SCHOOL", "MUSCLE CAR")."""
    marked = {i for i, w in enumerate(words) if w.get("punch")}
    if marked or not auto:
        return marked
    bare = [w["text"].strip(".,!?\"'").lower() for w in words]
    cands = [i for i, t in enumerate(bare) if t not in FILLER and len(t) >= 3]
    if not cands:
        return set()
    best = max(cands, key=lambda i: (len(bare[i]), i))
    out = {best}
    if pair and len(words) >= 4:
        for j in (best + 1, best - 1):
            if j in cands and len(bare[j]) >= 4:
                out.add(j)
                break
    return out


DEFAULT_HIGHLIGHT = {"mode": "off", "colors": ["#2ef0c8", "#ffe53b", "#ff3b3b"], "upcoming": "#9a9a9a",
                     "upcoming_opacity": 0.85, "punch_color": "", "emphasis_color": "", "auto_keywords": True,
                     "pair_keywords": True, "wipe": 0.12}


def apply_preset(anim: dict, key: str) -> dict:
    """Animation settings after picking a preset (speed/opacity/motion the user set are kept)."""
    out = dict(DEFAULT_ANIMATION)
    out.update({k: anim[k] for k in ("opacity", "motion") if k in anim})
    out["line_fade"] = out["grow"] = out["spread"] = 0.0
    out.update(PRESETS[key][3])
    out["preset"] = key
    return out


# ---------------------------------------------------------------- keyframes

DIRS = {"up": (0, -1), "down": (0, 1), "left": (1, 0), "right": (-1, 0), "none": (0, 0)}


def _env(kind: str, L: int, m: float, d: tuple[int, int]) -> tuple[dict, dict]:
    """Keys for one character's *in* animation, times 0..~L. Returns (number channels, point channels).
    d = direction the text comes *from* (unit vector, Fusion y up)."""
    dist = 0.06 * m
    off0 = (d[0] * dist, d[1] * dist)  # "up" = starts below (Fusion y points up) and rises
    h = max(1, L // 2)
    fade = [(0, 0.0), (max(1, int(L * 0.6)), 1.0)]
    num: dict[str, list] = {"Opacity1": fade}
    pts: dict[str, list] = {}
    if off0 != (0, 0):
        pts["CharacterOffset"] = [(0, off0), (L, (0.0, 0.0))]
    if kind == "burst":
        num["CharacterSizeX"] = num["CharacterSizeY"] = [(0, 0.0), (L, 1.0)]
    elif kind == "type":
        num["Opacity1"] = [(0, 0.0), (1, 1.0)]
    elif kind == "close":
        num["CharacterSpacing"] = [(0, 1 + 2.5 * m), (int(L * 1.6), 1.0)]
        num["Opacity1"] = [(0, 0.0), (L, 1.0)]
    elif kind == "smear":
        num["CharacterSizeX"] = [(0, 1 + 1.8 * m), (L, 1.0)]
        pts["CharacterOffset"] = [(0, (d[0] * 0.15 * m, d[1] * 0.15 * m)), (L, (0.0, 0.0))]
        num["Opacity1"] = [(0, 0.0), (max(1, L // 3), 1.0)]
    elif kind == "tilt":
        num["CharacterAngleZ"] = [(0, 35.0 * m), (L, 0.0)]
    elif kind == "bounce":
        num["CharacterSizeX"] = num["CharacterSizeY"] = [(0, 0.0), (int(L * 0.55), 1.3), (int(L * 0.8), 0.92),
                                                          (L, 1.0)]
        num["Opacity1"] = [(0, 0.0), (max(1, L // 4), 1.0)]
    elif kind == "slam":  # each pose is held, then cut to the next: squashed, too big, settled
        t = max(1, int(round(L / 3)))
        k = 1 + 0.2 * m
        num["CharacterSizeX"] = [(0, 0.6), (t, 0.6), (t + 1, k), (2 * t, k), (2 * t + 1, 1.0)]
        num["CharacterSizeY"] = [(0, 0.35), (t, 0.35), (t + 1, k), (2 * t, k), (2 * t + 1, 1.0)]
        num["Opacity1"] = [(0, 0.0), (1, 1.0)]
    elif kind == "jolt":  # the letters are there at once; jolt_keys() throws them (and the plates) about
        num["Opacity1"] = [(0, 0.0), (1, 1.0)]
    elif kind == "flip":
        num["CharacterAngleX"] = [(0, 90.0), (L, 0.0)]
        num["Opacity1"] = [(0, 0.0), (max(1, L // 3), 1.0)]
    elif kind == "neon":
        num["Opacity1"] = [(0, 0.0), (h // 2 + 1, 1.0), (h, 0.15), (h + 2, 1.0), (h + 4, 0.35), (L + 2, 1.0)]
    elif kind == "flicker":
        num["Opacity1"] = [(0, 0.0), (2, 0.8), (4, 0.1), (7, 1.0), (9, 0.2), (12, 0.9), (14, 0.4), (L + 10, 1.0)]
    elif kind == "glitch":
        rnd = random.Random(7)
        j = 0.025 * m
        pts["CharacterOffset"] = [(f, (rnd.uniform(-j, j), rnd.uniform(-j / 2, j / 2))) for f in range(0, L, 2)] + \
            [(L, (0.0, 0.0))]
        num["Opacity1"] = [(0, 0.0), (1, 1.0), (3, 0.3), (4, 1.0)]
    elif kind == "glowup":  # the whole word eases in over the "In time", no slam
        num["Opacity1"] = [(0, 0.0), (L, 1.0)]
    elif kind in ("pop", "spoken", "number"):
        num["CharacterSizeX"] = num["CharacterSizeY"] = [(0, 0.6), (int(L * 0.6), 1.1), (L, 1.0)]
        num["Opacity1"] = [(0, 0.0), (max(1, L // 3), 1.0)]
    elif kind == "focus":
        num["CharacterSizeX"] = num["CharacterSizeY"] = [(0, 1.35), (L, 1.0)]
        num["Opacity1"] = [(0, 0.0), (max(1, L // 2), 1.0)]
    return num, pts


def _mirror(keys: list, start: int, length: int, flip_point=None) -> list:
    """The in-keys played backwards from `start` (an out animation)."""
    out = []
    for t, v in reversed(keys):
        if flip_point is not None and isinstance(v, tuple):
            v = flip_point(v)
        out.append((start + (length - t), v))
    return out


def follower_keys(anim: dict, fps: float, dur: int, offsets: list[int], nchars: int,
                  kind: str | None = None) -> dict:
    """Follower settings + keys. `offsets` = frames where the in animation (re)starts (one for most layers,
    one per word for the sliding highlight layer)."""
    kind = kind or anim.get("preset", "rise")
    speed = max(0.1, float(anim.get("speed", 1.0)))
    L = max(2, int(round(fps * 0.3 / speed)))
    m = float(anim.get("motion", 1.0))
    by = anim.get("by", "character")
    delay = float(anim.get("delay", 1.0)) if by == "character" else 0.0
    mode = anim.get("mode", "inout")
    din = DIRS.get(anim.get("dir_in", "up"), (0, 0))
    dout = DIRS.get(anim.get("dir_out", "down"), (0, 0))
    num_in, pts_in = _env(kind, L, m, din)
    want_in, want_out = mode in ("inout", "in"), mode in ("inout", "out")
    num: dict[str, list] = {}
    pts: dict[str, list] = {}
    if want_in:
        for ch, ks in num_in.items():
            num[ch] = [(o + t, v) for o in offsets for t, v in ks]
        for ch, ks in pts_in.items():
            pts[ch] = [(o + t, v) for o in offsets for t, v in ks]
    if kind == "ripple":  # keep bobbing after the in animation
        amp, per = 0.012 * m, max(8, int(fps * 0.8))
        start = (offsets[-1] if offsets else 0) + L
        pts["CharacterOffset"] = (pts.get("CharacterOffset") or [(0, (0.0, -0.06 * m))])[:-1] + \
            [(f, (0.0, amp * math.sin(2 * math.pi * (f - start) / per))) for f in range(start, dur + per, per // 4)]
    if want_out:
        spread = int(delay * max(0, nchars - 1))
        out_kind = kind if kind in ("burst", "close", "smear", "tilt", "bounce", "flip", "pop", "spoken", "number",
                                    "focus") else "rise"
        out_num, _ = _env(out_kind, L, m, (0, 0))
        out_span = max(ks[-1][0] for ks in out_num.values())
        in_end = max((k[-1][0] for k in num.values()), default=0)
        os_ = max(in_end + 1, dur - 1 - out_span - spread)
        for ch, ks in out_num.items():
            num[ch] = num.get(ch, []) + [(os_, ks[-1][1])] + _mirror(ks, os_, ks[-1][0])
        if dout != (0, 0):
            o_end = (-dout[0] * 0.06 * m, -dout[1] * 0.06 * m)
            pts["CharacterOffset"] = pts.get("CharacterOffset", [(0, (0.0, 0.0))]) + \
                [(os_, (0.0, 0.0)), (os_ + L, o_end)]
    if not num and not pts:
        return {}
    order = 1 if anim.get("reverse") else 0
    if kind == "burst":
        order = 2
    elif kind == "glitch":
        order = 5
    return {"order": order, "delay": delay, "ease": anim.get("easing", "smooth"),
            "num": {k: _clean(v) for k, v in num.items()}, "pt": {k: _clean(v) for k, v in pts.items()}}


def _clean(keys: list) -> list:
    """Sorted, one key per frame (later wins), frames as ints, values rounded."""
    d = {}
    for f, v in keys:
        d[int(round(f))] = [round(v[0], 5), round(v[1], 5)] if isinstance(v, tuple) else round(float(v), 5)
    return [[f, d[f]] for f in sorted(d)]


def _steps(values: list[tuple[int, float]]) -> list:
    """Hold each value until the next one (a key one frame before each change)."""
    out = []
    for i, (f, v) in enumerate(values):
        if i and f > 0:
            out.append((f - 1, values[i - 1][1]))
        out.append((f, v))
    return _clean(out)


def _ramps(values: list[tuple[int, float]], length: int) -> list:
    """Like _steps, but each change glides over `length` frames (a quick left-to-right wipe)."""
    out = []
    for i, (f, v) in enumerate(values):
        if i == 0:
            out.append((f, v))
            continue
        nxt = values[i + 1][0] if i + 1 < len(values) else f + length + 1
        r = max(1, min(length, nxt - f - 1))
        out += [(f, values[i - 1][1]), (f + r, v)]
    return _clean(out)


# ---------------------------------------------------------------- recipes

def word_ranges(text: str, words: list[str]) -> list[tuple[int, int]]:
    """Character [start, end) of each word in `text` (the caption text is the words joined by spaces)."""
    out, pos = [], 0
    for w in words:
        i = text.find(w, pos)
        if i < 0:
            i = pos
        out.append((i, i + len(w)))
        pos = i + len(w)
    return out


def recipe(text: str, words: list[dict], dur: int, fps: float, look: dict, index: int = 0) -> dict:
    """Layers for one caption. words: [{"text", "start" (frame from caption start), "punch"}]."""
    anim = {**DEFAULT_ANIMATION, **(look.get("animation") or {})}
    hl = {**DEFAULT_HIGHLIGHT, **(look.get("highlight") or {})}
    font = look.get("font") or {}
    kind = anim.get("preset", "rise")
    if kind == "spoken" and hl["mode"] == "off":
        hl["mode"] = "active"
    n = max(1, len(text))
    if not words:
        words = [{"text": text, "start": 0}]
    rng = word_ranges(text, [w["text"] for w in words])
    starts = [0] + [max(0, int(w["start"])) for w in words[1:]]
    frac = lambda a, b: (max(0.0, (a - 0.25) / n), min(1.0, (b + 0.25) / n))  # noqa: E731
    base = font.get("color", "#ffffff")
    mode = hl["mode"]
    wipe = max(1, int(round(float(hl.get("wipe", 0.12)) * fps)))  # a spoken word brightens over this, no snap
    by = anim.get("by", "character")
    scramble = kind == "decode"
    layers: list[dict] = []

    def fol(offsets, k=None):
        return {} if scramble else follower_keys(anim, fps, dur, offsets, n, k)

    def layer(name, color, start=0.0, end=1.0, f=None, **kw):
        lay = {"name": name, "color": color, "start": start, "end": end, "fol": f or {}}
        if scramble:
            L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
            lay["scramble"] = {"keys": _clean([(0, 1.0), (int(L * 2.5), 0.0)])}
        lay.update(kw)
        layers.append(lay)
        return lay

    if kind == "echo":  # ghost copies under everything
        L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
        for g, dy in ((1, 0.035), (2, -0.035)):
            t1 = int(L * 1.4)
            layer(f"Echo{g}", base, f={"order": 0, "delay": 0.0, "ease": "snappy",
                                       "num": {"Opacity1": _clean([(0, 0.55), (t1, 0.0)])},
                                       "pt": {"CharacterOffset": _clean([(0, (0.0, dy * float(anim.get("motion", 1)))),
                                                                         (t1, (0.0, 0.0))])}})
    cols = [c for c in hl["colors"] if c] or ["#fff000"]
    accent = cols[index % len(cols)]
    keys = pick_keywords(words, bool(hl.get("auto_keywords", True)), bool(hl.get("pair_keywords", True))) \
        if mode == "keywords" else set()
    if mode == "keywords" and hl.get("emphasis_color") and any(w.get("emph") for w in words):
        accent, keys = hl["emphasis_color"], set(range(len(words)))  # "BECAUSE OF YOU?": whole line in red
    dim = mode == "karaoke" or (mode == "keywords" and float(hl.get("upcoming_opacity", 0)) > 0.01)
    if dim:
        layer("Upcoming", hl["upcoming"], f=fol([0]), alpha=float(hl["upcoming_opacity"]), decor=True)
    if by == "word" and len(words) > 1:
        # each whole word fades in as it's spoken (starting a touch early so it's half there on the beat);
        # key words already in their colour
        L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
        lead = int(L * 0.4)
        wcols, _ = word_colors(words, look, index)
        for i, (a, b) in enumerate(rng):
            s, e = frac(a, b)
            layer(f"Word{i + 1}", wcols[i], s, e, fol([max(0, starts[i] - lead) if i else 0]), decor=not dim)
    elif mode in ("karaoke", "keywords"):
        ends = [(starts[i], frac(*rng[i])[1]) for i in range(len(words))]
        layer("Spoken", base, 0.0, _ramps(ends, wipe), fol([0]))
    else:
        layer("Text", base, f=fol([0]), decor=True)
    if hl.get("punch_color"):
        for i, w in enumerate(words):
            if w.get("punch"):
                s, e = frac(*rng[i])
                layer(f"Punch{i + 1}", hl["punch_color"], s, e, fol([starts[i] if by == "word" else 0]))
    if mode == "keywords" and not (by == "word" and len(words) > 1):
        color = accent
        for i in sorted(keys):
            s_, e_ = frac(*rng[i])
            ends = s_ if starts[i] > 0 else e_
            layer(f"Key{i + 1}", color, s_, _ramps([(0, ends), (starts[i], e_)], wipe) if starts[i] > 0 else e_,
                  fol([starts[i] if by == "word" else 0]))
    if mode in ("active", "karaoke") and len(words) >= 1:
        cols = [c for c in hl["colors"] if c] or ["#ffe53b"]
        color = cols[index % len(cols)]
        st = _steps([(starts[i], frac(*rng[i])[0]) for i in range(len(words))])
        en = _steps([(starts[i], frac(*rng[i])[1]) for i in range(len(words))])
        layer("Highlight", color, st, en, fol(starts if by == "word" else [0]))
    if kind == "sweep":
        accent = (hl["colors"] or ["#ffe53b"])[index % max(1, len(hl["colors"]))] or "#ffe53b"
        L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
        f = follower_keys(anim, fps, dur, [0], n, "rise")
        f["num"] = {"Opacity1": _clean([(0, 0.0), (max(1, L // 3), 1.0), (L * 2, 0.0)])}
        f["pt"] = {}
        layer("Sweep", accent, f=f)
    if kind == "number":
        digits = [(i, j) for i, j in rng if any(ch.isdigit() for ch in text[i:j])] or []
        for k, (a, b) in enumerate(digits):
            s, e = frac(a, b)
            L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
            layer(f"Number{k + 1}", (hl["colors"] or [base])[0] or base, s, e, fol([0]),
                  scramble={"keys": _clean([(0, 1.0), (L * 3, 0.0)]), "chars": "0123456789"})
    if kind == "underline":
        pick = next((i for i, w in enumerate(words) if w.get("punch")), None)
        if pick is None:
            pick = max(range(len(words)), key=lambda i: rng[i][1] - rng[i][0])
        a, b = rng[pick]
        s, e = frac(a, b)
        L = max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1))))))
        t0 = starts[pick] + L
        layer("Underline", (hl["colors"] or ["#ffe53b"])[0] or "#ffe53b", s, _clean([(0, s), (t0, s), (t0 + L, e)]),
              {}, fill=0.0, bar=True)
    fade = float(anim.get("line_fade", 0.0) or 0.0)
    spread = float(anim.get("spread", 0.0) or 0.0)
    end = max(1, dur - 1)
    for lay in layers:
        if lay.get("scramble"):
            continue
        f = lay.setdefault("fol", {})
        if not f:
            f.update({"order": 0, "delay": 0.0, "ease": "smooth", "num": {}, "pt": {}})
        num = f.setdefault("num", {})
        # Resolve won't take keyframes on a layer's Blend from a script, so timed opacity lives in the
        # Follower (which does animate): the whole line fades out together at the end.
        if fade > 0:
            k = max(1, int(round(fade * fps)))
            op = [list(x) for x in num.get("Opacity1", [[0, 1.0]])]
            in_end = op[-1][0] if op else 0
            hold = max(0, end - k, min(in_end, end - 2))  # never cut a word's fade-in short
            kept = [(t, v) for t, v in op if t < hold]
            num["Opacity1"] = _clean(kept + [(hold, value_at(op, hold)), (end, 0.0)])
        if spread > 0:  # letters drift apart very slightly
            num["CharacterSpacing"] = _clean([(0, 1.0), (end, 1.0 + spread)])
    drift = line_size(anim, end, fps)
    return {"text": text, "layers": layers, "drift": drift,
            "blur": _clean([(0, 18.0 * float(anim.get("motion", 1))),
                            (max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1)))))), 0.0)])
            if kind == "focus" else None}


# ---------------------------------------------------------------- single Text+ build

# Presets that only work as a stack of layers (ghost copies, a separate bar, scrambled text).
LAYER_ONLY = {"echo", "sweep", "number", "underline", "decode"}

# Every "Advanced" setting, with its default. Kits store these under look["advanced"].
DEFAULT_ADVANCED = {
    "build": "single",        # single = one Text+ per caption; layered = the old stack of Text+ layers
    "x_offset": 0.0,          # nudge left/right, fraction of the frame width
    "wrap": 0.0,              # 0 = never wrap; else wrap lines at this fraction of the frame width
    "lead": 0.4,              # a word starts its entrance this fraction of its In time before it's said
    "custom_in": False,       # use my own word entrance (below) instead of the preset's
    "in_opacity": 0.0, "in_size": 1.0, "in_x": 0.0, "in_y": 0.0, "in_angle": 0.0, "overshoot": 0.0,
    "box": {"on": False, "color": "#000000", "opacity": 0.6, "pad_x": 0.25, "pad_y": 0.15, "round": 0.3,
            "per_word": False, "plates": []},   # plates: hard copies of the box, like "plates" below (up to 2)
    # Print effects, as on a badly registered comic page. A plate is a hard-edged copy of the letters behind them:
    # {"color", "x", "y"}, moved by that fraction of the Text+ Size (+ = right / up). Up to 2.
    "plates": [],
    "tilt": 0.0,              # degrees the whole line leans; every other caption leans the other way
    "flash": "",              # a key word swaps to this colour for 2 film frames just after it lands
    "stroke_softness": 0.0,   # 0..1, soft outline edge
    "shadow_color": "#000000",
    "glow_threshold": 0.0,    # 0 = everything glows; higher = only the brightest parts
    "fade_node": True,        # line fade-out on its own node (full length, never cut short) vs in the Follower
    "fusion": "",             # raw Fusion inputs, one "Tool.Input = value" per line (see parse_overrides)
}

OVERRIDE_TARGETS = {"text": "Template", "template": "Template", "follower": "Follower", "glow": "Glow",
                    "grow": "Grow", "blur": "Blur", "shake": "Shake", "fade": "Fade"}
_OVR_RE = None


def parse_overrides(src: str) -> tuple[list[list], list[str]]:
    """Raw Fusion inputs typed by the user, one per line:
        Enabled4 = 1                (no tool name = the caption's Text+)
        Glow.Gain = 2.5
        Text.Center = {0.5, 0.3}
        Text.Font = "Inter"
    Returns ([[tool, input, value], ...], [error messages])."""
    import re
    global _OVR_RE
    if _OVR_RE is None:
        _OVR_RE = re.compile(r"^(?:([A-Za-z]+)\.)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")
    out, errs = [], []
    for n, raw in enumerate((src or "").splitlines(), 1):
        line = raw.split("--", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        m = _OVR_RE.match(line)
        if not m:
            errs.append(f"line {n}: write it as  Input = value  or  Tool.Input = value")
            continue
        tool = OVERRIDE_TARGETS.get((m.group(1) or "text").lower())
        if not tool:
            errs.append(f"line {n}: unknown tool \"{m.group(1)}\" (use Text, Follower, Glow, Grow, Blur, Shake or Fade)")
            continue
        v = m.group(3)
        val = None
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            val = v[1:-1]
        elif v.lower() in ("true", "on", "yes"):
            val = 1
        elif v.lower() in ("false", "off", "no"):
            val = 0
        elif v.startswith("{") and v.endswith("}"):
            try:
                parts = [float(x) for x in v[1:-1].split(",")]
                if len(parts) == 2:
                    val = parts
            except ValueError:
                pass
        else:
            try:
                val = float(v)
                if val.is_integer() and "." not in v:
                    val = int(val)
            except ValueError:
                pass
        if val is None:
            errs.append(f"line {n}: value must be a number, \"text\", or {{x, y}}")
            continue
        out.append([tool, m.group(2), val])
    return out, errs


def line_size(anim: dict, end: int, fps: float) -> dict | None:
    """Whole-line size over the caption: starts at `grow_from`, reaches 1 + `grow` after `grow_time` seconds
    (0 = it takes the whole caption, slowly). None when the size never changes."""
    grow = float(anim.get("grow", 0.0) or 0.0)
    start = float(anim.get("grow_from", 1.0) or 1.0)
    if grow <= 0 and abs(start - 1.0) < 1e-4:
        return None
    t = float(anim.get("grow_time", 0.0) or 0.0)
    at = end if t <= 0 else max(1, min(end, int(round(t * fps))))
    keys = [(0, start), (at, 1.0 + grow)] + ([(end, 1.0 + grow)] if at < end else [])
    return {"size": _clean(keys), "ease": "linear" if t <= 0 else "smooth"}


def needs_layers(look: dict) -> bool:
    adv = look.get("advanced") or {}
    return adv.get("build") == "layered" or (look.get("animation") or {}).get("preset") in LAYER_ONLY


def _in_time(anim: dict, fps: float) -> int:
    return max(2, int(round(fps * 0.3 / max(0.1, float(anim.get("speed", 1.0))))))


def custom_env(adv: dict, L: int) -> tuple[dict, dict]:
    """The user's own word entrance: start state -> normal over L frames."""
    num: dict[str, list] = {"Opacity1": [(0, float(adv.get("in_opacity", 0.0))), (L, 1.0)]}
    pts: dict[str, list] = {}
    size = float(adv.get("in_size", 1.0))
    over = float(adv.get("overshoot", 0.0))
    if abs(size - 1.0) > 1e-4 or over > 1e-4:
        ks = [(0, size)] + ([(int(L * 0.65), 1.0 + over)] if over > 1e-4 else []) + [(L, 1.0)]
        num["CharacterSizeX"] = num["CharacterSizeY"] = ks
    if abs(float(adv.get("in_angle", 0.0))) > 1e-4:
        num["CharacterAngleZ"] = [(0, float(adv["in_angle"])), (L, 0.0)]
    x, y = float(adv.get("in_x", 0.0)), float(adv.get("in_y", 0.0))
    if abs(x) > 1e-5 or abs(y) > 1e-5:
        pts["CharacterOffset"] = [(0, (x, y)), (L, (0.0, 0.0))]
    return num, pts


MAX_PLATES = 2
DEFAULT_PLATES = [{"color": "#ff2d8a", "x": -0.06, "y": -0.03}, {"color": "#1f6bff", "x": 0.06, "y": 0.027}]
DEFAULT_BOX_PLATES = [{"color": "#070205", "x": -0.09, "y": -0.09}]
FILM_FRAME = 1 / 24  # comic timing is counted in film frames, whatever the timeline's rate


def _ticks(n: float, fps: float) -> int:
    return max(1, int(round(n * FILM_FRAME * fps)))


def clean_plates(plates) -> list[dict]:
    """The usable plates of a look (it can be hand-written JSON): at most MAX_PLATES, numbers where needed."""
    out = []
    for p in plates if isinstance(plates, list) else []:
        try:
            out.append({"color": str(p["color"]), "x": float(p.get("x", 0.0)), "y": float(p.get("y", 0.0))})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out[:MAX_PLATES]


def plate_distance(plates: list[dict]) -> float:
    return max((math.hypot(p["x"], p["y"]) for p in plates), default=0.0)


def scale_plates(plates: list[dict], distance: float) -> None:
    """Move plates in or out along their own directions, so the furthest sits `distance` away."""
    distance = max(0.001, distance)  # never quite 0: that would forget which way each one goes
    now = plate_distance(plates)
    if now <= 0:
        for p, d in zip(plates, DEFAULT_PLATES):
            p["x"], p["y"] = d["x"], d["y"]
        now = plate_distance(plates)
    for p in plates:
        p["x"], p["y"] = round(p["x"] * distance / now, 5), round(p["y"] * distance / now, 5)


def jolt_keys(home: tuple[float, float], amp: float, fps: float, dur: int, seed: int) -> list:
    """Point keys that throw something off `home` in hard steps: a tear for 6 film frames at the start, then one
    short slip about half a second later (if the caption is long enough)."""
    rnd = random.Random(seed)
    off = lambda k: (home[0] + rnd.uniform(-amp, amp) * k, home[1] + rnd.uniform(-amp, amp) * 0.35 * k)  # noqa: E731
    steps = [(0, off(1.0)), (_ticks(2, fps), off(0.7)), (_ticks(4, fps), off(0.4)), (_ticks(6, fps), home)]
    slip, back = _ticks(14, fps), _ticks(16, fps)
    if back < dur - 2:
        steps += [(slip, off(0.8)), (back, home)]
    keys = []
    for i, (f, v) in enumerate(steps):  # hold each step until the frame before the next
        if i and f - 1 > steps[i - 1][0]:
            keys.append((f - 1, steps[i - 1][1]))
        keys.append((f, v))
    return keys


def _squeeze(keys: list, start: int, length: int) -> list:
    """The in-keys played backwards from `start`, fitted into `length` frames (an out animation)."""
    span = max(1, keys[-1][0])
    k = max(1, length) / span
    return [(start + int(round((span - t) * k)), v) for t, v in reversed(keys)]


def word_colors(words: list[dict], look: dict, index: int) -> tuple[list[str], dict]:
    """Static colour of each word (key words, ?/! lines, PUNCH) + highlight settings."""
    hl = {**DEFAULT_HIGHLIGHT, **(look.get("highlight") or {})}
    base = (look.get("font") or {}).get("color", "#ffffff")
    cols = [c for c in hl["colors"] if c] or ["#fff000"]
    accent = cols[index % len(cols)]
    out = [base] * len(words)
    if hl["mode"] == "keywords":
        keys = pick_keywords(words, bool(hl.get("auto_keywords", True)), bool(hl.get("pair_keywords", True)))
        if hl.get("emphasis_color") and any(w.get("emph") for w in words):
            accent, keys = hl["emphasis_color"], set(range(len(words)))
        for i in keys:
            out[i] = accent
    if hl.get("punch_color"):
        for i, w in enumerate(words):
            if w.get("punch"):
                out[i] = hl["punch_color"]
    for i, w in enumerate(words):  # colours picked by hand in the caption list win
        c = w.get("color")
        if c is not None:
            out[i] = c or base
    return out, hl


def spec(text: str, words: list[dict], dur: int, fps: float, look: dict, index: int = 0) -> dict:
    """Everything the Resolve script needs to build ONE Text+ caption (see the module doc).
    words: [{"text", "start" (frame from caption start), "punch", "emph"}]."""
    anim = {**DEFAULT_ANIMATION, **(look.get("animation") or {})}
    adv = {**DEFAULT_ADVANCED, **(look.get("advanced") or {})}
    kind = anim.get("preset", "rise")
    n = max(1, len(text))
    if not words:
        words = [{"text": text, "start": 0}]
    rng = word_ranges(text, [w["text"] for w in words])
    starts = [0] + [max(0, int(w["start"])) for w in words[1:]]
    L = _in_time(anim, fps)
    m = float(anim.get("motion", 1.0))
    by, mode = anim.get("by", "character"), anim.get("mode", "inout")
    cols, hl = word_colors(words, look, index)
    hmode = hl["mode"]
    if kind == "spoken" and hmode == "off":
        hmode = "active"
    up = float(hl.get("upcoming_opacity", 0.0))
    dim = hmode == "karaoke" or (hmode == "keywords" and up > 0.01)
    per_word = (by == "word" or dim) and len(words) > 1
    end = max(1, dur - 1)

    # --- when each letter starts: word delays (manual curve), or the Follower's own order + delay
    order, delay, delays = 0, 0.0, None
    if per_word:
        lead = int(round(L * float(adv.get("lead", 0.4))))
        reveal, prev = [], 0
        for i in range(len(words)):
            r = 0 if i == 0 else max(prev, starts[i] - lead, 0)
            reveal.append(r)
            prev = r
        delays = [[rng[i][0], reveal[i]] for i in range(len(words))]
        order = 6
        last_start = reveal[-1]
    elif by == "character":
        delay = float(anim.get("delay", 1.0))
        order = 1 if anim.get("reverse") else 0
        if kind == "burst":
            order = 2
        elif kind == "glitch":
            order = 5
        last_start = int(math.ceil(delay * (n - 1)))
    else:
        last_start = 0

    # --- the entrance every letter plays (relative to its own start)
    if adv.get("custom_in"):
        num_in, pts_in = custom_env(adv, L)
    else:
        din = DIRS.get(anim.get("dir_in", "up"), (0, 0))
        num_in, pts_in = _env(kind, L, m, din)
    want_in, want_out = mode in ("inout", "in"), mode in ("inout", "out")
    if not want_in:  # "Out only": letters just appear (words still on their beat)
        num_in, pts_in = ({"Opacity1": [(0, 0.0), (1, 1.0)]} if per_word else {}), {}
    if dim and "Opacity1" in num_in:  # words not said yet sit at the upcoming opacity instead of 0
        num_in["Opacity1"] = [(t, up + (1 - up) * v) for t, v in num_in["Opacity1"]]
    elif dim:
        num_in["Opacity1"] = [(0, up), (L, 1.0)]
    num = {k: list(v) for k, v in num_in.items()}
    pts = {k: list(v) for k, v in pts_in.items()}
    in_end = max([ks[-1][0] for ks in list(num.values()) + list(pts.values())] or [0])
    if kind == "ripple":  # keep bobbing after the entrance
        amp, per = 0.012 * m, max(8, int(fps * 0.8))
        base = pts.get("CharacterOffset") or [(0, (0.0, -0.06 * m))]
        pts["CharacterOffset"] = base[:-1] + [(f, (0.0, amp * math.sin(2 * math.pi * (f - in_end) / per)))
                                             for f in range(in_end, dur, max(1, per // 4))]

    if kind == "jolt" and want_in and not adv.get("custom_in"):
        pts["CharacterOffset"] = jolt_keys((0.0, 0.0), 0.012 * m, fps, dur, 11 + index)
    # --- the exit: the whole line leaves together (Follower order switches to "all at once")
    fade_k = int(round(float(anim.get("line_fade", 0.0) or 0.0) * fps))
    fade_keys = None
    if fade_k and adv.get("fade_node", True):
        # a node at the end of the chain fades the whole line (glow too) over the full fade time, however late
        # the last word was said; the Follower is left with the entrance (and a moving exit, if any)
        k = min(fade_k, max(2, end // 2))
        fade_keys = _clean([(0, 1.0), (end - k, 1.0), (end, 0.0)])
        fade_k = 0
    out_num, out_span = {}, 0
    if want_out:
        out_kind = kind if kind in ("burst", "close", "smear", "tilt", "bounce", "flip", "pop", "spoken",
                                    "number", "focus") else "rise"
        out_num, _ = _env(out_kind, L, m, (0, 0))
        out_span = max(ks[-1][0] for ks in out_num.values())
    out_len = max(out_span, fade_k)
    together = per_word or fade_k > 0 or by != "character"
    switch = None
    if out_len:
        if together:
            os_ = max(end - out_len, min(last_start + in_end, end - 2))
        else:  # letters leave one after another, like they came in
            os_ = max(in_end + 1, end - out_span - last_start)
        os_ = max(0, min(os_, end - 1))
        room = max(1, end - os_)
        for ch, ks in out_num.items():
            hold = ks[-1][1]
            num[ch] = [k for k in num.get(ch, [(0, hold)]) if k[0] < os_] + [(os_, hold)] + \
                _squeeze(ks, os_, min(out_span, room))
        dout = DIRS.get(anim.get("dir_out", "down"), (0, 0)) if want_out else (0, 0)
        if dout != (0, 0):
            o_end = (-dout[0] * 0.06 * m, -dout[1] * 0.06 * m)
            pts["CharacterOffset"] = [k for k in pts.get("CharacterOffset", [(0, (0.0, 0.0))]) if k[0] < os_] + \
                [(os_, (0.0, 0.0)), (os_ + min(L, room), o_end)]
        if fade_k:
            op = num.get("Opacity1", [(0, 1.0)])
            num["Opacity1"] = [k for k in op if k[0] < os_] + [(os_, 1.0), (end, 0.0)]
        if together and (order != 0 or delay > 0):
            switch = os_
    if not per_word and delay == 0 and float(anim.get("spread", 0.0) or 0.0) > 0:
        num["CharacterSpacing"] = [(0, 1.0), (end, 1.0 + float(anim["spread"]))]

    # --- colours (Character Level Styling): static runs, or keys when the spoken word lights up
    runs = lambda cs: [[rng[i][0], rng[i][1] - 1, c] for i, c in enumerate(cs)]  # noqa: E731
    base = (look.get("font") or {}).get("color", "#ffffff")
    colors = [r for r in runs(cols) if r[2].lower() != base.lower()]
    color_keys = None
    if hmode in ("active", "karaoke"):
        pal = [c for c in hl["colors"] if c] or ["#ffe53b"]
        active = pal[index % len(pal)]
        color_keys = []
        for j in range(len(words)):
            state = [active if i == j else (hl["upcoming"] if hmode == "karaoke" and i > j else cols[i])
                     for i in range(len(words))]
            color_keys.append([starts[j], runs(state)])
    elif adv.get("flash") and colors:  # key words blink to the flash colour once they've landed
        hot = [i for i, c in enumerate(cols) if c.lower() != base.lower()]
        on, off = in_end + 1, in_end + 1 + _ticks(2, fps)
        at = [reveal[i] if per_word else 0 for i in hot]
        color_keys = [[0, runs(cols)]]
        for f in sorted({a + d for a in at for d in (on, off)}):
            now = {i for i, a in zip(hot, at) if a + on <= f < a + off}
            color_keys.append([f, runs([adv["flash"] if i in now else c for i, c in enumerate(cols)])])

    # --- print effects: plates behind the letters and the box, and the lean of the line
    def plates(src, seed):
        out = []
        for i, p in enumerate(clean_plates(src)):
            home = (p["x"], p["y"])
            keys = jolt_keys(home, 0.45 * m, fps, dur, seed + i + 7 * index) if kind == "jolt" and want_in else None
            out.append({"color": p["color"], "offset": list(home), "keys": _clean(keys) if keys else None})
        return out

    tilt = float(adv.get("tilt", 0.0) or 0.0) * (-1 if index % 2 else 1)

    return {
        "build": "single", "text": text, "order": order, "delay": delay, "delays": delays, "switch": switch,
        "fol": {"ease": anim.get("easing", "smooth"), "num": {k: _clean(v) for k, v in num.items()},
                "pt": {k: _clean(v) for k, v in pts.items()}},
        "colors": colors, "color_keys": color_keys,
        "plates": plates(adv.get("plates"), 23), "box_plates": plates((adv.get("box") or {}).get("plates"), 41),
        "tilt": tilt, "drift": line_size(anim, end, fps), "fade": fade_keys,
        "blur": _clean([(0, 18.0 * m), (L, 0.0)]) if kind == "focus" else None,
        "words": [{"text": w["text"], "i0": rng[i][0], "i1": rng[i][1], "start": starts[i]}
                  for i, w in enumerate(words)],
    }


def spec_char_state(sp: dict, i: int, f: float) -> dict:
    """Follower values for character i at frame f, as Fusion evaluates a single-build caption."""
    st = {"Opacity1": 1.0, "CharacterSizeX": 1.0, "CharacterSizeY": 1.0, "CharacterAngleZ": 0.0,
          "CharacterAngleX": 0.0, "CharacterSpacing": 1.0, "CharacterOffset": [0.0, 0.0]}
    fol = sp.get("fol") or {}
    if sp.get("switch") is not None and f >= sp["switch"]:
        d = 0.0
    elif sp.get("delays"):
        d = 0.0
        for idx, frame in sp["delays"]:
            if i >= idx:
                d = frame
    else:
        d = char_order(len(sp["text"]), sp.get("order", 0))[i] * float(sp.get("delay", 0.0))
    lf = f - d
    for ch, ks in fol.get("num", {}).items():
        st[ch] = value_at(ks, lf, fol.get("ease", "smooth"))
    for ch, ks in fol.get("pt", {}).items():
        st[ch] = value_at(ks, lf, fol.get("ease", "smooth"))
    return st


def spec_char_color(sp: dict, i: int, f: float, base: str) -> str:
    runs = sp.get("colors") or []
    if sp.get("color_keys"):
        runs = sp["color_keys"][0][1]
        for frame, r in sp["color_keys"]:
            if f >= frame:
                runs = r
    for a, b, c in runs:
        if a <= i <= b:
            return c
    return base


def normalize_look(look: dict) -> dict:
    """Fill keys missing from older kits (nested dicts too)."""
    from .store import DEFAULT_LOOK

    def fill(cur: dict, default: dict):
        for k, v in default.items():
            if k not in cur:
                cur[k] = copy.deepcopy(v)
            elif isinstance(v, dict) and isinstance(cur[k], dict):
                fill(cur[k], v)

    out = copy.deepcopy(look or {})
    for part, default in DEFAULT_LOOK.items():
        if isinstance(default, dict):
            cur = out.setdefault(part, {})
            if not isinstance(cur, dict):
                cur = out[part] = {}
            fill(cur, default)
    a = out["animation"]
    if "stretch" in a:  # v2.1 had one "stretch" for both; far too strong in Resolve -> keep it tiny
        st = float(a.pop("stretch") or 0)
        if st and "grow" not in (look or {}).get("animation", {}):
            a["grow"], a["spread"] = min(st, 0.02), 0.0
    if "distance" in out["animation"] and "motion" not in (look or {}).get("animation", {}):
        out["animation"]["motion"] = out["animation"].pop("distance")
    out["animation"].pop("distance", None)
    return out


# ---------------------------------------------------------------- evaluation (preview)

EASES = {
    "smooth": lambda t: t * t * (3 - 2 * t),
    "linear": lambda t: t,
    "snappy": lambda t: 1 - (1 - t) ** 3,
    "slow": lambda t: t * t,
}


def value_at(keys, f: float, ease: str = "linear"):
    """Value of a key list at frame f (holds the ends, eases between keys)."""
    if isinstance(keys, (int, float)):
        return keys
    if not keys:
        return None
    if f <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= f <= f1:
            t = 0.0 if f1 == f0 else (f - f0) / (f1 - f0)
            t = EASES.get(ease, EASES["linear"])(t)
            if isinstance(v0, list):
                return [v0[0] + (v1[0] - v0[0]) * t, v0[1] + (v1[1] - v0[1]) * t]
            return v0 + (v1 - v0) * t
    return keys[-1][1]


def char_order(n: int, order: int, seed: int = 3) -> list[int]:
    """Position in the Follower sequence of each character index."""
    idx = list(range(n))
    if order == 1:
        return [n - 1 - i for i in idx]
    if order == 2:
        mid = (n - 1) / 2
        return [int(abs(i - mid)) for i in idx]
    if order == 3:
        mid = (n - 1) / 2
        return [int(mid - abs(i - mid)) for i in idx]
    if order in (4, 5):
        r = list(range(n))
        random.Random(seed).shuffle(r)
        return r
    return idx


def char_state(fol: dict, i: int, n: int, f: float) -> dict:
    """Follower values for character i at frame f."""
    st = {"Opacity1": 1.0, "CharacterSizeX": 1.0, "CharacterSizeY": 1.0, "CharacterAngleZ": 0.0,
          "CharacterAngleX": 0.0, "CharacterSpacing": 1.0, "CharacterOffset": [0.0, 0.0]}
    if not fol:
        return st
    pos = char_order(n, fol.get("order", 0))[i]
    lf = f - pos * float(fol.get("delay", 0))
    ease = fol.get("ease", "smooth")
    for ch, ks in fol.get("num", {}).items():
        st[ch] = value_at(ks, lf, ease)
    for ch, ks in fol.get("pt", {}).items():
        st[ch] = value_at(ks, lf, ease)
    return st
