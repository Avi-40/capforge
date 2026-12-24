from capforge.captions import (Caption, CaptionDoc, Style, Word, apply_fixes, caption_text, format_word,
                               group_words, srt_ts, timed, to_srt, word_index_at)


def W(text, s, e, punch=False):
    return Word(text, s, e, punch)


WORDS = [W("Dekho", 0.0, 0.3), W("bhai", 0.3, 0.5), W("ab", 0.5, 0.7), W("kitne", 0.7, 1.0),
         W("sahi", 1.0, 1.2), W("tareeke.", 1.2, 1.6), W("Main", 2.5, 2.7), W("dikhata", 2.7, 3.0),
         W("hoon", 3.0, 3.2)]


def test_group_by_word_count():
    caps = group_words(WORDS, Style(words_per_caption=3))
    assert [len(c.words) for c in caps] == [3, 3, 3]


def test_group_breaks_on_pause_and_sentence_end():
    caps = group_words(WORDS, Style(words_per_caption=4))
    # "tareeke." ends a sentence and there's a 0.9 s pause before "Main"
    assert [c.words[-1].text for c in caps] == ["kitne", "tareeke.", "hoon"]


def test_group_max_duration():
    slow = [W(f"w{i}", i * 0.6, i * 0.6 + 0.5) for i in range(6)]
    caps = group_words(slow, Style(words_per_caption=4, max_duration=1.2))
    assert all(c.end - c.start <= 1.2 for c in caps)


def test_one_word_per_caption():
    caps = group_words(WORDS, Style(words_per_caption=1))
    assert len(caps) == len(WORDS)


def test_format_punctuation_and_case():
    st = Style(punctuation=False, case="upper")
    assert format_word("tareeke.", st) == "TAREEKE"
    assert format_word("don't,", st) == "DON'T"
    assert format_word("₹150", st) == "₹150"
    assert format_word("2.5", st) == "2.5"
    assert format_word("kya?", Style(case="title")) == "Kya?"
    assert format_word("BHAI", Style(case="lower")) == "bhai"
    assert format_word("bhai", Style(), punch=True) == "BHAI"


def test_caption_text():
    c = Caption([W("Dekho", 0, 1), W("bhai,", 1, 2, punch=True)])
    assert caption_text(c, Style(punctuation=False)) == "Dekho BHAI"


def test_timed_bridges_small_gaps_and_never_overlaps():
    caps = [Caption([W("a", 0.0, 0.5)]), Caption([W("b", 0.6, 0.8)]), Caption([W("c", 2.0, 2.05)])]
    rows = timed(caps, Style())
    assert rows[0][1] == 0.6           # 0.1 s gap bridged
    assert rows[1][1] == 1.2           # big gap kept; 0.2 s caption held, then stretched to the 0.6 s minimum
    assert rows[2][1] >= 2.25          # min duration applied
    for (s1, e1, _), (s2, _, _) in zip(rows, rows[1:]):
        assert e1 <= s2


def test_srt():
    assert srt_ts(3725.5) == "01:02:05,500"
    caps = group_words(WORDS[:3], Style(words_per_caption=3))
    out = to_srt(caps, Style())
    assert out.startswith("1\n00:00:00,000 --> 00:00:01,000\nDekho bhai ab\n")  # held 0.3 s after the last word
    assert to_srt(caps, Style(), offset=10).splitlines()[1].startswith("00:00:10,000")


def test_split_merge_delete_undo_redo():
    doc = CaptionDoc(group_words(WORDS, Style(words_per_caption=3)))
    assert doc.split(0, 1)
    assert [len(c.words) for c in doc.caps] == [1, 2, 3, 3]
    assert doc.merge_next(0)
    assert [len(c.words) for c in doc.caps] == [3, 3, 3]
    doc.delete(2)
    assert len(doc.caps) == 2
    assert doc.undo() and len(doc.caps) == 3
    assert doc.undo() and [len(c.words) for c in doc.caps] == [1, 2, 3, 3]
    assert doc.redo() and len(doc.caps) == 3
    assert not doc.split(0, 0)


def test_edit_display_learns_fix_but_ignores_formatting():
    doc = CaptionDoc([Caption([W("Jason", 0, 0.5), W("bhai.", 0.5, 1)])])
    st = Style(punctuation=False, case="upper")
    assert not doc.edit_display(0, "JASON BHAI", st)          # only formatting differs
    assert doc.edit_display(0, "AAYAN BHAI", st)
    assert doc.caps[0].words[0].text == "aayan"
    assert doc.caps[0].words[1].text == "bhai."                # untouched raw word kept
    assert doc.fixes == {"jason": "aayan"}
    ws = apply_fixes([W("Jason,", 0, 1)], doc.fixes)
    assert ws[0].text == "aayan,"


def test_edit_with_different_word_count_respreads_time():
    doc = CaptionDoc([Caption([W("a", 1.0, 1.5), W("b", 1.5, 2.0)])])
    doc.set_text(0, "x y z w")
    ws = doc.caps[0].words
    assert len(ws) == 4 and ws[0].start == 1.0 and abs(ws[-1].end - 2.0) < 1e-9


def test_regroup_keeps_edits():
    doc = CaptionDoc(group_words(WORDS, Style(words_per_caption=3)))
    doc.edit_display(0, "Dekho bhai abhi", Style())
    doc.regroup(Style(words_per_caption=1))
    assert doc.caps[2].words[0].text == "abhi"
    assert len(doc.caps) == len(WORDS)


def test_roundtrip_dict():
    doc = CaptionDoc(group_words(WORDS, Style()))
    doc.fixes = {"a": "b"}
    doc.caps[0].words[0].punch = True
    doc2 = CaptionDoc.from_dict(doc.to_dict())
    assert doc2.to_dict() == doc.to_dict()


def test_word_index_at():
    assert word_index_at("Dekho bhai ab", 6) == 1
    assert word_index_at("Dekho bhai ab", 7) == 2   # inside "bhai" -> bhai stays left
    assert word_index_at("Dekho bhai ab", 0) == 0


def test_word_colours_are_saved_and_undoable():
    from capforge.captions import CaptionDoc, Caption, Word
    doc = CaptionDoc([Caption([Word("saari", 0, 0.3), Word("doori", 0.3, 0.6)])])
    doc.set_color(0, [1], "#ff0000")
    doc.set_color(0, [0], "")
    assert [w.color for w in doc.caps[0].words] == ["", "#ff0000"]
    again = CaptionDoc.from_dict(doc.to_dict())
    assert [w.color for w in again.caps[0].words] == ["", "#ff0000"]
    doc.undo()
    assert [w.color for w in doc.caps[0].words] == [None, "#ff0000"]
    doc.set_color(0, None, None)  # whole caption back to automatic
    assert [w.color for w in doc.caps[0].words] == [None, None]


def test_words_in_range_for_colouring():
    from capforge.ui.captions_page import words_in_range
    t = "Kya bhai kaisa?"
    assert words_in_range(t, 0, 8) == [0, 1]       # "Kya bhai" selected
    assert words_in_range(t, 0, 9) == [0, 1]       # with the space after it
    assert words_in_range(t, 5, 12) == [1, 2]      # starts inside "bhai", ends inside "kaisa?"
    assert words_in_range(t, 4, 8) == [1]          # just "bhai"
    assert words_in_range(t, 0, len(t)) == [0, 1, 2]
    assert words_in_range(t, 6, 6) == [1]          # cursor inside "bhai"
    assert words_in_range(t, 8, 8) == [1]          # cursor right after "bhai"
    assert words_in_range(t, 0, 0) == [0]
