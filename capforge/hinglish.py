"""Devanagari -> casual Roman Hinglish, word-aligned so timings survive.

Whisper with language=hi writes Hindi (and often English loanwords) in Devanagari.
We send the words as a numbered list to a free Groq chat model and require a JSON
array of exactly the same length back.
"""
from __future__ import annotations

import json
import re
import urllib.request

from .captions import Word

DEVANAGARI = re.compile(r"[ऀ-ॿ]")
BATCH = 120
PREFERRED_MODELS = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "moonshotai/kimi-k2-instruct",
                    "qwen/qwen3-32b", "llama-3.1-8b-instant"]

SYSTEM = (
    "You transliterate Hindi words written in Devanagari into casual Roman-script Hinglish, the way "
    "Indian YouTubers and gamers type captions. Rules: keep the SAME number of items in the SAME order; "
    "one output item per input item; never merge, split, translate or drop items. English loanwords written "
    "in Devanagari go back to normal English spelling (लोकेशन -> location, सब्सक्राइब -> subscribe). "
    "The items are consecutive words of speech, so read them as sentences: the speech recognizer often writes "
    "English phrases phonetically or slightly misheard, restore the English the speaker meant "
    "(यू नो -> you know, मेबी -> maybe, देट -> that, थिंग -> thing, आई गेस -> I guess, स्ट्रीम -> stream). "
    "Use common spellings: है -> hai, हूँ -> hoon, नहीं -> nahi, क्या -> kya, अच्छा -> achha, मैं -> main, "
    "भाई -> bhai, ये -> ye, तो -> to. Keep punctuation attached as in the input. Items already in Roman "
    "script are returned unchanged. Answer with JSON: {\"words\": [ ... ]}"
)

_model_cache: str | None = None


def has_devanagari(text: str) -> bool:
    return bool(DEVANAGARI.search(text))


def _pick_model(key: str) -> str:
    global _model_cache
    if _model_cache:
        return _model_cache
    from .engines.groq import API, _request
    req = urllib.request.Request(f"{API}/models", headers={"Authorization": f"Bearer {key}",
                                                           "User-Agent": "capforge/1.0"})
    try:
        ids = {m["id"] for m in _request(req).get("data", []) if m.get("active", True)}
    except Exception:
        ids = set()
    for m in PREFERRED_MODELS:
        if m in ids:
            _model_cache = m
            return m
    chat = sorted(i for i in ids if not re.search(r"whisper|guard|tts|orpheus|playai|distil", i))
    _model_cache = chat[0] if chat else PREFERRED_MODELS[0]
    return _model_cache


def _chat(items: list[str], key: str, model: str) -> list[str] | None:
    from .engines.groq import API, _request
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))
    body = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"{len(items)} items:\n{numbered}"},
        ],
    }
    req = urllib.request.Request(f"{API}/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "capforge/1.0"})
    resp = _request(req)
    try:
        out = json.loads(resp["choices"][0]["message"]["content"])["words"]
    except (KeyError, IndexError, ValueError, TypeError):
        return None
    if not isinstance(out, list) or len(out) != len(items):
        return None
    out = [re.sub(r"^\d+\.\s*", "", str(x)).strip() for x in out]
    return out


def merge_aligned(words: list[Word], romanized: list[str]) -> list[Word]:
    """Replace word texts 1:1; empty or still-Devanagari results keep the original."""
    for w, r in zip(words, romanized):
        if r and " " not in r.strip():
            w.text = r
        elif r:
            w.text = r.replace(" ", "")  # model joined something oddly; keep one token
    return words


def romanize_words(words: list[Word], progress=None, chat=None) -> list[Word]:
    """Romanize any Devanagari words in place. `chat(items) -> list|None` can be injected for tests."""
    progress = progress or (lambda m, f: None)
    idx = [i for i, w in enumerate(words) if has_devanagari(w.text)]
    if not idx:
        return words
    if chat is None:
        from .engines.groq import api_key
        key = api_key()
        model = _pick_model(key)
        chat = lambda items: _chat(items, key, model)  # noqa: E731
    for b in range(0, len(idx), BATCH):
        part = idx[b:b + BATCH]
        progress(f"Converting to Roman Hinglish ({b + len(part)}/{len(idx)})…", 0.86 + 0.12 * b / len(idx))
        items = [words[i].text for i in part]
        out = None
        for _ in range(2):  # one retry on a bad answer / count mismatch
            out = chat(items)
            if out and len(out) == len(items):
                break
            out = None
        if out:
            merge_aligned([words[i] for i in part], out)
    return words
