"""NVIDIA Parakeet TDT 0.6B v3 via onnx-asr: offline, CPU int8, English (+24 European languages)."""
from __future__ import annotations

from .. import audio
from ..captions import Word
from . import EngineError, Progress

MODEL = "nemo-parakeet-tdt-0.6b-v3"
_model = None


def _load(progress: Progress):
    global _model
    if _model is None:
        try:
            import onnx_asr
        except ImportError as e:
            raise EngineError("The offline English engine (onnx-asr) isn't installed. Re-run the installer.") from e
        progress("Loading Parakeet (first run downloads ~700 MB)…", 0.05)
        vad = onnx_asr.load_vad("silero")
        asr = onnx_asr.load_model(MODEL, quantization="int8", providers=["CPUExecutionProvider"])
        _model = asr.with_vad(vad, min_silence_duration_ms=250, max_speech_duration_s=20,
                              speech_pad_ms=60).with_timestamps()
    return _model


def tokens_to_words(tokens: list[str], stamps: list[float], seg_start: float, seg_end: float,
                    absolute: bool) -> list[Word]:
    """SentencePiece tokens -> words. A token starting with a space (or '▁') begins a new word.
    Each word ends where the next word starts (capped), or at the segment end."""
    base = 0.0 if absolute else seg_start
    groups: list[tuple[str, float]] = []
    for tok, t in zip(tokens, stamps):
        new_word = tok.startswith((" ", "▁")) or not groups
        piece = tok.replace("▁", " ")
        if new_word and piece.strip():
            groups.append((piece.strip(), base + float(t)))
        elif groups:
            text, st = groups[-1]
            groups[-1] = (text + piece.strip(), st)
    words = []
    for i, (text, st) in enumerate(groups):
        nxt = groups[i + 1][1] if i + 1 < len(groups) else seg_end
        end = min(nxt, st + 1.2)
        words.append(Word(text, st, max(end, st + 0.05)))
    return words


def transcribe(media: str, progress: Progress, start: float = 0.0, duration: float | None = None) -> list[Word]:
    model = _load(progress)
    progress("Preparing audio…", 0.1)
    pcm = audio.load_pcm(media, start, duration)
    total = len(pcm) / audio.SR
    if total < 0.3:
        raise EngineError("The audio between In and Out is empty.")
    progress("Transcribing with Parakeet (offline)…", 0.2)
    words: list[Word] = []
    for seg in model.recognize(pcm, sample_rate=audio.SR):
        stamps = list(seg.timestamps or [])
        toks = list(seg.tokens or [])
        if not toks:
            continue
        # onnx-asr 0.12 reports token times relative to the VAD segment start (verified)
        words += tokens_to_words(toks, stamps, seg.start, seg.end, absolute=False)
        progress("Transcribing with Parakeet (offline)…", 0.2 + 0.75 * min(1.0, seg.end / total))
    return words
