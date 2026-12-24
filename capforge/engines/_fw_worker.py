"""Child process for local_hinglish: python -m capforge.engines._fw_worker <audio.f32> <json list of models>

Prints JSON lines: {"progress": msg, "f": 0..1}, then {"words": [{"w", "s", "e"}]} or {"error": msg}.
Tries GPU first, then smaller settings, then the CPU, so a GPU busy with Resolve still works.
"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

SR = 16000
MAX_WORD_SEC = 1.2


def say(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def attempts(models: list[str]):
    for m in models:
        yield m, "cuda", "int8_float16", 5
        yield m, "cuda", "int8_float16", 1
    yield models[-1], "cpu", "int8", 1


def collapsed(words: list[dict]) -> bool:
    """Word alignment failed for this stretch: most words got a zero length or share one start time.
    faster-whisper does this on some 20-30 s chunks of long files (every word after the first lands on the
    chunk's end); the same audio aligned on its own comes back right."""
    if len(words) < 3:
        return False
    flat = sum(1 for w in words if w["e"] - w["s"] < 0.05)
    run = best = 1
    for p, w in zip(words, words[1:]):  # back-to-back words stamped with the same start
        run = run + 1 if abs(w["s"] - p["s"]) < 0.02 else 1
        best = max(best, run)
    return flat >= 0.5 * len(words) or best >= 3


def drop_loops(words: list[dict]) -> list[dict]:
    """A phrase repeated 3+ times back to back with collapsed times is the model looping (often over
    music): keep it once."""
    def key(ws):
        return [w["w"].lower().strip(".,!?") for w in ws]

    out: list[dict] = []
    i = 0
    while i < len(words):
        skip = 0
        for n in (1, 2, 3):
            phrase = key(words[i:i + n])
            if len(phrase) < n:
                break
            k = i + n
            while key(words[k:k + n]) == phrase:
                k += n
            reps = (k - i) // n
            if (reps >= 3 and collapsed(words[i:k])) or reps >= 5:
                skip = k - i
                break
        if skip:
            out.extend(words[i:i + n])
            i += skip
        else:
            out.append(words[i])
            i += 1
    return out


def spread(words: list[dict], s: float, e: float) -> list[dict]:
    """Last resort: lay the words across the stretch's real span, by length."""
    total = sum(max(1, len(w["w"])) for w in words) or 1
    t, out = s, []
    for w in words:
        d = (e - s) * max(1, len(w["w"])) / total
        out.append({"w": w["w"], "s": t, "e": t + d})
        t += d
    return out


def norm(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def seg_words(seg, offset: float = 0.0) -> list[dict]:
    out = []
    for w in seg.words or []:
        st, en = float(w.start) + offset, float(w.end) + offset
        if not (math.isfinite(st) and math.isfinite(en)) or norm(w.word) in ("", "nan"):
            continue
        if en - st > MAX_WORD_SEC:
            st = en - MAX_WORD_SEC
        out.append({"w": w.word.strip(), "s": st, "e": en})
    return out


def retime(orig: list[dict], redo: list[dict], s: float, e: float) -> list[dict]:
    """Keep the long pass's words (it heard them with more context) and take each one's time from the
    realigned pass: same words map 1:1, a respelt run ("hug karo" / "chhaag karoge") is laid over the
    redo's span for it, and words the redo missed are laid in the gap between their neighbours. A phrase
    only the redo heard (the long pass looped or dropped it) is taken from the redo as it is."""
    import difflib
    ws: list[str] = []
    times: list[tuple[float, float] | None] = []
    sm = difflib.SequenceMatcher(None, [norm(w["w"]) for w in orig], [norm(w["w"]) for w in redo],
                                 autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            ws += [w["w"] for w in orig[i1:i2]]
            times += [(w["s"], w["e"]) for w in redo[j1:j2]]
        elif op == "replace" and j2 - j1 >= 3 * (i2 - i1) + 2:  # the long pass missed most of it
            ws += [w["w"] for w in redo[j1:j2]]
            times += [(w["s"], w["e"]) for w in redo[j1:j2]]
        elif op == "replace":
            ws += [w["w"] for w in orig[i1:i2]]
            times += [(w["s"], w["e"]) for w in spread(orig[i1:i2], redo[j1]["s"], redo[j2 - 1]["e"])]
        elif op == "delete":
            ws += [w["w"] for w in orig[i1:i2]]
            times += [None] * (i2 - i1)
        elif j2 - j1 >= 3:  # insert: a whole phrase the long pass dropped
            ws += [w["w"] for w in redo[j1:j2]]
            times += [(w["s"], w["e"]) for w in redo[j1:j2]]
    i = 0
    while i < len(ws):  # fill the words the redo didn't hear
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(ws) and times[j] is None:
            j += 1
        lo = times[i - 1][1] if i else s
        hi = times[j][0] if j < len(ws) else e
        a = i
        if hi - lo < 0.08 * (j - i) and i:  # no room: share the previous word's time
            a, lo = i - 1, times[i - 1][0]
        for k, w in enumerate(spread([{"w": x} for x in ws[a:j]], lo, max(hi, lo + 0.08 * (j - a)))):
            times[a + k] = (w["s"], w["e"])
        i = j
    out, last = [], s
    for w, (st, en) in zip(ws, times):
        st = max(st, last)
        out.append({"w": w, "s": st, "e": max(en, st + 0.04)})
        last = st
    return out


def run(pcm: np.ndarray, repo: str, device: str, ctype: str, beam: int) -> list[dict]:
    from faster_whisper import WhisperModel
    name = "Prime" if "prime" in repo else "Apex"
    where = "GPU" if device == "cuda" else "CPU (GPU busy, slower)"
    say(progress=f"Loading Hinglish {name} on {where} (first run downloads it)…", f=0.04)
    model = WhisperModel(repo, device=device, compute_type=ctype)
    total = len(pcm) / SR
    opts = dict(language=None, word_timestamps=True, condition_on_previous_text=False)
    vad = {"min_silence_duration_ms": 300, "speech_pad_ms": 200}
    segs, _ = model.transcribe(pcm, beam_size=beam, vad_filter=True, vad_parameters=vad, **opts)
    parts: list[tuple[float, float, list[dict], bool]] = []
    for seg in segs:
        if seg.no_speech_prob > 0.6 and seg.avg_logprob < -0.5:
            continue
        words = seg_words(seg)
        parts.append((float(seg.start), float(seg.end), words, collapsed(words)))
        say(progress=f"Transcribing on {where}… {int(seg.end)}/{int(total)} s", f=0.05 + 0.75 * seg.end / total)

    # Broken stretches that touch or overlap become one realign, so no audio is redone twice.
    groups: list[list] = []
    for s, e, words, bad in parts:
        if bad and groups and groups[-1][3] and s <= groups[-1][1] + 1.0:
            g = groups[-1]
            g[1], g[2] = max(g[1], e), g[2] + words
        else:
            groups.append([s, e, list(words), bad])
    out: list[dict] = []
    for s, e, words, bad in groups:
        if bad:  # realign this stretch on its own, like a short clip; only its timings are used
            say(progress=f"Realigning words at {int(s)}-{int(e)} s…", f=0.8 + 0.15 * s / total)
            words = drop_loops(words)
            a, b = max(0.0, s - 0.3), min(total, e + 0.3)
            again, _ = model.transcribe(pcm[int(a * SR):int(b * SR)], beam_size=1, temperature=0.0, **opts,
                                        vad_filter=True, vad_parameters=vad)
            redo = [w for s2 in again for w in seg_words(s2, a)]
            words = retime(words, redo, s, e) if redo and not collapsed(redo) else spread(words, s, e)
        out.extend(words)
    return drop_loops(out)


def main() -> None:
    pcm = np.fromfile(sys.argv[1], dtype=np.float32)
    models = json.loads(sys.argv[2])
    last = ""
    for repo, device, ctype, beam in attempts(models):
        try:
            say(words=run(pcm, repo, device, ctype, beam))
            return
        except Exception as e:  # CUDA OOM / missing libs -> next, smaller attempt
            last = f"{type(e).__name__}: {e}"
            if "out of memory" not in last.lower() and device == "cuda" and "cuda" not in last.lower() \
                    and "cublas" not in last.lower() and "cudnn" not in last.lower():
                break  # a real error, not a GPU problem
            import gc
            gc.collect()
    say(error=last or "unknown error")


if __name__ == "__main__":
    main()
