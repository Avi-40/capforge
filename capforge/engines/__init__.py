"""Transcription engines. Each returns a list of captions.Word with times in seconds."""
from __future__ import annotations

from collections import Counter
from typing import Callable

from ..captions import Word

Progress = Callable[[str, float], None]  # (message, fraction 0..1)

LANGUAGES = {
    # key: (label, whisper language code or None for auto)
    "hinglish": ("Hinglish (Roman)", "hi"),
    "hindi": ("Hindi (देवनागरी)", "hi"),
    "english": ("English", "en"),
    "auto": ("Auto detect", None),
}

ENGINES = {
    "hinglish-local": "Hinglish AI · GPU (best)",
    "hinglish-local-max": "Hinglish AI · GPU max",
    "groq": "Groq · fast",
    "groq-large": "Groq · max accuracy",
    "parakeet": "Parakeet · offline (English)",
}


class EngineError(RuntimeError):
    pass


def installed(engine: str) -> bool:
    """Is this engine's Python package there? (A light install only has the Groq cloud engines.)"""
    import importlib.util
    if engine.startswith("hinglish-local"):
        return importlib.util.find_spec("faster_whisper") is not None
    if engine == "parakeet":
        return importlib.util.find_spec("onnx_asr") is not None
    return True


def transcribe(engine: str, media: str, language: str, glossary: list[str] | None = None,
               progress: Progress | None = None, start: float = 0.0, duration: float | None = None) -> list[Word]:
    return drop_collapsed_repeats(_transcribe(engine, media, language, glossary, progress, start, duration))


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def drop_collapsed_repeats(words: list[Word], min_run: int = 4) -> list[Word]:
    """Whisper sometimes writes the text of the next stretch as one segment with every word at the same
    instant, then transcribes that stretch again with real timing, so the captions show it twice. Drop
    such a run when the words after it repeat it; a run that isn't repeated is kept (crammed beats lost)."""
    out, i, n = [], 0, len(words)
    while i < n:
        j = i
        while j < n and words[j].end - words[j].start <= 0.02 and abs(words[j].start - words[i].start) <= 0.02:
            j += 1
        if j - i >= min_run:
            run = Counter(_norm(w.text) for w in words[i:j])
            ahead = Counter(_norm(w.text) for w in words[j:j + 2 * (j - i)])
            if sum((run & ahead).values()) >= 0.6 * (j - i):
                i = j
                continue
        j = max(j, i + 1)
        out.extend(words[i:j])
        i = j
    return out


def _transcribe(engine: str, media: str, language: str, glossary: list[str] | None,
                progress: Progress | None, start: float, duration: float | None) -> list[Word]:
    progress = progress or (lambda m, f: None)
    if engine in ("groq", "groq-large"):
        from . import groq
        model = "whisper-large-v3" if engine == "groq-large" else "whisper-large-v3-turbo"
        words = groq.transcribe(media, language, glossary or [], progress, model=model, start=start, duration=duration)
        if language == "hinglish":
            from .. import hinglish
            words = hinglish.romanize_words(words, progress)
        return words
    if engine in ("hinglish-local", "hinglish-local-max"):
        if language == "hindi":
            raise EngineError("The Hinglish AI engine writes Roman script. For Devanagari pick a Groq engine.")
        from . import local_hinglish
        return local_hinglish.transcribe(media, progress, "prime" if engine.endswith("max") else "apex",
                                         start=start, duration=duration)
    if engine == "parakeet":
        if language in ("hinglish", "hindi"):
            raise EngineError("Parakeet v3 doesn't support Hindi/Hinglish. Switch the engine to Groq for this clip.")
        from . import parakeet
        return parakeet.transcribe(media, progress, start=start, duration=duration)
    raise EngineError(f"Unknown engine: {engine}")
