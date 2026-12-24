"""Hinglish-tuned Whisper (Oriserve Hindi2Hinglish, CTranslate2 builds) run locally with faster-whisper.

Scored against a hand-made transcript of a Hinglish gaming stream (spelling-tolerant word error): Groq large-v3 +
romanizer 66%, Apex 32%, Prime 24%. The models write Roman Hinglish directly and keep English words
in English, so no romanizer pass is needed.

The model runs in a child process: the CUDA libraries need LD_LIBRARY_PATH set before the process
starts, and the GPU memory (shared with Resolve on a 4 GB card) is released as soon as it exits.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import audio
from ..captions import Word
from . import EngineError, Progress

MODELS = {
    "apex": "abhayhadez/anchor-hinglish-apex-ct2",        # large-v3-turbo fine-tune, ~0.9 GB, fast
    "prime": "itsskofficial/livewhisper-hinglish-prime",  # large-v3 fine-tune, ~3 GB, most accurate
}


def _cuda_lib_path() -> str:
    """Directories of the pip-installed CUDA runtime libs (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    import site
    dirs = []
    for sp in site.getsitepackages():
        subs = ("lib", "bin") if sys.platform == "win32" else ("lib",)  # Windows keeps the DLLs in bin
        for sub in (f"nvidia/{pkg}/{d}" for pkg in ("cublas", "cudnn", "cuda_runtime") for d in subs):
            d = Path(sp) / sub
            if d.is_dir():
                dirs.append(str(d))
    return os.pathsep.join(dirs)


def available() -> bool:
    import importlib.util
    return importlib.util.find_spec("faster_whisper") is not None


def transcribe(media: str, progress: Progress, model: str = "apex", start: float = 0.0,
               duration: float | None = None) -> list[Word]:
    if not available():
        raise EngineError("The local Hinglish engine isn't installed. Re-run the installer (it adds faster-whisper), "
                          "or pick a Groq engine.")
    progress("Preparing audio…", 0.02)
    pcm = audio.load_pcm(media, start, duration)
    total = len(pcm) / audio.SR
    if total < 0.3:
        raise EngineError("The audio between In and Out is empty.")
    env = dict(os.environ)
    libs = _cuda_lib_path()
    var = "PATH" if sys.platform == "win32" else "LD_LIBRARY_PATH"
    if libs:
        env[var] = libs + (os.pathsep + env[var] if env.get(var) else "")
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2]) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    with tempfile.TemporaryDirectory(prefix="capforge-") as tmp:
        raw = Path(tmp) / "audio.f32"
        raw.write_bytes(pcm.astype("float32").tobytes())
        order = ["prime", "apex"] if model == "prime" else ["apex"]  # Prime out of memory -> Apex
        errlog = open(Path(tmp) / "stderr.txt", "w+")  # a file, so a chatty stderr can't block the pipe
        proc = subprocess.Popen([sys.executable, "-m", "capforge.engines._fw_worker", str(raw), json.dumps(
            [MODELS[m] for m in order])], stdout=subprocess.PIPE, stderr=errlog, text=True, env=env)
        words, err = None, ""
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "progress" in msg:
                progress(msg["progress"], min(0.97, msg.get("f", 0.0)))
            elif "words" in msg:
                words = msg["words"]
            elif "error" in msg:
                err = msg["error"]
        proc.wait()
        if words is None:
            errlog.seek(0)
            tail = (err or errlog.read()[-800:]).strip()
            raise EngineError(f"Local Hinglish engine failed: {tail}")
        errlog.close()
    progress("Transcribed", 0.98)
    out = [Word(w["w"], start + w["s"], start + w["e"]) for w in words if w["w"].strip()]
    from .. import hinglish  # safety net: if the model ever writes Devanagari, romanize it
    if any(hinglish.has_devanagari(w.text) for w in out):
        out = hinglish.romanize_words(out, progress)
    return out
