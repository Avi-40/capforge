import pytest

from capforge import audio, hinglish
from capforge.captions import Word
from capforge.engines import EngineError, drop_collapsed_repeats, transcribe
from capforge.engines.groq import _attach_punctuation, build_prompt, words_from_response
from capforge.engines.parakeet import tokens_to_words


def test_devanagari_detection():
    assert hinglish.has_devanagari("भाई")
    assert not hinglish.has_devanagari("bhai")


def test_romanize_keeps_timing_and_skips_roman():
    words = [Word("देखो", 0, 0.3), Word("bhai", 0.3, 0.5), Word("लोकेशन", 0.5, 1.0)]
    calls = []

    def fake_chat(items):
        calls.append(items)
        return {"देखो": "dekho", "लोकेशन": "location"} and [{"देखो": "dekho", "लोकेशन": "location"}[i]
                                                          for i in items]

    out = hinglish.romanize_words(words, chat=fake_chat)
    assert [w.text for w in out] == ["dekho", "bhai", "location"]
    assert calls == [["देखो", "लोकेशन"]]
    assert (out[2].start, out[2].end) == (0.5, 1.0)


def test_romanize_count_mismatch_keeps_original():
    words = [Word("देखो", 0, 0.3), Word("भाई", 0.3, 0.5)]
    out = hinglish.romanize_words(words, chat=lambda items: ["dekho"])  # wrong length both tries
    assert [w.text for w in out] == ["देखो", "भाई"]


def test_chunk_planning_cuts_in_silences():
    chunks = audio.plan_chunks(100, [(40, 42), (55, 56), (95, 96)], max_len=50)
    assert chunks[0] == (0.0, 41.0)
    assert chunks[-1][1] == 100
    assert all(e - s <= 50 for s, e in chunks)
    assert audio.plan_chunks(30, [], 50) == [(0.0, 30)]
    hard = audio.plan_chunks(120, [], 50)
    assert hard == [(0.0, 50), (50, 100), (100, 120)]


def test_groq_words_offset_and_punctuation():
    resp = {"words": [{"word": "dekho", "start": 0.0, "end": 0.4}, {"word": "bhai", "start": 0.4, "end": 0.8}],
            "segments": [{"text": " Dekho bhai!", "start": 0, "end": 0.8}]}
    ws = words_from_response(resp, offset=60.0)
    assert [w.text for w in ws] == ["Dekho", "bhai!"]
    assert ws[0].start == 60.0 and ws[1].end == 60.8


def test_groq_segment_fallback():
    resp = {"segments": [{"text": "a b", "start": 1.0, "end": 2.0}]}
    ws = words_from_response(resp, 0)
    assert [(w.text, w.start, w.end) for w in ws] == [("a", 1.0, 1.5), ("b", 1.5, 2.0)]


def test_attach_punctuation_skips_mismatch():
    ws = [Word("hello", 0, 1), Word("world", 1, 2)]
    _attach_punctuation(ws, [{"text": "Hello, there world."}], 0)
    assert [w.text for w in ws] == ["Hello,", "world."]


def test_prompt():
    assert build_prompt("hinglish", ["Aayan"]) == ""
    assert build_prompt("english", ["Aayan", "GTA"]) == "Aayan, GTA"


def test_parakeet_tokens_to_words():
    toks = [" I", "'", "ll", " sho", "w", " you", "."]
    st = [0.0, 0.08, 0.08, 0.24, 0.32, 0.5, 0.7]
    ws = tokens_to_words(toks, st, seg_start=2.0, seg_end=3.0, absolute=False)
    assert [w.text for w in ws] == ["I'll", "show", "you."]
    assert ws[0].start == 2.0 and ws[1].start == 2.24 and ws[2].end == 3.0


def test_parakeet_rejects_hindi():
    with pytest.raises(EngineError, match="Hindi"):
        transcribe("parakeet", "x.wav", "hinglish")


def test_groq_clamps_stretched_words():
    resp = {"words": [{"word": "dekho", "start": 0.0, "end": 2.74}], "segments": []}
    w = words_from_response(resp, 0)[0]
    assert abs(w.start - 1.94) < 1e-9 and w.end == 2.74


def test_groq_drops_hallucinated_segments():
    resp = {"words": [{"word": "bhai", "start": 0.1, "end": 0.4}, {"word": "झाल", "start": 5.0, "end": 5.7}],
            "segments": [{"text": " bhai", "start": 0, "end": 0.5, "no_speech_prob": 0.01, "avg_logprob": -0.1},
                         {"text": " झाल", "start": 5.0, "end": 5.72, "no_speech_prob": 0.7, "avg_logprob": -0.4}]}
    assert [w.text for w in words_from_response(resp, 0)] == ["bhai"]


def test_groq_chunks_long_audio(monkeypatch, tmp_path):
    import numpy as np
    from capforge.engines import groq
    monkeypatch.setattr(groq, "api_key", lambda: "k")
    monkeypatch.setattr(audio, "load_pcm", lambda *a, **k: np.zeros(audio.SR * 95, np.float32))
    monkeypatch.setattr(audio, "find_silences", lambda *a, **k: [])
    monkeypatch.setattr(audio, "encode_flac", lambda pcm, path: path)
    calls = []

    def fake_chunk(flac, language, prompt, model):
        calls.append(model)
        return {"words": [{"word": "w", "start": 1.0, "end": 1.2}], "segments": []}
    monkeypatch.setattr(groq, "transcribe_chunk", fake_chunk)
    ws = groq.transcribe("x.wav", "hinglish", [], lambda m, f: None)
    assert len(calls) == 4 and set(calls) == {"whisper-large-v3"}
    assert [w.start for w in ws] == [1.0, 31.0, 61.0, 91.0]


def test_drops_a_collapsed_run_that_is_transcribed_again():
    # what Prime gave on a 33 s clip: the next stretch crammed into one instant, then the same text timed
    said = "What the fuck? Hey kind in the middle of something here. Am I? Bhai kya ho raha hai?".split()
    timed = "What the fuck? Hey, kind of in the middle of something here. Am I? Bye, kya ho gaya?".split()
    words = ([Word("member.", 3.24, 3.94)] + [Word(t, 4.12, 4.12) for t in said]
             + [Word(t, 4.6 + 0.3 * k, 4.8 + 0.3 * k) for k, t in enumerate(timed)])
    words[len(said) + 4] = Word("Hey,", 5.8, 5.8)  # two zero-length words in a row are normal: kept
    words[len(said) + 5] = Word("kind", 5.8, 5.8)
    out = drop_collapsed_repeats(words)
    assert [w.text for w in out] == ["member."] + timed and out[4].text == "Hey,"


def test_keeps_a_collapsed_run_that_is_not_repeated():
    words = [Word(t, 2.0, 2.0) for t in "ek do teen char paanch".split()] + [Word("chhe", 3.0, 3.4)]
    assert drop_collapsed_repeats(words) == words
