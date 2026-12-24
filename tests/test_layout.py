"""Clip layouts: the Inspector maths, storage, and the Resolve handlers against the fake Resolve."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from capforge import layout as L
from capforge import resolve_link as rl

RUNNER = Path(__file__).parent / "lua" / "runner.lua"
needs_luajit = pytest.mark.skipif(not shutil.which("luajit"), reason="luajit not installed")
TW, TH, SW, SH = 1080, 1920, 1920, 1080  # a 9:16 short made from a 16:9 recording


def lay(**kw):
    return L.normalize({"layers": [{**L.LAYER_DEFAULT, **kw}]})["layers"][0]


def resolve_values(res, mx=3413.33, my=1920.0):
    """What Connect puts on the clip: crop fractions turned into crop units (9:16 timeline, 16:9 clip)."""
    c = res["crop"]
    return {**res["props"], "CropLeft": c[0] * mx, "CropRight": c[1] * mx, "CropTop": c[2] * my,
            "CropBottom": c[3] * my, "CropSoftness": res["soft"]}


def test_full_clip_across_the_width_needs_no_change():
    r = L.layer_props(lay(role="gameplay"), TW, TH, SW, SH)
    p = r["props"]
    assert p["ZoomX"] == p["ZoomY"] == 1.0 and p["Pan"] == 0 and p["Tilt"] == 0 and r["crop"] == [0, 0, 0, 0]


def test_top_right_facecam_lands_across_the_top():
    cam = lay(role="camera", crop=[0.72, 0.0, 0.28, 0.3], box=[0.5, 0.17, 1.0])
    r = L.layer_props(cam, TW, TH, SW, SH)
    p = r["props"]
    k = 1080 / (0.28 * 1920)  # timeline pixels per clip pixel
    assert p["ZoomX"] == pytest.approx(k / 0.5625, abs=1e-4)
    # Pan/Tilt are fractions of the clip's own size at Zoom 1 (1080 x 607.5 here) times the timeline's size
    assert p["Pan"] == pytest.approx(-(0.36 * 1920) * k * 1080 / 1080, abs=0.01)  # crop centre 0.86 → frame centre
    shift_y = 0.17 * 1920 - 960 + 378 * k
    assert p["Tilt"] == pytest.approx(-shift_y * 1920 / 607.5, abs=0.01)
    assert r["crop"] == pytest.approx([0.72, 0.0, 0.0, 0.7])  # left, right, top, bottom


def test_fill_covers_the_frame_with_extra_zoom():
    bg = lay(role="background", fill=True, zoom=1.1)
    left, top, w, h = L.box_rect(bg, TW, TH, SW, SH)
    assert h == pytest.approx(1920 * 1.1) and w == pytest.approx(1920 * 1.1 * 16 / 9)
    assert left + w / 2 == pytest.approx(540) and top + h / 2 == pytest.approx(960)
    p = L.layer_props(bg, TW, TH, SW, SH)["props"]
    assert p["ZoomX"] == pytest.approx(1920 / 1080 * 1.1 / 0.5625, abs=1e-4) and p["Pan"] == 0 and p["Tilt"] == 0


@pytest.mark.parametrize("behavior", ["scaleToFit", "scaleToCrop", "centerCrop", "stretch"])
@pytest.mark.parametrize("crop,box", [([0.72, 0.0, 0.28, 0.3], [0.5, 0.17, 1.0]),
                                      ([0.2, 0.1, 0.6, 0.85], [0.4, 0.6, 0.8]),
                                      ([0.0, 0.5, 0.5, 0.5], [0.25, 0.9, 0.5])])
def test_inspector_values_read_back_to_the_same_layer(behavior, crop, box):
    src = lay(role="gameplay", crop=crop, box=box, soft=0.2)
    back = L.props_layer(resolve_values(L.layer_props(src, TW, TH, SW, SH, behavior)), TW, TH, SW, SH, behavior,
                         "gameplay", (3413.33, 1920.0))
    assert back["crop"] == pytest.approx(src["crop"], abs=1e-4)
    assert back["box"] == pytest.approx(src["box"], abs=1e-4)
    assert back["soft"] == pytest.approx(0.2, abs=1e-4)


def test_normalize_clamps_anything():
    d = L.normalize({"target": ["x", None], "layers": [{"role": "boss", "crop": [2, -1, 9], "box": "no", "blur": 7},
                                                       "junk"]})
    assert d["target"] == [1080, 1920] and len(d["layers"]) == 1
    layer = d["layers"][0]
    assert layer["role"] == "extra" and layer["blur"] == 1.0 and layer["box"] == [0.5, 0.5, 1.0]
    x, y, w, h = layer["crop"]
    assert 0 <= x <= 0.98 and 0 <= y and x + w <= 1.0001 and y + h <= 1.0001
    assert L.normalize({})["layers"][0]["fill"] is True  # never empty


def test_plan_skips_hidden_layers_and_keeps_track_names_apart():
    d = {"layers": [{"role": "background", "fill": True, "blur": 0.5},
                    {"role": "extra", "name": "Zoom"}, {"role": "extra", "name": "Zoom"},
                    {"role": "camera", "on": False}]}
    steps = L.plan(d, TW, TH, SW, SH)
    assert [s["name"] for s in steps] == ["Background", "Zoom", "Zoom 2"]
    assert steps[0]["blur"] == 0.5 and "ZoomX" in steps[1]["props"] and steps[1]["crop"] == [0, 0, 0, 0]


def test_builtin_starter_puts_the_camera_on_top():
    d = L.list_layouts()["Facecam top · gameplay below"]
    roles = [x["role"] for x in d["layers"]]
    assert roles == ["background", "gameplay", "camera"]
    cam = d["layers"][2]
    assert cam["crop"][0] + cam["crop"][2] == pytest.approx(1.0) and cam["crop"][1] == 0  # top-right corner
    _, top, _, h = L.box_rect(cam, TW, TH, SW, SH)
    assert top >= -1 and top + h < TH / 2  # in the top half


def test_cam_corner_and_box_height_helpers():
    cam = lay(role="camera", crop=[0.72, 0.0, 0.28, 0.3])
    L.move_cam(cam, "bottom-left")
    assert cam["crop"][:2] == [0.0, 0.7]
    L.set_box_height(cam, 0.25, TW, TH, SW, SH)
    assert L.box_rect(cam, TW, TH, SW, SH)[3] == pytest.approx(0.25 * TH)


def test_save_list_import_export(tmp_path):
    name = L.save_layout("My Shorts", {"layers": [{"role": "gameplay"}]})
    assert name in L.list_layouts() and not L.is_builtin(name)
    f = tmp_path / "x.capforge.json"
    L.export_layout(L.list_layouts()[name], f)
    assert json.loads(f.read_text())["capforge_layout"] == 1
    assert L.delete_layout(name) and name not in L.list_layouts()
    assert L.import_layout(f) == "My Shorts"
    (tmp_path / "bad.json").write_text("{}")
    with pytest.raises(ValueError):
        L.import_layout(tmp_path / "bad.json")
    assert L.is_builtin("Gameplay · blurred background") and not L.delete_layout("Gameplay · blurred background")


def test_from_grab_turns_a_hand_built_stack_into_a_layout():
    cam = lay(role="camera", crop=[0.72, 0.0, 0.28, 0.3], box=[0.5, 0.17, 1.0])
    bg = lay(role="background", fill=True, zoom=1.2)
    v = lambda x: resolve_values(L.layer_props(x, TW, TH, SW, SH))  # noqa: E731
    res = {"width": TW, "height": TH, "behavior": "scaleToFit", "crop_max": [3413.33, 1920],
           "items": [{"source_w": SW, "source_h": SH, "props": v(bg), "blur": 30, "gain": 0.7},
                     {"source_w": SW, "source_h": SH, "props": v(lay(role="gameplay"))},
                     {"source_w": SW, "source_h": SH, "props": v(cam)}]}
    d = L.from_grab(res)
    assert [x["role"] for x in d["layers"]] == ["background", "gameplay", "camera"]
    assert d["layers"][0]["fill"] and d["layers"][0]["zoom"] == pytest.approx(1.2, abs=1e-3)
    assert d["layers"][0]["blur"] == pytest.approx(30 / L.BLUR_MAX) and d["layers"][0]["dim"] == pytest.approx(0.3)
    assert d["layers"][2]["box"] == pytest.approx(cam["box"], abs=1e-4)


# ---------------------------------------------------------------- Resolve side (fake Resolve, free-Resolve sandbox)

def call(tmp_path, action, data, scenario="layout"):
    script = rl.build_script("bridge", "b1", None, {**rl.bridge_extra(), "bridge_dir": str(tmp_path), "max_ticks": 4})
    (tmp_path / "request.json").write_text(rl.encode_request("q1", action, data))
    f = tmp_path / "b.lua"
    f.write_text(script)
    out = subprocess.run(["luajit", str(RUNNER), str(f), scenario], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    res = json.loads((tmp_path / "response.json").read_text().split(" ", 1)[1])
    return res, out.stdout.splitlines()


def tracks_of(lines):
    out, cur = [], None
    for line in lines:
        parts = line.split("\t")
        if parts[0] == "TRACK":
            cur = {"name": parts[2], "items": []}
            out.append(cur)
        elif parts[0] == "ITEM":
            cur["items"].append((int(parts[1]), int(parts[2]), json.loads(parts[3])))
    return out


@needs_luajit
def test_probe_finds_the_clip_under_the_playhead(tmp_path):
    res, _ = call(tmp_path, "layout_probe", {"scope": "playhead", "track": 0})
    assert res["width"] == 1080 and res["height"] == 1920 and res["behavior"] == "scaleToFit"  # Fit is set per clip
    assert res["clips"] == [{"track": 1, "start": 86500, "end": 86800, "name": "stream.mkv", "source_w": 1920,
                             "source_h": 1080}]
    res, _ = call(tmp_path, "layout_probe", {"scope": "range", "track": 0})
    assert [c["start"] for c in res["clips"]] == [86500, 86800]
    res, _ = call(tmp_path, "layout_probe", {"scope": "range", "track": 2})
    assert "CapForge's own tracks" in res["error"]


@needs_luajit
def test_without_scale_constants_the_timeline_setting_is_used(tmp_path):
    res, _ = call(tmp_path, "layout_probe", {"scope": "playhead"}, scenario="layout_old_api")
    assert res["behavior"] == "scaleToCrop"  # what this timeline's "mismatched resolution" is set to
    plan = L.plan(L.list_layouts()["Gameplay · blurred background"], TW, TH, SW, SH, res["behavior"])
    res, lines = call(tmp_path, "layout_apply", {"timeline_id": "tl-1234-abcd", "clips": [
        {"track": 1, "start": 86500, "name": "stream.mkv", "layers": plan}]}, scenario="layout_old_api")
    assert res["warnings"] == [] and "Scaling" not in tracks_of(lines)[0]["items"][0][2]["props"]


@needs_luajit
def test_apply_builds_the_stack_and_keeps_captions_on_top(tmp_path):
    d = L.list_layouts()["Facecam top · gameplay below"]
    clips = [{"track": 1, "start": 86500, "name": "stream.mkv", "layers": L.plan(d, TW, TH, SW, SH)}]
    data = {"timeline_id": "tl-1234-abcd", "clips": clips, "blur_max": L.BLUR_MAX}
    res, lines = call(tmp_path, "layout_apply", data)
    assert res["clips"] == 1 and res["copies"] == 2 and res["warnings"] == [], res
    assert res["tracks"] == ["Layout · Gameplay", "Layout · Camera"]
    tr = tracks_of(lines)
    assert [t["name"] for t in tr] == ["Video 1", "Layout · Gameplay", "Layout · Camera", "CapForge Captions"]
    assert len(tr[3]["items"]) == 1  # the caption moved up with them
    start, dur, bg = tr[0]["items"][0]
    assert bg["props"]["Scaling"] == 2 and bg["props"]["ZoomX"] > 3  # Fit, then zoomed to cover the 9:16 frame
    assert bg["tools"]["CF_LayoutBlur"]["vals"]["XBlurSize"] == pytest.approx(0.6 * L.BLUR_MAX)
    assert bg["tools"]["CF_LayoutBlur"]["conn"]["Input"] == "MediaIn1"
    assert bg["tools"]["MediaOut1"]["conn"]["Input"] == "CF_LayoutDim"
    for t in (tr[1], tr[2]):
        (s, du, it), = t["items"]
        assert (s, du) == (86500, 300) and it["media_type"] == 1 and it["left"] == 1200  # video only, same frames
    cam = tr[2]["items"][0][2]["props"]
    assert cam["CropLeft"] == pytest.approx(0.72 * 3413.33) and cam["CropBottom"] == pytest.approx(0.7 * 1920)
    assert "tools" in bg and "CF_LayoutBlur" not in tr[1]["items"][0][2]["tools"]  # no blur on the gameplay


@needs_luajit
def test_reapplying_replaces_the_copies(tmp_path):
    d = L.list_layouts()["Gameplay · blurred background"]
    plan = L.plan(d, TW, TH, SW, SH)
    clips = [{"track": 1, "start": 86500, "name": "stream.mkv", "layers": plan},
             {"track": 1, "start": 86800, "name": "stream.mkv", "layers": plan}]
    res, lines = call(tmp_path, "layout_apply", {"timeline_id": "tl-1234-abcd", "clips": clips})
    assert res["clips"] == 2 and res["copies"] == 2
    tr = tracks_of(lines)
    assert [len(t["items"]) for t in tr] == [2, 2, 1]
    assert [i[2]["left"] for i in tr[1]["items"]] == [1200, 2000]


@needs_luajit
def test_apply_refuses_another_timeline(tmp_path):
    res, _ = call(tmp_path, "layout_apply", {"timeline_id": "other", "clips": []})
    assert "timeline changed" in res["error"]


@needs_luajit
def test_frame_export_hides_captions_then_shows_them_again(tmp_path):
    res, lines = call(tmp_path, "frame", {"kind": "timeline", "path": "/tmp/f.jpg"})
    assert res["width"] == 1080 and res["height"] == 1920 and res["image_w"] == 900, res
    exp = json.loads(next(x for x in lines if x.startswith("EXPORT")).split("\t", 1)[1])
    assert exp == {"hidden": [2], "kind": "timeline", "offset": 110, "path": "/tmp/f.jpg"}
    assert "TOGGLES\t2" in lines  # off for the export, back on after
    res, lines = call(tmp_path, "frame", {"kind": "source", "path": "/tmp/s.jpg"})
    exp = json.loads(next(x for x in lines if x.startswith("EXPORT")).split("\t", 1)[1])
    assert exp["kind"] == "source" and exp["offset"] == 1210 and res["source_w"] == 1920  # left offset + 10 frames


@needs_luajit
def test_grab_reads_the_stack_under_the_playhead(tmp_path):
    res, _ = call(tmp_path, "layout_grab", None, scenario="layout_grab")
    assert [i["track"] for i in res["items"]] == [1, 3] and res["items"][0]["blur"] == 30
    assert res["items"][1]["props"]["CropLeft"] == 1382.4 and res["items"][0]["behavior"] == "scaleToCrop"
    assert res["crop_max"] == [3413.33, 1920]  # measured on the cropped clip...
    res2, lines = call(tmp_path, "layout_grab", None, scenario="layout_grab")
    cam = tracks_of(lines)[2]["items"][0][2]["props"]
    assert cam["CropLeft"] == 1382.4 and cam["CropBottom"] == 756  # ...which got its own crop back
    d = L.from_grab(res)
    assert [x["role"] for x in d["layers"]] == ["background", "gameplay"] and d["layers"][0]["fill"]
