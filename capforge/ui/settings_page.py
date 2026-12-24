"""Settings page."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import REPO_URL, __version__, config, store
from .widgets import Segmented, Worker, card, hbox, label, row


class SettingsPage(QWidget):
    on_top_changed = Signal(bool)
    data_imported = Signal()
    scripts_reinstalled = Signal()
    back = Signal()
    key_saved = Signal()

    def __init__(self, app_state):
        super().__init__()
        self.state = app_state
        s = app_state.settings

        self.key = QLineEdit(config.read_groq_key())
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("gsk_…")
        save_key = QPushButton("Save")
        save_key.clicked.connect(self._save_key)
        test_key = QPushButton("Test")
        test_key.clicked.connect(self._test_key)
        self.key_msg = label("Get one free (no card needed) at console.groq.com/keys", "muted", wrap=True)
        key_row = QHBoxLayout()
        key_row.addWidget(self.key, 1)
        key_row.addWidget(save_key)
        key_row.addWidget(test_key)

        self.check_first = Segmented([("off", "Off"), ("on", "On")], "on" if s["check_first"] else "off")
        self.learn = Segmented([("off", "Off"), ("on", "On")], "on" if s["learn_fixes"] else "off")
        self.on_top = Segmented([("off", "Off"), ("on", "On")], "on" if s["always_on_top"] else "off")
        self.check_first.changed.connect(lambda v: self._set("check_first", v == "on"))
        self.learn.changed.connect(lambda v: self._set("learn_fixes", v == "on"))
        self.on_top.changed.connect(self._on_top)

        self.glossary = QPlainTextEdit("\n".join(s.get("glossary") or []))
        self.glossary.setPlaceholderText("One per line, e.g.\nPriya\nMinecraft")
        self.glossary.setFixedHeight(90)
        self.glossary.textChanged.connect(
            lambda: self._set("glossary", [x.strip() for x in self.glossary.toPlainText().splitlines() if x.strip()]))

        exp = QPushButton("Export")
        exp.clicked.connect(self._export)
        imp = QPushButton("Import")
        imp.clicked.connect(self._import)
        backup = QHBoxLayout()
        backup.addWidget(exp)
        backup.addWidget(imp)
        bw = QWidget()
        bw.setLayout(backup)
        reveal = QPushButton("Open")
        reveal.clicked.connect(lambda: config.open_folder(config.DATA))
        diag = QPushButton("Reinstall")
        diag.setToolTip("Rewrite the CapForge script(s) in Resolve's Scripts folder")
        diag.clicked.connect(self.scripts_reinstalled.emit)
        self.step = Segmented([("off", "Off"), ("on", "On")], "on" if s.get("step_scripts") else "off")
        self.step.setToolTip("Off: only “CapForge 0 - Connect” is in Resolve's Scripts menu.\n"
                             "On: also the numbered step scripts (1-5), for when Connect can't run.\n"
                             "Restart Resolve after changing this so its menu updates.")
        self.step.changed.connect(lambda v: (self._set("step_scripts", v == "on"), self.scripts_reinstalled.emit()))
        self.reuse = Segmented([("off", "Off"), ("on", "On")], "on" if s.get("restyle_in_place") else "off")
        self.reuse.setToolTip("On: Update restyles caption clips that didn't move instead of replacing them (faster).\n"
                              "Off (safer): every Update puts fresh clips on the track.")
        self.reuse.changed.connect(lambda v: self._set("restyle_in_place", v == "on"))

        back = QPushButton("← Back")
        back.setObjectName("link")
        back.clicked.connect(self.back.emit)
        docs = QPushButton("Read the guide")
        docs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL + "/blob/main/docs/USER_GUIDE.md")))
        bug = QPushButton("Report a problem")
        bug.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL + "/issues/new/choose")))

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(16, 6, 16, 12)
        v.setSpacing(10)
        v.addLayout(hbox(label("Settings", "h1"), None, back))
        v.addWidget(label("TRANSCRIPTION", "section"))
        v.addWidget(card(label("Groq key", "h2"),
                         label("Only needed for the two <b>Groq</b> engines (free, fast, in the cloud: your audio is "
                               "uploaded to Groq). The other engines run on your computer and upload nothing.",
                               "muted", wrap=True),
                         key_row, self.key_msg))
        v.addWidget(card(label("Glossary", "h2"),
                         label("Names and words the AI should spell your way. One per line.", "muted", wrap=True),
                         self.glossary,
                         row("Learn my fixes", self.learn, "correct a word once, it's fixed next time")))
        v.addWidget(label("WORKFLOW", "section"))
        v.addWidget(card(row("Check before placing", self.check_first, "show the list first"),
                         row("Always on top", self.on_top, "keep this window above Resolve")))
        v.addWidget(label("RESOLVE", "section"))
        v.addWidget(card(row("Connect script", diag, "rewrite it in Resolve's Scripts menu"),
                         row("Step scripts", self.step, "numbered scripts 1-5 (not needed with Connect)"),
                         row("Restyle in place", self.reuse, "faster Update (experimental)")))
        v.addWidget(label("YOUR DATA", "section"))
        v.addWidget(card(row("Backup", bw, "looks, captions and settings"),
                         row("Data folder", reveal, str(config.DATA))))
        v.addWidget(label("ABOUT", "section"))
        v.addWidget(card(label(f"<b>CapForge {__version__}</b> · free and open source (MIT licence)", wrap=True),
                         hbox(docs, bug, None)))
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll)

    def _set(self, k, v):
        self.state.settings[k] = v
        config.save_settings(self.state.settings)

    def _on_top(self, v):
        self._set("always_on_top", v == "on")
        self.on_top_changed.emit(v == "on")

    def _save_key(self):
        config.write_groq_key(self.key.text())
        self.key_msg.setText("Saved (only readable by you).")
        self.key_saved.emit()

    def _test_key(self):
        self._save_key()
        self.key_msg.setText("Testing…")

        def job(_p):
            import urllib.request
            from ..engines.groq import API, _request, api_key
            req = urllib.request.Request(f"{API}/models", headers={"Authorization": f"Bearer {api_key()}",
                                                                    "User-Agent": "capforge/1.0"})
            ids = [m["id"] for m in _request(req).get("data", [])]
            return [i for i in ids if "whisper" in i]
        self._w = Worker(job, self)
        self._w.done.connect(lambda ids: self.key_msg.setText(f"✓ Key works. Speech models: {', '.join(ids)}"))
        self._w.failed.connect(lambda m: self.key_msg.setText(f"✗ {m}"))
        self._w.start()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export backup", str(Path.home() / "capforge-backup.zip"),
                                              "Zip (*.zip)")
        if path:
            store.export_backup(Path(path))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import backup", str(Path.home()), "Zip (*.zip)")
        if path:
            store.import_backup(Path(path))
            self.data_imported.emit()
