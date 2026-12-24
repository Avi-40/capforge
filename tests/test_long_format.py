"""Long-video kits and closed-caption (.srt for the player's CC button) export."""
import re
import shutil

import pytest

from capforge import config, store
from capforge.captions import CCStyle, Word, cc_cues, split_lines, to_cc_srt


def W(text, s, e, punch=False):
    return Word(text, s, e, punch)


def talk(text: str, start=0.0, step=0.3):
    out, t = [], start
    for tok in text.split():
        out.append(W(tok, t, t + step - 0.05))
        t += step
    return out


# ---------------------------------------------------------------- closed captions

def test_cc_breaks_on_sentences_and_keeps_case_and_punctuation():
    words = talk("Dekho bhai, ye mission bahut tough hai. Ab hum bank lootenge!")
    words[0].punch = True  # PUNCH is on-screen styling: never CAPS in closed captions
    cues = cc_cues(words)
    assert [c[2] for c in cues] == ["Dekho bhai, ye mission bahut tough hai.", "Ab hum bank lootenge!"]


def test_cc_cues_fit_two_lines_of_42():
    words = talk(" ".join(["paisa"] * 60))
    cues = cc_cues(words)
    assert len(cues) > 1
    for _, _, text in cues:
        lines = text.split("\n")
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)


def test_cc_breaks_on_long_pause_and_max_duration():
    words = talk("pehla hissa") + talk("doosra hissa", start=5.0)
    assert [c[2] for c in cc_cues(words)] == ["pehla hissa", "doosra hissa"]
    slow = talk(" ".join(["ek"] * 20), step=0.9)  # 18 s of slow words, no punctuation
    assert all(e - s <= CCStyle().max_duration + CCStyle().hold + 1e-6 for s, e, _ in cc_cues(slow))


def test_cc_timing_holds_but_never_overlaps():
    words = talk("Pehli line.") + talk("Doosri line.", start=0.8)
    cues = cc_cues(words)
    for (s0, e0, _), (s1, _, _) in zip(cues, cues[1:]):
        assert s0 < e0 <= s1
    # a lone short line is held for the minimum time
    (s, e, _), = cc_cues([W("Haan.", 3.0, 3.2)])
    assert e - s >= CCStyle().min_duration


def test_split_lines_balances_and_prefers_punctuation():
    toks = "ye wala mission bahut mushkil hai, lekin hum isko aaram se kar lenge".split()
    a, b = split_lines(toks, 42)
    assert a.endswith("hai,") and len(a) <= 42 and len(b) <= 42
    assert split_lines(["short", "line"], 42) == ["short line"]


def test_cc_srt_format_and_offset():
    srt = to_cc_srt(talk("Hello doston."), offset=60.0)
    assert re.match(r"1\n00:01:00,000 --> 00:01:0\d,\d{3}\nHello doston.\n$", srt), srt


def test_cc_without_punctuation():
    cues = cc_cues(talk("Kya baat hai, bhai!"), CCStyle(punctuation=False))
    assert cues[0][2] == "Kya baat hai bhai"


# ---------------------------------------------------------------- long-video kits

LONG = ["Big Stakes · Long", "Long · Clean", "Long · Boxed", "Long · Spoken Word"]


def test_long_kits_are_built_in_with_a_format_hint():
    kits = store.list_kits()
    for name in LONG:
        fmt = store.kit_format(kits[name])
        assert fmt["video"] == "long" and fmt["position"] == "bottom" and fmt["words"] >= 5, name
        assert kits[name]["advanced"]["wrap"] > 0, name  # never runs off a 16:9 frame
    assert store.kit_format(kits["Big Stakes"]) == {}  # Shorts kits leave the Captions page alone
    bl, b = kits["Big Stakes · Long"], kits["Big Stakes"]
    assert bl["font"]["family"] == b["font"]["family"] and bl["font"]["size"] < b["font"]["size"]
    assert bl["highlight"]["colors"] == b["highlight"]["colors"]
    assert kits["Long · Boxed"]["advanced"]["box"]["on"] is True


def test_saved_copy_of_a_long_kit_keeps_its_format(tmp_path):
    look = store.list_kits()["Long · Clean"]
    store.save_kit("My long", look, {"font"})
    assert store.kit_format(store.list_kits()["My long"])["words"] == 8


def test_project_remembers_timeline_start():
    p = store.Project("tl-x")
    p.timeline_start, p.mark_in = 86400, 87000
    p.save()
    assert store.Project.load("tl-x").timeline_start == 86400
    assert config.PROJECTS.exists()


@pytest.mark.skipif(not shutil.which("luajit"), reason="luajit not installed")
@pytest.mark.parametrize("name", LONG)
def test_long_kits_place_cleanly(tmp_path, name):
    from capforge import resolve_link as rl
    from test_lua_link import make_payload, run
    _, res, _ = run(tmp_path, rl.build_script("place", "lk", make_payload(store.list_kits()[name])))
    assert res["warnings"] == [], res
    assert res["placed"] > 0
