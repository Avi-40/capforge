"""Style page: a gallery of looks, then Text / Motion / Effects / Expert to change one, over a live preview."""
from __future__ import annotations

import copy
import json
import math
import random
import struct
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QRawFont, QTransform)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFontComboBox,
                               QGridLayout, QHBoxLayout, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget)

from .. import fonts, motion, store
from .widgets import ColorButton, Segmented, SliderRow, card, hbox, label, row

PREVIEW_FPS = 30
PREVIEW_DUR = 75  # frames per loop


LINE = 0.8  # Text+ draws a font's line (its hhea ascent + descent) this many times Size x frame width high


def line_metrics(font: QFont) -> tuple[float, float]:
    """(ascent, descent) of a font in ems, from the table Resolve goes by. With LINE they give the exact size
    Resolve draws (measured there on seven fonts); Qt's own metrics come from another table for some fonts."""
    raw = QRawFont.fromFont(font)
    t = bytes(raw.fontTable("hhea"))
    if len(t) >= 8 and raw.unitsPerEm():
        up, down = struct.unpack(">hh", t[4:8])
        if up - down > 0:
            return up / raw.unitsPerEm(), -down / raw.unitsPerEm()
    return 0.95, 0.25


class Preview(QWidget):
    """Plays the same layer recipe the Resolve script builds (approximate drawing, real timing)."""

    def __init__(self, animate: bool = True):
        super().__init__()
        fonts.load_for_qt()
        self.setMinimumHeight(190)
        self.look = motion.normalize_look(store.DEFAULT_LOOK)
        self.text = "This is the big one"
        self.aspect = "9:16"      # the frame drawn: 9:16 (a phone, shown as a band around the caption) or 16:9
        self.position = "bottom"  # Top / Middle / Bottom, like the Captions page
        self.loop = 0
        self.zoom = 1.0        # line widths, shadow and glow are drawn for a ~360 px wide frame; a render scales them
        self.wrap_lines = False  # break long lines in two like Resolve does (renders), or shrink them (preview)
        self._recipe = None
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        if animate:
            self.timer.start(33)

    def set_frame(self, aspect: str | None = None, position: str | None = None):
        if aspect in ("9:16", "16:9"):
            self.aspect = aspect
        if position in store.POS_Y:
            self.position = position
        self.update()

    def frame_rect(self, r: QRectF) -> QRectF:
        """Where the video frame sits in the widget. 16:9 fits whole; 9:16 is phone-width and slides up or
        down so the caption is in view (text size stays true to the frame width)."""
        if self.aspect == "16:9":
            w = min(r.width() - 12, (r.height() - 12) * 16 / 9)
            h = w * 9 / 16
            return QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h)
        w = r.width() * 0.62
        h = w * 16 / 9
        cy = 1 - (store.POS_Y.get(self.position, 0.18) + float(self.look["font"].get("y_offset", 0.0)))
        top = r.center().y() - cy * h
        top = max(r.bottom() - h - 8, min(r.top() + 8, top))
        return QRectF(r.center().x() - w / 2, top, w, h)

    def render_still(self, size, frame: float, fill: bool = False) -> QImage:
        """One frame of the animation as an image (for the looks gallery)."""
        img = QImage(size, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        self._still = True
        self._recipe = self._build(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        self.draw(p, QRectF(img.rect()), frame, fill)
        p.end()
        return img

    def set_look(self, look: dict, text: str | None = None):
        self.look = motion.normalize_look(look)
        if text:
            self.text = " ".join(text.split()[:6])
        self._recipe = None
        self.update()

    def _build(self, index: int) -> dict:
        text = self.text.upper() if self.look["font"].get("caps") else self.text
        toks = text.split()
        step = PREVIEW_DUR * 0.55 / max(1, len(toks))
        emph = bool(toks) and toks[-1].endswith(("?", "!"))
        words = [{"text": t, "start": int(i * step), "emph": emph} for i, t in enumerate(toks)]
        if motion.needs_layers(self.look):
            return motion.recipe(" ".join(toks), words, PREVIEW_DUR, PREVIEW_FPS, self.look, index)
        sp = motion.spec(" ".join(toks), words, PREVIEW_DUR, PREVIEW_FPS, self.look, index)
        return self.single_recipe(sp)

    def single_recipe(self, sp: dict) -> dict:
        """What draw() needs for a one-Text+ caption (see motion.spec)."""
        base = self.look["font"].get("color", "#ffffff")
        return {"text": sp["text"], "drift": sp["drift"], "blur": sp["blur"], "spec": sp, "fade": sp["fade"],
                "layers": [{"name": "Text", "color": base, "decor": True, "spec": sp}]}

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        total = self.clock.elapsed() / 1000 * PREVIEW_FPS
        loop = int(total // (PREVIEW_DUR + 12))
        f = total % (PREVIEW_DUR + 12)
        if self._recipe is None or loop != self.loop:
            self.loop = loop
            self._recipe = self._build(loop)
        self.draw(p, QRectF(self.rect()), f if f <= PREVIEW_DUR else None)

    def _backdrop(self, p: QPainter, r: QRectF, fr: QRectF):
        p.fillRect(r, QColor("#0a0c10"))
        g = QLinearGradient(fr.topLeft(), fr.bottomRight())
        g.setColorAt(0, QColor("#232a3a"))
        g.setColorAt(1, QColor("#141821"))
        path = QPainterPath()
        path.addRoundedRect(fr, 8, 8)
        p.fillPath(path, g)
        p.setPen(QPen(QColor("#323a4a"), 1))
        p.drawPath(path)
        if getattr(self, "_still", False):
            return
        tag = self.aspect + ("  ·  " + self.position if self.aspect == "9:16" else "")
        p.setPen(QColor("#5d6575"))
        f = QFont()
        f.setPixelSize(10)
        p.setFont(f)
        p.drawText(r.adjusted(8, 4, -8, -4), Qt.AlignRight | Qt.AlignBottom, tag)

    def draw(self, p: QPainter, r: QRectF, f: float | None, fill: bool = False):
        """Paint the backdrop and, at frame f (None = the gap between loops), the caption."""
        fr = self.frame_rect(r)
        self._backdrop(p, r, fr)
        if f is None:
            return
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(fr, 8, 8)
        p.setClipPath(clip)
        self._draw_caption(p, r, fr, f, fill)
        p.restore()

    def _draw_caption(self, p: QPainter, r: QRectF, fr: QRectF, f: float, fill: bool):
        rec = self._recipe
        fx = self.look["effects"]
        fx_on = fx.get("enabled", True)
        stop = int(fx.get("stop_motion", 1)) if fx_on else 1
        if stop > 1:
            f = math.floor(f / stop) * stop
        font_d = self.look["font"]
        font = QFont(font_d.get("family", "Montserrat"))
        font.setStyleName(font_d.get("style", "Black"))
        up, down = line_metrics(font)
        per_size = LINE / (up + down)  # letter pixels per unit of Text+ Size x width
        font.setPixelSize(max(6, round(fr.width() * float(font_d.get("size", 0.075)) * per_size)))
        text = rec["text"]
        fm = QFontMetricsF(font)
        track = float(font_d.get("tracking", 1.0))
        gap = lambda: (track - 1.0) * font.pixelSize() / per_size  # noqa: E731 (Resolve adds it after every letter)
        adv = [fm.horizontalAdvance(c) + gap() for c in text]
        width = sum(adv)
        acfg = self.look.get("advanced") or {}
        limit = fr.width() * (0.82 if fill else min(0.92, float(acfg.get("wrap") or 0.92)))
        lines = [(0, len(text))]
        if self.wrap_lines and width > limit and float(acfg.get("wrap") or 0) > 0:  # fill each line, like Resolve
            lines, a, last = [], 0, None
            for i in [i for i, c in enumerate(text) if c == " "] + [len(text)]:
                if last is not None and sum(adv[a:i]) > limit:
                    lines.append((a, last))
                    a = last + 1
                last = i
            lines.append((a, len(text)))
            width = max(sum(adv[a:b]) for a, b in lines)
        if width > limit or (fill and width > 0):
            font.setPixelSize(max(6, int(font.pixelSize() * limit / width)))
            fm = QFontMetricsF(font)
            adv = [fm.horizontalAdvance(c) + gap() for c in text]
        x0 = fr.center().x() + float(acfg.get("x_offset", 0.0)) * fr.width()
        if fill:  # gallery thumbnails: always centred
            cy = fr.center().y()
        else:  # where Resolve puts Text+ Center: y measured up from the bottom of the frame
            cy = fr.bottom() - (store.POS_Y.get(self.position, 0.18) + float(font_d.get("y_offset", 0.0))) * fr.height()
        y0 = cy + fm.capHeight() / 2
        z = self.zoom
        r = fr  # everything below is relative to the video frame
        shake = fx.get("shake", {})
        if fx_on and float(shake.get("motion", 0)) > 0:
            rnd = random.Random(int(f * (0.3 + float(shake.get("speed", 0.5)))))
            amp = 6 * z * float(shake["motion"])
            x0 += rnd.uniform(-amp, amp)
            y0 += rnd.uniform(-amp, amp)
        blur = motion.value_at(rec["blur"], f) if rec.get("blur") else 0.0
        opacity = float(self.look["animation"].get("opacity", 1.0))
        if rec.get("fade"):
            opacity *= max(0.0, motion.value_at(rec["fade"], f, "smooth"))
        n = len(text)
        unit = r.width()  # Fusion offsets are fractions of the frame width
        drift = rec.get("drift") or {}
        dsize = motion.value_at(drift["size"], f) if drift.get("size") else 1.0
        dtrack = 1.0
        xs, ys = [0.0] * n, [0.0] * n  # left edge and baseline of every letter
        up, down = up * font.pixelSize(), down * font.pixelSize()
        pitch = (up + down) * float(font_d.get("line_spacing", 1.0))
        for k, (a, b) in enumerate(lines):
            x = x0 - sum(adv[a:b]) / 2
            for i in range(a, b):
                xs[i], ys[i] = x, y0 + (k - (len(lines) - 1) / 2) * pitch
                x += adv[i]
        em = font.pixelSize() / per_size  # Text+ Size as pixels: plate offsets are fractions of it
        canvas = QImage(p.device().width(), p.device().height(), QImage.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.transparent)
        q = QPainter(canvas)
        q.setRenderHint(QPainter.Antialiasing)
        tilt = float((rec.get("spec") or {}).get("tilt") or 0.0)
        if tilt:
            q.translate(x0, cy)
            q.rotate(-tilt)
            q.translate(-x0, -cy)
        for lay in rec["layers"]:
            s = motion.value_at(lay.get("start", 0.0), f) or 0.0
            e = motion.value_at(lay.get("end", 1.0), f)
            e = 1.0 if e is None else e
            alpha = float(lay.get("alpha", 1.0)) * opacity
            if lay.get("blend"):
                alpha *= motion.value_at(lay["blend"], f)
            if alpha <= 0.01:
                continue
            sx, sy = (motion.value_at(lay["shift"], f) if lay.get("shift") else [0.0, 0.0])
            chars = text
            if lay.get("scramble"):
                rnd_amt = motion.value_at(lay["scramble"]["keys"], f)
                pool = lay["scramble"].get("chars") or "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
                rr = random.Random(int(f))
                chars = "".join(c if c == " " or rr.random() > rnd_amt else rr.choice(pool) for c in text)
            color = QColor(lay.get("color") or font_d.get("color", "#ffffff"))
            sp = lay.get("spec")
            state = (lambda i: motion.spec_char_state(sp, i, f)) if sp else \
                (lambda i, fol=lay.get("fol") or {}: motion.char_state(fol, i, n, f))
            spacing = state(0)["CharacterSpacing"]
            vis = [i for i in range(n) if s <= (i + 0.5) / n <= e]
            box = acfg.get("box") or {}
            shown = {k: [(pl["color"], *(motion.value_at(pl["keys"], f) if pl.get("keys") else pl["offset"]))
                         for pl in (sp or {}).get(k) or []] for k in ("plates", "box_plates")}
            boxed = bool(box.get("on") and lay.get("decor") and vis)
            if boxed:
                for col, px_, py_ in shown["box_plates"]:
                    self._draw_box(q, {**box, "color": col, "opacity": 1.0}, state, text, xs, ys, up, down, adv, alpha,
                                   lines, px_ * em, -py_ * em)
                self._draw_box(q, box, state, text, xs, ys, up, down, adv, alpha, lines)
            if lay.get("bar") and vis:
                bx = xs[vis[0]]
                bw = sum(adv[vis[0]:vis[-1] + 1])
                q.setOpacity(alpha)
                q.fillRect(QRectF(bx, y0 + fm.descent() * 0.6, bw, max(3.0, fm.height() * 0.12)), color)
            if float(lay.get("fill", 1.0)) <= 0:
                continue
            groups: dict[str, tuple] = {}  # colour -> (solid path, [(alpha, path)])
            for i, ch in enumerate(chars):
                cx = xs[i] + adv[i] / 2
                if i not in vis or ch == " ":
                    continue
                st = state(i)
                a = max(0.0, min(1.0, st["Opacity1"]))
                if a <= 0.01:
                    continue
                path = QPainterPath()
                path.setFillRule(Qt.WindingFill)  # overlapping glyph contours: no holes
                path.addText(-fm.horizontalAdvance(ch) / 2, 0, font, ch)
                t = QTransform()
                ox, oy = st["CharacterOffset"]
                t.translate(r.center().x() + (cx - r.center().x()) * spacing * dsize * dtrack + (ox + sx) * unit,
                            y0 + (ys[i] - y0) * dsize - (oy + sy) * unit)
                t.rotate(-st["CharacterAngleZ"])
                t.scale(st["CharacterSizeX"] * dsize,
                        st["CharacterSizeY"] * dsize * math.cos(math.radians(st["CharacterAngleX"])))
                col = motion.spec_char_color(sp, i, f, color.name()) if sp else color.name()
                if col not in groups:
                    solid = QPainterPath()
                    solid.setFillRule(Qt.WindingFill)
                    groups[col] = (solid, [])
                if a > 0.98:
                    groups[col][0].addPath(t.map(path))
                else:
                    groups[col][1].append((a, t.map(path)))
            stroke = float(font_d.get("stroke", 0)) if lay.get("decor") else 0
            pen = QPen(QColor(font_d.get("stroke_color", "#000000")), stroke * 0.1 * em, Qt.SolidLine, Qt.RoundCap,
                       Qt.RoundJoin) if stroke > 0 else None
            if not boxed:  # in Resolve the box covers them
                for pcol, px_, py_ in shown["plates"]:
                    for solid, fading in groups.values():
                        for a, path in ([(1.0, solid)] if not solid.isEmpty() else []) + fading:
                            q.setOpacity(alpha * a)
                            q.fillPath(path.translated(px_ * em, -py_ * em), QColor(pcol))
            for col, (solid, fading) in groups.items():
                for a, path in ([(1.0, solid)] if not solid.isEmpty() else []) + fading:
                    q.setOpacity(alpha * a)
                    if pen:
                        q.strokePath(path, pen)
                    q.fillPath(path, QColor(col))
        q.end()
        self._composite(p, canvas, fx if fx_on else {}, blur)

    @staticmethod
    def _draw_box(q: QPainter, box: dict, state, text: str, xs, ys, up, down, advs, alpha, lines, dx=0.0, dy=0.0):
        """The background box: one round rect behind each line, or one per word (fading with its word)."""
        size_px = up + down
        pad_x = float(box.get("pad_x", 0.25)) * size_px
        pad_y = float(box.get("pad_y", 0.15)) * size_px
        spans = []
        if box.get("per_word"):
            pos = 0
            for w in text.split(" "):
                a, b = pos, pos + len(w)
                spans.append((a, b, max(0.0, min(1.0, state(a)["Opacity1"]))))
                pos = b + 1
        else:
            spans += [(a, b, 1.0) for a, b in lines]
        rad = float(box.get("round", 0.3)) * size_px * 0.5
        for a, b, op in spans:
            if b <= a or op <= 0.01:
                continue
            rect = QRectF(xs[a] + dx - pad_x, ys[a] + dy - up - pad_y, sum(advs[a:b]) + 2 * pad_x,
                          size_px + 2 * pad_y)
            q.setOpacity(alpha * op * float(box.get("opacity", 0.6)))
            pathb = QPainterPath()
            pathb.addRoundedRect(rect, rad, rad)
            q.fillPath(pathb, QColor(box.get("color", "#000000")))
        q.setOpacity(1.0)

    @staticmethod
    def _blurred(img: QImage, k: float) -> QImage:
        """Cheap blur: shrink, then scale back up smoothly."""
        k = max(1.5, k)
        w, h = max(1, int(img.width() / k)), max(1, int(img.height() / k))
        small = img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return small.scaled(img.width(), img.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def _composite(self, p: QPainter, canvas: QImage, fx: dict, blur: float):
        sh = fx.get("shadow", {})
        if float(sh.get("strength", 0)) > 0:
            soft = self._blurred(canvas, (1.5 + 6 * float(sh.get("blur", 0.5))) * self.zoom)
            shp = QPainter(soft)
            shp.setCompositionMode(QPainter.CompositionMode_SourceIn)
            shp.fillRect(soft.rect(), QColor(0, 0, 0))
            shp.end()
            ang = math.radians(float(sh.get("angle", 45)))
            d = (1 + 10 * float(sh.get("distance", 0.2))) * self.zoom
            p.setOpacity(min(1.0, float(sh["strength"])))
            p.drawImage(QPointF(math.cos(ang) * d, math.sin(ang) * d), soft)
        glow = fx.get("glow", {})
        if float(glow.get("strength", 0)) > 0:
            g = float(glow["strength"])
            rad = (0.5 + float(glow.get("radius", 0.5))) * self.zoom
            p.setOpacity(min(1.0, 1.2 * g))
            p.drawImage(0, 0, self._blurred(canvas, 4 * rad))
            p.setOpacity(min(1.0, 0.8 * g))
            p.drawImage(0, 0, self._blurred(canvas, 10 * rad))
        p.setOpacity(1.0)
        if blur > 0.5:  # focus snap
            p.drawImage(0, 0, self._blurred(canvas, 1 + blur / 3 * self.zoom))
        else:
            p.drawImage(0, 0, canvas)


class JsonDialog(QDialog):
    """Edit (or just read) a block of JSON."""

    def __init__(self, title: str, data, parent=None, read_only: bool = False, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 720)
        self.edit = QPlainTextEdit(json.dumps(data, indent=2, ensure_ascii=False))
        self.edit.setReadOnly(read_only)
        self.msg = label(note, "muted", wrap=True)
        v = QVBoxLayout(self)
        v.addWidget(self.msg)
        v.addWidget(self.edit, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close if read_only else (QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.value = data

    def _ok(self):
        try:
            self.value = json.loads(self.edit.toPlainText())
        except ValueError as e:
            self.msg.setText(f"✗ Not valid JSON: {e}")
            return
        if not isinstance(self.value, dict):
            self.msg.setText("✗ A look must be one { … } object.")
            return
        self.accept()


class SaveKitDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Save as my look")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Name, e.g. My Shorts")
        self.parts = {k: QCheckBox(t) for k, t in (("font", "Text & colours"), ("animation", "Animation"),
                                                    ("effects", "Effects"), ("advanced", "Advanced"))}
        v = QVBoxLayout(self)
        v.addWidget(label("Name"))
        v.addWidget(self.name)
        v.addWidget(label("What gets saved"))
        for c in self.parts.values():
            c.setChecked(True)
            v.addWidget(c)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)


def _scroll(*widgets) -> QScrollArea:
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(16, 6, 16, 12)
    v.setSpacing(10)
    for w in widgets:
        if isinstance(w, QWidget):
            v.addWidget(w)
        else:
            v.addLayout(w)
    v.addStretch(1)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setWidget(body)
    return sc


class StylePage(QWidget):
    look_changed = Signal()
    kits_changed = Signal()
    apply_requested = Signal()

    def __init__(self, app_state):
        super().__init__()
        self.state = app_state
        self._loading = False
        self.look = motion.normalize_look(store.DEFAULT_LOOK)
        self.kits: dict[str, dict] = {}

        self.kit = QComboBox(self)  # the selected look; the gallery drives it (kept for the Captions page wiring)
        self.kit.currentTextChanged.connect(self.load_kit)
        self.kit.hide()
        self.video = self.state.settings.get("video", "short")
        self.preview = Preview()
        self.preview.set_frame("16:9" if self.video == "long" else "9:16")
        self.look_name = label("", "h2")
        self.look_tag = label("", "faint")
        more = QPushButton("Look ▾")
        more.setToolTip("Save, delete, import or export looks")
        menu = QMenu(more)
        menu.addAction("Save as my look…", self.save_kit)
        menu.addAction("Delete this look", self.delete_kit)
        menu.addSeparator()
        menu.addAction("Import a look…", self.import_kit)
        menu.addAction("Export this look…", self.export_kit)
        more.setMenu(menu)

        tabs = [("looks", "Looks"), ("text", "Text"), ("animation", "Motion"), ("effects", "Effects"),
                ("advanced", "Expert")]
        self.tabs = Segmented(tabs)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._looks_page())
        self.pages.addWidget(self._text_page())
        self.pages.addWidget(self._animation_page())
        self.pages.addWidget(self._effects_page())
        self.pages.addWidget(self._advanced_page())
        self.tabs.changed.connect(lambda k: self.pages.setCurrentIndex([t[0] for t in tabs].index(k)))

        apply = QPushButton("Use this look on the timeline")
        apply.setObjectName("primary")
        apply.setToolTip("Re-places your captions in Resolve with this look (nothing is transcribed again)")
        apply.clicked.connect(self.apply_requested.emit)

        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.look_name)
        names.addWidget(self.look_tag)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 8)
        lay.setSpacing(8)
        head = QVBoxLayout()
        head.setContentsMargins(16, 0, 16, 0)
        head.setSpacing(8)
        head.addLayout(hbox(names, None, more))
        head.addWidget(self.preview)
        head.addWidget(self.tabs)
        lay.addLayout(head)
        lay.addWidget(self.pages, 1)
        foot = QVBoxLayout()
        foot.setContentsMargins(16, 0, 16, 0)
        foot.addWidget(apply)
        lay.addLayout(foot)
        self.refresh_kits(self.state.settings.get("kit", "Shorts Pop"))

    # ------------------------------------------------------------------ pages
    def _reset_btn(self, part: str, text: str) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(lambda: self._reset(part))
        return b

    def _text_page(self):
        self.family = QFontComboBox()
        self.family.setMaximumWidth(190)
        self.fstyle = QComboBox()
        self.size = SliderRow(0.02, 0.2, 0.075, 3)
        self.tracking = SliderRow(0.5, 2.0, 1.0)
        self.line_spacing = SliderRow(0.5, 2.0, 1.0)
        self.caps = Segmented([("off", "As typed"), ("on", "ALL CAPS")])
        self.color = ColorButton()
        self.stroke = SliderRow(0.0, 1.0, 0.25)
        self.stroke_color = ColorButton("#000000")
        self.y_offset = SliderRow(-0.3, 0.3, 0.0, 2)
        self.tilt = SliderRow(-10.0, 10.0, 0.0, 1)
        self.tilt.setToolTip("The whole line leans. Every other caption leans the other way")
        self.plates_on = QCheckBox()
        self.plates_on.setToolTip("Two hard copies of the letters behind them, like a comic page printed out of line")
        self.plate_cols = [ColorButton(p["color"]) for p in motion.DEFAULT_PLATES]
        self.plate_dist = SliderRow(0.0, 0.15, 0.06, 3)
        self._plates = copy.deepcopy(motion.DEFAULT_PLATES)  # keeps each copy's direction; the slider scales them
        self.flash_on = QCheckBox("Flash as they land")
        self.flash_on.setToolTip("Key words swap to this colour for a blink (2 film frames), then back")
        self.flash_color = ColorButton("#1ffffb")
        for w in (self.tilt, self.plate_dist, self.flash_color, *self.plate_cols):
            w.changed.connect(self._changed)
        self.plates_on.toggled.connect(self._changed)
        self.flash_on.toggled.connect(self._changed)
        self.hl_mode = Segmented([("off", "Off"), ("active", "Word"), ("karaoke", "Word + dim"),
                                  ("keywords", "Keywords")])
        self.hl_mode.setToolTip("Word: the word being said lights up\nWord + dim: also grey out words not said yet\n"
                                "Keywords: key words (the ones you emphasized, or picked automatically) get the highlight colour.\n"
                                "Set Upcoming opacity above 0 to show words not said yet in grey")
        self.hl_cols = [ColorButton(c) for c in motion.DEFAULT_HIGHLIGHT["colors"]]
        self.upcoming = ColorButton("#9a9a9a")
        self.up_op = SliderRow(0.0, 1.0, 0.85)
        self.auto_keys = QCheckBox("Pick key words automatically")
        self.auto_keys.setToolTip("Off: only words you emphasize (★ on the Edit tab) get the colour")
        self.pair_keys = QCheckBox("Allow two-word key words (HIGH SCHOOL)")
        self.wipe = SliderRow(0.0, 0.6, 0.12, 2)
        self.wipe.setToolTip("Word + dim mode: how long a spoken word takes to turn from grey to white")
        self.emph_on = QCheckBox("Whole line for ? and ! lines")
        self.emph_color = ColorButton("#ff2a2a")
        self.punch_on = QCheckBox("Colour emphasized words")
        self.punch_color = ColorButton("#ffe53b")
        for w in (self.size, self.tracking, self.line_spacing, self.stroke, self.y_offset, self.up_op):
            w.changed.connect(self._changed)
        for w in [self.color, self.stroke_color, self.upcoming, self.punch_color, self.emph_color, *self.hl_cols]:
            w.changed.connect(self._changed)
        for w in (self.caps, self.hl_mode):
            w.changed.connect(self._changed)
        self.punch_on.toggled.connect(self._changed)
        self.emph_on.toggled.connect(self._changed)
        self.auto_keys.toggled.connect(self._changed)
        self.pair_keys.toggled.connect(self._changed)
        self.wipe.changed.connect(self._changed)
        self.family.currentFontChanged.connect(self._family_changed)
        self.fstyle.currentTextChanged.connect(self._changed)
        cols = QHBoxLayout()
        for c in self.hl_cols:
            cols.addWidget(c)
        cols.addStretch(1)
        colw = QWidget()
        colw.setLayout(cols)
        emph = QHBoxLayout()
        emph.addWidget(self.emph_on)
        emph.addStretch(1)
        emph.addWidget(self.emph_color)
        punch = QHBoxLayout()
        punch.addWidget(self.punch_on)
        punch.addStretch(1)
        punch.addWidget(self.punch_color)
        plates = QWidget()
        plates.setLayout(hbox(self.plates_on, *self.plate_cols))
        self.plate_row = QWidget()
        self.plate_row.setLayout(row("Offset distance", self.plate_dist))
        self.plate_row.layout().setContentsMargins(0, 0, 0, 0)
        return _scroll(
            label("FONT", "section"),
            card(row("Font", self.family), row("Weight", self.fstyle), row("Size", self.size),
                 label("Case"), self.caps, row("Letters", self.tracking, "spacing"),
                 row("Lines", self.line_spacing, "spacing")),
            label("COLOUR", "section"),
            card(row("Colour", self.color), row("Outline", self.stroke), row("Outline colour", self.stroke_color),
                 row("Colour offset", plates, "comic misprint"), self.plate_row),
            label("WORD HIGHLIGHT", "section"),
            card(label("Colour words as they're spoken", "muted", wrap=True), self.hl_mode,
                 row("Colours", colw, "one per caption, in turn"), row("Upcoming", self.upcoming),
                 row("Upcoming opacity", self.up_op), row("Brighten time", self.wipe, "seconds, grey → white"),
                 label("Key words", "h2"), self.auto_keys, self.pair_keys, emph, punch,
                 hbox(self.flash_on, None, self.flash_color)),
            label("POSITION", "section"),
            card(row("Nudge up/down", self.y_offset, "on top of Top/Middle/Bottom"),
                 row("Tilt", self.tilt, "degrees")),
            self._reset_btn("font", "Reset Text"))

    def _animation_page(self):
        self.preset_btns: dict[str, QPushButton] = {}
        gallery = QWidget()
        g = QVBoxLayout(gallery)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for cat in motion.CATEGORIES:
            g.addWidget(label(cat.upper(), "section"))
            grid = QGridLayout()
            grid.setSpacing(6)
            items = [(k, v) for k, v in motion.PRESETS.items() if v[0] == cat]
            for i, (key, (_, name, desc, _o)) in enumerate(items):
                b = QPushButton(name)
                b.setObjectName("tile")
                b.setCheckable(True)
                b.setToolTip(desc)
                b.clicked.connect(lambda _=False, k=key: self._pick_preset(k))
                self.preset_btns[key] = b
                grid.addWidget(b, i // 3, i % 3)
            for c in range(3):
                grid.setColumnStretch(c, 1)
            g.addLayout(grid)
        self.preset_desc = label("", "muted", wrap=True)
        g.addWidget(self.preset_desc)
        self.by = Segmented([("character", "Character"), ("word", "Word"), ("line", "Line")])
        self.by.setToolTip("Word = each word appears exactly when it's spoken")
        self.mode = Segmented([("inout", "In + Out"), ("in", "In only"), ("out", "Out only")])
        dirs = [("up", "Up"), ("down", "Down"), ("left", "Left"), ("right", "Right"), ("none", "None")]
        self.dir_in = Segmented(dirs)
        self.dir_out = Segmented(dirs, "down")
        self.speed = SliderRow(0.05, 1.5, 0.3, 2)  # shown as seconds; stored as speed = 0.3 / seconds
        self.speed.setToolTip("How long one letter / word / line takes to animate in, in seconds")
        self.delay = SliderRow(0.0, 5.0, 1.0, 1)
        self.easing = QComboBox()
        self.easing.addItems(["smooth", "snappy", "linear", "slow"])
        self.reverse = QCheckBox("Reverse order")
        self.motion = SliderRow(0.0, 2.0, 1.0)
        self.motion.setToolTip("How far / how much things move, tilt, stretch or jitter")
        self.opacity = SliderRow(0.0, 1.0, 1.0)
        self.mblur = SliderRow(0.0, 1.0, 0.5)
        self.grow = SliderRow(0.0, 0.1, 0.0, 3)
        self.grow.setToolTip("The line slowly gets bigger while it's on screen. 0.02 = 2% by the end")
        self.spread = SliderRow(0.0, 0.1, 0.0, 3)
        self.spread.setToolTip("The letters slowly move apart while it's on screen. Strong in Resolve: try 0.005")
        self.grow_from = SliderRow(0.1, 1.5, 1.0, 2)
        self.grow_from.setToolTip("Size of the whole line when it appears. 0.5 = half size, growing to full size")
        self.grow_time = SliderRow(0.0, 3.0, 0.0, 2)
        self.grow_time.setToolTip("How long the line takes to reach full size, in seconds.\n"
                                  "0 = slowly, over the whole caption")
        self.line_fade = SliderRow(0.0, 1.0, 0.0, 2)
        self.line_fade.setToolTip("Seconds. The whole line fades out together at the end of each caption")
        for w in (self.speed, self.delay, self.motion, self.opacity, self.mblur, self.line_fade, self.grow,
                  self.spread, self.grow_from, self.grow_time):
            w.changed.connect(self._changed)
        for w in (self.by, self.mode, self.dir_in, self.dir_out):
            w.changed.connect(self._changed)
        self.easing.currentTextChanged.connect(self._changed)
        self.reverse.toggled.connect(self._changed)
        return _scroll(
            label("PRESETS", "section"), gallery,
            label("REVEAL", "section"),
            card(label("Animate by"), self.by, label("Animate"), self.mode),
            label("DIRECTION", "section"),
            card(label("In"), self.dir_in, label("Out"), self.dir_out),
            label("TIMING", "section"),
            card(row("In time", self.speed, "seconds"), row("Delay", self.delay, "frames between letters"),
                 row("Easing", self.easing), self.reverse, row("Line fade-out", self.line_fade, "seconds, 0 = off")),
            label("LOOK", "section"),
            card(row("Motion", self.motion, "how far things move"), row("Opacity", self.opacity),
                 row("Motion blur", self.mblur)),
            label("WHILE ON SCREEN", "section"),
            card(row("Start size", self.grow_from, "whole line, 1 = normal"),
                 row("Grow time", self.grow_time, "seconds to full size, 0 = whole caption"),
                 row("Grow", self.grow, "extra size, 0.02 = 2%"), row("Spread", self.spread, "letter spacing"),
                 label("Start size 0.5 + Grow time 0 = the line slowly grows from half size to full size while "
                       "it's on screen. Grow time 0.3 = a quick zoom-in, then it stays.", "muted", wrap=True)),
            self._reset_btn("animation", "Reset Animation"))

    def _effects_page(self):
        self.fx_on = QCheckBox("Effects on")
        self.sh_strength = SliderRow(0, 1, 0.6)
        self.sh_angle = SliderRow(0, 360, 45, 0)
        self.sh_dist = SliderRow(0, 1, 0.2)
        self.sh_blur = SliderRow(0, 1, 0.5)
        self.blur = SliderRow(0, 1, 0)
        self.shake_m = SliderRow(0, 1, 0)
        self.shake_s = SliderRow(0, 1, 0.5)
        self.glow_s = SliderRow(0, 1, 0)
        self.glow_r = SliderRow(0, 1, 0.5)
        self.stop = QSpinBox()
        self.stop.setRange(1, 6)
        self.stop.setToolTip("Hold each frame N times (low-FPS stop-motion look). 1 = off")
        for w in (self.sh_strength, self.sh_angle, self.sh_dist, self.sh_blur, self.blur, self.shake_m,
                  self.shake_s, self.glow_s, self.glow_r):
            w.changed.connect(self._changed)
        self.fx_on.toggled.connect(self._changed)
        self.stop.valueChanged.connect(self._changed)
        return _scroll(
            card(self.fx_on),
            label("SHADOW", "section"),
            card(row("Strength", self.sh_strength), row("Angle", self.sh_angle), row("Distance", self.sh_dist),
                 row("Softness", self.sh_blur)),
            label("GLOW", "section"), card(row("Strength", self.glow_s), row("Radius", self.glow_r)),
            label("SHAKE", "section"), card(row("Motion", self.shake_m), row("Speed", self.shake_s)),
            label("BLUR", "section"), card(row("Strength", self.blur)),
            label("STOP-MOTION", "section"), card(row("Hold frames", self.stop)),
            self._reset_btn("effects", "Reset Effects"))

    def _advanced_page(self):
        self.build = Segmented([("single", "One Text+ (easy to edit)"), ("layered", "Layer stack (old)")])
        self.build.setToolTip("One Text+: each caption is a single Text+ node in Fusion. Change the words, font or "
                              "colours right there.\nLayer stack: the old way, one Text+ per word/colour, merged.")
        self.build_note = label("", "muted", wrap=True)
        self.x_off = SliderRow(-0.45, 0.45, 0.0, 3)
        self.wrap = SliderRow(0.0, 1.0, 0.0, 2)
        self.wrap.setToolTip("0 = keep every caption on one line. 0.8 = wrap onto a new line at 80% of the frame width")
        self.lead = SliderRow(0.0, 1.0, 0.4, 2)
        self.lead.setToolTip("How early a word starts appearing, as a share of its In time.\n"
                             "0 = starts exactly when it's said; 0.5 = half-way in on the beat")
        self.custom_in = QCheckBox("Use my own word entrance (instead of the preset's)")
        self.in_opacity = SliderRow(0.0, 1.0, 0.0, 2)
        self.in_size = SliderRow(0.0, 3.0, 1.0, 2)
        self.in_x = SliderRow(-0.3, 0.3, 0.0, 3)
        self.in_y = SliderRow(-0.3, 0.3, 0.0, 3)
        self.in_angle = SliderRow(-180.0, 180.0, 0.0, 0)
        self.overshoot = SliderRow(0.0, 0.6, 0.0, 2)
        self.overshoot.setToolTip("Grow past full size, then settle (a pop). 0.15 = 15% bigger for a moment")
        self.box_on = QCheckBox("Box behind the text")
        self.box_word = QCheckBox("One box per word (appears with its word)")
        self.box_color = ColorButton("#000000")
        self.box_op = SliderRow(0.0, 1.0, 0.6)
        self.box_px = SliderRow(-0.2, 2.0, 0.25)
        self.box_py = SliderRow(-0.2, 2.0, 0.15)
        self.box_round = SliderRow(0.0, 1.0, 0.3)
        self.box_drop = QCheckBox("Hard shadow")
        self.box_drop.setToolTip("A solid copy of the box behind it, down and to the side, like a comic caption box")
        self.box_drop_color = ColorButton("#070205")
        self._box_plates = copy.deepcopy(motion.DEFAULT_BOX_PLATES)
        self.stroke_soft = SliderRow(0.0, 1.0, 0.0)
        self.shadow_color = ColorButton("#000000")
        self.fade_node = QCheckBox("Fade the line out on its own node (smooth, full length)")
        self.fade_node.setToolTip("On: the Line fade-out always gets its full time, glow included.\n"
                                  "Off: the old way, inside the Follower (cut short when the last word is late)")
        self.fade_node.toggled.connect(self._changed)
        self.glow_thr = SliderRow(0.0, 1.0, 0.0)
        self.glow_thr.setToolTip("0 = everything glows. Higher = only the brightest parts (e.g. coloured key words)")
        self.fusion = QPlainTextEdit()
        self.fusion.setPlaceholderText("Enabled4 = 1\nText.Red4 = 0.1\nGlow.Gain = 2.5\nText.Center = {0.5, 0.3}\n"
                                       "Follower.CharacterAngleZ = 0")
        self.fusion.setFixedHeight(120)
        self.fusion_msg = label("", "muted", wrap=True)
        for w in (self.x_off, self.wrap, self.lead, self.in_opacity, self.in_size, self.in_x, self.in_y,
                  self.in_angle, self.overshoot, self.box_op, self.box_px, self.box_py, self.box_round,
                  self.stroke_soft, self.glow_thr):
            w.changed.connect(self._changed)
        for w in (self.box_color, self.shadow_color, self.box_drop_color):
            w.changed.connect(self._changed)
        self.build.changed.connect(self._changed)
        for c in (self.custom_in, self.box_on, self.box_word, self.box_drop):
            c.toggled.connect(self._changed)
        self._fusion_timer = QTimer(self)
        self._fusion_timer.setSingleShot(True)
        self._fusion_timer.setInterval(500)
        self._fusion_timer.timeout.connect(self._changed)
        self.fusion.textChanged.connect(self._fusion_timer.start)

        json_btn = QPushButton("Edit the whole look as text (JSON)…")
        json_btn.clicked.connect(self.edit_json)
        values_btn = QPushButton("Show what goes to Resolve…")
        values_btn.setToolTip("The exact values CapForge will put on the preview caption")
        values_btn.clicked.connect(self.show_values)
        imp = QPushButton("Import look…")
        imp.clicked.connect(self.import_kit)
        exp = QPushButton("Export look…")
        exp.clicked.connect(self.export_kit)
        jb = QHBoxLayout()
        jb.addWidget(imp)
        jb.addWidget(exp)
        jb.addStretch(1)
        return _scroll(
            label("HOW CAPTIONS ARE BUILT", "section"),
            card(self.build, self.build_note),
            label("LAYOUT", "section"),
            card(row("Left / right", self.x_off, "nudge, share of frame width"),
                 row("Wrap width", self.wrap, "0 = one line")),
            label("WORD TIMING", "section"),
            card(row("Start early", self.lead, "share of the In time")),
            label("MY OWN ENTRANCE", "section"),
            card(self.custom_in,
                 label("Each word (or letter / line, per Animate by) starts like this and eases to normal over the "
                       "In time.", "muted", wrap=True),
                 row("Start opacity", self.in_opacity), row("Start size", self.in_size, "1 = normal"),
                 row("Start X", self.in_x, "+ = from the right"), row("Start Y", self.in_y, "+ = from above"),
                 row("Start tilt", self.in_angle, "degrees"), row("Pop", self.overshoot, "overshoot")),
            label("BOX", "section"),
            card(self.box_on, self.box_word, row("Colour", self.box_color), row("Opacity", self.box_op),
                 row("Padding sides", self.box_px), row("Padding top/bottom", self.box_py),
                 row("Round corners", self.box_round), hbox(self.box_drop, None, self.box_drop_color)),
            label("FINE TUNING", "section"),
            card(row("Outline softness", self.stroke_soft), row("Shadow colour", self.shadow_color),
                 row("Glow threshold", self.glow_thr), self.fade_node),
            label("FUSION OVERRIDES", "section"),
            card(label("Set any Fusion input yourself, one per line: <b>Input = value</b> for the caption's Text+, or "
                       "<b>Tool.Input = value</b> with Tool = Text, Follower, Glow, Grow, Blur or Shake. Values: "
                       "numbers, \"text\" or {x, y}. They're applied last, so they win. To find an input's name, "
                       "hover over the control in Resolve's Fusion Inspector.", "muted", wrap=True),
                 self.fusion, self.fusion_msg),
            label("THE WHOLE LOOK", "section"),
            card(label("Every setting as text: change anything, even what has no control.", "muted", wrap=True),
                 json_btn, values_btn, jb),
            self._reset_btn("advanced", "Reset Advanced"))

    def edit_json(self):
        d = JsonDialog("Look as JSON", self.look, self,
                       note="Edit any value, then OK. Missing keys get their defaults. Look ▾ → Save as my look afterwards to "
                            "keep it.")
        if d.exec() != QDialog.Accepted:
            return
        self.look = motion.normalize_look(d.value)
        self._to_widgets()
        self.look_changed.emit()

    def show_values(self):
        p = self.preview
        rec = p._build(0)
        data = rec.get("spec") or {k: v for k, v in rec.items() if k != "layers"} | {"layers": rec.get("layers")}
        from .. import pipeline
        from ..store import Project
        proj = getattr(self.state, "project", None) or Project("preview")
        style = pipeline.style_payload(proj, motion.normalize_look(self.look))
        JsonDialog("What goes to Resolve", {"caption (preview text, 30 fps)": data, "style": style}, self,
                   read_only=True,
                   note="Frames are counted from the caption's start. Character positions start at 0.").exec()

    def export_kit(self):
        name = self.kit.currentText() or "kit"
        path, _ = QFileDialog.getSaveFileName(self, "Export look", str(Path.home() / f"{name}.capforge.json"),
                                              "CapForge look (*.json)")
        if path:
            store.export_kit(name, self.look, Path(path))

    def import_kit(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import look", str(Path.home()), "CapForge look (*.json)")
        if not path:
            return
        try:
            name = store.import_kit(Path(path))
        except (OSError, ValueError) as e:
            self.grab_msg.setText(f"✗ Couldn't import: {e}")
            return
        self.refresh_kits(name)
        self.kits_changed.emit()

    def _looks_page(self):
        self.look_filter = Segmented([("short", "For Shorts"), ("long", "For long videos"), ("mine", "Mine")],
                                     self.video if self.video in ("short", "long") else "short")
        self.look_filter.changed.connect(lambda _: self._fill_gallery())
        self.gallery = QWidget()
        self.gallery_grid = QGridLayout(self.gallery)
        self.gallery_grid.setContentsMargins(0, 0, 0, 0)
        self.gallery_grid.setSpacing(8)
        self.gallery_empty = label("No looks of your own yet. Pick one, change it on the other tabs, then "
                                   "Look ▾ → Save as my look.", "muted", wrap=True)
        self.look_cards: dict[str, QToolButton] = {}
        self._thumbs: dict[str, QIcon] = {}
        self.grab_btn = QPushButton("Copy the look of a caption in Resolve")
        self.grab_btn.clicked.connect(self.grab_from_resolve)
        self.grab_msg = label("", "muted", wrap=True)
        return _scroll(
            self.look_filter, self.gallery, self.gallery_empty,
            label("FROM RESOLVE", "section"),
            card(label("Restyled a caption by hand in Fusion or the Inspector? Put the playhead on it and press "
                       "this. Font, size, colours, outline, shadow and glow come back here.", "muted", wrap=True),
                 self.grab_btn, self.grab_msg))

    def _thumb(self, name: str, look: dict) -> QIcon:
        if name not in self._thumbs:
            pv = Preview(animate=False)
            pv.set_look(look, "Let's go now")
            pv.set_frame("16:9" if store.kit_format(look).get("video") == "long" else "9:16", "middle")
            img = pv.render_still(QSize(184, 100), PREVIEW_DUR * 0.78, fill=True)
            pv.deleteLater()
            self._thumbs[name] = QIcon(QPixmap.fromImage(img))
        return self._thumbs[name]

    def _fill_gallery(self):
        while self.gallery_grid.count():
            it = self.gallery_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.look_cards = {}
        want = self.look_filter.value()
        names = []
        for name, lk in self.kits.items():
            mine = not store.is_builtin(name)
            long_ = store.kit_format(lk).get("video") == "long"
            if (want == "mine" and mine) or (want == "long" and long_) or (want == "short" and not long_):
                names.append(name)
        for i, name in enumerate(names):
            b = QToolButton()
            b.setObjectName("lookcard")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIcon(self._thumb(name, self.kits[name]))
            b.setIconSize(QSize(184, 100))
            b.setText(name + ("" if store.is_builtin(name) else "  ·  mine"))
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setChecked(name == self.kit.currentText())
            b.clicked.connect(lambda _=False, n=name: self.kit.setCurrentText(n))
            self.look_cards[name] = b
            self.gallery_grid.addWidget(b, i // 2, i % 2)
        self.gallery_empty.setVisible(not names)

    def set_video(self, video: str):
        """Shorts (9:16) or long video (16:9), chosen on the Start page."""
        self.video = video
        self.preview.set_frame("16:9" if video == "long" else "9:16")
        if self.look_filter.value() != "mine":
            self.look_filter.set(video)
            self._fill_gallery()

    def set_position(self, position: str):
        self.preview.set_frame(position=position)

    # ------------------------------------------------------------------ kits
    def refresh_kits(self, select: str | None = None):
        self.kits = store.list_kits()
        self._thumbs = {}
        cur = select or self.kit.currentText()
        self.kit.blockSignals(True)
        self.kit.clear()
        self.kit.addItems(list(self.kits))
        self.kit.setCurrentText(cur if cur in self.kits else next(iter(self.kits)))
        self.kit.blockSignals(False)
        self._fill_gallery()
        self.load_kit(self.kit.currentText())

    def load_kit(self, name: str):
        if name not in self.kits:
            return
        self.look = motion.normalize_look(self.kits[name])
        self.state.settings["kit"] = name
        for n, b in self.look_cards.items():
            b.setChecked(n == name)
        fmt = store.kit_format(self.look)
        self.look_name.setText(name)
        self.look_tag.setText(("Built-in" if store.is_builtin(name) else "Your look")
                              + (" · made for long videos (16:9)" if fmt.get("video") == "long" else
                                 " · made for Shorts / Reels (9:16)"))
        self._to_widgets()
        self.look_changed.emit()

    def save_kit(self):
        d = SaveKitDialog(self)
        d.name.setText("" if store.is_builtin(self.kit.currentText()) else self.kit.currentText())
        if d.exec() != QDialog.Accepted or not d.name.text().strip():
            return
        parts = {k for k, c in d.parts.items() if c.isChecked()}
        if "font" in parts:
            parts.add("highlight")
        name = d.name.text().strip()
        store.save_kit(name, self.look, parts, base=self.kits.get(name))
        self.refresh_kits(name)
        self.kits_changed.emit()

    def delete_kit(self):
        if store.delete_kit(self.kit.currentText()):
            self.refresh_kits()
            self.kits_changed.emit()

    def select_kit(self, name: str):
        self.kit.setCurrentText(name)

    def grab_from_resolve(self):
        from .. import pipeline
        from .widgets import Worker
        self._grab_cancel = False
        self.grab_btn.setEnabled(False)
        pos = getattr(getattr(self.state, "project", None), "position", "bottom") or "bottom"

        def job(progress):
            return pipeline.grab_style(progress, lambda: self._grab_cancel)

        def on_progress(msg, _f):
            if msg.startswith("WAITING:"):
                self.grab_msg.setText(f"Now in Resolve click: <b>{msg[8:]}</b>")

        def on_done(res):
            self.grab_btn.setEnabled(True)
            if not isinstance(res, dict) or res.get("error"):
                self.grab_msg.setText(f"✗ {res.get('error') if isinstance(res, dict) else res}")
                return
            self.look = store.apply_grab(self.look, res, pos)
            self._to_widgets()
            self.look_changed.emit()
            self.grab_msg.setText(f"✓ Copied the look of “{res.get('caption', 'caption')}”. Check the other "
                                  "tabs, then Look ▾ → Save as my look.")

        def on_fail(m):
            self.grab_btn.setEnabled(True)
            self.grab_msg.setText(f"✗ {m}")

        self._grab_worker = Worker(job, self)
        self._grab_worker.progress.connect(on_progress)
        self._grab_worker.done.connect(on_done)
        self._grab_worker.failed.connect(on_fail)
        self._grab_worker.start()

    def _reset(self, part: str):
        kit = motion.normalize_look(self.kits.get(self.kit.currentText(), store.DEFAULT_LOOK))
        self.look[part] = copy.deepcopy(kit[part])
        if part == "font":
            self.look["highlight"] = copy.deepcopy(kit["highlight"])
            self.look["advanced"].update({k: copy.deepcopy(kit["advanced"][k]) for k in ("plates", "tilt", "flash")})
        self._to_widgets()
        self.look_changed.emit()

    def _pick_preset(self, key: str):
        self.look["animation"] = motion.apply_preset(self.look["animation"], key)
        if key == "spoken" and self.look["highlight"]["mode"] == "off":
            self.look["highlight"]["mode"] = "active"
        if key == "neon" and float(self.look["effects"]["glow"]["strength"]) < 0.2:
            self.look["effects"]["glow"]["strength"] = 0.45
        self._to_widgets()
        self.look_changed.emit()

    # ------------------------------------------------------------------ widgets <-> look
    def _family_changed(self, qfont):
        styles = QFontDatabase.styles(qfont.family())
        self.fstyle.blockSignals(True)
        self.fstyle.clear()
        self.fstyle.addItems(styles or ["Regular"])
        want = self.look["font"].get("style", "Black")
        self.fstyle.setCurrentText(want if want in styles else ("Black" if "Black" in styles else
                                                                 ("Bold" if "Bold" in styles else styles[0] if styles else "Regular")))
        self.fstyle.blockSignals(False)
        self._changed()

    def _to_widgets(self):
        self._loading = True
        f, a, fx, h = self.look["font"], self.look["animation"], self.look["effects"], self.look["highlight"]
        self.family.setCurrentFont(QFont(f["family"]))
        self._family_changed(QFont(f["family"]))
        self.fstyle.setCurrentText(f.get("style", "Black"))
        self.size.set(f["size"])
        self.tracking.set(f.get("tracking", 1.0))
        self.line_spacing.set(f.get("line_spacing", 1.0))
        self.caps.set("on" if f.get("caps") else "off")
        self.color.set(f["color"])
        self.stroke.set(f.get("stroke", 0))
        self.stroke_color.set(f.get("stroke_color", "#000000"))
        self.y_offset.set(f.get("y_offset", 0.0))
        self.hl_mode.set(h.get("mode", "off"))
        for b, c in zip(self.hl_cols, (h.get("colors") or []) + ["#ffffff"] * 3):
            b.set(c)
        self.upcoming.set(h.get("upcoming", "#9a9a9a"))
        self.up_op.set(h.get("upcoming_opacity", 0.85))
        self.punch_on.setChecked(bool(h.get("punch_color")))
        self.emph_on.setChecked(bool(h.get("emphasis_color")))
        self.auto_keys.setChecked(bool(h.get("auto_keywords", True)))
        self.pair_keys.setChecked(bool(h.get("pair_keywords", True)))
        self.wipe.set(h.get("wipe", 0.12))
        self.emph_color.set(h.get("emphasis_color") or "#ff2a2a")
        self.punch_color.set(h.get("punch_color") or "#ffe53b")
        for k, b in self.preset_btns.items():
            b.setChecked(k == a.get("preset"))
        pre = motion.PRESETS.get(a.get("preset", ""))
        self.preset_desc.setText(f"<b>{pre[1]}</b> · {pre[2]}" if pre else "")
        self.by.set(a["by"])
        self.mode.set(a["mode"])
        self.dir_in.set(a["dir_in"])
        self.dir_out.set(a["dir_out"])
        self.speed.set(round(0.3 / max(0.05, float(a["speed"])), 2))
        self.delay.set(a["delay"])
        self.easing.setCurrentText(a["easing"])
        self.reverse.setChecked(bool(a["reverse"]))
        self.motion.set(a.get("motion", 1.0))
        self.opacity.set(a["opacity"])
        self.mblur.set(a["motion_blur"])
        self.line_fade.set(a.get("line_fade", 0.0))
        self.grow.set(a.get("grow", 0.0))
        self.spread.set(a.get("spread", 0.0))
        self.grow_from.set(a.get("grow_from", 1.0))
        self.grow_time.set(a.get("grow_time", 0.0))
        self.fx_on.setChecked(bool(fx["enabled"]))
        self.sh_strength.set(fx["shadow"]["strength"])
        self.sh_angle.set(fx["shadow"]["angle"])
        self.sh_dist.set(fx["shadow"]["distance"])
        self.sh_blur.set(fx["shadow"]["blur"])
        self.blur.set(fx["blur"])
        self.shake_m.set(fx["shake"]["motion"])
        self.shake_s.set(fx["shake"]["speed"])
        self.glow_s.set(fx["glow"]["strength"])
        self.glow_r.set(fx["glow"]["radius"])
        self.stop.setValue(int(fx["stop_motion"]))
        ad = self.look["advanced"]
        bx = ad.get("box") or {}
        self.build.set(ad.get("build", "single"))
        self.x_off.set(ad.get("x_offset", 0.0))
        self.wrap.set(ad.get("wrap", 0.0))
        self.lead.set(ad.get("lead", 0.4))
        self.custom_in.setChecked(bool(ad.get("custom_in")))
        self.in_opacity.set(ad.get("in_opacity", 0.0))
        self.in_size.set(ad.get("in_size", 1.0))
        self.in_x.set(ad.get("in_x", 0.0))
        self.in_y.set(ad.get("in_y", 0.0))
        self.in_angle.set(ad.get("in_angle", 0.0))
        self.overshoot.set(ad.get("overshoot", 0.0))
        self.box_on.setChecked(bool(bx.get("on")))
        self.box_word.setChecked(bool(bx.get("per_word")))
        self.box_color.set(bx.get("color", "#000000"))
        self.box_op.set(bx.get("opacity", 0.6))
        self.box_px.set(bx.get("pad_x", 0.25))
        self.box_py.set(bx.get("pad_y", 0.15))
        self.box_round.set(bx.get("round", 0.3))
        drop = motion.clean_plates(bx.get("plates"))
        self.box_drop.setChecked(bool(drop))
        self._box_plates = drop or copy.deepcopy(motion.DEFAULT_BOX_PLATES)
        self.box_drop_color.set(self._box_plates[0]["color"])
        plates = motion.clean_plates(ad.get("plates"))
        self.plates_on.setChecked(bool(plates))
        self._plates = plates or copy.deepcopy(motion.DEFAULT_PLATES)
        for i, b in enumerate(self.plate_cols):
            b.setVisible(i < len(self._plates))
            if i < len(self._plates):
                b.set(self._plates[i]["color"])
        self.plate_dist.set(motion.plate_distance(self._plates))
        self.tilt.set(ad.get("tilt", 0.0))
        self.flash_on.setChecked(bool(ad.get("flash")))
        self.flash_color.set(ad.get("flash") or "#1ffffb")
        self.stroke_soft.set(ad.get("stroke_softness", 0.0))
        self.shadow_color.set(ad.get("shadow_color", "#000000"))
        self.glow_thr.set(ad.get("glow_threshold", 0.0))
        self.fade_node.setChecked(bool(ad.get("fade_node", True)))
        if self.fusion.toPlainText() != ad.get("fusion", ""):
            self.fusion.blockSignals(True)
            self.fusion.setPlainText(ad.get("fusion", ""))
            self.fusion.blockSignals(False)
        self._check_fusion()
        self._loading = False
        self.preview.set_look(self.look)
        self._update_enabled()

    def _update_enabled(self):
        """Grey out controls that do nothing with the current settings."""
        a, h = self.look["animation"], self.look["highlight"]
        by, mode = a.get("by"), h.get("mode", "off")
        dim = mode == "karaoke" or (mode == "keywords" and float(h.get("upcoming_opacity", 0)) > 0.01)
        rules = {
            self.delay: by == "character", self.reverse: by == "character",
            self.dir_out: a.get("mode") in ("inout", "out"),
            self.upcoming: mode in ("karaoke", "keywords"), self.up_op: mode in ("karaoke", "keywords"),
            self.wipe: dim and by != "word",
            self.auto_keys: mode == "keywords", self.pair_keys: mode == "keywords",
            self.emph_on: mode == "keywords", self.emph_color: mode == "keywords",
        }
        for b in self.hl_cols:
            rules[b] = mode != "off" or a.get("preset") in ("sweep", "number", "underline")
        ad = self.look.get("advanced") or {}
        custom = bool(ad.get("custom_in"))
        for w in (self.in_opacity, self.in_size, self.in_x, self.in_y, self.in_angle, self.overshoot):
            rules[w] = custom
        box = bool((ad.get("box") or {}).get("on"))
        for w in (self.box_word, self.box_color, self.box_op, self.box_px, self.box_py, self.box_round):
            rules[w] = box
        one = not motion.needs_layers(self.look)  # the layer stack draws none of these
        offset = bool(ad.get("plates"))
        rules[self.plates_on] = one and not box  # the box would cover them
        for w in (*self.plate_cols, self.plate_dist):
            rules[w] = one and not box and offset
        self.plate_row.setVisible(offset)
        rules[self.tilt] = one
        rules[self.flash_on] = one and mode in ("keywords", "off")
        rules[self.flash_color] = rules[self.flash_on] and bool(ad.get("flash"))
        rules[self.box_drop] = one and box
        rules[self.box_drop_color] = one and box and bool((ad.get("box") or {}).get("plates"))
        rules[self.lead] = by == "word" or dim
        rules[self.spread] = by == "line" or ad.get("build") == "layered"
        forced = a.get("preset") in motion.LAYER_ONLY
        rules[self.build] = not forced
        self.build_note.setText(
            f"The {motion.PRESETS[a['preset']][1]} preset needs extra layers, so it always uses the layer stack."
            if forced else
            "One Text+: in Fusion each caption is just Template → Grow → Glow → Fade. Edit its text, font or colours "
            "there (key-word colours are in Modifiers → Character Level Styling). After editing words in "
            "Resolve, press “Read changes from Resolve” on the Edit tab so CapForge keeps them."
            if ad.get("build", "single") == "single" else
            "Layer stack: one Text+ per word/colour, merged. Editing a word means editing every layer.")
        for w, on in rules.items():
            w.setEnabled(bool(on))
        self.mblur.setToolTip("Motion blur only shows in Resolve (the preview doesn't draw it)")

    def _changed(self, *_):
        if self._loading:
            return
        for p, b in zip(self._plates, self.plate_cols):
            p["color"] = b.color
        if self.sender() is self.plate_dist:
            motion.scale_plates(self._plates, self.plate_dist.value())
        self._box_plates[0]["color"] = self.box_drop_color.color
        self.look = {
            "font": {"family": self.family.currentFont().family(), "style": self.fstyle.currentText(),
                     "size": self.size.value(), "tracking": self.tracking.value(),
                     "line_spacing": self.line_spacing.value(), "color": self.color.color,
                     "stroke": self.stroke.value(), "stroke_color": self.stroke_color.color,
                     "caps": self.caps.value() == "on", "y_offset": self.y_offset.value()},
            "animation": {"preset": self.look["animation"].get("preset", "rise"), "by": self.by.value(),
                          "mode": self.mode.value(), "dir_in": self.dir_in.value(), "dir_out": self.dir_out.value(),
                          "speed": round(0.3 / max(0.05, self.speed.value()), 4), "delay": self.delay.value(),
                          "easing": self.easing.currentText(), "reverse": self.reverse.isChecked(),
                          "motion_blur": self.mblur.value(), "opacity": self.opacity.value(),
                          "motion": self.motion.value(), "line_fade": self.line_fade.value(),
                          "grow": self.grow.value(), "spread": self.spread.value(),
                          "grow_from": self.grow_from.value(), "grow_time": self.grow_time.value()},
            "highlight": {"mode": self.hl_mode.value(), "colors": [b.color for b in self.hl_cols],
                          "upcoming": self.upcoming.color, "upcoming_opacity": self.up_op.value(),
                          "punch_color": self.punch_color.color if self.punch_on.isChecked() else "",
                          "emphasis_color": self.emph_color.color if self.emph_on.isChecked() else "",
                          "auto_keywords": self.auto_keys.isChecked(), "pair_keywords": self.pair_keys.isChecked(),
                          "wipe": self.wipe.value()},
            "effects": {"enabled": self.fx_on.isChecked(),
                        "shadow": {"strength": self.sh_strength.value(), "angle": self.sh_angle.value(),
                                   "distance": self.sh_dist.value(), "blur": self.sh_blur.value()},
                        "blur": self.blur.value(),
                        "shake": {"motion": self.shake_m.value(), "speed": self.shake_s.value()},
                        "glow": {"strength": self.glow_s.value(), "radius": self.glow_r.value()},
                        "stop_motion": self.stop.value()},
            **({"format": self.look["format"]} if store.kit_format(self.look) else {}),
            "advanced": {"build": self.build.value(), "x_offset": self.x_off.value(), "wrap": self.wrap.value(),
                         "lead": self.lead.value(), "custom_in": self.custom_in.isChecked(),
                         "in_opacity": self.in_opacity.value(), "in_size": self.in_size.value(),
                         "in_x": self.in_x.value(), "in_y": self.in_y.value(), "in_angle": self.in_angle.value(),
                         "overshoot": self.overshoot.value(),
                         "box": {"on": self.box_on.isChecked(), "per_word": self.box_word.isChecked(),
                                 "color": self.box_color.color, "opacity": self.box_op.value(),
                                 "pad_x": self.box_px.value(), "pad_y": self.box_py.value(),
                                 "round": self.box_round.value(),
                                 "plates": copy.deepcopy(self._box_plates) if self.box_drop.isChecked() else []},
                         "plates": copy.deepcopy(self._plates) if self.plates_on.isChecked() else [],
                         "tilt": self.tilt.value(),
                         "flash": self.flash_color.color if self.flash_on.isChecked() else "",
                         "stroke_softness": self.stroke_soft.value(), "shadow_color": self.shadow_color.color,
                         "glow_threshold": self.glow_thr.value(), "fade_node": self.fade_node.isChecked(),
                         "fusion": self.fusion.toPlainText()},
        }
        self._check_fusion()
        self.preview.set_look(self.look)
        self._update_enabled()
        self.look_changed.emit()

    def _check_fusion(self):
        ok, errs = motion.parse_overrides(self.fusion.toPlainText())
        if errs:
            self.fusion_msg.setText("✗ " + "; ".join(errs[:3]) + ("  (those lines are skipped)" if ok else ""))
        elif ok:
            self.fusion_msg.setText(f"✓ {len(ok)} override(s) will be applied after CapForge's own settings.")
        else:
            self.fusion_msg.setText("")

    def set_preview_text(self, text: str):
        self.preview.set_look(self.look, text)
