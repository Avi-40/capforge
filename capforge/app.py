"""CapForge window. Talks to Resolve through "CapForge 0 - Connect" (or the numbered menu scripts)."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from . import config, resolve_link as link
from .store import Project
from .ui.captions_page import CaptionsPage
from .ui.settings_page import SettingsPage
from .ui.style_page import StylePage
from .ui.widgets import ACCENT_HI, OK, QSS, WARN, StepBar, hbox, label

INSTANCE = "capforge-single-instance"
ICON = str(Path(__file__).parent / "assets" / "capforge.svg")


class AppState:
    def __init__(self):
        self.settings = config.load_settings()
        self.project: Project | None = None
        self.look = lambda: {}
        self.connected = False
        self.bridge: str | None = None  # ok / outdated / off, from the last Connect ping


STEPS = ["Transcribe", "Edit", "Style"]


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        config.ensure_dirs()
        self.state = AppState()
        self.setWindowTitle("CapForge")
        self.resize(460, 860)
        self.setMinimumWidth(400)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # header: logo · connection badge · pin · settings
        mark = QLabel()
        mark.setPixmap(QIcon(ICON).pixmap(QSize(26, 26), self.devicePixelRatioF()))
        logo = label(f'Cap<span style="color:{ACCENT_HI}">Forge</span>', "logo")
        self.link = QPushButton("● Checking…")
        self.link.setObjectName("pill")
        self.link.setCursor(Qt.PointingHandCursor)
        self.link.clicked.connect(self._explain_connection)
        self.pin = QPushButton("📌")
        self.pin.setObjectName("icon")
        self.pin.setCheckable(True)
        self.pin.setToolTip("Keep this window on top of Resolve")
        self.pin.setChecked(self.state.settings.get("always_on_top", True))
        self.pin.toggled.connect(self.set_on_top)
        self.gear = QPushButton("⚙")
        self.gear.setObjectName("icon")
        self.gear.setCheckable(True)
        self.gear.setToolTip("Settings")
        self.gear.clicked.connect(lambda on: self.go_settings() if on else self.go_step(self._step))
        v.addLayout(hbox(mark, logo, None, self.link, self.pin, self.gear, spacing=4, margins=(16, 10, 10, 2)))

        self.steps = StepBar(STEPS)
        self.steps.picked.connect(self.go_step)
        v.addLayout(hbox(self.steps, margins=(12, 2, 12, 0)))
        self.banner = label("", "banner", wrap=True)
        self.banner.hide()
        v.addLayout(hbox(self.banner, margins=(16, 8, 16, 0)))

        # pages
        self.captions = CaptionsPage(self.state)
        self.style_page = StylePage(self.state)
        self.settings_page = SettingsPage(self.state)
        self.state.look = lambda: self.style_page.look
        self.pages = QStackedWidget()
        for page in (self.captions, self.style_page, self.settings_page):
            self.pages.addWidget(page)
        v.addWidget(self.pages, 1)

        # wiring
        self.captions.kit_look = lambda n: self.style_page.kits.get(n) or {}
        self.captions.set_kits(list(self.style_page.kits), self.style_page.kit.currentText())
        self.captions.kit.currentTextChanged.connect(self.style_page.select_kit)
        self.style_page.kit.currentTextChanged.connect(
            lambda n: (self.captions.kit.blockSignals(True), self.captions.kit.setCurrentText(n),
                       self.captions.kit.blockSignals(False), self.captions.apply_kit_format(n),
                       config.save_settings(self.state.settings)))
        self.style_page.kits_changed.connect(
            lambda: self.captions.set_kits(list(self.style_page.kits), self.style_page.kit.currentText()))
        self.style_page.apply_requested.connect(self._apply_style)
        self.style_page.look_changed.connect(self.captions.refresh_colours)
        self.captions.view_changed.connect(self._on_view)
        self.captions.video_changed.connect(self.style_page.set_video)
        self.captions.position_changed.connect(self.style_page.set_position)
        self.captions.open_settings.connect(self.go_settings)
        self.captions.placed.connect(self._update_steps)
        self.settings_page.back.connect(lambda: self.go_step(self._step))
        self.settings_page.key_saved.connect(self.captions.refresh_setup)
        self.settings_page.on_top_changed.connect(self.pin.setChecked)
        self.settings_page.data_imported.connect(lambda: self.style_page.refresh_kits())
        self.captions.status.connect(self.flash)

        self._step = 0
        self.go_step(0)
        self.settings_page.scripts_reinstalled.connect(self._scripts_status)
        self._scripts_status()
        self._load_last_project()
        self.captions.refresh_setup()
        self.set_on_top(self.pin.isChecked())

    # ------------------------------------------------------------------ navigation
    def go_step(self, i: int):
        if i == 1 and not (self.state.project and self.state.project.doc.caps):
            self.flash("Transcribe something first: then the captions show up here to check and edit.")
            i = 0
        self._step = i
        self.gear.setChecked(False)
        self.steps.set_current(i)
        if i == 2:
            self.pages.setCurrentWidget(self.style_page)
        else:
            self.pages.setCurrentWidget(self.captions)
            if self.captions.stack.currentIndex() != i:
                self.captions.show_view(i)
        self._update_steps()

    def go_settings(self):
        self.gear.setChecked(True)
        self.steps.set_current(-1)
        self.pages.setCurrentWidget(self.settings_page)

    def _on_view(self, i: int):
        if self.pages.currentWidget() is self.captions:
            self._step = i
            self.steps.set_current(i)
        self._update_steps()

    def _update_steps(self, *_):
        p = self.state.project
        self.steps.set_done(0, bool(p and p.doc.caps))
        self.steps.set_done(1, bool(p and p.placed))

    def set_on_top(self, on: bool):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.state.settings["always_on_top"] = on
        config.save_settings(self.state.settings)
        self.show()

    def flash(self, msg: str):
        self.banner.setText(msg)
        self.banner.show()
        QTimer.singleShot(9000, self.banner.hide)

    def _apply_style(self):
        p = self.state.project
        if not p or not p.doc.caps:
            self.flash("Transcribe something first. This look is used when you place the captions.")
            return
        if p.mark_in < 0:
            self.flash("These captions come from a file, not the timeline: use Export ▾ on the Edit tab.")
            return
        self.go_step(1)
        self.captions.restyle()

    def _explain_connection(self):
        st = self.state.bridge
        if st == "ok":
            self.flash("Connected: CapForge talks to Resolve by itself. Nothing to click in Resolve.")
        elif st == "outdated":
            self.flash("CapForge was updated. In Resolve run Workspace → Scripts → CapForge 0 - Connect again.")
        else:
            self.flash("Open Resolve and run Workspace → Scripts → CapForge 0 - Connect (once each time you start "
                       "Resolve). Don't see it? Quit Resolve fully and start it again.")

    def _scripts_status(self):
        try:
            link.install_scripts(bool(self.state.settings.get("step_scripts", False)))
            self._scripts_ok = True
        except OSError as e:
            self._scripts_ok = False
            self.link.setText("● Scripts not installed")
            self.link.setStyleSheet(f"color:{WARN}")
            self.flash(f"Couldn't write the Resolve scripts: {e}")
            return
        self._show_connection(None)
        if not hasattr(self, "_conn_timer"):
            self._conn_timer = QTimer(self)
            self._conn_timer.timeout.connect(self._check_connection)
            self._conn_timer.start(6000)
        self._check_connection()

    def _check_connection(self):
        """Ping 'CapForge 0 - Connect' in the background (never blocks the window)."""
        if getattr(self, "_conn_thread", None) and self._conn_thread.is_alive():
            return
        import threading

        def ping():
            st = link.bridge_state()
            if st is not None:  # None = a request is running right now: leave the label as it is
                QTimer.singleShot(0, self, lambda: self._show_connection(st))
        self._conn_thread = threading.Thread(target=ping, daemon=True)
        self._conn_thread.start()

    def _show_connection(self, st):
        self.state.connected = st == "ok"
        self.state.bridge = st
        text, color, tip = {
            "ok": ("● Connected", OK, "CapForge talks to Resolve directly. No scripts to click."),
            "outdated": ("● Reconnect", WARN, "CapForge was updated: run CapForge 0 - Connect in Resolve again."),
        }.get(st, ("● Not connected", WARN, "Click to see how to connect to Resolve."))
        self.link.setText(text)
        self.link.setStyleSheet(f"color:{color}")
        self.link.setToolTip(tip)
        self.captions.refresh_setup()

    def _load_last_project(self):
        files = sorted(config.PROJECTS.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files:
            d = config.read_json(f) or {}
            if d.get("timeline_id"):
                self.captions.load_project(Project.load(d["timeline_id"]))
                self._update_steps()
                return


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("CapForge")
    app.setDesktopFileName("capforge")
    # single instance: a second launch just raises the existing window
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE)
    if sock.waitForConnected(300):
        sock.write(b"raise")
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(INSTANCE)
    server = QLocalServer()
    server.listen(INSTANCE)
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(ICON))
    w = Window()

    def on_conn():
        c = server.nextPendingConnection()
        if c:
            c.readyRead.connect(lambda: (w.showNormal(), w.raise_(), w.activateWindow()))
    server.newConnection.connect(on_conn)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
