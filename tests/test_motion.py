import copy

import pytest

from capforge import motion, store
from capforge.motion import PRESETS, apply_preset, char_state, follower_keys, recipe, value_at


def look_with(preset, **hl):
    lk = copy.deepcopy(store.DEFAULT_LOOK)
    lk["animation"] = apply_preset(lk["animation"], preset)
    lk["highlight"].update(hl)
    return lk


WORDS = [{"text": "WHATEVER", "start": 0}, {"text": "CAR", "start": 20}, {"text": "NOLAN", "start": 35}]
TEXT = "WHATEVER CAR NOLAN"


def visible(layer, f):
    n = len(TEXT)
    s, e = value_at(layer["start"], f), value_at(layer["end"], f)
    return "".join(c if s <= (i + 0.5) / n <= e else "_" for i, c in enumerate(TEXT))


def test_karaoke_layers_follow_speech():
    r = recipe(TEXT, WORDS, 60, 60, look_with("spoken", mode="karaoke"), index=1)
    names = [l["name"] for l in r["layers"]]
    assert names == ["Upcoming", "Spoken", "Highlight"]
    up, spoken, hl = r["layers"]
    assert visible(up, 0) == TEXT and up["decor"] and up["color"] == store.DEFAULT_LOOK["highlight"]["upcoming"]
    assert visible(spoken, 23) == "WHATEVER C________"  # mid-wipe: brightens smoothly
    assert visible(spoken, 28) == "WHATEVER CAR______"
    assert visible(hl, 25) == "_________CAR______" and hl["color"] == motion.DEFAULT_HIGHLIGHT["colors"][1]
    assert visible(hl, 50) == "_____________NOLAN"


def test_word_mode_one_layer_per_word_timed_to_speech():
    lk = look_with("rise")
    lk["animation"]["by"] = "word"
    r = recipe(TEXT, WORDS, 60, 60, lk)
    assert [l["name"] for l in r["layers"]] == ["Word1", "Word2", "Word3"]
    car = r["layers"][1]
    assert visible(car, 0) == "_________CAR______"
    op = car["fol"]["num"]["Opacity1"]
    assert value_at(op, 0) == 0.0 and 0 < value_at(op, 20) < 1 and value_at(op, 40) == 1.0  # fading in as "car" is said


@pytest.mark.parametrize("key", list(PRESETS))
def test_every_preset_builds_sane_keys(key):
    r = recipe(TEXT, WORDS, 90, 60, look_with(key), index=0)
    assert r["layers"]
    for lay in r["layers"]:
        for ks in list(lay["fol"].get("num", {}).values()) + list(lay["fol"].get("pt", {}).values()):
            frames = [k[0] for k in ks]
            assert frames == sorted(set(frames)) and frames[0] >= 0
        op = lay["fol"].get("num", {}).get("Opacity1")
        if op and lay["name"] not in ("Sweep", "Echo1", "Echo2"):
            mode = PRESETS[key][3].get("mode", "inout")
            on = 62 if PRESETS[key][3].get("by") == "word" else 45  # word layers start when the word is said
            assert value_at(op, on) == pytest.approx(1.0, abs=0.01), (key, op)  # fully on mid-caption
            if mode == "inout":
                assert value_at(op, 400) == pytest.approx(0.0, abs=0.01)


def test_out_animation_ends_inside_caption():
    f = follower_keys(apply_preset(motion.DEFAULT_ANIMATION, "rise"), 60, 90, [0], 13)
    last = max(k[-1][0] for k in f["num"].values())
    assert last + 1.0 * 12 <= 90  # last char (delay 1 x 12) finishes by the end


def test_char_state_delay_and_order():
    f = follower_keys(apply_preset(motion.DEFAULT_ANIMATION, "rise"), 60, 90, [0], 5)
    a, e = char_state(f, 0, 5, 6), char_state(f, 4, 5, 6)
    assert a["Opacity1"] > e["Opacity1"]
    f["order"] = 1
    assert char_state(f, 4, 5, 6)["Opacity1"] > char_state(f, 0, 5, 6)["Opacity1"]


def test_old_kits_get_new_keys():
    old = {"font": {"family": "Inter"}, "animation": {"by": "line", "distance": 1.5}, "effects": {}}
    lk = motion.normalize_look(old)
    assert lk["animation"]["motion"] == 1.5 and lk["highlight"]["mode"] == "off" and lk["font"]["caps"] is False


def test_pick_keywords():
    w = lambda *ts: [{"text": t} for t in ts]  # noqa: E731
    assert motion.pick_keywords(w("WHATEVER", "CAR", "NOLAN")) == {0}
    assert motion.pick_keywords(w("WHEN", "HE", "WAS", "IN", "HIGH", "SCHOOL")) == {5, 4}
    assert motion.pick_keywords(w("ab", "hai", "na")) == set()
    assert motion.pick_keywords([{"text": "kya"}, {"text": "CAR", "punch": True}]) == {1}


def test_keywords_mode_and_line_fade():
    lk = store.list_kits()["Big Stakes"]
    words = [{"text": "WHATEVER", "start": 0}, {"text": "CAR", "start": 20, "punch": True},
             {"text": "NOLAN", "start": 35}]
    r = recipe(TEXT, words, 60, 60, lk, index=0)
    # no grey layer: each whole word fades in when spoken, key word already in its colour
    assert [l["name"] for l in r["layers"]] == ["Word1", "Word2", "Word3"]
    w1, car, nolan = r["layers"]
    assert car["color"] == "#fff000" and w1["color"] == nolan["color"] == "#ffffff"
    assert visible(car, 0) == "_________CAR______" and car["fol"]["delay"] == 0  # whole word, not per letter
    op = car["fol"]["num"]["Opacity1"]
    assert value_at(op, 10) == 0.0 and 0 < value_at(op, 20) < 1 and value_at(op, 34) == 1.0  # ~0.37 s ease-in, a touch early
    assert value_at(op, 59) == 0.0  # then the fade-out, squeezed into what's left, never cutting the fade-in
    assert r["drift"]["size"][-1][1] == pytest.approx(1.02) and "CharacterSpacing" not in car["fol"]["num"]  # barely grows, no spread
    assert value_at(w1["fol"]["num"]["Opacity1"], 30) == 1.0  # line fades out together, via the Follower
    assert value_at(w1["fol"]["num"]["Opacity1"], 59) == 0.0 and lk["font"]["family"] == "Poppins"
    assert "blend" not in w1


def test_keywords_with_dim_upcoming():
    lk = copy.deepcopy(store.list_kits()["Big Stakes"])
    lk["highlight"]["upcoming_opacity"] = 0.6
    r = recipe(TEXT, WORDS, 60, 60, lk, index=1)
    assert r["layers"][0]["name"] == "Upcoming" and r["layers"][0]["decor"] and not r["layers"][1]["decor"]


def test_question_line_goes_all_emphasis_colour():
    lk = store.list_kits()["Big Stakes"]
    words = [{"text": t, "start": 10 * i, "emph": True} for i, t in enumerate(["BECAUSE", "OF", "YOU?"])]
    r = recipe("BECAUSE OF YOU?", words, 60, 60, lk, index=0)
    assert {l["color"] for l in r["layers"]} == {"#ff2a2a"}
    plain = [dict(w, emph=False) for w in words]
    cols = [recipe("BECAUSE OF YOU", plain, 60, 60, lk, index=i)["layers"][0]["color"] for i in range(3)]
    assert cols == ["#fff000", "#00f0ff", "#22ee55"]  # BECAUSE is the keyword; colour takes turns per caption



def test_keyword_options_and_old_stretch_migration():
    w = [{"text": t} for t in ("WHEN", "HE", "WAS", "IN", "HIGH", "SCHOOL")]
    assert motion.pick_keywords(w, pair=False) == {5}
    assert motion.pick_keywords(w, auto=False) == set()
    old = {"animation": {"preset": "glowup", "stretch": 0.06}}
    a = motion.normalize_look(old)["animation"]
    assert a["grow"] == 0.02 and a["spread"] == 0.0 and "stretch" not in a


# ---------------------------------------------------------------- single Text+ build

from capforge.motion import LAYER_ONLY, needs_layers, parse_overrides, spec, spec_char_color, spec_char_state  # noqa: E402


@pytest.mark.parametrize("key", [k for k in PRESETS if k not in LAYER_ONLY])
@pytest.mark.parametrize("by", ["character", "word", "line"])
def test_every_preset_builds_a_sane_single_spec(key, by):
    lk = look_with(key)
    lk["animation"]["by"] = by
    sp = spec(TEXT, WORDS, 90, 60, lk)
    for ks in list(sp["fol"]["num"].values()) + list(sp["fol"]["pt"].values()):
        frames = [k[0] for k in ks]
        assert frames == sorted(set(frames)) and frames[0] >= 0 and frames[-1] <= 90
    if sp["switch"] is not None:
        assert 0 < sp["switch"] < 89
    mode = lk["animation"]["mode"]
    if mode in ("in", "inout"):
        # nothing is visible on frame 0 except the first letters starting their entrance
        assert spec_char_state(sp, len(TEXT) - 1, 0)["Opacity1"] < 0.05 or sp["delays"] is None
    for i in range(len(TEXT)):  # everything is in place mid-caption (fully in, not yet leaving)
        if TEXT[i] != " " and mode == "inout" and by != "character" and \
                key not in ("neon", "flicker", "glitch", "ripple"):
            st = spec_char_state(sp, i, 64)
            assert st["Opacity1"] > 0.95, (key, by, i, st)


def test_word_spec_times_each_word_to_speech():
    lk = look_with("glowup")
    sp = spec(TEXT, WORDS, 90, 60, lk)
    assert sp["order"] == 6 and sp["delays"] == [[0, 0], [9, 20 - 9], [13, 35 - 9]]  # lead = 40% of 22 frames
    car, nolan = 9, 13
    assert spec_char_state(sp, car, 10)["Opacity1"] == 0.0  # "car" not started yet
    assert 0.3 < spec_char_state(sp, car, 20)["Opacity1"] < 0.9  # half there on its beat
    assert spec_char_state(sp, nolan, 20)["Opacity1"] == 0.0
    # line fade: its own node, the full 0.3 s (18 frames at 60 fps), all letters at once
    assert sp["switch"] is None and sp["fade"] == [[0, 1.0], [71, 1.0], [89, 0.0]]
    # the old way (inside the Follower) is still there for whoever wants it
    lk["advanced"]["fade_node"] = False
    old = spec(TEXT, WORDS, 90, 60, lk)
    assert old["fade"] is None and old["switch"] is not None
    a, b = spec_char_state(old, 0, 84)["Opacity1"], spec_char_state(old, nolan, 84)["Opacity1"]
    assert 0 < a < 1 and abs(a - b) < 1e-9


def test_late_word_keeps_its_beat_and_the_fade_keeps_its_length():
    lk = look_with("glowup")
    words = [{"text": "WHATEVER", "start": 0}, {"text": "CAR", "start": 20}, {"text": "NOLAN", "start": 80}]
    sp = spec(TEXT, words, 90, 60, lk)
    assert sp["delays"][-1] == [13, 80 - 9]  # NOLAN still starts on its beat
    assert sp["fade"][-1][0] - sp["fade"][-2][0] == 18  # and the line still fades for the full 0.3 s
    short = spec(TEXT, words[:2], 20, 60, lk)  # a caption shorter than its fade: fade gets half of it
    assert short["fade"] == [[0, 1.0], [10, 1.0], [19, 0.0]]


def test_line_start_size():
    lk = look_with("glowup")
    lk["animation"].update(grow_from=0.5, grow=0.0, grow_time=0.0)
    assert spec(TEXT, WORDS, 90, 60, lk)["drift"] == {"size": [[0, 0.5], [89, 1.0]], "ease": "linear"}
    lk["animation"].update(grow_time=0.25, grow=0.02)
    assert spec(TEXT, WORDS, 90, 60, lk)["drift"] == {"size": [[0, 0.5], [15, 1.02], [89, 1.02]], "ease": "smooth"}
    lk["animation"].update(grow_from=1.0, grow=0.0)
    assert spec(TEXT, WORDS, 90, 60, lk)["drift"] is None


def test_spec_colours_keywords_and_spoken_word():
    lk = look_with("glowup")
    sp = spec(TEXT, WORDS, 90, 60, lk, index=1)  # Big Stakes-like keywords off by default
    assert sp["colors"] == [] and sp["color_keys"] is None
    lk["highlight"].update(mode="keywords", colors=["#111111", "#222222"], auto_keywords=True)
    sp = spec(TEXT, WORDS, 90, 60, lk, index=1)
    assert sp["colors"] == [[0, 7, "#222222"]]  # WHATEVER = longest real word, second colour (caption 2)
    lk["highlight"].update(mode="active", colors=["#00ff00"])
    sp = spec(TEXT, WORDS, 90, 60, lk)
    assert [k[0] for k in sp["color_keys"]] == [0, 20, 35]
    assert spec_char_color(sp, 10, 25, "#ffffff") == "#00ff00" and spec_char_color(sp, 0, 25, "#ffffff") == "#ffffff"


def test_custom_entrance():
    lk = look_with("rise")
    lk["animation"]["by"] = "word"
    lk["advanced"].update(custom_in=True, in_opacity=0.2, in_size=0.5, in_y=-0.05, overshoot=0.1)
    sp = spec(TEXT, WORDS, 90, 60, lk)
    num, pt = sp["fol"]["num"], sp["fol"]["pt"]
    assert num["Opacity1"][0] == [0, 0.2] and num["CharacterSizeX"][0] == [0, 0.5]
    assert max(v for _, v in num["CharacterSizeX"]) == 1.1 and pt["CharacterOffset"][0] == [0, [0.0, -0.05]]


def test_layer_only_presets_and_build_switch():
    assert needs_layers(look_with("echo")) and not needs_layers(look_with("glowup"))
    lk = look_with("glowup")
    lk["advanced"]["build"] = "layered"
    assert needs_layers(lk)


def test_parse_overrides():
    ok, errs = parse_overrides('Enabled4 = 1\n# note\nGlow.Gain = 2.5 -- brighter\nText.Center = {0.5, 0.3}\n'
                               'Text.Font = "Inter"\nfollower.Opacity1 = off\nBad line\nNope.X = 1\nA = {1}')
    assert ok == [["Template", "Enabled4", 1], ["Glow", "Gain", 2.5], ["Template", "Center", [0.5, 0.3]],
                  ["Template", "Font", "Inter"], ["Follower", "Opacity1", 0]]
    assert len(errs) == 3 and "line 7" in errs[0] and "Nope" in errs[1] and "line 9" in errs[2]


def test_old_kits_get_advanced_defaults():
    lk = motion.normalize_look({"font": {"family": "Inter"}, "advanced": {"box": {"on": True}}})
    assert lk["advanced"]["build"] == "single" and lk["advanced"]["box"]["on"] is True
    assert lk["advanced"]["box"]["opacity"] == 0.6 and lk["font"]["size"] == 0.075


def test_hand_picked_word_colours_win():
    from capforge.motion import word_colors
    lk = look_with("glowup")
    lk["highlight"].update(mode="keywords", colors=["#fff000"], auto_keywords=True)
    words = [{"text": "WHATEVER"}, {"text": "CAR"}, {"text": "NOLAN"}]
    assert word_colors(words, lk, 0)[0] == ["#fff000", "#ffffff", "#ffffff"]  # auto pick: WHATEVER
    words[0]["color"] = ""          # back to plain white
    words[2]["color"] = "#00f0ff"   # and colour another word instead
    assert word_colors(words, lk, 0)[0] == ["#ffffff", "#ffffff", "#00f0ff"]
    sp = spec(TEXT, [dict(w, start=s) for w, s in zip(words, (0, 20, 35))], 90, 60, lk)
    assert sp["colors"] == [[13, 17, "#00f0ff"]]
    lk["animation"]["by"] = "word"
    lk["advanced"]["build"] = "layered"
    r = motion.recipe(TEXT, [dict(w, start=s) for w, s in zip(words, (0, 20, 35))], 90, 60, lk)
    assert [ly["color"] for ly in r["layers"] if ly["name"].startswith("Word")] == ["#ffffff", "#ffffff", "#00f0ff"]
