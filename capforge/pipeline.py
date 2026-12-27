"""Glue between Resolve (via generated Lua scripts), the audio, the engines and the caption model."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from . import audio, config, fonts, resolve_link as link
from .captions import CaptionDoc, Style, apply_fixes, caption_text, group_words, timed
from .engines import transcribe
from .store import Project


class Step:
    """What the UI shows while waiting for the user to click a script in Resolve."""

    def __init__(self, action: str):
        self.action = action
        self.menu = link.MENU[action]


def get_audio(progress, cancel) -> tuple[dict, str]:
    """Read In/Out and the clips under it in Resolve, then mix the clips' source audio."""
    info = run_script("get_audio", None, progress, cancel)
    segs = info.get("segments") or []
    skipped = sorted(set(info.get("skipped") or []))
    if skipped:  # captioning only the rest would silently miss that speech
        raise link.LinkError(
            f"CapForge can't read the audio of {', '.join(skipped)} between In and Out (Resolve gives no file "
            "or timeline for it). Right-click it › Decompose in Place, or turn off its audio track, and try again.")
    if not segs:
        raise link.LinkError("No audio clips with a file on disk were found between In and Out "
                             "(or their audio tracks are disabled).")
    progress("Reading the clips' audio…", 0.03)
    out = config.CACHE / f"source_{info['timeline_id'][:8]}.wav"
    assemble(segs, (info["mark_out"] - info["mark_in"]) / info["fps"], out)
    return info, str(out)


def assemble(segments: list[dict], duration: float, out: Path) -> Path:
    """Mix the clips' source audio into one 16 kHz mono file laid out like the timeline."""
    total = np.zeros(int(duration * audio.SR) + 1, np.float32)
    for s in segments:
        rec_start = max(0.0, s["rec_start"])
        skip = rec_start - s["rec_start"]  # clip starts before In
        length = min(s["rec_end"], duration) - rec_start
        if length <= 0:
            continue
        pcm = audio.load_pcm(s["path"], s["src_start"] + skip, length)
        if len(pcm) < (length - 1.0) * audio.SR:
            got = len(pcm) / audio.SR
            raise link.LinkError(
                f"Only {got:.0f}s of the {length:.0f}s needed could be read from {Path(s['path']).name} "
                f"(starting {s['src_start'] + skip:.1f}s into the file; Resolve reported {s.get('src_raw')}, "
                f"start TC {s.get('start_tc')}). Send this message to get it fixed.")
        a = int(rec_start * audio.SR)
        total[a:a + len(pcm)] += pcm[: len(total) - a]
    peak = float(np.max(np.abs(total))) or 1.0
    if peak > 1.0:
        total /= peak
    config.ensure_dirs()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(audio.SR),
                    "-ac", "1", "-i", "-", str(out)], input=total.tobytes(), check=True)
    return out


def generate(settings: dict, style: Style, progress, cancel=lambda: False) -> Project:
    info, wav = get_audio(progress, cancel)
    lang, engine = settings["language"], settings["engine"]
    words = transcribe(engine, wav, lang, settings.get("glossary") or [],
                       lambda m, f: progress(m, 0.1 + 0.9 * f))
    if not words:
        raise link.LinkError("No speech found between In and Out.")
    proj = Project.load(info["timeline_id"]) or Project(info["timeline_id"])
    fixes = proj.doc.fixes if settings.get("learn_fixes", True) else {}
    words = apply_fixes(words, fixes)
    proj.timeline_name = info["timeline"]
    proj.fps = info["fps"]
    proj.mark_in, proj.mark_out = info["mark_in"], info["mark_out"]
    if isinstance(info.get("start_frame"), (int, float)):
        proj.timeline_start = int(info["start_frame"])
    proj.language, proj.engine = lang, engine
    proj.raw_words = words
    proj.style = style
    proj.doc = CaptionDoc(group_words(words, style))
    proj.doc.fixes = fixes
    proj.placed = False
    proj.save()
    progress("Done", 1.0)
    return proj


def word_colors_of(proj: Project, look: dict, i: int) -> list[tuple[str, str, bool]]:
    """(word as shown, colour it gets, picked by hand?) for caption i with this kit, like placing would."""
    from .motion import normalize_look, word_colors
    look = normalize_look(look)
    c = proj.doc.caps[i]
    text = caption_text(c, proj.style)
    if look["font"].get("caps"):
        text = text.upper()
    toks = text.split(" ")
    if len(toks) != len(c.words):
        return [(t, look["font"].get("color", "#ffffff"), False) for t in toks]
    emph = bool(c.words) and c.words[-1].text.rstrip().endswith(("?", "!"))
    words = [{"text": t, "punch": bool(w.punch), "emph": emph, "color": w.color} for w, t in zip(c.words, toks)]
    cols, _ = word_colors(words, look, i)
    return [(t, col, w.color is not None) for t, col, w in zip(toks, cols, c.words)]


def style_payload(proj: Project, look: dict) -> dict:
    """The kit settings the Lua side reads (everything except per-caption timing)."""
    from .motion import parse_overrides
    adv = look["advanced"]
    overrides, _errs = parse_overrides(adv.get("fusion", ""))
    font = look["font"]
    return {"font": font, "font_file": fonts.for_resolve(font.get("family", ""), font.get("style", "")),
            "effects": look["effects"], "position": proj.position,
            "y_offset": float(look["font"].get("y_offset", 0.0)),
            "motion_blur": float(look["animation"].get("motion_blur", 0.0)),
            "opacity": float(look["animation"].get("opacity", 1.0)),
            "advanced": {"x_offset": float(adv.get("x_offset", 0.0)), "wrap": float(adv.get("wrap", 0.0)),
                         "box": adv.get("box") or {}, "stroke_softness": float(adv.get("stroke_softness", 0.0)),
                         "shadow_color": adv.get("shadow_color", "#000000"),
                         "glow_threshold": float(adv.get("glow_threshold", 0.0)), "overrides": overrides}}


def placement_payload(proj: Project, look: dict) -> dict:
    from .motion import needs_layers, normalize_look, recipe, spec
    look = normalize_look(look)
    # a caption the next one follows straight on cuts to it: fading out first would blink the screen empty
    cut_look = {**look, "animation": {**look["animation"], "line_fade": 0.0}}
    layered = needs_layers(look)
    fps, base = proj.fps, proj.mark_in
    caps_on = bool(look["font"].get("caps"))
    caps = []
    placed_map = []
    rows = timed(proj.doc.caps, proj.style)
    for i, (s, e, c) in enumerate(rows):
        text = caption_text(c, proj.style)
        if not text:
            continue
        if caps_on:
            text = text.upper()
        sf, ef = base + round(s * fps), base + round(e * fps)
        followed = False
        if i + 1 < len(rows):
            nxt = base + round(rows[i + 1][0] * fps)
            ef = min(ef, nxt)
            followed = nxt - ef <= 1
        elif proj.mark_out:
            ef = min(ef, proj.mark_out)  # the last caption's hold never runs past Out
        if ef - sf < 2:
            ef = sf + 2
        if caps and sf < caps[-1]["end_frame"]:
            sf = caps[-1]["end_frame"]
            ef = max(ef, sf + 2)
        toks = text.split(" ")
        emph = bool(c.words) and c.words[-1].text.rstrip().endswith(("?", "!"))  # from the raw words
        words = [{"text": t, "start": base + round(w.start * fps) - sf, "punch": bool(w.punch), "emph": emph,
                  "color": w.color}
                 for w, t in zip(c.words, toks)] if len(toks) == len(c.words) else []
        cap = {"text": text, "start_frame": sf, "end_frame": ef, "index": len(caps)}
        lk = cut_look if followed else look
        if layered:
            cap["recipe"] = recipe(text, words, ef - sf, fps, lk, len(caps))
        else:
            cap["spec"] = spec(text, words, ef - sf, fps, lk, len(caps))
        caps.append(cap)
        placed_map.append({"doc": i, "text": text, "start": sf, "end": ef, "caps": caps_on})
    return {"captions": caps, "style": style_payload(proj, look), "timeline_id": proj.timeline_id,
            "timeline_name": proj.timeline_name, "placed_map": placed_map}


WORKING = {"get_audio": "Reading the timeline in Resolve…", "place": "Placing captions in Resolve…",
           "clear": "Removing captions in Resolve…", "grab": "Reading the caption in Resolve…",
           "edits": "Reading your edits in Resolve…", "frame": "Getting the frame from Resolve…",
           "layout_probe": "Finding the clips in Resolve…", "layout_apply": "Building the layout in Resolve…",
           "layout_grab": "Reading the layout in Resolve…"}


def run_script(action: str, data: dict | None, progress, cancel) -> dict:
    """Do `action` in Resolve through 'CapForge 0 - Connect'. If it isn't running: wait for the user to start
    it, or (only with the step scripts turned on in Settings) write the numbered script and wait for a click."""
    state = link.bridge_state()
    if state == "outdated":  # CapForge's Resolve code changed since Connect was started: start it again
        progress(f"WAITING:{link.MENU['bridge']}", 0.0)
        link.wait_for_bridge(cancel)
    elif state != "ok":
        if action not in link.SCRIPT_NAMES or not link.step_scripts_installed():
            # Connect isn't running (e.g. Resolve was restarted): ask for it, then carry on by itself
            progress(f"WAITING:{link.MENU['bridge']}", 0.0)
            link.wait_for_bridge(cancel)
        else:
            offset = link.log_offset()
            nonce = link.write_script(action, data=data)
            progress(f"WAITING:{link.MENU[action]}", 0.0)
            return link.wait_result(nonce, offset, cancel)
    progress(WORKING.get(action, "Working in Resolve…"), 0.0)
    res = link.bridge_call(action, data, cancel=cancel)
    try:  # keep the last reply of each kind for troubleshooting (warnings etc.)
        (link.BRIDGE_DIR / f"last_{action}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    except (OSError, TypeError, ValueError):
        pass
    return link.check_result(res)


def jump_to(frame: int) -> bool:
    """Move Resolve's playhead (only when Connect is running). Returns False if it isn't."""
    if not link.bridge_alive(timeout=0.8):
        return False
    try:
        link.check_result(link.bridge_call("jump", {"frame": int(frame)}, timeout=5))
        return True
    except link.LinkError:
        return False


def place(proj: Project, look: dict, progress, cancel=lambda: False, reuse: bool = False) -> dict:
    payload = placement_payload(proj, look)
    placed_map = payload.pop("placed_map")
    payload["reuse"] = bool(reuse)
    res = run_script("place", payload, progress, cancel)
    proj.placed = True
    proj.placed_map = placed_map
    proj.save()
    return res


def apply_edits(proj: Project, items: list[dict]) -> dict:
    """Bring changes made to the placed captions in Resolve back into the caption list:
    edited text (kept per word where it can be), clips moved or trimmed (word times follow), and
    deleted clips. Captions changed in CapForge since they were placed are left alone (`skipped`)."""
    from .captions import caption_text
    doc, fps = proj.doc, proj.fps or 24.0
    by_index = {it["index"]: it for it in items if isinstance(it.get("index"), int)}
    out = {"edited": 0, "moved": 0, "removed": 0, "skipped": 0, "foreign": len(items) - len(by_index)}
    deletions = []
    for k, m in enumerate(proj.placed_map):
        di = m.get("doc", -1)
        if not 0 <= di < len(doc.caps):
            out["skipped"] += 1
            continue
        shown = caption_text(doc.caps[di], proj.style)
        if shown.upper() != str(m.get("text", "")).upper():
            out["skipped"] += 1  # edited in CapForge after placing: CapForge's version wins
            continue
        it = by_index.get(k)
        if it is None:
            deletions.append(di)
            continue
        new = " ".join(str(it.get("text", "")).split())
        if new and new != m["text"]:
            toks, old = new.split(), shown.split()
            if m.get("caps"):  # captions are shown in CAPS: keep the list's own case for unchanged words
                pool = {o.upper(): o for o in old}
                toks = [pool.get(t.upper(), t.lower()) for t in toks]
            if doc.edit_display(di, " ".join(toks), proj.style):
                out["edited"] += 1
        s0, e0 = m.get("start"), m.get("end")
        s1, e1 = it.get("start"), it.get("end")
        if all(isinstance(v, (int, float)) for v in (s0, e0, s1, e1)) and (s0, e0) != (s1, e1) and e1 > s1:
            a0, a1 = (s0 - proj.mark_in) / fps, (e0 - proj.mark_in) / fps
            b0, b1 = (s1 - proj.mark_in) / fps, (e1 - proj.mark_in) / fps
            k_ = (b1 - b0) / max(1e-6, a1 - a0)
            for w in doc.caps[di].words:
                w.start = round(b0 + (w.start - a0) * k_, 3)
                w.end = round(max(w.start, b0 + (w.end - a0) * k_), 3)
            out["moved"] += 1
    for di in sorted(set(deletions), reverse=True):
        doc.delete(di)
        out["removed"] += 1
    doc.caps.sort(key=lambda c: c.start)
    proj.placed_map = []  # stale now; the next Place writes a fresh one
    proj.save()
    return out


def pull_edits(proj: Project, progress, cancel=lambda: False) -> dict:
    """Run 'CapForge 5 - Read Edits' and apply what it found to the caption list."""
    if not proj.placed_map:
        raise link.LinkError("Place the captions with this version of CapForge first (press Update and run "
                             "CapForge 2), then edit them in Resolve, then pull the edits.")
    res = run_script("edits", {"timeline_id": proj.timeline_id, "timeline_name": proj.timeline_name},
                     progress, cancel)
    summary = apply_edits(proj, res.get("items") or [])
    summary["clips"] = len(res.get("items") or [])
    return summary


def clear(proj: Project | None, progress, cancel=lambda: False) -> dict:
    res = run_script("clear", None, progress, cancel)
    if proj:
        proj.placed = False
        proj.save()
    return res


def grab_style(progress, cancel=lambda: False) -> dict:
    """Run 'CapForge 4 - Grab Style' and return what it read from the caption under the playhead."""
    return run_script("grab", None, progress, cancel)


# ---------------------------------------------------------------- frames and layouts (Connect only)

def grab_frame(kind: str = "timeline", progress=lambda m, f: None, cancel=lambda: False, track: int = 0) -> dict:
    """Export the frame under Resolve's playhead to a JPEG: "timeline" = the picture without captions,
    "source" = the clip's own frame (for drawing a layout on). Returns the reply with its "path"."""
    config.ensure_dirs()
    path = config.CACHE / f"frame_{kind}.jpg"
    try:
        path.unlink()
    except OSError:
        pass
    res = run_script("frame", {"kind": kind, "path": str(path), "max": 1600, "track": int(track)}, progress, cancel)
    if not path.exists():
        raise link.LinkError("Resolve said it exported the frame, but there's no file. Is Resolve 21.1.2 or newer?")
    return res


def apply_layout(lay: dict, scope: str = "playhead", track: int = 0, progress=lambda m, f: None,
                 cancel=lambda: False) -> dict:
    """Turn the clip under the playhead (scope "playhead") or every clip between In and Out on `track`
    (scope "range"; 0 = the lowest track with clips there) into the stacked layers of `lay`."""
    from . import layout as L
    probe = run_script("layout_probe", {"scope": scope, "track": int(track)}, progress, cancel)
    tw, th = float(probe["width"]), float(probe["height"])
    clips = []
    for c in probe.get("clips") or []:
        sw, sh = float(c.get("source_w") or tw), float(c.get("source_h") or th)
        clips.append({"track": c["track"], "start": c["start"], "name": c.get("name", ""),
                      "layers": L.plan(lay, tw, th, sw, sh, probe.get("behavior") or "scaleToFit")})
    res = run_script("layout_apply", {"timeline_id": probe["timeline_id"], "clips": clips, "blur_max": L.BLUR_MAX},
                     progress, cancel)
    res["timeline"] = probe.get("timeline", "")
    return res


def grab_layout(progress=lambda m, f: None, cancel=lambda: False) -> dict:
    """Read a layout built by hand in Resolve (the clips stacked under the playhead) as a CapForge layout."""
    from . import layout as L
    return L.from_grab(run_script("layout_grab", None, progress, cancel))

