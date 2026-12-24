"""Caption model: word grouping, display formatting, editing with undo, SRT export.

Pure Python (no Qt) so it can be unit-tested and reused by the CLI.
Times are seconds relative to the start of the transcribed audio (the timeline In mark).
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, asdict

SENTENCE_END = (".", "?", "!", "।", "॥")
# Characters removed when punctuation is off. Apostrophes inside words ("don't") and
# currency/number signs (₹150, 2.5) are kept.
_PUNCT_RE = re.compile(r"[\"“”‘’`,;:!?¿¡…।॥()\[\]{}]|(?<!\d)\.(?!\d)|(?<=\s)-+(?=\s)|^-+|-+$|^'+|'+$")


@dataclass
class Word:
    text: str
    start: float
    end: float
    punch: bool = False  # punch word: always CAPS + accent colour
    color: str | None = None  # None = automatic (kit's key-word rules), "" = plain (never coloured), "#rrggbb"


@dataclass
class Caption:
    words: list[Word] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


@dataclass
class Style:
    words_per_caption: int = 3
    max_duration: float | None = None  # None -> derived from words_per_caption
    gap_break: float = 0.35
    punctuation: bool = True
    case: str = "as_spoken"  # as_spoken | upper | title | lower
    min_duration: float = 0.6  # shortest time a caption is on screen (if the next one isn't sooner)
    bridge_gap: float = 0.6  # extend a caption to the next one if the gap is shorter than this
    hold: float = 0.3  # stay on screen this long after the last word, so the line isn't gone the instant it's said

    def effective_max_duration(self) -> float:
        if self.max_duration:
            return self.max_duration
        return 0.5 + 0.3 * self.words_per_caption  # 3 words -> 1.4 s, 6 (long videos) -> 2.3 s


# ---------------------------------------------------------------- grouping

def clean_words(words: list[Word]) -> list[Word]:
    out = []
    for w in words:
        t = w.text.strip()
        if not t:
            continue
        end = max(w.end, w.start)
        out.append(Word(t, float(w.start), float(end), w.punch, w.color))
    out.sort(key=lambda w: w.start)
    return out


def group_words(words: list[Word], style: Style) -> list[Caption]:
    """Split words into captions: N words max, max duration, break on pauses and sentence ends."""
    words = clean_words(words)
    max_dur = style.effective_max_duration()
    caps: list[Caption] = []
    cur: list[Word] = []
    for w in words:
        if cur and (
            len(cur) >= style.words_per_caption
            or w.end - cur[0].start > max_dur
            or w.start - cur[-1].end > style.gap_break
            or cur[-1].text.endswith(SENTENCE_END)
        ):
            caps.append(Caption(cur))
            cur = []
        cur.append(w)
    if cur:
        caps.append(Caption(cur))
    return caps


# ---------------------------------------------------------------- display

def format_word(text: str, style: Style, punch: bool = False) -> str:
    if not style.punctuation:
        text = _PUNCT_RE.sub("", text).strip()
    if punch or style.case == "upper":
        return text.upper()
    if style.case == "lower":
        return text.lower()
    if style.case == "title":
        return text[:1].upper() + text[1:].lower() if text else text
    return text


def caption_text(cap: Caption, style: Style) -> str:
    parts = (format_word(w.text, style, w.punch) for w in cap.words)
    return " ".join(p for p in parts if p)


def timed(caps: list[Caption], style: Style) -> list[tuple[float, float, Caption]]:
    """(start, end, caption) held a moment after the last word, with min duration, small gaps bridged,
    never overlapping."""
    out = []
    for i, c in enumerate(caps):
        s, e = c.start, max(c.end + style.hold, c.start + style.min_duration)
        if i + 1 < len(caps):
            nxt = caps[i + 1].start
            if nxt - e < style.bridge_gap:
                e = nxt
            e = min(e, nxt)
        e = max(e, s + 0.04)
        out.append((s, e, c))
    return out


def srt_ts(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def to_srt(caps: list[Caption], style: Style, offset: float = 0.0) -> str:
    lines = []
    n = 0
    for s, e, c in timed(caps, style):
        text = caption_text(c, style)
        if not text:
            continue
        n += 1
        lines.append(f"{n}\n{srt_ts(s + offset)} --> {srt_ts(e + offset)}\n{text}\n")
    return "\n".join(lines)


# ---------------------------------------------------------------- closed captions (viewer can turn on/off)

@dataclass
class CCStyle:
    """Normal subtitle rules for a .srt uploaded to YouTube (or any player) as closed captions. They're
    independent of the on-screen kit: full sentences, up to 2 lines, sentence case, punctuation kept."""
    max_chars: int = 42        # per line (YouTube / Netflix-style readable width)
    max_lines: int = 2
    max_duration: float = 6.0  # longest a cue stays up
    min_duration: float = 1.0  # shortest (if the next cue isn't sooner)
    gap_break: float = 0.8     # a pause this long always starts a new cue
    hold: float = 0.5          # stay up this long after the last word, when there's room
    min_gap: float = 0.0       # space between one cue's end and the next start (some players like 0.04)
    punctuation: bool = True


_SOFT_BREAK = (",", ";", ":", "—", "–")


def _cc_word(w: Word, cc: CCStyle) -> str:
    t = w.text.strip()
    if not cc.punctuation:
        t = _PUNCT_RE.sub("", t).strip()
    return t  # never CAPS: PUNCH and the kit's caps are on-screen styling, not captions


def split_lines(tokens: list[str], max_chars: int, max_lines: int = 2) -> list[str]:
    """Break a cue's words into at most max_lines balanced lines (short top line preferred to a lonely last
    word; a break after a comma/full stop wins a close tie)."""
    text = " ".join(tokens)
    if len(text) <= max_chars or max_lines < 2 or len(tokens) < 2:
        return [text]
    best, best_score = None, None
    for i in range(1, len(tokens)):
        a, b = " ".join(tokens[:i]), " ".join(tokens[i:])
        over = max(0, len(a) - max_chars) + max(0, len(b) - max_chars)
        score = over * 100 + abs(len(a) - len(b))
        if tokens[i - 1].endswith(SENTENCE_END + _SOFT_BREAK):
            score -= 8
        if best_score is None or score < best_score:
            best, best_score = i, score
    return [" ".join(tokens[:best]), " ".join(tokens[best:])]


def cc_cues(words: list[Word], cc: CCStyle | None = None) -> list[tuple[float, float, str]]:
    """(start, end, text) subtitle cues from word timings: grouped by sentence, pauses and the size of two
    lines, never overlapping."""
    cc = cc or CCStyle()
    limit = cc.max_chars * max(1, cc.max_lines)
    words = [w for w in clean_words(words) if _cc_word(w, cc)]
    groups: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur:
            length = len(" ".join(_cc_word(x, cc) for x in cur + [w]))
            last = cur[-1].text
            cur_len = len(" ".join(_cc_word(x, cc) for x in cur))
            if (length > limit
                    or w.end - cur[0].start > cc.max_duration
                    or w.start - cur[-1].end >= cc.gap_break
                    or last.endswith(SENTENCE_END)
                    or (last.endswith(_SOFT_BREAK) and cur_len >= limit * 0.6)):
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)

    cues = []
    for i, g in enumerate(groups):
        s = g[0].start
        e = max(g[-1].end + cc.hold, s + cc.min_duration)
        if i + 1 < len(groups):
            nxt = groups[i + 1][0].start
            # stop before the next cue, but never before the last word is said (unless words overlap)
            e = min(max(min(e, nxt - cc.min_gap), g[-1].end), nxt)
        e = max(e, s + 0.04)
        text = "\n".join(split_lines([_cc_word(w, cc) for w in g], cc.max_chars, cc.max_lines))
        cues.append((s, e, text))
    return cues


def cues_to_srt(cues: list[tuple[float, float, str]], offset: float = 0.0) -> str:
    return "\n".join(f"{n}\n{srt_ts(s + offset)} --> {srt_ts(e + offset)}\n{t}\n"
                     for n, (s, e, t) in enumerate(cues, 1))


def to_cc_srt(words: list[Word], cc: CCStyle | None = None, offset: float = 0.0) -> str:
    """Closed-caption .srt (for YouTube's CC button) from word timings."""
    return cues_to_srt(cc_cues(words, cc), offset)


def fmt_time(t: float) -> str:
    m, s = divmod(max(0.0, t), 60)
    return f"{int(m)}:{s:04.1f}"


# ---------------------------------------------------------------- editing

class CaptionDoc:
    """Editable list of captions with undo/redo."""

    def __init__(self, caps: list[Caption] | None = None):
        self.caps: list[Caption] = caps or []
        self._undo: list[list[Caption]] = []
        self._redo: list[list[Caption]] = []
        self.fixes: dict[str, str] = {}  # learned word corrections (old lower -> new)

    # --- history
    def _push(self) -> None:
        self._undo.append(copy.deepcopy(self.caps))
        self._undo = self._undo[-200:]
        self._redo.clear()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(copy.deepcopy(self.caps))
        self.caps = self._undo.pop()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(copy.deepcopy(self.caps))
        self.caps = self._redo.pop()
        return True

    # --- whole-document ops
    def all_words(self) -> list[Word]:
        return [w for c in self.caps for w in c.words]

    def regroup(self, style: Style) -> None:
        """Re-chunk from the current (edited) words. Manual splits/merges are replaced."""
        self._push()
        self.caps = group_words(self.all_words(), style)

    # --- caption ops
    def set_text(self, idx: int, new_text: str) -> None:
        """Replace a caption's words. Keeps per-word timings when the word count matches,
        otherwise spreads the new words evenly over the caption's time span."""
        cap = self.caps[idx]
        new = new_text.split()
        if not new:
            self.delete(idx)
            return
        old = cap.words
        if [w.text for w in old] == new:
            return
        self._push()
        if len(new) == len(old):
            for w, t in zip(old, new):
                if _norm(w.text) != _norm(t) and _norm(w.text):
                    self.fixes[_norm(w.text)] = _strip_p(t)
                w.text = t
            return
        s, e = cap.start, cap.end
        step = (e - s) / len(new)
        cap.words = [Word(t, s + i * step, s + (i + 1) * step) for i, t in enumerate(new)]

    def edit_display(self, idx: int, new_text: str, style: Style) -> bool:
        """Apply an edit made to the *displayed* text (after case/punctuation formatting).
        Unchanged tokens keep their original raw word; changed ones are replaced and, with the
        same word count, learned as fixes. Returns True if anything changed."""
        cap = self.caps[idx]
        new = new_text.split()
        shown = [format_word(w.text, style, w.punch) for w in cap.words]
        if new == shown:
            return False
        if not new:
            self.delete(idx)
            return True
        if len(new) != len(cap.words):
            self.set_text(idx, new_text)
            return True
        self._push()
        for w, old_shown, t in zip(cap.words, shown, new):
            if t == old_shown:
                continue
            learned = t.lower() if style.case in ("upper", "lower", "title") else t
            if _norm(w.text):
                self.fixes[_norm(w.text)] = _strip_p(learned)
            w.text = learned if style.case in ("upper", "lower", "title") else t
        return True

    def split(self, idx: int, word_index: int) -> bool:
        """Split caption idx so words[word_index:] become a new caption."""
        cap = self.caps[idx]
        if not 0 < word_index < len(cap.words):
            return False
        self._push()
        self.caps[idx:idx + 1] = [Caption(cap.words[:word_index]), Caption(cap.words[word_index:])]
        return True

    def merge_next(self, idx: int) -> bool:
        if idx + 1 >= len(self.caps):
            return False
        self._push()
        self.caps[idx] = Caption(self.caps[idx].words + self.caps[idx + 1].words)
        del self.caps[idx + 1]
        return True

    def delete(self, idx: int) -> None:
        self._push()
        del self.caps[idx]

    def set_color(self, idx: int, word_indices: list[int] | None, color: str | None) -> None:
        """Colour words of caption idx (all of them if word_indices is None). None = back to automatic,
        "" = plain/white (never a key-word colour), "#rrggbb" = that colour."""
        cap = self.caps[idx]
        targets = [cap.words[i] for i in word_indices if 0 <= i < len(cap.words)] if word_indices else cap.words
        self._push()
        for w in targets:
            w.color = color

    def toggle_punch(self, idx: int, word_indices: list[int] | None = None) -> None:
        cap = self.caps[idx]
        targets = [cap.words[i] for i in word_indices] if word_indices else cap.words
        self._push()
        on = not all(w.punch for w in targets)
        for w in targets:
            w.punch = on

    # --- persistence
    def to_dict(self) -> dict:
        return {"captions": [[asdict(w) for w in c.words] for c in self.caps], "fixes": self.fixes}

    @classmethod
    def from_dict(cls, d: dict) -> "CaptionDoc":
        doc = cls([Caption([Word(**w) for w in ws]) for ws in d.get("captions", []) if ws])
        doc.fixes = dict(d.get("fixes", {}))
        return doc


def word_index_at(text: str, cursor: int) -> int:
    """Words before the cursor in a caption's display text (a word the cursor sits inside
    counts as before it, so splitting never cuts a word in half)."""
    return len(text[:max(0, cursor)].split())


def _strip_p(t: str) -> str:
    return re.sub(r"^[^\w₹]+|[^\w]+$", "", t)


def _norm(t: str) -> str:
    return _strip_p(t).lower()


def apply_fixes(words: list[Word], fixes: dict[str, str]) -> list[Word]:
    """Apply learned corrections (case-insensitive whole words, punctuation kept)."""
    if not fixes:
        return words
    for w in words:
        key = _norm(w.text)
        if key in fixes:
            core = _strip_p(w.text)
            w.text = w.text.replace(core, fixes[key], 1) if core else fixes[key]
    return words
