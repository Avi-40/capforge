"""The window's flow, run headless: Short/Long switching, the setup checklist, steps, closed-caption export."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from capforge.captions import CaptionDoc, Style, Word, group_words  # noqa: E402
from capforge.store import Project  # noqa: E402


@pytest.fixture
def win(monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from capforge import app as appmod, resolve_link
    monkeypatch.setattr(resolve_link, "bridge_state", lambda timeout=1.2: "off")  # no Resolve here
    w = appmod.Window()
    yield w
    w.close()
    app.processEvents()


def project(name="tl-1"):
    p = Project(name)
    p.timeline_name, p.fps, p.mark_in, p.timeline_start = "Test", 24.0, 86400 + 240, 86400
    ws = [Word(t, i * 0.3, i * 0.3 + 0.25) for i, t in enumerate("One two three. Four five six seven!".split())]
    p.raw_words = ws
    p.doc = CaptionDoc(group_words(ws, Style(words_per_caption=3)))
    p.save()
    return p


def test_short_long_switch_picks_look_words_and_preview(win):
    c, sp = win.captions, win.style_page
    c.set_video("long")
    assert c.long_card.isChecked() and int(c.words.value()) >= 5
    assert c.kit.currentText().startswith(("Long", "Big Stakes · Long"))
    assert sp.preview.aspect == "16:9" and sp.look_filter.value() == "long"
    c.set_video("short")
    assert c.short_card.isChecked() and int(c.words.value()) <= 4 and sp.preview.aspect == "9:16"


def test_picking_a_long_look_switches_to_long_video(win):
    c = win.captions
    c.kit.setCurrentText("Long · Boxed")
    assert c.long_card.isChecked() and c.words.value() == "8"
    c.kit.setCurrentText("Big Stakes")
    assert c.short_card.isChecked()


def test_setup_checklist(win, monkeypatch):
    from capforge import config
    c = win.captions
    assert not c.setup_card.isHidden()  # not connected, no template yet
    win._show_connection("ok")
    win.state.settings["template_ok"] = True
    monkeypatch.setattr("capforge.ui.captions_page.engine_installed", lambda e: True)
    monkeypatch.setattr(config, "read_groq_key", lambda: "")
    c.engine.setCurrentIndex(c.engine.findData("hinglish-local"))
    c.refresh_setup()
    assert c.setup_card.isHidden()  # everything ready
    c.engine.setCurrentIndex(c.engine.findData("groq"))  # needs a key
    assert not c.setup_card.isHidden() and not c.chk_engine.button.isHidden()


def test_steps_need_captions_first(win):
    win.go_step(1)
    assert win._step == 0  # nothing to edit yet
    win.captions.load_project(project())
    win._update_steps()
    win.go_step(1)
    assert win._step == 1 and win.captions.stack.currentIndex() == 1 and 0 in win.steps.done
    win.go_settings()
    win.settings_page.back.emit()
    assert win._step == 1


def test_editing_a_look_keeps_its_long_video_hint(win):
    sp = win.style_page
    sp.kit.setCurrentText("Long · Clean")
    sp.size.set(0.05)
    sp._changed()
    assert sp.look["format"]["video"] == "long"


def test_closed_captions_export_with_whole_timeline_offset(win, tmp_path, monkeypatch):
    c = win.captions
    c.load_project(project())
    out = tmp_path / "cc.srt"
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QtWidgets.QMessageBox, "clickedButton",
                        lambda self: next(b for b in self.buttons() if b.text() == "Whole timeline"))
    c.save_cc()
    text = out.read_text()
    assert text.startswith("1\n00:00:10,000 --> ")  # In is 240 frames (10 s at 24 fps) after the timeline start
    assert "One two three." in text


def test_empty_xdg_vars_mean_default(monkeypatch):
    import sys
    from capforge import config
    if sys.platform in ("win32", "darwin"):
        pytest.skip("XDG is Linux only")
    monkeypatch.setenv("XDG_DATA_HOME", "")
    assert config._data_root().is_absolute()
