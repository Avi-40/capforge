"""Comic looks: plates, tilt, flash, hard entrances, the look editor's controls and capforge-render."""
import copy
import os
import shutil
import subprocess

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from capforge import motion, render, store  # noqa: E402
from capforge.ass_export import rows_from_srt, to_ass  # noqa: E402
from capforge.captions import Style  # noqa: E402

CUES = [(i * 0.32, i * 0.32 + 0.3, w) for i, w in enumerate("and then it just BROKE completely".split())]
WORDS = [{"text": "just", "start": 0, "emph": False}, {"text": "completely", "start": 12, "emph": False}]


def look(name="Comic Hit"):
    return motion.normalize_look(copy.deepcopy(store.COMIC_KITS[name]))


def spec(lk, index=0, dur=48):
    return motion.spec("just completely", WORDS, dur, 24.0, lk, index)


def test_flash_blinks_the_key_word_for_two_film_frames():
    sp = spec(look())
    col = [motion.spec_char_color(sp, 6, f, "base").lower() for f in range(48)]
    lit = [f for f, c in enumerate(col) if c == "#1ffffb"]
    assert len(lit) == 2 and lit[0] > 12 and col[lit[0] - 1] == col[lit[1] + 1] == "#ff5a36"


def test_slam_is_three_hard_poses():
    sp = spec(look("Spray Tag"))
    size = [round(motion.spec_char_state(sp, 0, f)["CharacterSizeX"], 2) for f in range(1, 12)]
    assert set(size) == {0.6, 1.2, 1.0} and size[-1] == 1.0


def test_tilt_alternates_and_plates_are_cleaned():
    lk = look()
    assert spec(lk, 0)["tilt"] == -spec(lk, 1)["tilt"] == 3.0
    assert motion.clean_plates([{"color": "#fff"}, {"x": 1}, None, "x"]) == [{"color": "#fff", "x": 0.0, "y": 0.0}]
    assert motion.clean_plates(None) == [] and len(motion.clean_plates([{"color": "#1"}] * 5)) == motion.MAX_PLATES


def test_jolt_comes_home():
    for p in spec(look("Dimension Jolt"))["plates"]:
        assert p["keys"][-1][1] == p["offset"] or tuple(p["keys"][-1][1]) == tuple(p["offset"])
        assert p["keys"][0][1] != p["offset"]


def test_old_looks_have_no_print_effects():
    for name, kit in store.BUILTIN_KITS.items():
        if name not in store.COMIC_KITS:
            sp = spec(motion.normalize_look(copy.deepcopy(kit)))
            assert (sp["plates"], sp["box_plates"], sp["tilt"]) == ([], [], 0), name


def test_render_frames_are_repeatable_and_empty_between():
    lk = look("Dimension Jolt")
    caps = render.build(CUES, lk, 3, "as_spoken", "middle", 24.0)
    n = caps[-1]["end_frame"] + 2
    a, b = ([bytes(f) for f in render.frames(caps, lk, (180, 320), "middle", n)] for _ in range(2))
    assert a == b and len(a) == n and any(a[5]) and not any(a[-1])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_render_writes_a_see_through_video(tmp_path):
    srt = tmp_path / "a.srt"
    srt.write_text("1\n00:00:00,100 --> 00:00:00,600\nBOOM\n")
    assert render.main([str(srt), "--kit", "Comic Hit", "--size", "180x320", "--fps", "24"]) == 0
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt", "-of", "csv=p=0",
                        str(tmp_path / "a.mov")], capture_output=True, text=True)
    assert r.stdout.startswith("prores,yuva444p")


def test_ass_draws_plates_and_the_box_shadow():
    rows = rows_from_srt(CUES, Style(words_per_caption=3))
    hit = [ln for ln in to_ass(rows, Style(), look()).splitlines() if ln.startswith("Dialogue")]
    assert len(hit) == 2 * 3 and "\\frz3.0" in hit[0]  # two plates and the text, per caption
    box = [ln for ln in to_ass(rows, Style(), look("Caption Box")).splitlines() if ln.startswith("Dialogue")]
    assert len(box) == 2 * 2


def test_editor_keeps_and_edits_print_effects():
    from types import SimpleNamespace
    from capforge.ui.style_page import StylePage
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    sp = StylePage(SimpleNamespace(settings={"kit": "Comic Hit", "video": "short"}))
    want = look()["advanced"]
    sp.size.spin.setValue(0.12)  # touching anything else must not lose them
    got = sp.look["advanced"]
    assert got["plates"] == want["plates"] and got["tilt"] == 3.0 and got["flash"] == want["flash"]
    sp.plate_dist.spin.setValue(0.134)
    p = sp.look["advanced"]["plates"]
    assert abs(motion.plate_distance(p) - 0.134) < 1e-3 and p[0]["x"] < 0 < p[1]["x"]
    sp.plates_on.setChecked(False)
    assert sp.look["advanced"]["plates"] == [] and sp.plate_row.isHidden()
    sp._reset("font")
    assert sp.look["advanced"]["plates"] == want["plates"] and not sp.plate_row.isHidden()
    sp.kit.setCurrentText("Caption Box")
    sp.box_op.spin.setValue(0.9)
    assert sp.look["advanced"]["box"]["plates"] == store.COMIC_KITS["Caption Box"]["advanced"]["box"]["plates"]
    sp.kit.setCurrentText("Shorts Pop")
    sp.size.spin.setValue(0.08)
    assert sp.look["advanced"]["plates"] == [] and sp.look["advanced"]["box"]["plates"] == []
    app.processEvents()
