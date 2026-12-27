"""The fonts CapForge ships: every look has its font, and Resolve is told where they are."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from capforge import config, fonts, store
from capforge import resolve_link as rl

PREFS = '{\n\tGlobal = {\n\t\tPaths = {\n\t\t\tMap = {\n\t\t\t\t["LUTs:"] = "UserPaths:LUTs",\n' \
        '\t\t\t\t["Fonts:"] = "SystemFonts:",\n\t\t\t}\n\t\t}\n\t}\n}\n'


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(fonts, "_found", {})


def test_every_look_has_its_font_and_licence():
    for name, kit in store.BUILTIN_KITS.items():
        f = kit["font"]
        assert (f["family"], f["style"]) in fonts.BUNDLED, name
    for file in fonts.BUNDLED.values():
        assert (fonts.SHIPPED / file).stat().st_size > 10000
    assert len(list(fonts.SHIPPED.glob("LICENSE-*.txt"))) == len({f for f, _ in fonts.BUNDLED})


def test_font_path_is_added_once_and_nothing_else_changes(tmp_path):
    p, d = tmp_path / "Fusion.prefs", tmp_path / "my fonts"
    p.write_text(PREFS)
    assert fonts.add_to_font_path(p, d) and not fonts.add_to_font_path(p, d)
    assert p.read_text() == PREFS.replace("SystemFonts:", f"SystemFonts:;{d}")
    assert (tmp_path / "Fusion.prefs.before-capforge").read_text() == PREFS
    other = tmp_path / "other.prefs"
    other.write_text("{ Something = 1 }")
    assert not fonts.add_to_font_path(other, d) and other.read_text() == "{ Something = 1 }"


def test_new_resolve_without_settings_gets_a_small_file(tmp_path):
    p = tmp_path / "Profiles" / "Default" / "Fusion.prefs"
    assert fonts.add_to_font_path(p, tmp_path / "f")
    assert f'["Fonts:"] = "SystemFonts:;{tmp_path}/f"' in p.read_text()
    assert not fonts.add_to_font_path(p, tmp_path / "f")


def test_fonts_resolve_cannot_see_are_kept_in_our_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(fonts.sys, "platform", "linux")
    mine = tmp_path / "Mine-Regular.ttf"
    mine.write_bytes(b"font")
    where = {"Mine": str(mine), "System": "/usr/share/fonts/x/System.ttf"}
    monkeypatch.setattr(fonts, "_installed", lambda fam, st: where.get(fam))
    assert Path(fonts.for_resolve("Mine", "Regular")).parent == config.DATA / "fonts"
    assert fonts.for_resolve("System", "Regular") == "/usr/share/fonts/x/System.ttf"
    assert fonts.for_resolve("Knewave", "Regular").endswith("capforge/data/fonts/Knewave-Regular.ttf")
    assert fonts.for_resolve("Nope", "Bold") is None


def test_install_sets_up_the_fonts():
    rl.install_scripts()
    assert {f.name for f in (config.DATA / "fonts").iterdir()} == set(fonts.BUNDLED.values())
    if sys.platform.startswith("linux"):
        assert (rl.SCRIPTS_DIR.parents[1] / "Profiles/Default/Fusion.prefs").exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="fontconfig")
def test_the_app_draws_with_shipped_fonts_on_a_computer_without_them(tmp_path):
    conf = tmp_path / "fonts.conf"
    conf.write_text(f'<?xml version="1.0"?><fontconfig><cachedir>{tmp_path}/c</cachedir></fontconfig>')
    code = ("import json; from PySide6.QtWidgets import QApplication; a = QApplication([]); "
            "from PySide6.QtGui import QFont, QFontInfo, QRawFont; from capforge import fonts; fonts.load_for_qt(); o = []\n"
            "for fam, st in fonts.BUNDLED:\n f = QFont(fam); f.setStyleName(st); r = QRawFont.fromFont(f); "
            "o.append([fam, st, r.familyName(), r.styleName()])\nprint(json.dumps(o))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
                       env={**os.environ, "FONTCONFIG_FILE": str(conf), "QT_QPA_PLATFORM": "offscreen"})
    assert r.returncode == 0, r.stderr
    for fam, st, got_fam, got_st in json.loads(r.stdout.strip().splitlines()[-1]):
        assert got_fam.startswith(fam) and (got_st == st or got_fam.endswith(st)), (fam, st, got_fam, got_st)
