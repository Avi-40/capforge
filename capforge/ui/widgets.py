"""Shared widgets, theme and a background worker."""
from __future__ import annotations

import traceback

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QSlider, QVBoxLayout, QWidget)

# ---------------------------------------------------------------- theme
# Ink background, violet accent, mint for "done", amber for "needs you". All colours live here.
INK, SURFACE, RAISED, LINE = "#0e1014", "#161a21", "#1d222b", "#272d38"
TEXT, MUTED, FAINT = "#e8ebf1", "#8b93a3", "#5d6575"
ACCENT, ACCENT_HI, ACCENT_LO = "#8b7bff", "#a497ff", "#2a2550"
OK, WARN, BAD = "#43d6a0", "#f5b84b", "#ff7a7a"

QSS = f"""
* {{ font-family: Inter, "Segoe UI", "Noto Sans", sans-serif; font-size: 13px; color: {TEXT}; }}
QMainWindow, #root {{ background: {INK}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
#card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 14px; }}
#h1 {{ font-size: 19px; font-weight: 750; }}
#h2 {{ font-size: 14px; font-weight: 650; }}
#section {{ color: {MUTED}; font-size: 11px; font-weight: 650; letter-spacing: 1px; margin-top: 4px; }}
#muted {{ color: {MUTED}; font-size: 12px; }}
#faint {{ color: {FAINT}; font-size: 11px; }}
#error {{ color: {BAD}; }}
#ok {{ color: {OK}; }}
#banner {{ background: {ACCENT_LO}; border: 1px solid #3d3675; border-radius: 10px; padding: 9px 12px; color: #dcd7ff; }}
#logo {{ font-size: 18px; font-weight: 800; }}
QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 9px; padding: 7px 12px; }}
QPushButton:hover {{ border-color: #3a4252; background: #222833; }}
QPushButton:disabled {{ color: {FAINT}; }}
QPushButton::menu-indicator {{ width: 0px; }}
QPushButton#primary {{ background: {ACCENT}; border: none; border-radius: 12px; padding: 13px; font-size: 14px;
                       font-weight: 700; color: #0e0b24; }}
QPushButton#primary:hover {{ background: {ACCENT_HI}; }}
QPushButton#primary:disabled {{ background: #3a3566; color: #8f88c4; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 7px; padding: 6px 9px; color: {MUTED}; }}
QPushButton#seg:hover {{ color: {TEXT}; }}
QPushButton#seg:checked {{ background: {RAISED}; color: {TEXT}; font-weight: 650; border: 1px solid #3a4252; }}
QWidget#segbar {{ background: {INK}; border: 1px solid {LINE}; border-radius: 9px; }}
QPushButton#link {{ background: transparent; border: none; color: {ACCENT_HI}; padding: 2px; }}
QPushButton#link:hover {{ color: white; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; padding: 6px 8px; }}
QPushButton#ghost:hover {{ color: {TEXT}; border-color: {LINE}; }}
QPushButton#time {{ background: transparent; border: none; color: {FAINT}; font-family: monospace; padding: 2px 6px; }}
QPushButton#time:hover {{ color: {ACCENT_HI}; }}
QPushButton#icon {{ background: transparent; border: none; font-size: 16px; padding: 4px 6px; color: {MUTED}; }}
QPushButton#icon:hover {{ color: {TEXT}; }}
QPushButton#icon:checked {{ color: {ACCENT_HI}; }}
QPushButton#pill {{ border-radius: 11px; padding: 3px 10px; font-size: 12px; background: {SURFACE}; }}
QPushButton#step {{ background: transparent; border: none; border-bottom: 2px solid {LINE}; border-radius: 0;
                    padding: 8px 4px; color: {FAINT}; font-weight: 600; }}
QPushButton#step:hover {{ color: {TEXT}; }}
QPushButton#step:checked {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QPushButton#choice {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; padding: 10px 12px;
                      text-align: left; }}
QPushButton#choice:hover {{ border-color: #3a4252; }}
QPushButton#choice:checked {{ background: {ACCENT_LO}; border: 1px solid {ACCENT}; }}
QToolButton#lookcard {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; padding: 6px;
                        font-size: 12px; color: {MUTED}; }}
QToolButton#lookcard:hover {{ border-color: #3a4252; color: {TEXT}; }}
QToolButton#lookcard:checked {{ border: 2px solid {ACCENT}; color: {TEXT}; font-weight: 650; background: {RAISED}; }}
QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox, QSpinBox, QFontComboBox {{
    background: {INK}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px 8px; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QLineEdit#row {{ background: transparent; border: 1px solid transparent; font-weight: 600; font-size: 14px; }}
QLineEdit#row:hover {{ background: {SURFACE}; }}
QLineEdit#row:focus {{ border: 1px solid {ACCENT}; background: {RAISED}; }}
QDoubleSpinBox, QSpinBox {{ padding: 3px 6px; min-height: 18px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2e3542; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {LINE}; selection-background-color: {ACCENT_LO}; }}
QMenu {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_LO}; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QProgressBar {{ background: {RAISED}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QPushButton#tile {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; padding: 8px 10px;
                    text-align: left; color: {MUTED}; font-size: 12px; }}
QPushButton#tile:hover {{ border-color: #3a4252; color: {TEXT}; }}
QPushButton#tile:checked {{ background: {ACCENT_LO}; border: 1px solid {ACCENT}; color: white; }}
QListWidget {{ background: {INK}; border: 1px solid {LINE}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {ACCENT_LO}; color: white; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px; }}
QMessageBox, QDialog {{ background: {SURFACE}; }}
"""


class Worker(QThread):
    """Run fn(progress) off the UI thread."""
    progress = Signal(str, float)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent: QObject | None = None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(lambda m, f: self.progress.emit(m, float(f))))
        except Exception as e:  # shown to the user
            if not str(e):
                traceback.print_exc()
            self.failed.emit(str(e) or type(e).__name__)


def card(*widgets, spacing=10) -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(spacing)
    for w in widgets:
        if isinstance(w, QWidget):
            lay.addWidget(w)
        else:
            lay.addLayout(w)
    return f


def label(text: str, obj: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


def row(title: str, widget: QWidget, sub: str = "") -> QHBoxLayout:
    h = QHBoxLayout()
    v = QVBoxLayout()
    v.setSpacing(0)
    v.addWidget(label(title))
    if sub:
        v.addWidget(label(sub, "muted"))
    h.addLayout(v)
    h.addStretch(1)
    h.addWidget(widget)
    return h


class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str | None = None):
        super().__init__()
        self.setObjectName("segbar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
        self.set(value or options[0][0])

    def set(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def value(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return next(iter(self.buttons))


class SliderRow(QWidget):
    changed = Signal(float)

    def __init__(self, lo: float, hi: float, value: float, decimals: int = 2):
        super().__init__()
        self.lo, self.hi = lo, hi
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setMinimumWidth(110)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep((hi - lo) / 100)
        self.spin.setFixedWidth(72)
        lay.addWidget(self.slider)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.set(value)

    def _from_slider(self, v):
        val = self.lo + (self.hi - self.lo) * v / 1000
        self.spin.blockSignals(True)
        self.spin.setValue(val)
        self.spin.blockSignals(False)
        self.changed.emit(val)

    def _from_spin(self, val):
        self.slider.blockSignals(True)
        self.slider.setValue(int(round((val - self.lo) / (self.hi - self.lo) * 1000)))
        self.slider.blockSignals(False)
        self.changed.emit(val)

    def set(self, val: float) -> None:
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setValue(val)
        self.slider.setValue(int(round((val - self.lo) / (self.hi - self.lo) * 1000)))
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def value(self) -> float:
        return self.spin.value()


class ColorButton(QPushButton):
    changed = Signal(str)

    def __init__(self, color: str = "#ffffff"):
        super().__init__()
        self.setFixedSize(64, 26)
        self.set(color)
        self.clicked.connect(self._pick)

    def set(self, color: str) -> None:
        self.color = color
        self.setStyleSheet(f"background:{color}; border:1px solid #555; border-radius:6px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self, "Pick colour")
        if c.isValid():
            self.set(c.name())
            self.changed.emit(c.name())



# ---------------------------------------------------------------- building blocks for the pages

def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    """A row: widgets, layouts, ints (fixed space) or None (stretch)."""
    h = QHBoxLayout()
    h.setContentsMargins(*margins)
    h.setSpacing(spacing)
    for it in items:
        if it is None:
            h.addStretch(1)
        elif isinstance(it, int):
            h.addSpacing(it)
        elif isinstance(it, QWidget):
            h.addWidget(it)
        else:
            h.addLayout(it)
    return h


def set_role(w: QWidget, name: str) -> None:
    """Change a widget's objectName (its style role) and restyle it now."""
    w.setObjectName(name)
    w.style().unpolish(w)
    w.style().polish(w)


class ChoiceCard(QPushButton):
    """A big checkable button with a title and a line of explanation."""

    def __init__(self, icon, title: str, sub: str):
        """icon: a short text, or (w, h) to draw a little frame of that shape (e.g. (9, 16) for a phone)."""
        super().__init__()
        self.setObjectName("choice")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(64)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        ic = QLabel()
        if isinstance(icon, tuple):
            ic.setPixmap(frame_icon(*icon))
        else:
            ic.setText(icon)
        ic.setStyleSheet("font-size: 20px; background: transparent;")
        ic.setAttribute(Qt.WA_TransparentForMouseEvents)
        text = QLabel(f"<b>{title}</b><br><span style='color:{MUTED}; font-size:11px'>{sub}</span>")
        text.setStyleSheet("background: transparent;")
        text.setWordWrap(True)
        text.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(ic)
        lay.addWidget(text, 1)


def frame_icon(w: float, h: float, box: int = 26) -> QPixmap:
    """A small outlined frame with the given aspect (9:16 phone, 16:9 screen) and a caption line in it."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter, QPen
    k = box / max(w, h)
    rw, rh = w * k, h * k
    pm = QPixmap(box + 2, box + 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF((box - rw) / 2 + 1, (box - rh) / 2 + 1, rw, rh)
    p.setPen(QPen(QColor(ACCENT_HI), 1.6))
    p.drawRoundedRect(r, 3, 3)
    p.fillRect(QRectF(r.left() + rw * 0.2, r.bottom() - rh * 0.28, rw * 0.6, max(2.0, rh * 0.08)), QColor(TEXT))
    p.end()
    return pm


class Collapsible(QWidget):
    """A header line you click to show/hide its body. The header can show a one-line summary."""
    toggled = Signal(bool)

    def __init__(self, title: str, body: QWidget, open_: bool = False):
        super().__init__()
        self.title = title
        self.head = QPushButton()
        self.head.setObjectName("ghost")
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setStyleSheet("text-align: left; padding-left: 2px;")
        self.head.clicked.connect(lambda: self.set_open(not self.body.isVisible()))
        self.body = body
        self.summary = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self.head)
        lay.addWidget(body)
        self.set_open(open_)

    def set_summary(self, text: str) -> None:
        self.summary = text
        self._paint_head()

    def set_open(self, on: bool) -> None:
        self.body.setVisible(on)
        self._paint_head()
        self.toggled.emit(on)

    def _paint_head(self):
        arrow = "▾" if self.body.isVisible() else "▸"
        extra = f"   ·   {self.summary}" if self.summary and not self.body.isVisible() else ""
        self.head.setText(f"{arrow}  {self.title}{extra}")


class CheckItem(QWidget):
    """One line of the setup checklist: a status dot, a title, how to fix it, and an optional button."""

    def __init__(self, title: str, button: str = ""):
        super().__init__()
        self.dot = QLabel("●")
        self.dot.setFixedWidth(16)
        self.dot.setAlignment(Qt.AlignTop)
        self.title = QLabel(f"<b>{title}</b>")
        self.hint = label("", "muted", wrap=True)
        self.button = QPushButton(button) if button else None
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.title)
        text.addWidget(self.hint)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.addWidget(self.dot)
        lay.addLayout(text, 1)
        if self.button:
            lay.addWidget(self.button, 0, Qt.AlignTop)

    def set_state(self, ok: bool | None, hint: str) -> None:
        """ok True = done (mint), False = needs you (amber), None = unknown yet (grey)."""
        self.dot.setStyleSheet(f"color: {OK if ok else WARN if ok is False else FAINT};")
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        if self.button:
            self.button.setVisible(ok is not True)


class StepBar(QWidget):
    """The 1 · 2 · 3 workflow tabs at the top. A finished step shows a tick."""
    picked = Signal(int)

    def __init__(self, names: list[str]):
        super().__init__()
        self.names = names
        self.done: set[int] = set()
        self.group = QButtonGroup(self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.buttons = []
        for i, _ in enumerate(names):
            b = QPushButton()
            b.setObjectName("step")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.picked.emit(i))
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b, 1)
        self._paint()

    def set_current(self, i: int) -> None:
        """Select step i (-1 = none, e.g. while Settings is open)."""
        self.group.setExclusive(False)
        for k, b in enumerate(self.buttons):
            b.setChecked(k == i)
        self.group.setExclusive(True)

    def set_done(self, i: int, on: bool) -> None:
        (self.done.add if on else self.done.discard)(i)
        self._paint()

    def _paint(self):
        for i, (b, n) in enumerate(zip(self.buttons, self.names)):
            b.setText(f"{'✓' if i in self.done else i + 1}  {n}")
