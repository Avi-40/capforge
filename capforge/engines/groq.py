"""Groq cloud Whisper (free tier) with word timestamps. stdlib HTTP only."""
from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import audio, config
from ..captions import Word
from . import EngineError, Progress

API = "https://api.groq.com/openai/v1"
# Whisper on one long upload drifts and loops (6.5 min of Hinglish gave ~570 words and repeated
# hallucinations). Short independent chunks, cut in pauses, stay accurate. Sent 4 at a time.
CHUNK_SEC = 30.0
PARALLEL = 4
MAX_WORD_SEC = 0.8



def api_key() -> str:
    key = os.environ.get("GROQ_API_KEY") or config.read_groq_key()
    if not key:
        raise EngineError("No Groq API key. Get a free key at https://console.groq.com/keys "
                          "and paste it in CapForge → Settings.")
    return key


def _request(req: urllib.request.Request, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:500]
            if e.code == 429 and attempt + 1 < retries:
                wait = float(e.headers.get("retry-after") or 10 * (attempt + 1))
                time.sleep(min(wait, 60))
                continue
            if e.code == 401:
                raise EngineError("Groq rejected the API key (401). Check it in Settings.") from None
            raise EngineError(f"Groq error {e.code}: {body}") from None
        except urllib.error.URLError as e:
            if attempt + 1 < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise EngineError(f"Can't reach Groq ({e.reason}). Check your internet connection.") from None
    raise EngineError("Groq request failed")


def _multipart(fields: list[tuple[str, str]], file_field: str, file_path: Path) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields:
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
            f'filename="{file_path.name}"\r\nContent-Type: audio/flac\r\n\r\n').encode()
    out += file_path.read_bytes() + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def build_prompt(language: str, glossary: list[str]) -> str:
    # Tested on Hinglish gameplay audio: any prompt (Roman or Devanagari) makes Whisper translate to
    # English or hallucinate, so Hindi/Hinglish get no prompt. The glossary is applied after
    # romanization instead (learned fixes) and passed to the romanizer.
    if language in ("hinglish", "hindi"):
        return ""
    return ", ".join(glossary)[:600]  # ~224 tokens max on Groq's side


def model_for(language: str, requested: str) -> str:
    # whisper-large-v3-turbo produced gibberish on Hindi in testing; large-v3 was accurate.
    return "whisper-large-v3" if language in ("hinglish", "hindi") else requested


def transcribe_chunk(flac: Path, language: str, prompt: str, model: str) -> dict:
    from . import LANGUAGES
    fields = [("model", model), ("response_format", "verbose_json"), ("temperature", "0"),
              ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")]
    code = LANGUAGES.get(language, ("", None))[1]
    if code:
        fields.append(("language", code))
    if prompt:
        fields.append(("prompt", prompt))
    body, ctype = _multipart(fields, "file", flac)
    req = urllib.request.Request(f"{API}/audio/transcriptions", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {api_key()}", "Content-Type": ctype,
                                          "User-Agent": "capforge/1.0"})
    return _request(req)


def _bad_segment(seg: dict) -> bool:
    """Whisper's own signals for 'this is music/noise, not speech' or 'stuck in a loop'."""
    nsp, lp = seg.get("no_speech_prob", 0.0), seg.get("avg_logprob", 0.0)
    return (nsp >= 0.6 and lp < -0.25) or seg.get("compression_ratio", 0.0) > 2.6 or lp < -1.0


def words_from_response(resp: dict, offset: float) -> list[Word]:
    segments = resp.get("segments", [])
    bad = [(s["start"], s["end"]) for s in segments if _bad_segment(s)]
    segments = [s for s in segments if not _bad_segment(s)]
    in_bad = lambda st, en: any(a - 0.05 <= (st + en) / 2 <= b + 0.05 for a, b in bad)  # noqa: E731
    words = resp.get("words")
    if not words:  # fall back to segment-level timing, spread evenly
        out = []
        for seg in segments:
            toks = seg.get("text", "").split()
            if not toks:
                continue
            step = (seg["end"] - seg["start"]) / len(toks)
            out += [Word(t, offset + seg["start"] + i * step, offset + seg["start"] + (i + 1) * step)
                    for i, t in enumerate(toks)]
        return out
    out = []
    for w in words:
        if not w.get("word", "").strip():
            continue
        st, en = float(w["start"]), float(w["end"])
        if in_bad(st, en):
            continue
        if en - st > MAX_WORD_SEC:  # Whisper often stretches a word over the silence before it
            st = en - MAX_WORD_SEC
        out.append(Word(w["word"].strip(), offset + st, offset + en))
    out.sort(key=lambda w: w.start)
    return _attach_punctuation(out, segments, offset)


def _attach_punctuation(words: list[Word], segments: list[dict], offset: float) -> list[Word]:
    """Groq's word list has no punctuation; the segment text does. Re-attach it by walking
    each segment's tokens in order and matching bare words."""
    import re
    norm = lambda s: re.sub(r"[^\w']", "", s).lower()
    toks = [t for seg in segments for t in seg.get("text", "").split()]
    j = 0
    for w in words:
        target = norm(w.text)
        for k in range(j, min(j + 4, len(toks))):
            if norm(toks[k]) == target and target:
                w.text = toks[k]
                j = k + 1
                break
    return words


def transcribe(media: str, language: str, glossary: list[str], progress: Progress,
               model: str = "whisper-large-v3-turbo", start: float = 0.0,
               duration: float | None = None) -> list[Word]:
    api_key()  # fail fast before decoding audio
    progress("Preparing audio…", 0.02)
    pcm = audio.load_pcm(media, start, duration)
    total = len(pcm) / audio.SR
    if total < 0.3:
        raise EngineError("The audio between In and Out is empty.")
    sil = audio.find_silences(pcm, -35.0, 0.2) if total > CHUNK_SEC else []
    chunks = audio.plan_chunks(total, sil, CHUNK_SEC)
    prompt = build_prompt(language, glossary)
    model = model_for(language, model)
    done = [0]
    with tempfile.TemporaryDirectory(prefix="capforge-") as tmp:
        def job(i: int) -> list[Word]:
            s, e = chunks[i]
            flac = audio.encode_flac(pcm[int(s * audio.SR):int(e * audio.SR)], Path(tmp) / f"chunk{i}.flac")
            words = words_from_response(transcribe_chunk(flac, language, prompt, model), s)
            done[0] += 1
            progress(f"Transcribing with Groq ({done[0]}/{len(chunks)})…", 0.05 + 0.8 * done[0] / len(chunks))
            return [w for w in words if w.start < e + 0.5]

        progress(f"Transcribing with Groq (0/{len(chunks)})…", 0.05)
        with ThreadPoolExecutor(PARALLEL) as ex:
            parts = list(ex.map(job, range(len(chunks))))
    progress("Transcribed", 0.85)
    return [w for part in parts for w in part]
