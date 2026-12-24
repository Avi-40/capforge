"""Transcribe (setup checklist, Short/Long, options -> generate) and Edit (check/fix -> place / update / export)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QProgressBar, QPushButton, QScrollArea, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import config, pipeline, resolve_link as link
from ..captions import Style, caption_text, fmt_time, to_cc_srt, to_srt, word_index_at
from ..engines import ENGINES, LANGUAGES, installed as engine_installed
from ..store import Project, kit_format
from .widgets import (CheckItem, ChoiceCard, Collapsible, Segmented, Worker, card, hbox, label, row,
                      set_role)


def words_in_range(text: str, start: int, end: int) -> list[int]:
    """Indexes of the words that the character range [start, end] touches. An empty range (a cursor) picks the
    word it's in or right next to."""
    import re
    spans = [m.span() for m in re.finditer(r"\S+", text)]
    hit = [i for i, (a, b) in enumerate(spans) if a <= end and start <= b and (start < b or start == end)]
    if start != end:
        hit = [i for i in hit if spans[i][0] < end and start < spans[i][1]]
    if not hit and spans and start == end:  # cursor in a gap: the next word, else the last
        hit = [next((i for i, (a, _) in enumerate(spans) if a >= start), len(spans) - 1)]
    return hit[:1] if start == end else hit


class RowEdit(QLineEdit):
    split = Signal(int)          # cursor position
    merge_prev = Signal()
    color_menu = Signal(object, int)  # (QMenu to fill, cursor position of the right-click)

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        first = menu.actions()[0] if menu.actions() else None
        sub = QMenu("Colour this word", menu)
        self.color_menu.emit(sub, self.cursorPositionAt(e.pos()))
        menu.insertMenu(first, sub)
        menu.insertSeparator(first)
        menu.exec(e.globalPos())

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and not self.isModified():
            if e.matches(QKeySequence.Undo) or e.matches(QKeySequence.Redo):
                e.ignore()   # let the page-level undo/redo shortcut handle it
                return False
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.split.emit(self.cursorPosition())
            return
        if e.key() == Qt.Key_Backspace and self.cursorPosition() == 0 and not self.hasSelectedText():
            self.merge_prev.emit()
            return
        super().keyPressEvent(e)


class WaitCard(QWidget):
    """Big 'now click this in Resolve' prompt with a Cancel button."""
    cancel = Signal()

    def __init__(self):
        super().__init__()
        self.title = label("Now in Resolve, click:", "muted")
        self.menu = label("", "h2", wrap=True)
        self.menu.setStyleSheet("color:#ff4a1c; font-size:16px;")
        self.hint = label("", "muted", wrap=True)
        btn = QPushButton("Cancel")
        btn.clicked.connect(self.cancel.emit)
        h = QHBoxLayout()
        h.addWidget(self.hint, 1)
        h.addWidget(btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(card(self.title, self.menu, h))
        self.hide()

    def show_for(self, menu: str, hint: str):
        self.menu.setText(menu)
        tip = "" if "Connect" in menu else ("<br><br><b>Tip:</b> run <b>CapForge 0 - Connect</b> once per Resolve "
                                             "session and CapForge does this by itself from then on.")
        self.hint.setText(hint + tip)
        self.show()


WORD_CHOICES = ("1", "2", "3", "4", "5", "6", "8")

HINTS = {
    "get_audio": "Set In and Out (I / O keys) around the part to caption first. CapForge continues by itself.",
    "place": "CapForge waits here and shows the result. Re-run it any time to re-place.",
    "clear": "Removes everything on the “CapForge Captions” track.",
    "edits": "Reads the captions as they are now in Resolve (text, position, length). Nothing is changed there.",
    "bridge": "Connect isn't running (Resolve restarted?), or CapForge was updated since you started it. Run it "
              "once and CapForge carries on by itself.",
}


class CaptionsPage(QWidget):
    status = Signal(str)
    placed = Signal()
    view_changed = Signal(int)      # 0 = Start, 1 = Edit
    video_changed = Signal(str)     # short / long
    position_changed = Signal(str)  # top / middle / bottom
    open_settings = Signal()

    def __init__(self, app_state):
        super().__init__()
        self.state = app_state
        self.worker: Worker | None = None
        self.rows: list[RowEdit] = []
        self.current = 0
        self._cancel = False

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_options())
        self.stack.addWidget(self._build_editor())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.stack)

        for seq, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo),
                        (QKeySequence("Ctrl+M"), self.merge_next), (QKeySequence("Ctrl+D"), self.delete),
                        (QKeySequence("Ctrl+B"), self.punch)):
            sc = QShortcut(seq, self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    # ------------------------------------------------------------------ options view
    def _build_options(self) -> QWidget:
        s = self.state.settings
        self.lang = QComboBox()
        for k, (lbl, _) in LANGUAGES.items():
            self.lang.addItem(lbl, k)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s["language"])))
        self.engine = QComboBox()
        for k, lbl in ENGINES.items():
            self.engine.addItem(lbl, k)
        self.engine.setCurrentIndex(max(0, self.engine.findData(s["engine"])))
        self.kit = QComboBox()
        self.kit.setMinimumWidth(160)
        self.kit.setToolTip("How the captions look. See them all, and change them, on the Style tab.")
        self.words = Segmented([(n, n) for n in WORD_CHOICES], "3")
        self.words.setToolTip("Shorts: 1-3 words.  Long videos: 5-8 words.")
        self.position = Segmented([("top", "Top"), ("middle", "Middle"), ("bottom", "Bottom")], "bottom")
        self.punct = Segmented([("off", "Off"), ("on", "On")], "on")
        self.case = Segmented([("as_spoken", "As spoken"), ("upper", "CAPS"), ("title", "Title"),
                               ("lower", "lower")], "as_spoken")
        self.kit.currentTextChanged.connect(self.apply_kit_format)
        self.kit_look = lambda name: {}  # set by the window: name -> look
        self.lang.currentIndexChanged.connect(self._lang_changed)
        self.engine.currentIndexChanged.connect(self._lang_changed)
        for w in (self.punct, self.case, self.position, self.words):
            w.changed.connect(lambda _: self._style_changed())

        # what are you making?
        self.short_card = ChoiceCard((9, 16), "Short / Reel", "9:16 · a few words at a time, animated")
        self.long_card = ChoiceCard((16, 9), "Long video", "16:9 · full lines, like subtitles")
        self.video_group = QButtonGroup(self)
        for c in (self.short_card, self.long_card):
            self.video_group.addButton(c)
        self.short_card.clicked.connect(lambda: self.set_video("short"))
        self.long_card.clicked.connect(lambda: self.set_video("long"))
        (self.long_card if s.get("video") == "long" else self.short_card).setChecked(True)

        # setup checklist
        self.chk_connect = CheckItem("Connect to Resolve")
        self.chk_template = CheckItem("Add the caption template", "I did it")
        self.chk_template.button.clicked.connect(lambda: self._set_template(True))
        self.chk_engine = CheckItem("Speech engine", "Open Settings")
        self.chk_engine.button.clicked.connect(self.open_settings.emit)
        hide = QPushButton("Hide")
        hide.setObjectName("link")
        hide.clicked.connect(lambda: (self.state.settings.__setitem__("setup_hidden", True),
                                      config.save_settings(self.state.settings), self.refresh_setup()))
        self.setup_card = card(hbox(label("Get set up", "h2"), None, hide), self.chk_connect, self.chk_template,
                               self.chk_engine, spacing=6)

        # fine-tune options
        opts = QWidget()
        ov = QVBoxLayout(opts)
        ov.setContentsMargins(0, 0, 0, 0)
        ov.addWidget(card(row("Words", self.words, "per caption"), row("Position", self.position),
                          row("Punctuation", self.punct), label("Case"), self.case))
        self.opts_box = Collapsible("Caption options", opts)

        self.gen_btn = QPushButton("Transcribe from Resolve")
        self.gen_btn.setObjectName("primary")
        self.gen_btn.setToolTip("Transcribes the part of your timeline between In and Out (I / O keys in Resolve)")
        self.gen_btn.clicked.connect(self.generate)
        self.gen_hint = label("Set In and Out (I / O) in Resolve around the part to caption.", "faint")
        self.gen_hint.setAlignment(Qt.AlignHCenter)
        self.file_btn = QPushButton("or transcribe a video file (makes an .srt)")
        self.file_btn.setObjectName("link")
        self.file_btn.clicked.connect(self.generate_from_file)
        self.resume_btn = QPushButton("")
        self.resume_btn.setObjectName("choice")
        self.resume_btn.setCursor(Qt.PointingHandCursor)
        self.resume_btn.clicked.connect(self.open_editor)
        self.resume_btn.hide()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.hide()
        self.prog_label = label("", "muted", wrap=True)
        self.prog_label.hide()
        self.engine_note = label("", "muted", wrap=True)
        self.wait1 = WaitCard()
        self.wait1.cancel.connect(self.cancel)

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(16, 10, 16, 8)
        v.setSpacing(10)
        v.addWidget(self.setup_card)
        v.addWidget(self.resume_btn)
        v.addWidget(label("WHAT ARE YOU MAKING?", "section"))
        v.addLayout(hbox(self.short_card, self.long_card))
        v.addWidget(card(row("Look", self.kit)))
        v.addWidget(label("SPEECH", "section"))
        v.addWidget(card(row("Language", self.lang), row("Engine", self.engine), self.engine_note))
        v.addWidget(self.opts_box)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)

        page = QWidget()
        pv = QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)
        pv.addWidget(scroll, 1)
        foot = QVBoxLayout()
        foot.setContentsMargins(16, 0, 16, 10)
        foot.setSpacing(6)
        foot.addWidget(self.wait1)
        foot.addWidget(self.prog_label)
        foot.addWidget(self.progress)
        foot.addWidget(self.gen_btn)
        foot.addWidget(self.gen_hint)
        foot.addWidget(self.file_btn, alignment=Qt.AlignHCenter)
        pv.addLayout(foot)
        self._lang_changed()
        self._update_summary()
        return page

    # ------------------------------------------------------------------ start page helpers
    def set_video(self, video: str):
        """Short (9:16) or long video (16:9): picks a fitting look and words per caption."""
        s = self.state.settings
        s["video"] = video
        (self.long_card if video == "long" else self.short_card).setChecked(True)
        cur = self.kit.currentText()
        cur_long = kit_format(self.kit_look(cur)).get("video") == "long"
        if cur_long != (video == "long"):
            s["kit_long" if cur_long else "kit_short"] = cur
            want = s.get("kit_" + video) or ("Long · Clean" if video == "long" else "Shorts Pop")
            if self.kit.findText(want) < 0:
                want = next((self.kit.itemText(i) for i in range(self.kit.count())
                             if (kit_format(self.kit_look(self.kit.itemText(i))).get("video") == "long")
                             == (video == "long")), cur)
            if want != cur:
                self.kit.setCurrentText(want)  # -> apply_kit_format sets words / position
        w = int(self.words.value())
        if video == "short" and w > 4:
            self.words.set("3")
            self._style_changed()
        elif video == "long" and w < 5:
            self.words.set("6")
            self._style_changed()
        config.save_settings(s)
        self._update_summary()
        self.video_changed.emit(video)

    def _set_template(self, ok: bool):
        self.state.settings["template_ok"] = ok
        config.save_settings(self.state.settings)
        self.refresh_setup()

    def refresh_setup(self):
        """The "Get set up" checklist: shown until everything is ready (or hidden)."""
        s = self.state.settings
        st = getattr(self.state, "bridge", None)
        if st == "ok":
            self.chk_connect.set_state(True, "")
        elif st == "outdated":
            self.chk_connect.set_state(False, "CapForge was updated. In Resolve run <b>Workspace → Scripts → "
                                              "CapForge 0 - Connect</b> again.")
        else:
            self.chk_connect.set_state(False, "Open Resolve, then run <b>Workspace → Scripts → CapForge 0 - "
                                              "Connect</b>. Do it once each time you start Resolve.")
        self.chk_template.set_state(True if s.get("template_ok") else None,
                                    "" if s.get("template_ok") else
                                    "One time only: in Resolve open <b>Effects → Titles</b> and drag <b>Text+</b> "
                                    "into the Media Pool. Every caption is a copy of it.")
        eng, lang = self.engine.currentData(), self.lang.currentData()
        if not engine_installed(eng):
            self.chk_engine.set_state(False, "This engine isn't installed yet. Pick a <b>Groq</b> engine (free key), "
                                             "or run the installer again for the engines that run on your computer.")
        elif eng.startswith("groq") and not config.read_groq_key():
            self.chk_engine.set_state(False, "This engine needs a free Groq key. Paste it in Settings, or pick an "
                                             "engine that runs on your computer.")
        elif eng == "parakeet" and lang in ("hinglish", "hindi"):
            self.chk_engine.set_state(False, "Parakeet only understands English. Pick another engine.")
        else:
            self.chk_engine.set_state(True, "")
        ready = st == "ok" and s.get("template_ok") and self.chk_engine.button.isHidden()
        self.setup_card.setVisible(not ready and not s.get("setup_hidden"))

    def _update_summary(self):
        punct = "punctuation" if self.punct.value() == "on" else "no punctuation"
        case = dict(as_spoken="as spoken", upper="CAPS", title="Title Case", lower="lowercase")[self.case.value()]
        self.opts_box.set_summary(f"{self.words.value()} words · {self.position.value()} · {punct} · {case}")

    def _lang_changed(self):
        lang, eng = self.lang.currentData(), self.engine.currentData()
        if eng == "parakeet" and lang in ("hinglish", "hindi"):
            note = "⚠ Parakeet is English-only. Use Groq for Hindi / Hinglish."
        elif eng.startswith("hinglish-local") and lang == "hindi":
            note = "⚠ Hinglish AI writes Roman script. For Devanagari use Groq."
        elif eng.startswith("hinglish-local"):
            note = ("Runs on your GPU, nothing uploaded. Best for Hinglish." if eng == "hinglish-local" else
                    "Bigger model: a bit more accurate, needs more GPU memory (falls back if Resolve uses it).")
        elif eng.startswith("groq"):
            note = "Audio is sent to Groq (free tier). Needs a free API key in Settings."
        else:
            note = "Runs offline on your CPU."
        self.engine_note.setText(note)
        self.state.settings["language"], self.state.settings["engine"] = lang, eng
        config.save_settings(self.state.settings)
        if hasattr(self, "chk_engine"):
            self.refresh_setup()

    def current_style(self) -> Style:
        return Style(words_per_caption=int(self.words.value()), punctuation=self.punct.value() == "on",
                     case=self.case.value())

    def _style_changed(self):
        self._update_summary()
        self.position_changed.emit(self.position.value())
        p = self.state.project
        if not p:
            return
        new = self.current_style()
        regroup = new.words_per_caption != p.style.words_per_caption
        p.style = new
        p.position = self.position.value()
        if regroup and p.doc.caps:
            p.doc.regroup(new)
        p.save()
        self._update_resume()
        if self.stack.currentIndex() == 1:
            self.rebuild_rows()

    def apply_kit_format(self, name: str):
        """A kit made for long videos sets words per caption and position to suit it."""
        fmt = kit_format(self.kit_look(name))
        video = "long" if fmt.get("video") == "long" else "short"
        if video != self.state.settings.get("video", "short"):  # the look decides: Short or Long video
            self.state.settings["video"] = video
            (self.long_card if video == "long" else self.short_card).setChecked(True)
            config.save_settings(self.state.settings)
            self.video_changed.emit(video)
        if not fmt:
            return
        changed = []
        words = str(fmt.get("words", ""))
        if words in self.words.buttons and words != self.words.value():
            self.words.set(words)
            changed.append(f"{words} words per caption")
        pos = fmt.get("position")
        if pos in self.position.buttons and pos != self.position.value():
            self.position.set(pos)
            changed.append(f"position {pos}")
        if changed:
            self._style_changed()
            self.status.emit(f"“{name}” is a long-video style: set " + ", ".join(changed) + ".")

    def set_kits(self, names: list[str], current: str):
        self.kit.blockSignals(True)
        self.kit.clear()
        self.kit.addItems(names)
        self.kit.setCurrentText(current)
        self.kit.blockSignals(False)

    def load_project(self, p: Project | None):
        self.state.project = p
        if p:
            for w in (self.words, self.punct, self.case, self.position):
                w.blockSignals(True)
            self.words.set(str(p.style.words_per_caption))
            self.punct.set("on" if p.style.punctuation else "off")
            self.case.set(p.style.case)
            self.position.set(p.position)
            for w in (self.words, self.punct, self.case, self.position):
                w.blockSignals(False)
            self._update_summary()
            self.position_changed.emit(p.position)
        self._update_resume()

    def _update_resume(self):
        p = self.state.project
        if p and p.doc.caps:
            state = "on the timeline" if p.placed else "not placed yet"
            self.resume_btn.setText(f"↻  Continue with “{p.timeline_name}”  ·  {len(p.doc.caps)} captions, {state}")
            self.resume_btn.show()
        else:
            self.resume_btn.hide()

    # ------------------------------------------------------------------ busy / progress
    def _busy(self, on: bool, msg: str = ""):
        for b in (self.gen_btn, self.place_btn, self.remove_btn, self.file_btn, self.pull_btn):
            b.setEnabled(not on)
        self.progress.setVisible(on)
        self.ed_progress.setVisible(on)
        self.prog_label.setVisible(on or bool(msg))
        self._label_style(self.prog_label, "muted")
        self.prog_label.setText(msg)
        if not on:
            self.wait1.hide()
            self.wait2.hide()

    @staticmethod
    def _label_style(lb, obj):
        set_role(lb, obj)

    def _error(self, msg: str):
        self._busy(False)
        if msg == "Cancelled.":
            self.prog_label.setText("")
            self.ed_msg.setText("Cancelled.")
            return
        for lb in (self.prog_label, self.ed_msg):
            self._label_style(lb, "error")
            lb.setText(msg)
            lb.show()
        self.status.emit(msg)

    def _on_progress(self, msg: str, frac: float):
        if msg.startswith("WAITING:"):
            action = next((k for k, v in link.MENU.items() if v == msg[8:]), "")
            w = self.wait1 if self.stack.currentIndex() == 0 else self.wait2
            w.show_for(msg[8:], HINTS.get(action, ""))
            self.prog_label.setText("Waiting for Resolve…")
            self.progress.setRange(0, 0)
            self.ed_progress.setRange(0, 0)
            return
        self.wait1.hide()
        self.wait2.hide()
        self.progress.setRange(0, 1000)
        self.ed_progress.setRange(0, 1000)
        self.prog_label.setText(msg)
        self.ed_msg.setText(msg)
        self.progress.setValue(int(frac * 1000))
        self.ed_progress.setValue(int(frac * 1000))

    def cancel(self):
        self._cancel = True

    def _start(self, job, on_done):
        if self.worker and self.worker.isRunning():
            return False
        self._cancel = False
        self.worker = Worker(job, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.failed.connect(self._error)
        self.worker.done.connect(on_done)
        self.worker.start()
        return True

    # ------------------------------------------------------------------ generate
    def generate(self):
        settings = dict(self.state.settings)
        style = self.current_style()
        pos, kit = self.position.value(), self.kit.currentText()
        self._busy(True, "Starting…")

        def job(progress):
            proj = pipeline.generate(settings, style, progress, cancel=lambda: self._cancel)
            proj.position, proj.kit = pos, kit
            proj.save()
            return proj
        self._start(job, self._generated)

    def generate_from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Caption a file", str(Path.home()),
                                              "Media (*.mov *.mp4 *.mkv *.wav *.mp3 *.m4a *.flac);;All (*)")
        if not path:
            return
        settings = dict(self.state.settings)
        style = self.current_style()
        self._busy(True, "Starting…")

        def job(progress):
            from ..captions import CaptionDoc, apply_fixes, group_words
            from ..engines import transcribe
            words = transcribe(settings["engine"], path, settings["language"], settings.get("glossary") or [],
                               progress)
            proj = Project("file:" + Path(path).name)
            proj.timeline_name = Path(path).name
            proj.raw_words = apply_fixes(words, {})
            proj.style = style
            proj.doc = CaptionDoc(group_words(words, style))
            proj.mark_in = -1  # not on a timeline: SRT only
            proj.save()
            return proj
        self._start(job, self._generated)

    def _generated(self, proj: Project):
        self._busy(False)
        self.load_project(proj)
        self.open_editor()
        if proj.mark_in >= 0:
            self._set_template(bool(getattr(proj, "template_ok", True)))
        if not getattr(proj, "template_ok", True):
            self.status.emit(link.TEMPLATE_MSG)
        if proj.mark_in >= 0 and not self.state.settings.get("check_first", True):
            self.place()

    # ------------------------------------------------------------------ editor view
    def _build_editor(self) -> QWidget:
        self.ed_title = label("", "h2")
        self.ed_sub = label("", "muted")
        export = QPushButton("Export ▾")
        export.setToolTip("Closed captions: a normal subtitle file viewers can switch on/off (YouTube CC).\n"
                          "Same as on screen: the captions exactly as placed.")
        srt_menu = QMenu(export)
        srt_menu.addAction("Closed captions for YouTube (.srt, viewers turn them on/off)…", self.save_cc)
        srt_menu.addAction("Captions as on screen (.srt)…", self.save_srt)
        export.setMenu(srt_menu)
        hv = QVBoxLayout()
        hv.setSpacing(0)
        hv.addWidget(self.ed_title)
        hv.addWidget(self.ed_sub)
        head = hbox(hv, None, export)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        for text, tip, fn in (("Split", "Split at the cursor (Enter)", self.split_here),
                              ("Join ↓", "Join with the next caption (Ctrl+M). Backspace at the start joins it "
                                         "with the one above.", self.merge_next),
                              ("★ Emphasize", "Make the selected words (or the whole caption) stand out: CAPS and "
                                             "the look's accent colour (Ctrl+B)", self.punch),
                              ("Colour ▾", "Colour the selected words, or the word at the cursor. Right-click a word "
                                           "works too.", self.colour_button)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch(1)
        for text, tip, fn in (("✕", "Delete this caption (Ctrl+D)", self.delete), ("↶", "Undo (Ctrl+Z)", self.undo),
                              ("↷", "Redo (Ctrl+Shift+Z)", self.redo)):
            b = QPushButton(text)
            b.setObjectName("icon")
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(fn)
            tools.addWidget(b)

        self.list_host = QWidget()
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(4, 4, 4, 4)
        self.list_lay.setSpacing(0)
        self.list_lay.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.list_host)
        keys = label("Type to fix a word · Enter splits · Backspace at the start joins up · Click a time to jump "
                     "there in Resolve", "faint", wrap=True)

        self.place_btn = QPushButton("Place captions")
        self.place_btn.setObjectName("primary")
        self.place_btn.clicked.connect(self.place)
        self.ed_msg = label("Captions go on their own track. Nothing else on your timeline moves.", "muted",
                            wrap=True)
        self.ed_progress = QProgressBar()
        self.ed_progress.setRange(0, 1000)
        self.ed_progress.hide()
        self.wait2 = WaitCard()
        self.wait2.cancel.connect(self.cancel)
        self.remove_btn = QPushButton("Remove from timeline")
        self.remove_btn.setObjectName("ghost")
        self.remove_btn.setToolTip("Deletes everything on the “CapForge Captions” track. Your list here stays.")
        self.remove_btn.clicked.connect(self.remove_from_timeline)
        self.pull_btn = QPushButton("Read changes from Resolve")
        self.pull_btn.setObjectName("ghost")
        self.pull_btn.setToolTip("Fixed words, moved, trimmed or deleted caption clips in Resolve? This reads them "
                                 "back into the list, so the next Update keeps them (and fixes their timing).")
        self.pull_btn.clicked.connect(self.pull_edits)

        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(16, 10, 16, 10)
        v.setSpacing(8)
        v.addLayout(head)
        v.addLayout(tools)
        v.addWidget(card(self.scroll, spacing=0), 1)
        v.addWidget(keys)
        v.addWidget(self.wait2)
        v.addWidget(self.ed_progress)
        v.addWidget(self.place_btn)
        v.addWidget(self.ed_msg)
        v.addLayout(hbox(self.pull_btn, None, self.remove_btn))
        return page

    def show_view(self, i: int):
        """0 = Start, 1 = Edit."""
        if i == 1 and not self.state.project:
            return
        self.stack.setCurrentIndex(i)
        if i == 1:
            self.rebuild_rows()
        self.view_changed.emit(i)

    def open_editor(self):
        self.show_view(1)

    def rebuild_rows(self, focus: int | None = None, cursor: int | None = None):
        p = self.state.project
        if not p:
            return
        while self.list_lay.count() > 1:
            it = self.list_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.rows = []
        self.chips = []
        caps = p.doc.caps
        for i, c in enumerate(caps):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 1, 0, 1)
            t = QPushButton(fmt_time(c.start))
            t.setObjectName("time")
            t.setFixedWidth(64)
            t.setToolTip("Copy this caption's timeline timecode")
            t.setFocusPolicy(Qt.NoFocus)
            t.clicked.connect(lambda _=False, i=i: self.copy_tc(i))
            e = RowEdit(caption_text(c, p.style))
            e.setObjectName("row")
            e.editingFinished.connect(lambda i=i, e=e: self.commit(i, e))
            e.split.connect(lambda pos, i=i, e=e: self._split(i, e, pos))
            e.merge_prev.connect(lambda i=i: self._merge_prev(i))
            e.installEventFilter(self)
            e.setProperty("idx", i)
            e.color_menu.connect(lambda menu, pos, i=i, e=e: self._fill_colour_menu(menu, i, e, pos))
            chip = QLabel()
            chip.setObjectName("muted")
            chip.setFixedWidth(118)
            chip.setToolTip("Words the current look colours in this caption (underlined = coloured by you)")
            h.addWidget(t)
            h.addWidget(e, 1)
            h.addWidget(chip)
            self.list_lay.insertWidget(self.list_lay.count() - 1, w)
            self.rows.append(e)
            self.chips.append(chip)
        self.refresh_colours()
        n = len(caps)
        span = f"{fmt_time(caps[0].start)} to {fmt_time(caps[-1].end)}" if caps else ""
        self.ed_title.setText(p.timeline_name or "Captions")
        self.ed_sub.setText(f"{n} captions · {span}" + (" · on the timeline" if p.placed else ""))
        on_timeline = p.mark_in >= 0
        self.place_btn.setEnabled(on_timeline)
        self.place_btn.setText(f"{'Update the' if p.placed else 'Place'} {n} captions on the timeline"
                               if on_timeline
                               else "From a file: use Export ▾ to save an .srt")
        if focus is not None and self.rows:
            focus = max(0, min(focus, len(self.rows) - 1))
            self.current = focus
            e = self.rows[focus]
            QTimer.singleShot(0, lambda: (e.setFocus(), e.setCursorPosition(
                cursor if cursor is not None else len(e.text())), self.scroll.ensureWidgetVisible(e)))

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FocusIn and isinstance(obj, RowEdit):
            self.current = obj.property("idx")
        return super().eventFilter(obj, ev)

    # --- edits
    def commit(self, i: int, e: RowEdit):
        p = self.state.project
        if not p or i >= len(p.doc.caps) or not e.isModified():
            return
        e.setModified(False)
        if p.doc.edit_display(i, e.text(), p.style):
            p.save()
            if i < len(p.doc.caps) and len(e.text().split()) == len(p.doc.caps[i].words):
                e.setText(caption_text(p.doc.caps[i], p.style))
            else:
                self.rebuild_rows(focus=i)

    def _flush(self):
        if self.rows and 0 <= self.current < len(self.rows):
            self.commit(self.current, self.rows[self.current])

    def _split(self, i: int, e: RowEdit, pos: int):
        self._flush()
        p = self.state.project
        if p.doc.split(i, word_index_at(e.text(), pos)):
            p.save()
            self.rebuild_rows(focus=i + 1, cursor=0)

    def split_here(self):
        if self.rows:
            e = self.rows[self.current]
            self._split(self.current, e, e.cursorPosition())

    def _merge_prev(self, i: int):
        if i > 0:
            self._flush()
            prev_len = len(self.rows[i - 1].text())
            if self.state.project.doc.merge_next(i - 1):
                self.state.project.save()
                self.rebuild_rows(focus=i - 1, cursor=prev_len + 1)

    def merge_next(self):
        self._flush()
        i = self.current
        if self.state.project and self.state.project.doc.merge_next(i):
            self.state.project.save()
            self.rebuild_rows(focus=i)

    def delete(self):
        p = self.state.project
        if p and p.doc.caps:
            self._flush()
            p.doc.delete(self.current)
            p.save()
            self.rebuild_rows(focus=self.current)

    def punch(self):
        p = self.state.project
        if not p or not self.rows:
            return
        e = self.rows[self.current]
        sel = None
        if e.hasSelectedText():
            a = word_index_at(e.text(), e.selectionStart())
            b = len(e.text()[: e.selectionStart() + len(e.selectedText())].split())
            sel = list(range(min(a, b - 1), b)) if b > 0 else None
        self._flush()
        p.doc.toggle_punch(self.current, sel)
        p.save()
        self.rebuild_rows(focus=self.current)

    # --- word colours
    def refresh_colours(self):
        """The little preview beside each caption: its coloured words, in their colours."""
        p = self.state.project
        if not p or not getattr(self, "chips", None):
            return
        look = self.state.look() or {}
        base = ((look.get("font") or {}).get("color") or "#ffffff").lower()
        for i, chip in enumerate(self.chips):
            if i >= len(p.doc.caps):
                break
            try:
                parts = pipeline.word_colors_of(p, look, i)
            except (ValueError, KeyError, IndexError):
                parts = []
            html = " ".join(f'<span style="color:{c};{"text-decoration:underline;" if mine else ""}">{t}</span>'
                            for t, c, mine in parts if c.lower() != base or mine)
            chip.setText(html)

    def _palette(self) -> list[tuple[str, str | None]]:
        look = self.state.look() or {}
        hl = look.get("highlight") or {}
        names = ["Key colour 1", "Key colour 2", "Key colour 3"]
        out: list[tuple[str, str | None]] = [("Automatic (the look decides)", None), ("Plain / white (no colour)", "")]
        for n, c in zip(names, [c for c in (hl.get("colors") or []) if c]):
            out.append((f"{n}  {c}", c))
        for n, c in (("Red", "#ff2a2a"), ("Orange", "#ff8a00"), ("Pink", "#ff4fd8")):
            out.append((n, c))
        return out

    def _word_targets(self, e: RowEdit, pos: int | None = None) -> list[int]:
        """Words to colour: every word the selection touches (also when you right-click inside the selection),
        otherwise the word at the cursor / under the mouse."""
        sel = (e.selectionStart(), e.selectionStart() + len(e.selectedText())) if e.hasSelectedText() else None
        if sel and (pos is None or sel[0] <= pos <= sel[1]):
            return words_in_range(e.text(), *sel)
        at = e.cursorPosition() if pos is None else pos
        return words_in_range(e.text(), at, at)

    def _fill_colour_menu(self, menu: QMenu, i: int, e: RowEdit, pos: int | None = None):
        targets = self._word_targets(e, pos)
        words = e.text().split()
        what = " ".join(words[k] for k in targets if k < len(words)) or "this word"
        menu.setTitle(f"Colour “{what}”")
        for name, col in self._palette():
            act = menu.addAction(name)
            if col:
                pm = QPixmap(12, 12)
                pm.fill(QColor(col))
                act.setIcon(QIcon(pm))
            act.triggered.connect(lambda _=False, col=col: self._set_colour(i, targets, col))
        menu.addSeparator()
        other = menu.addAction("Other colour…")
        other.triggered.connect(lambda: self._pick_colour(i, targets))

    def colour_button(self):
        if not self.rows:
            return
        e = self.rows[self.current]
        menu = QMenu(self)
        self._fill_colour_menu(menu, self.current, e)
        menu.exec(e.mapToGlobal(e.rect().bottomLeft()))

    def _pick_colour(self, i: int, targets: list[int]):
        c = QColorDialog.getColor(QColor("#fff000"), self, "Word colour")
        if c.isValid():
            self._set_colour(i, targets, c.name())

    def _set_colour(self, i: int, targets: list[int], col: str | None):
        p = self.state.project
        if not p or not targets:
            return
        self._flush()
        p.doc.set_color(i, targets, col)
        p.save()
        self.rebuild_rows(focus=i)
        self._label_style(self.ed_msg, "muted")
        self.ed_msg.setText("Colour set. Press Update to put it in Resolve." if p.placed else "Colour set.")

    def undo(self):
        p = self.state.project
        if p and p.doc.undo():
            p.save()
            self.rebuild_rows(focus=self.current)

    def redo(self):
        p = self.state.project
        if p and p.doc.redo():
            p.save()
            self.rebuild_rows(focus=self.current)

    def copy_tc(self, i: int):
        p = self.state.project
        if not p or p.mark_in < 0:
            return
        frame = p.mark_in + round(p.doc.caps[i].start * p.fps)
        tc = link.frames_to_tc(frame, p.fps)
        self._label_style(self.ed_msg, "muted")
        if i < len(self.rows):
            self.rows[i].setFocus()
        if getattr(self.state, "connected", False):
            import threading

            def go():
                ok = pipeline.jump_to(frame)
                QTimer.singleShot(0, self, lambda: self.ed_msg.setText(
                    f"Resolve is at {tc}." if ok else f"Couldn't move Resolve's playhead (to {tc})."))
            threading.Thread(target=go, daemon=True).start()
            return
        QGuiApplication.clipboard().setText(tc)
        self.ed_msg.setText(f"Copied {tc}. In Resolve click the timecode above the viewer and paste. "
                            "(With CapForge 0 - Connect running, clicking a time moves Resolve there.)")

    # --- output
    def save_srt(self):
        p = self.state.project
        if not p:
            return
        self._flush()
        name = Path(p.timeline_name or "captions").stem
        default = str(Path.home() / f"{name}.srt")
        path, _ = QFileDialog.getSaveFileName(self, "Save captions", default, "SubRip (*.srt)")
        if path:
            Path(path).write_text(to_srt(p.doc.caps, p.style), encoding="utf-8")
            self._label_style(self.ed_msg, "muted")
            self.ed_msg.setText(f"Saved {path}. Times start at 0:00 (your In mark).")

    def save_cc(self):
        """Normal subtitles (2 lines, full sentences, no CAPS) for the player's CC button."""
        p = self.state.project
        if not p or not p.doc.caps:
            return
        self._flush()
        offset, where = 0.0, "your In mark"
        start = p.timeline_start
        if p.mark_in >= 0 and isinstance(start, int) and p.mark_in > start:
            from PySide6.QtWidgets import QMessageBox
            box = QMessageBox(self)
            box.setWindowTitle("Closed captions")
            box.setText("Where does the video you'll upload start?")
            box.setInformativeText(f"Your In mark is {link.frames_to_tc(p.mark_in, p.fps)}; the timeline starts at "
                                   f"{link.frames_to_tc(start, p.fps)}.")
            whole = box.addButton("Whole timeline", QMessageBox.AcceptRole)
            box.addButton("At my In mark", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is whole:
                offset, where = (p.mark_in - start) / p.fps, "the start of the timeline"
        name = Path(p.timeline_name or "captions").stem
        default = str(Path.home() / f"{name}.cc.srt")
        path, _ = QFileDialog.getSaveFileName(self, "Save closed captions", default, "SubRip (*.srt)")
        if not path:
            return
        Path(path).write_text(to_cc_srt(p.doc.all_words(), offset=offset), encoding="utf-8")
        self._label_style(self.ed_msg, "muted")
        self.ed_msg.setText(f"Saved {path} (times from {where}). On YouTube: Subtitles → Add language → "
                            "Upload file → With timing.")

    def _run(self, fn, done_msg):
        self._flush()
        self._busy(True)
        self.ed_msg.setText("")

        def ok(res):
            self._busy(False)
            warn = res.get("warnings") or []
            msg = done_msg(res) + (f"  ({len(warn)} warning(s): {warn[0]})" if warn else "")
            self._label_style(self.ed_msg, "muted")
            self.ed_msg.setText(msg)
            self.rebuild_rows(focus=self.current)
            self.placed.emit()
        self._start(lambda progress: fn(progress), ok)

    def place(self):
        p = self.state.project
        if not p or not p.doc.caps or p.mark_in < 0:
            return
        look = self.state.look()
        reuse = bool(self.state.settings.get("restyle_in_place", False))
        self._run(lambda progress: pipeline.place(p, look, progress, lambda: self._cancel, reuse),
                  lambda r: f"✓ Placed {r['placed']} captions on track V{r['track']}"
                  + (f" ({r['reused']} restyled in place)." if r.get("reused") else ".")
                  + (f" {r['failed']} failed." if r.get("failed") else ""))

    def restyle(self):
        self.place()

    def pull_edits(self):
        p = self.state.project
        if not p:
            return
        self._flush()
        self._busy(True)
        self.ed_msg.setText("")

        def ok(r):
            self._busy(False)
            bits = [f"{r[k]} {w}" for k, w in (("edited", "retyped"), ("moved", "moved/trimmed"),
                                              ("removed", "deleted")) if r.get(k)]
            msg = ("✓ From Resolve: " + ", ".join(bits) + ". Press Update to re-time them."
                   if bits else "✓ No changes found in Resolve.")
            if r.get("skipped"):
                msg += f" {r['skipped']} caption(s) you'd changed here since placing were kept as they are here."
            if r.get("foreign"):
                msg += f" {r['foreign']} clip(s) on the captions track weren't made by CapForge (ignored)."
            self._label_style(self.ed_msg, "muted")
            self.ed_msg.setText(msg)
            self.rebuild_rows(focus=self.current)
        self._start(lambda progress: pipeline.pull_edits(p, progress, lambda: self._cancel), ok)

    def remove_from_timeline(self):
        p = self.state.project
        self._run(lambda progress: pipeline.clear(p, progress, lambda: self._cancel),
                  lambda r: f"Removed {r['deleted']} captions from the timeline.")
