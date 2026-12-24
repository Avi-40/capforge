from capforge.engines._fw_worker import collapsed, drop_loops, retime, spread


def W(w, s, e):
    return {"w": w, "s": s, "e": e}


def starts(words):
    return [round(w["s"], 2) for w in words]


def test_collapsed_spots_failed_alignment():
    good = [W("a", 0, 0.3), W("b", 0.3, 0.6), W("c", 0.6, 0.9), W("d", 0.9, 1.2)]
    assert not collapsed(good)
    # every word after the first stamped on the chunk's end
    assert collapsed([W("a", 0, 0.3)] + [W(x, 30.0, 30.0) for x in "bcde"])
    # back-to-back words sharing one start, even with lengths
    assert collapsed([W("a", 1, 1.4), W("b", 2, 2.2), W("c", 2, 2.5), W("d", 2, 2.9)])
    assert not collapsed([W("a", 0, 0), W("b", 0, 0)])  # too few to judge


def test_drop_loops_keeps_a_loop_once():
    words = [W("hi", 0, 0.3)] + [W("nan", 5, 5) for _ in range(6)] + [W("bye", 6, 6.3)]
    assert [w["w"] for w in drop_loops(words)] == ["hi", "nan", "bye"]
    phrase = [W(x, 9, 9) for x in ["vo", "teri"] * 4]
    assert [w["w"] for w in drop_loops(phrase)] == ["vo", "teri"]
    real = [W("chalo", 0, 0.4), W("chalo", 0.4, 0.8)]  # said twice on purpose: kept
    assert len(drop_loops(real)) == 2


def test_spread_fills_the_span_in_order():
    out = spread([W("a", 0, 0), W("bbbb", 0, 0)], 10.0, 15.0)
    assert starts(out) == [10.0, 11.0] and out[-1]["e"] == 15.0


def test_retime_keeps_words_and_takes_times():
    orig = [W(x, 301, 301) for x in "hug karo bhai of course".split()]
    redo = [W(x, 301.5 + i * 0.4, 301.8 + i * 0.4) for i, x in enumerate("Chhaag karoge of course".split())]
    out = retime(orig, redo, 301, 306)
    assert [w["w"] for w in out] == ["hug", "karo", "bhai", "of", "course"]
    assert starts(out) == sorted(starts(out)) and len(set(starts(out))) == 5
    assert out[0]["s"] == 301.5 and starts(out)[-2:] == [302.3, 302.7]  # of / course from the redo
    assert not collapsed(out)


def test_retime_takes_phrases_only_the_redo_heard():
    orig = [W("This", 38, 38), W("is", 64, 64)]  # the long pass looped and lost the rest
    said = "This is ok jason see ya tell me how".split()
    redo = [W(x, 38 + i * 0.5, 38.4 + i * 0.5) for i, x in enumerate(said)]
    out = retime(orig, redo, 34, 64)
    assert [w["w"] for w in out] == said
    assert starts(out) == [38 + i * 0.5 for i in range(len(said))]


def test_retime_places_words_the_redo_missed():
    orig = [W(x, 10, 10) for x in "a b c d".split()]
    redo = [W("a", 10, 10.3), W("d", 12, 12.3)]
    out = retime(orig, redo, 10, 13)
    assert [w["w"] for w in out] == ["a", "b", "c", "d"]
    assert 10.3 <= out[1]["s"] < out[2]["s"] < 12.0
