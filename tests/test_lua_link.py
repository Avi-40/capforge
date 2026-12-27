"""Generated Resolve Lua scripts, run with luajit against a fake Resolve in a free-Resolve-like sandbox."""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from capforge import resolve_link as rl
from capforge.captions import CaptionDoc, Style, Word, group_words
from capforge.motion import apply_preset
from capforge.store import DEFAULT_LOOK, Project

RUNNER = Path(__file__).parent / "lua" / "runner.lua"
pytestmark = pytest.mark.skipif(not shutil.which("luajit"), reason="luajit not installed")


def run(tmp_path, script: str, scenario="default"):
    f = tmp_path / "s.lua"
    f.write_text(script)
    out = subprocess.run(["luajit", str(RUNNER), str(f), scenario], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    res_line = next(l for l in lines if l.startswith("RESULT"))
    m = rl.RESULT_RE.search(res_line)
    assert m, res_line
    return m.group(1), json.loads(m.group(2)), lines


def test_to_lua_literal():
    assert rl.to_lua({"a": [1, 2.5, "x\"y\n"], "b": None, "c": True}) == '{["a"] = {1, 2.5, "x\\"y\\n"}, ["c"] = true}'


def test_get_audio(tmp_path):
    nonce, res, lines = run(tmp_path, rl.build_script("get_audio", "abc123"))
    assert nonce == "abc123"
    assert res["fps"] == 60 and res["mark_in"] == 86520 and res["mark_out"] == 88080
    assert res["timeline_id"] == "tl-1234-abcd"
    assert "job" not in res  # no Resolve render any more
    seg = res["segments"][0]  # starts 2 s before In: cut to In, 2 s further into the file
    assert seg["path"] == "/tmp/S01.mov" and seg["rec_start"] == 0 and seg["src_start"] == 14.5
    assert seg["rec_end"] == 26 and res["skipped"] == []
    assert not any(l.startswith("RENDER") for l in lines)


def test_get_audio_reads_inside_compound_clips(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("get_audio", "n1"), "compound")
    segs = {s["path"]: s for s in res["segments"]}
    assert set(segs) == {"/tmp/S01.mov", "/tmp/voice.wav"}  # late.wav is past the compound clip's end
    v = segs["/tmp/voice.wav"]
    assert (v["rec_start"], v["rec_end"]) == (2, 12)
    assert abs(v["src_start"] - 13.5) < 1e-6  # 1 s into the inner timeline, 12.5 s into the file there
    assert res["skipped"] == []


def test_get_audio_names_clips_it_cannot_read(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("get_audio", "n1"), "unreadable")
    assert res["skipped"] == ["Compound Clip 1"]
    assert [s["path"] for s in res["segments"]] == ["/tmp/S01.mov"]


def test_unreadable_clip_stops_generate_with_its_name(monkeypatch):
    from capforge import pipeline
    info = {"segments": [{"path": "/tmp/chime.wav", "rec_start": 0, "rec_end": 0.6, "src_start": 0}],
            "skipped": ["Compound Clip 1"], "timeline_id": "tl", "mark_in": 0, "mark_out": 60, "fps": 60}
    monkeypatch.setattr(pipeline, "run_script", lambda *a, **k: info)
    with pytest.raises(rl.LinkError, match="Compound Clip 1.*Decompose in Place"):
        pipeline.get_audio(lambda *a: None, lambda: False)


def test_get_audio_without_marks(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("get_audio", "n1"), "no_marks")
    assert "In and Out" in res["error"]


def make_payload(look=None):
    from capforge import pipeline
    words = [Word("Dekho", 0.0, 0.3), Word("bhai", 0.3, 0.5), Word("ab", 0.5, 0.7),
             Word("kitne", 1.5, 1.8), Word("sahi", 1.8, 2.0)]
    p = Project("tl-1234-abcd")
    p.timeline_name = "Day 4 Short"
    p.fps, p.mark_in = 60.0, 86520
    # timing pinned (no hold, small bridge) so these tests check placement, not the timing defaults
    p.style = Style(words_per_caption=3, min_duration=0.25, bridge_gap=0.3, hold=0.0)
    p.doc = CaptionDoc(group_words(words, p.style))
    if look is None:
        look = copy.deepcopy(DEFAULT_LOOK)
        look["effects"].update(blur=0.2, stop_motion=2, shake={"motion": 0.3, "speed": 0.5},
                               glow={"strength": 0.4, "radius": 0.5})
        look["animation"].update(by="word", mode="inout")
        look["advanced"]["build"] = "layered"
    payload = pipeline.placement_payload(p, look)
    payload.pop("placed_map")
    return payload


def layered(look):
    look = copy.deepcopy(look)
    look.setdefault("advanced", {})["build"] = "layered"
    return look


def items_of(lines):
    out = []
    for l in lines:
        if l.startswith("ITEM"):
            _, start, dur, js = l.split("\t", 3)
            out.append((int(start), int(dur), json.loads(js)))
    return out


def test_place(tmp_path):
    _, res, lines = run(tmp_path, rl.build_script("place", "p1", make_payload()))
    assert res["placed"] == 2 and res["failed"] == 0 and res["warnings"] == [], res
    assert res["delta"] == 0 and res["template"] == "Text+"  # a Text+ already in the pool is used as it is
    assert not any(l.startswith("IMPORT") for l in lines)
    tracks = [l.split("\t") for l in lines if l.startswith("TRACK")]
    assert tracks[1][2] == "CapForge Captions" and tracks[1][3] == "2"
    start, dur, comp = items_of(lines)[0]
    assert (start, dur) == (86520, 42)
    t = comp["tools"]
    # by=word: one Text+ per word (template + 2 more), merged, then the effects chain
    assert comp["order"][:2] == ["Template", "MediaOut1"]
    layers = [n for n in comp["order"] if t[n]["id"] == "TextPlus"]
    assert layers == ["Template", "CF_Word2", "CF_Word3"]
    assert all(t[n]["vals"]["StyledText"] == "Dekho bhai ab" for n in layers)
    assert t["Template"]["vals"]["Font"] == "Montserrat" and t["Template"]["vals"]["Enabled2"] == 1
    assert abs(t["CF_Word2"]["vals"]["Start"] - 5.75 / 13) < 1e-5 and abs(t["CF_Word2"]["vals"]["End"] - 10.25 / 13) < 1e-5
    fol = t["CF_Word2"]["modifier"]
    assert fol["id"] == "StyledTextFollower" and fol["keys"]["Opacity1"] >= 4
    assert t["CF_Merge3"]["conn"] == {"Background": "CF_Merge2", "Foreground": "CF_Word3"}
    assert t["MediaOut1"]["conn"]["Input"] == "CF_StopMotion"
    assert t["CF_Shake"]["conn"]["Input"] == "CF_Merge3"
    assert t["CF_StopMotion"]["expr"]["SourceTime"] == "math.floor(time/2)*2" and comp["locked"] == 0


def test_place_layered_big_stakes(tmp_path):
    from capforge import store
    payload = make_payload(layered(store.list_kits()["Big Stakes"]))
    _, res, lines = run(tmp_path, rl.build_script("place", "pk", payload))
    assert res["warnings"] == [], res
    _, _, comp = items_of(lines)[0]
    t = comp["tools"]
    layers = [n for n in comp["order"] if t[n]["id"] == "TextPlus"]
    assert layers == ["Template", "CF_Word2", "CF_Word3"]
    assert t["Template"]["vals"]["StyledText"] == "DEKHO BHAI AB"  # caps
    assert t["Template"]["vals"]["Enabled3"] == 1 and t["CF_Word2"]["modifier"]["vals"]["Delay"] == 0
    assert t["Template"]["vals"]["Font"] == "Poppins" and "Blend" not in t["Template"]["keys"]
    assert "CharacterSpacingClone" not in t["Template"]["keys"] and t["Template"]["vals"]["CharacterSpacingClone"] == 0.97
    fol = t["Template"]["modifier"]
    assert fol["keys"]["Opacity1"] >= 3 and fol["vals"]["CharacterSpacing"] == 1.0  # fade in follower; spacing pinned
    assert t["CF_Grow"]["keys"]["Size"] == 2 and t["CF_Glow"]["conn"]["Input"] == f"CF_Merge{len(layers)}"
    assert res["diag"]["tracking"] == 0.97
    # later words must be invisible on frame 0 (Resolve's stray key at the current time is overwritten)
    assert t["CF_Word2"]["modifier"]["at0"]["Opacity1"] == 0.0
    assert t["Template"]["modifier"]["at0"]["Opacity1"] == 0.0
    assert t["CF_Grow"]["conn"]["Input"] == "CF_Glow"


def test_place_effects_off_and_line_mode(tmp_path):
    payload = make_payload()
    payload["style"]["effects"]["enabled"] = False
    for c in payload["captions"]:
        c["recipe"]["layers"] = c["recipe"]["layers"][:1]
        c["recipe"]["layers"][0]["fol"] = {}
    _, res, lines = run(tmp_path, rl.build_script("place", "p2", payload))
    _, _, comp = items_of(lines)[0]
    assert comp["order"] == ["Template", "MediaOut1"]
    assert comp["tools"]["MediaOut1"]["conn"]["Input"] == "Template"


def test_place_scramble_and_focus(tmp_path):
    look = copy.deepcopy(DEFAULT_LOOK)
    look["animation"] = apply_preset(look["animation"], "decode")
    _, res, lines = run(tmp_path, rl.build_script("place", "ps", make_payload(look)))
    assert res["warnings"] == [], res
    mod = items_of(lines)[0][2]["tools"]["Template"]["modifier"]
    assert mod["id"] == "TextScramble" and mod["keys"]["Randomness"] == 2
    look["animation"] = apply_preset(look["animation"], "focus")
    _, res, lines = run(tmp_path, rl.build_script("place", "pf", make_payload(look)))
    t = items_of(lines)[0][2]["tools"]
    assert t["CF_Blur"]["keys"]["XBlurSize"] == 2


def test_place_without_data_or_template(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("place", "p3", None))
    assert "Nothing to place" in res["error"]
    _, res, _ = run(tmp_path, rl.build_script("place", "p4", make_payload()), "import_fails")
    assert res["error"] == "TEMPLATE_MISSING"


@pytest.mark.parametrize("scenario", ["no_template", "slow_template", "other_title"])
def test_place_adds_its_own_title(tmp_path, scenario):
    """No Text+ in the media pool, one too slow for the timeline (24 fps on 60), or some other title: CapForge
    imports its own bin, whatever language Resolve is in, and leaves the user's bin selected."""
    _, want, ref = run(tmp_path, rl.build_script("place", "p6", make_payload()))
    _, res, lines = run(tmp_path, rl.build_script("place", "p6", make_payload()), scenario)
    assert res["placed"] == want["placed"] == 2 and res["failed"] == 0 and res["warnings"] == [], res
    assert (res["template"], res["template_fps"]) == ("CapForge Caption", 120)
    assert [i[:2] for i in items_of(lines)] == [i[:2] for i in items_of(ref)]  # same places, same lengths
    imports = [l.split("\t") for l in lines if l.startswith("IMPORT")]
    assert [i[1:] for i in imports] == [[str(rl.BRIDGE_DIR / "capforge-caption.drb"), "table"]]  # into the root bin
    assert "BIN\tthe user's bin" in lines


def test_place_length_is_corrected(tmp_path):
    """A Resolve that counts endFrame too: the first clip shows it, the rest are right straight away."""
    _, _, ref = run(tmp_path, rl.build_script("place", "p7", make_payload()))
    _, res, lines = run(tmp_path, rl.build_script("place", "p7", make_payload()), "inclusive")
    assert res["delta"] == -1 and [i[:2] for i in items_of(lines)] == [i[:2] for i in items_of(ref)]


def test_caption_title_is_shipped_and_installed():
    import zipfile
    rl.install_scripts()
    with zipfile.ZipFile(rl.BRIDGE_DIR / "capforge-caption.drb") as z:
        assert {"project.xml", "MediaPool/Master/MpFolder.xml"} <= set(z.namelist())
        bin_xml = next(z.read(n).decode() for n in z.namelist() if "CapForge" in n)
    assert "<Name>CapForge</Name>" in bin_xml and "<Name>CapForge Caption</Name>" in bin_xml


def test_place_wrong_timeline(tmp_path):
    payload = make_payload()
    payload["timeline_id"] = "other"
    _, res, _ = run(tmp_path, rl.build_script("place", "p5", payload))
    assert "Switch to it" in res["error"]


def test_clear(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("clear", "c1"))
    assert res == {"action": "clear", "deleted": 0, "timeline_id": "tl-1234-abcd"}


def test_log_parsing(tmp_path, monkeypatch):
    log = tmp_path / "ResolveDebug.txt"
    log.write_text("old line\n")
    monkeypatch.setattr(rl, "LOG_FILE", log)
    off = rl.log_offset()
    with open(log, "a") as f:
        f.write('0x1 | Fusion | ERROR | ...Utility/CapForge 2 - Place Captions.lua:9: CAPFORGE_RESULT zzz {"a":1}\n')
        f.write('0x1 | Fusion | ERROR | CAPFORGE_RESULT abc {"placed":3}\n')
    assert rl.find_result("abc", off) == {"placed": 3}
    assert rl.find_result("nope", off) is None
    with open(log, "a") as f:
        f.write("...Scripts/Utility/CapForge 2 - Place Captions.lua:120: attempt to call a nil value\n")
    assert "attempt to call" in rl.find_result("nope", off)["error"]
    log.write_text("rotated\n")  # Resolve restarted -> smaller file, read from start
    assert rl.find_result("abc", 10_000) is None


def test_grab_style(tmp_path):
    from capforge.store import apply_grab, list_kits
    _, res, _ = run(tmp_path, rl.build_script("grab", "g1"), "grab")
    assert res["action"] == "grab" and res["caption"] == "WHATEVER CAR NOLAN", res
    look = apply_grab(list_kits()["Big Stakes"], res, "middle")
    f, fx = look["font"], look["effects"]
    assert (f["family"], f["style"], f["size"], f["tracking"]) == ("Poppins", "SemiBold", 0.064, 0.95)
    assert f["color"] == "#ffe6cc" and f["y_offset"] == 0.12 and f["stroke"] == 0.0
    assert fx["shadow"]["strength"] == 0.5 and fx["shadow"]["blur"] == 0.6 and fx["shadow"]["angle"] == 90
    assert fx["glow"]["strength"] == 0.5 and fx["glow"]["radius"] == 0.4
    assert look["highlight"]["colors"][0] == "#00ff33"
    assert look["animation"]["preset"] == "glowup"  # animation untouched


def test_grab_without_captions(tmp_path):
    _, res, _ = run(tmp_path, rl.build_script("grab", "g2"))
    assert "Place captions first" in res["error"]


# ---------------------------------------------------------------- single Text+ build (default)

def test_place_single_big_stakes(tmp_path):
    from capforge import store
    payload = make_payload(store.list_kits()["Big Stakes"])
    _, res, lines = run(tmp_path, rl.build_script("place", "s1", payload))
    assert res["warnings"] == [], res
    assert res["diag"]["build"] == "single"
    _, dur, comp = items_of(lines)[0]
    t = comp["tools"]
    # one Text+ per caption: Template -> Grow -> Glow -> MediaOut, nothing else in the flow
    assert [n for n in comp["order"] if t[n]["id"] == "TextPlus"] == ["Template"]
    assert not any(n.startswith("CF_Merge") or n.startswith("CF_Word") for n in comp["order"])
    assert t["CF_Glow"]["conn"]["Input"] == "Template" and t["CF_Grow"]["conn"]["Input"] == "CF_Glow"
    # the line fade-out is its own node at the end, so it fades the glow too and is never cut short
    assert t["CF_Fade"]["conn"]["Input"] == "CF_Grow" and t["MediaOut1"]["conn"]["Input"] == "CF_Fade"
    assert t["CF_Fade"]["vals"]["Alpha"] == 1 and t["CF_Fade"]["keys"]["Gain"] >= 3
    tp = t["Template"]["vals"]
    assert tp["StyledText"] == "DEKHO BHAI AB" and tp["Font"] == "Poppins" and tp["CharacterSpacingClone"] == 0.97
    fol = t["Template"]["modifier"]
    assert fol["id"] == "StyledTextFollower" and fol["vals"]["DelayType"] == 0 and fol["vals"]["Delay"] == 0
    # each word's letters start on that word's beat: D(0) at 0, B(6) and A(11) a little before they're said
    delays = [(k[0], k[1]) for k in fol["steps"]["DelayByCharacterPosition"]]
    assert delays == [(0, 0), (6, 9), (11, 21)] and all(k[2] for k in fol["steps"]["DelayByCharacterPosition"])
    # word timing uses the manual curve all the way (the fade-out no longer needs the Follower)
    assert "Order" not in fol["steps"] and fol["vals"]["Order"] == 6
    assert fol["at0"]["Opacity1"] == 0.0 and fol["keys"]["Opacity1"] >= 2
    assert "Opacity3" in fol["keys"]  # the faint shadow appears with its word
    # key word colour through Character Level Styling: DEKHO (chars 0-4) in the first accent colour
    cls = fol["cls"]
    assert cls["text"] == "DEKHO BHAI AB" and len(cls["keys"]) == 1
    frame, idx, ctor, arr = cls["keys"][0]
    assert (frame, idx, ctor) == (0, 0, "StyledText")
    runs = {(a["1"], a["2"], a["3"]): a.get("Value") for a in arr}
    assert runs[(2401, 0, 4)] == 1.0 and abs(runs[(2402, 0, 4)] - 240 / 255) < 1e-6 and runs[(2000, 0, 4)] == 1
    assert all(a["Index"] == 0 for a in arr)


def test_place_single_spoken_highlight(tmp_path):
    look = copy.deepcopy(DEFAULT_LOOK)
    look["animation"] = apply_preset(look["animation"], "pop")
    look["highlight"].update(mode="karaoke", colors=["#00ff00"], upcoming="#808080")
    _, res, lines = run(tmp_path, rl.build_script("place", "s2", make_payload(look)))
    assert res["warnings"] == [], res
    fol = items_of(lines)[0][2]["tools"]["Template"]["modifier"]
    keys = fol["cls"]["keys"]
    assert [k[0] for k in keys] == [0, 18, 30] and [k[1] for k in keys] == [0, 1, 2]
    # at frame 18 "BHAI" is green, "AB" (not said yet) grey, "DEKHO" back to white
    at18 = {(a["1"], a["2"], a["3"]): a.get("Value") for a in keys[1][3]}
    assert at18[(2402, 6, 9)] == 1.0 and at18[(2401, 6, 9)] == 0
    assert abs(at18[(2401, 11, 12)] - 128 / 255) < 1e-6 and at18[(2401, 0, 4)] == 1.0
    assert fol["at0"]["Opacity1"] == 0.85  # karaoke: upcoming words already there, dimmed


def test_place_single_overrides_and_box(tmp_path):
    look = copy.deepcopy(DEFAULT_LOOK)
    look["effects"]["glow"] = {"strength": 0.5, "radius": 0.5}
    look["advanced"].update(x_offset=0.1, wrap=0.6, glow_threshold=0.2,
                            box={"on": True, "color": "#102030", "opacity": 0.5, "pad_x": 0.2, "pad_y": 0.1,
                                 "round": 0.4, "per_word": True},
                            fusion="Enabled4 = 1\nGlow.Gain = 2.5\nText.Center = {0.4, 0.3}\nBogus.X = 1")
    _, res, lines = run(tmp_path, rl.build_script("place", "s3", make_payload(look)))
    t = items_of(lines)[0][2]["tools"]
    tp = t["Template"]["vals"]
    assert tp["Center"] == [0.4, 0.3]  # the override wins over x_offset
    assert tp["Level4"] == 2 and tp["Opacity4"] == 0.5 and abs(tp["Red4"] - 16 / 255) < 1e-6
    assert tp["Wrap"] == 1 and tp["LayoutWidth"] == 0.6
    assert t["CF_Glow"]["vals"]["Gain"] == 2.5 and t["CF_Glow"]["vals"]["Threshold"] == 0.2
    assert "Opacity4" in t["Template"]["modifier"]["keys"]  # per-word box appears with its word
    assert res["warnings"] == [], res  # unknown tool names are dropped in CapForge, never sent


def test_read_edits_and_apply(tmp_path):
    from capforge import pipeline
    from capforge.captions import caption_text
    _, res, _ = run(tmp_path, rl.build_script("edits", "e1", {"timeline_id": "tl-1234-abcd"}), "edits")
    items = res["items"]
    assert [(i.get("index"), i["text"]) for i in items] == [(0, "DEKHO BHAI ABHI"), (1, "KITNE SAHI"),
                                                            (None, "Custom Title")]
    assert items[1]["start"] == 86565 and items[1]["end"] == 86595
    words = [Word("Dekho", 0.0, 0.3), Word("bhai", 0.3, 0.5), Word("ab", 0.5, 0.7),
             Word("kitne", 1.5, 1.8), Word("sahi", 1.8, 2.0), Word("hai", 2.2, 2.4)]
    p = Project("tl-1234-abcd")
    p.fps, p.mark_in = 60.0, 86520
    p.style = Style(words_per_caption=3, gap_break=0.1)
    p.doc = CaptionDoc(group_words(words, p.style))
    assert [caption_text(c, p.style) for c in p.doc.caps] == ["Dekho bhai ab", "kitne sahi", "hai"]
    p.placed_map = [{"doc": 0, "text": "DEKHO BHAI AB", "start": 86520, "end": 86562, "caps": True},
                    {"doc": 1, "text": "KITNE SAHI", "start": 86610, "end": 86640, "caps": True},
                    {"doc": 2, "text": "HAI", "start": 86652, "end": 86664, "caps": True}]
    out = pipeline.apply_edits(p, items)
    assert out == {"edited": 1, "moved": 1, "removed": 1, "skipped": 0, "foreign": 1}
    assert [caption_text(c, p.style) for c in p.doc.caps] == ["Dekho bhai abhi", "kitne sahi"]
    assert p.doc.fixes.get("ab") == "abhi"  # learned like an edit in the list
    k = p.doc.caps[1].words
    assert abs(k[0].start - 0.75) < 1e-6 and abs(k[-1].end - 1.25) < 1e-6  # moved 45 frames earlier
    assert p.placed_map == []


# ---------------------------------------------------------------- resident bridge + in-place restyle

def bridge_script(tmp_path, ticks=4):
    return rl.build_script("bridge", "b1", None, {**rl.bridge_extra(), "bridge_dir": str(tmp_path), "max_ticks": ticks})


def test_bridge_handles_a_chunked_place_request(tmp_path):
    payload = make_payload()
    (tmp_path / "request.json").write_text(rl.encode_request("r1", "place", payload, chunk=500))
    assert (tmp_path / "request.json").read_text().count("\n") > 3  # really split over lines
    _, _, lines = run_bridge(tmp_path)
    rid, _, body = (tmp_path / "response.json").read_text().strip().partition(" ")
    res = json.loads(body)
    assert rid == "r1" and res["action"] == "place" and res["placed"] == 2 and res["warnings"] == []
    assert len(items_of(lines)) == 2
    status = json.loads((tmp_path / "status.json").read_text())
    assert status["state"] == "stopped" and (tmp_path / "owner.txt").read_text().strip() == status["token"]


def run_bridge(tmp_path, scenario="default", ticks=4):
    f = tmp_path / "bridge.lua"
    f.write_text(bridge_script(tmp_path, ticks))
    out = subprocess.run(["luajit", str(RUNNER), str(f), scenario], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert next(l for l in lines if l.startswith("RESULT")).startswith("RESULT\ttrue"), lines[:5]
    return None, None, lines


def test_bridge_ping_jump_and_stale_requests(tmp_path):
    (tmp_path / "request.json").write_text(rl.encode_request("p1", "jump", {"frame": 216080}))
    _, _, lines = run_bridge(tmp_path)
    assert "PLAYHEAD\t01:00:01:20" in lines  # 60 fps timeline
    assert json.loads((tmp_path / "response.json").read_text().split(" ", 1)[1]) == {"action": "jump", "ok": True}
    (tmp_path / "response.json").unlink()
    (tmp_path / "request.json").write_text(rl.encode_request("old", "clear", None, t=1000))  # 1970: stale
    run_bridge(tmp_path)
    assert not (tmp_path / "response.json").exists()
    (tmp_path / "request.json").write_text(rl.encode_request("u1", "nope"))
    run_bridge(tmp_path)
    assert "Unknown CapForge action" in (tmp_path / "response.json").read_text()


def test_bridge_client_round_trip(tmp_path, monkeypatch):
    import threading
    import time as _t
    monkeypatch.setattr(rl, "BRIDGE_DIR", tmp_path)
    assert rl.bridge_alive(timeout=0.3) is False  # never started: no status file, no ping
    (tmp_path / "status.json").write_text('{"state": "running"}\n')  # Resolve closed without saying so
    assert rl.bridge_alive(timeout=0.3) is False
    assert not (tmp_path / "request.json").exists()  # cleaned up after the timeout

    def fake_loop():  # answers like bridge.lua: joins the lines, replies "<id> <json>"
        for _ in range(100):
            req = tmp_path / "request.json"
            if req.exists():
                text = "".join(req.read_text().split("\n"))
                rid, body = text.split(" ", 1)
                act = json.loads(body)["action"]
                (tmp_path / "response.json").write_text(f'{rid} {{"action": "{act}", "n": {len(body)}}}\n')
                return
            _t.sleep(0.02)
    th = threading.Thread(target=fake_loop)
    th.start()
    res = rl.bridge_call("place", {"captions": ["x" * 70000]}, timeout=5)
    th.join()
    assert res["action"] == "place" and res["n"] > 70000
    assert not (tmp_path / "request.json").exists() and not (tmp_path / "response.json").exists()
    with pytest.raises(rl.LinkError, match="couldn't add its caption title"):
        rl.check_result({"error": "TEMPLATE_MISSING"})


def test_place_restyles_existing_clips_in_place(tmp_path):
    payload = make_payload()
    _, res, _ = run(tmp_path, rl.build_script("place", "pf", payload), "placed")
    assert res["reused"] == 0  # off by default: fresh clips every time
    payload["reuse"] = True
    _, res, lines = run(tmp_path, rl.build_script("place", "pr", payload), "placed")
    assert res["placed"] == 2 and res["reused"] == 1 and res["warnings"] == [], res
    items = items_of(lines)
    assert [(s, d, c["reused"]) for s, d, c in items] == [(86520, 42, True), (86610, 30, False)]
    assert items[0][2]["tools"]["Template"]["vals"]["StyledText"] == "Dekho bhai ab"  # restyled


def test_live_bridge_with_the_real_client(tmp_path, monkeypatch):
    """CapForge's client against the real Connect loop running in the fake Resolve (a separate process)."""
    from capforge import pipeline
    monkeypatch.setattr(rl, "BRIDGE_DIR", tmp_path)
    f = tmp_path / "bridge.lua"
    f.write_text(rl.build_script("bridge", "live", None, {**rl.bridge_extra(),
                                                           "bridge_dir": str(tmp_path), "max_ticks": 400}))
    proc = subprocess.Popen(["luajit", str(RUNNER), str(f), "live"], stdout=subprocess.PIPE, text=True)
    try:
        import time as _t
        for _ in range(50):
            if (tmp_path / "status.json").exists():
                break
            _t.sleep(0.05)
        assert rl.bridge_alive(timeout=3) is True
        steps = []
        res = pipeline.run_script("place", make_payload(), lambda m, f: steps.append(m), lambda: False)
        assert res["placed"] == 2 and steps == ["Placing captions in Resolve…"]  # no "click this script"
        res = pipeline.run_script("edits", {"timeline_id": "tl-1234-abcd"}, lambda m, f: None, lambda: False)
        assert [i["index"] for i in res["items"]] == [0, 1]  # the clips it just placed, tagged
        assert rl.bridge_call("stop", timeout=5) == {"action": "stop"}
        proc.wait(timeout=10)
        assert json.loads((tmp_path / "status.json").read_text())["state"] == "stopped"
        assert rl.bridge_alive() is False
    finally:
        proc.kill()


def test_only_connect_is_installed_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(rl, "SCRIPTS_DIR", tmp_path / "Utility")
    monkeypatch.setattr(rl, "BRIDGE_DIR", tmp_path / "bridge")
    (tmp_path / "Utility").mkdir()
    for n in ("CapForge 1 - Get Audio.lua", "CapForge 5 - Read Edits.lua", "Someone Else.lua"):
        (tmp_path / "Utility" / n).write_text("--")
    rl.install_scripts()
    assert sorted(p.name for p in (tmp_path / "Utility").iterdir()) == ["CapForge 0 - Connect.lua", "Someone Else.lua"]
    assert rl.scripts_installed() and not rl.step_scripts_installed()
    rl.install_scripts(step_scripts=True)
    assert rl.step_scripts_installed()


def test_action_waits_for_connect_then_carries_on(monkeypatch):
    from capforge import pipeline
    answers = iter(["off", "off", "off", "ok"])  # not running, user starts it, ...
    monkeypatch.setattr(rl, "bridge_state", lambda timeout=1.2: next(answers, "ok"))
    monkeypatch.setattr(rl, "step_scripts_installed", lambda: False)
    monkeypatch.setattr(rl.time, "sleep", lambda s: None)
    monkeypatch.setattr(rl, "bridge_call", lambda action, data, **k: {"action": action, "placed": 3})
    steps = []
    res = pipeline.run_script("place", {}, lambda m, f: steps.append(m), lambda: False)
    assert res["placed"] == 3
    assert steps == ["WAITING:Workspace → Scripts → CapForge 0 - Connect", "Placing captions in Resolve…"]


def bezier_values(keys, steps=20):
    """Evaluate a Fusion spline whose handles are offsets from their key (as SetKeyFrames takes them)."""
    out = []
    for (f0, v0, _lh0, rh0), (f1, v1, lh1, _rh1) in zip(keys, keys[1:]):
        p0, p3 = (f0, v0), (f1, v1)
        p1 = (f0 + rh0[0], v0 + rh0[1]) if rh0 else (f0 + (f1 - f0) / 3, v0 + (v1 - v0) / 3)
        p2 = (f1 + lh1[0], v1 + lh1[1]) if lh1 else (f1 - (f1 - f0) / 3, v1 - (v1 - v0) / 3)
        if rh0:
            assert rh0[0] >= 0, ("right handle points backwards", keys)
        if lh1:
            assert lh1[0] <= 0, ("left handle points forwards", keys)
        for k in range(steps + 1):
            t = k / steps
            y = ((1 - t) ** 3) * p0[1] + 3 * ((1 - t) ** 2) * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1]
            out.append((min(v0, v1), y, max(v0, v1)))
    return out


def test_curves_never_overshoot_their_keys(tmp_path):
    """The fade (and every eased curve) stays between its keyframe values: brightness never goes above 1."""
    from capforge import store
    look = store.list_kits()["Big Stakes"]
    look["animation"].update(grow_from=0.5, grow_time=0.0)
    _, res, lines = run(tmp_path, rl.build_script("place", "ov", make_payload(look)))
    assert res["warnings"] == [], res
    t = items_of(lines)[0][2]["tools"]
    # glow first, then the grow, so the glow scales with the letters
    assert t["CF_Glow"]["conn"]["Input"] == "Template" and t["CF_Grow"]["conn"]["Input"] == "CF_Glow"
    curves = [t["CF_Fade"]["kf"]["Gain"], t["CF_Grow"]["kf"]["Size"]]
    curves += list(t["Template"]["modifier"]["kf"].values())
    checked = 0
    for keys in curves:
        if len(keys) < 2:
            continue
        for lo, y, hi in bezier_values(keys):
            assert lo - 1e-6 <= y <= hi + 1e-6, (keys, y)
            checked += 1
    assert checked > 100
    assert max(y for _, y, _ in bezier_values(t["CF_Fade"]["kf"]["Gain"])) <= 1.0 + 1e-6


def test_outdated_connect_is_noticed(tmp_path, monkeypatch):
    import threading
    import time as _t
    monkeypatch.setattr(rl, "BRIDGE_DIR", tmp_path)
    (tmp_path / "status.json").write_text('{"state": "running"}\n')

    def old_loop(build):
        for _ in range(100):
            req = tmp_path / "request.json"
            if req.exists():
                rid = req.read_text().split(" ", 1)[0]
                (tmp_path / "response.json").write_text(f'{rid} {{"action": "ping", "build": {json.dumps(build)}}}\n')
                return
            _t.sleep(0.02)
    for build, want in ((None, "outdated"), ("0ld", "outdated"), (rl.lua_build(), "ok")):
        th = threading.Thread(target=old_loop, args=(build,))
        th.start()
        assert rl.bridge_state(timeout=3) == want
        th.join()


def test_playhead_inside_a_reused_clip_leaves_no_stray_keys(tmp_path):
    """Fusion drops a key holding the old value at the comp's current time when an input gets animated. On a
    clip restyled in place that time is wherever the playhead was (here 30 frames in), and comp.CurrentTime
    can't be read. Order must not be animated at all, and no curve may keep a key CapForge didn't set."""
    from capforge import store
    payload = make_payload(store.list_kits()["Big Stakes"])
    _, res, lines = run(tmp_path, rl.build_script("place", "st", payload), "playhead30")
    assert res["warnings"] == [], res
    t = items_of(lines)[0][2]["tools"]
    fol = t["Template"]["modifier"]
    assert "Order" not in fol["keys"] and fol["vals"]["Order"] == 6  # a plain value: nothing to drift
    spec = payload["captions"][0]["spec"]
    assert [k[0] for k in fol["kf"]["Opacity1"]] == [k[0] for k in spec["fol"]["num"]["Opacity1"]]
    assert [k[0] for k in t["CF_Fade"]["kf"]["Gain"]] == [k[0] for k in spec["fade"]]
    assert [k[0] for k in fol["steps"]["DelayByCharacterPosition"]] == [d[0] for d in spec["delays"]]


def test_self_check_reports_keys_that_cant_be_removed(tmp_path):
    from capforge import store
    _, res, _ = run(tmp_path, rl.build_script("place", "nd", make_payload(store.list_kits()["Big Stakes"])),
                    "nodelete")
    w = [x for x in res["warnings"] if x.startswith("stray keys")]
    assert w and "Opacity1 has keys CapForge didn't set at 30" in w[0] and "DEKHO BHAI AB" in w[0], res["warnings"]


def test_inspect_a_placed_caption(tmp_path):
    script = rl.build_script("bridge", "i1", None, {**rl.bridge_extra(), "bridge_dir": str(tmp_path), "max_ticks": 4})
    (tmp_path / "request.json").write_text(rl.encode_request("i1", "inspect", {"index": 5}))
    f = tmp_path / "b.lua"
    f.write_text(script)
    subprocess.run(["luajit", str(RUNNER), str(f), "inspect"], capture_output=True, text=True, timeout=20, check=True)
    res = json.loads((tmp_path / "response.json").read_text().split(" ", 1)[1])
    assert res["action"] == "inspect" and res["index"] == 5 and res["start"] == 86900, res
    assert "Template:TextPlus" in res["tools"] and res["comp_time"] == 0


def comic(name="Comic Hit"):
    from capforge import store
    return copy.deepcopy(store.COMIC_KITS[name])


def test_plates_and_tilt_reach_resolve(tmp_path):
    _, res, lines = run(tmp_path, rl.build_script("place", "c1", make_payload(comic())))
    assert res["warnings"] == [], res
    t = items_of(lines)[0][2]["tools"]
    tp = t["Template"]["vals"]
    assert tp["Enabled5"] == 1 and tp["Enabled6"] == 1 and tp["ElementShape5"] == 0
    assert tp["Offset5"] == [-0.06, -0.03] and abs(tp["Red5"] - 1) < 1e-6
    assert abs(t["CF_Tilt"]["vals"]["Angle"]) == 3
    assert "Opacity5" in t["Template"]["modifier"]["keys"]  # plates appear with their letters


def test_box_padding_and_shadow_units(tmp_path):
    look = comic("Caption Box")
    look["font"].update(family="Bangers", style="Regular", size=0.1)
    look["advanced"]["box"].update(pad_x=0.3, pad_y=0.1)
    _, res, lines = run(tmp_path, rl.build_script("place", "c2", make_payload(look)))
    assert res["warnings"] == [], res
    tp = items_of(lines)[0][2]["tools"]["Template"]["vals"]
    assert abs(tp["ExtendVertical4"] - 0.08) < 1e-6 and abs(tp["ExtendHorizontal4"] - (0.24 - 0.155)) < 1e-6
    assert tp["Enabled7"] == 1 and abs(tp["Offset7"][0] + 0.009) < 1e-6  # a box moves in frame widths


def test_word_colours_jump_instead_of_blending():
    from pathlib import Path
    lua = (Path(rl.__file__).parent / "lua" / "common.lua").read_text()
    assert "Value = styled_text(at[f]), Flags = {StepIn = true}}" in lua


def test_font_only_the_user_has_is_loaded(tmp_path):
    payload = make_payload(comic("Neon Brush"))
    payload["style"]["font_file"] = "/home/me/fonts/Knewave-Regular.ttf"
    _, res, _ = run(tmp_path, rl.build_script("place", "c3", payload))
    assert res["warnings"] == [], res
    payload["style"]["font_file"] = None
    _, res, _ = run(tmp_path, rl.build_script("place", "c4", payload))
    assert any("Knewave" in w for w in res["warnings"]), res


def test_connect_reloads_itself_after_an_update(tmp_path):
    new = tmp_path / "new.lua"  # the "updated" Connect: same code, another build
    new.write_text(rl.build_script("bridge", "b2", None, {"bridge_dir": str(tmp_path), "build": "NEW", "max_ticks": 3,
                                                          "script": str(new)}))
    old = tmp_path / "bridge.lua"
    old.write_text(rl.build_script("bridge", "b1", None, {"bridge_dir": str(tmp_path), "build": "OLD", "max_ticks": 9,
                                                          "script": str(new)}))
    (tmp_path / "request.json").write_text(rl.encode_request("r1", "reload"))
    out = subprocess.run(["luajit", str(RUNNER), str(old), "default"], capture_output=True, text=True, timeout=20)
    assert out.stdout.startswith("RESULT\ttrue"), out.stdout[:300] + out.stderr
    assert json.loads((tmp_path / "status.json").read_text())["state"] == "stopped"
    owner = (tmp_path / "owner.txt").read_text().strip()
    assert json.loads((tmp_path / "status.json").read_text())["token"] == owner


def test_connect_says_so_when_it_cannot_reload(tmp_path):
    s = tmp_path / "bridge.lua"
    s.write_text(rl.build_script("bridge", "b1", None, {"bridge_dir": str(tmp_path), "build": "OLD", "max_ticks": 3,
                                                        "script": str(tmp_path / "gone.lua")}))
    (tmp_path / "request.json").write_text(rl.encode_request("r1", "reload"))
    subprocess.run(["luajit", str(RUNNER), str(s), "default"], capture_output=True, text=True, timeout=20)
    res = json.loads((tmp_path / "response.json").read_text().partition(" ")[2])
    assert "action" not in res and "reload" in res["error"]


def test_an_outdated_connect_is_reloaded_only_once(monkeypatch):
    rl.BRIDGE_DIR.mkdir(parents=True)
    (rl.BRIDGE_DIR / "status.json").write_text('{"state": "running"}')
    monkeypatch.setattr(rl, "_reload_tried", None)
    asked, live = [], {"build": "OLD"}

    def call(action, *_):
        asked.append(action)
        if action == "reload":
            live["build"] = rl.lua_build()
            return {"action": "reload"}
        return {"action": "ping", **live}
    monkeypatch.setattr(rl, "_bridge_call", call)
    assert rl.bridge_state() == "ok" and asked == ["ping", "reload", "ping"]
    live["build"] = "OLD"
    assert rl.bridge_state() == "outdated" and asked[3:] == ["ping"]  # tried already: ask the user
