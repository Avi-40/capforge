"""ffmpeg helpers: decode to 16 kHz mono, encode FLAC chunks, find silences for safe cut points."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

SR = 16000


def load_pcm(path: str | Path, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    """Decode any media to float32 mono 16 kHz (ffmpeg handles DNxHR .mov / wav / mp4)."""
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if duration:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    pcm = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0


def encode_flac(pcm: np.ndarray, out: str | Path) -> Path:
    data = (np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes()
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1",
         "-i", "-", "-c:a", "flac", str(out)],
        input=data, check=True,
    )
    return Path(out)


def find_silences(pcm: np.ndarray, noise_db: float = -35.0, min_len: float = 0.3) -> list[tuple[float, float]]:
    """(start, end) of silent stretches, via ffmpeg silencedetect."""
    data = (np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes()
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
         "-af", f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"],
        input=data, capture_output=True,
    )
    log = r.stderr.decode(errors="replace")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    return list(zip(starts, ends))


def plan_chunks(total: float, silences: list[tuple[float, float]], max_len: float) -> list[tuple[float, float]]:
    """Cut [0,total] into pieces no longer than max_len, cutting in the middle of silences
    when possible (hard cut otherwise)."""
    if total <= max_len:
        return [(0.0, total)]
    mids = sorted((s + e) / 2 for s, e in silences)
    chunks, start = [], 0.0
    while total - start > max_len:
        limit = start + max_len
        # latest silence midpoint in the back half of the window
        cands = [m for m in mids if start + max_len * 0.5 < m <= limit]
        cut = cands[-1] if cands else limit
        chunks.append((start, cut))
        start = cut
    chunks.append((start, total))
    return chunks
