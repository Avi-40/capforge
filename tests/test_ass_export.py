import re

from capforge import ass_export, store
from capforge.ass_export import ass_alpha, ass_color, ass_time, read_srt, rows_from_srt, to_ass
from capforge.captions import Style, Word, group_words, timed


def W(text, s, e, punch=False):
    return Word(text, s, e, punch)


WORDS = [W("Mutated", 0.0, 0.4), W("strawberries", 0.4, 1.0), W("dikh", 1.0, 1.2),
         W("Kyle", 2.0, 2.3), W("kya", 2.3, 2.5), W("karta", 2.5, 2.8), W("hai?", 2.8, 3.2)]


def _dialogues(ass: str) -> list[str]:
    return [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]


def _top_layers(ass: str) -> list[str]:
    """The text layer of each caption (the highest layer number at each start time)."""
    best = {}
    for ln in _dialogues(ass):
        layer, start = ln.split(",")[0], ln.split(",")[1]
        n = int(layer.split()[-1])
        if start not in best or n > best[start][0]:
            best[start] = (n, ln)
    return [ln for _, ln in sorted(best.values(), key=lambda v: v[1].split(",")[1])]


def test_helpers():
    assert ass_color("#fff000") == "&H00F0FF&"
    assert ass_color("#ff2a2a") == "&H2A2AFF&"
    assert ass_alpha(1.0) == "&H00&" and ass_alpha(0.0) == "&HFF&"
    assert ass_time(61.234) == "0:01:01.23"


def test_big_stakes_look():
    style = Style(words_per_caption=4)
    rows = timed(group_words(WORDS, style), style)
    ass = to_ass(rows, style, store.BUILTIN_KITS["Big Stakes"], (1080, 1920), "middle", 60)
    assert "Style: Cap,Poppins," in ass
    tops = _top_layers(ass)
    assert len(tops) == 2  # the pause after "dikh" splits the line
    # CAPS, words fade in one by one when said (0.3 s / speed 0.8 = 22 frames ≈ 366 ms)
    assert "MUTATED" in tops[0] and "\\alpha&HFF&\\t(0,366," in tops[0]
    # key word in the first colour, the ?-line all in the emphasis red
    assert "&H00F0FF&" in tops[0]
    assert tops[1].count("\\1c&H2A2AFF&") == 4
    # shadow and two glow layers under the text
    assert len(_dialogues(ass)) == 2 * 4


def test_position_and_nudge():
    style = Style()
    rows = timed(group_words(WORDS[:3], style), style)
    look = store.BUILTIN_KITS["Big Stakes"]
    y0 = float(re.search(r"\\pos\([\d.]+,([\d.]+)\)", _top_layers(to_ass(rows, style, look))[0]).group(1))
    y1 = float(re.search(r"\\pos\([\d.]+,([\d.]+)\)",
                         _top_layers(to_ass(rows, style, look, nudge=-0.1))[0]).group(1))
    assert 700 < y0 < 840            # middle + the look's 0.1 nudge: 40% down a 1920 frame
    assert abs((y1 - y0) - 192) < 1  # nudge -0.1 moves it down a tenth of the frame


def test_followed_caption_cuts_instead_of_fading():
    style = Style(words_per_caption=2, hold=0.0, bridge_gap=1.0)
    rows = timed(group_words([W("a1", 0, 0.5), W("b1", 0.5, 1.0), W("c1", 1.0, 1.5), W("d1", 1.5, 2.0)], style),
                 style)
    tops = _top_layers(to_ass(rows, style, store.BUILTIN_KITS["Big Stakes"]))
    assert "\\fad" not in tops[0]          # the next caption starts straight away
    assert "\\fad(0,300)" in tops[-1]      # the last one fades out


def test_static_shows_whole_caption_on_first_frame():
    style = Style()
    rows = timed(group_words(WORDS[:3], style), style)
    top = _top_layers(to_ass(rows, style, store.BUILTIN_KITS["Big Stakes"], entrance=False))[0]
    assert "\\alpha&HFF&" not in top and "\\fad(" not in top.split("}")[0].replace("\\fad(0,", "")


def test_srt_in(tmp_path):
    p = tmp_path / "s.srt"
    p.write_text("1\n00:00:00,000 --> 00:00:01,000\nye to *RED* *HULK*\n\n"
                 "2\n00:00:01,500 --> 00:00:02,000\nhai\n", encoding="utf-8")
    cues = read_srt(p)
    assert cues[0] == (0.0, 1.0, "ye to *RED* *HULK*")
    rows = rows_from_srt(cues, Style())
    assert [w.text for w in rows[0][2].words] == ["ye", "to", "RED", "HULK"]
    assert [w.punch for w in rows[0][2].words] == [False, False, True, True]
    assert rows[0][0] == 0.0 and rows[0][1] == 1.0
    starts = [w.start for w in rows[0][2].words]
    assert starts == sorted(starts) and starts[-1] < 1.0


def test_word_level_srt_is_regrouped(tmp_path):
    p = tmp_path / "w.srt"
    from capforge.captions import srt_ts
    p.write_text("".join(f"{i + 1}\n{srt_ts(i * 0.4)} --> {srt_ts(i * 0.4 + 0.3)}\nw{i}\n\n" for i in range(6)),
                 encoding="utf-8")
    rows = rows_from_srt(read_srt(p), Style(words_per_caption=3))
    assert [len(r[2].words) for r in rows] == [3, 3]


def test_cli(tmp_path):
    p = tmp_path / "c.srt"
    p.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello there\n", encoding="utf-8")
    out = tmp_path / "c.ass"
    assert ass_export.main([str(p), "--kit", "Long · Clean", "--size", "1920x1080", "-o", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "PlayResX: 1920" in text and "Style: Cap,Inter," in text


def test_spoken_word_lights_up_and_shadow_stays_black():
    style = Style(words_per_caption=4)
    rows = timed(group_words(WORDS[:3], style), style)
    lines = _dialogues(to_ass(rows, style, store.BUILTIN_KITS["Long · Spoken Word"], (1920, 1080), "bottom"))
    shadow, text = lines[0], lines[-1]
    yellow, white = ass_color("#ffe53b"), ass_color("#ffffff")
    # every word turns yellow when it's said, and back to white when the next one starts (the last one stays)
    assert text.count(f"\\1c{yellow}") == 3 and f"\\t(400,440,\\1c{yellow}" in text
    assert f"\\t(400,440,\\1c{white}" in text and f"\\t(1000,1040,\\1c{white}" in text
    assert yellow not in shadow and white not in shadow and ass_color("#000000") in shadow


def test_karaoke_waits_in_grey_then_lights_up():
    style = Style(words_per_caption=4)
    rows = timed(group_words(WORDS[:3], style), style)
    look = {**store.BUILTIN_KITS["Long · Spoken Word"],
            "highlight": {"mode": "karaoke", "colors": ["#00f0ff"], "upcoming": "#777777", "upcoming_opacity": 0.6}}
    text = _dialogues(to_ass(rows, style, look, (1920, 1080), "bottom"))[-1]
    assert text.count(f"\\1c{ass_color('#777777')}") == 3 and text.count(f"\\1c{ass_color('#00f0ff')}") == 3
