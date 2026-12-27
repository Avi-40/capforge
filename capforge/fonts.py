"""The fonts CapForge's looks use: shipped with it, and made visible to the app and to Resolve.

Resolve on Linux only reads /usr/share/fonts. A caption in any other font, even one installed for the user, comes out
invisible. So the fonts go in one folder (DATA/fonts) that Resolve is told about twice: Connect loads a look's font
into the running Resolve (ensure_font in lua/common.lua), and Fusion's own font path gets the folder, so captions still
show after Resolve is restarted.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

SHIPPED = Path(__file__).parent / "assets" / "fonts"
BUNDLED = {  # (family, style): file
    ("Bangers", "Regular"): "Bangers-Regular.ttf",
    ("Bowlby One", "Regular"): "BowlbyOne-Regular.ttf",
    ("Comic Neue", "Bold Italic"): "ComicNeue-BoldItalic.ttf",
    ("Inter", "Bold"): "Inter-Bold.ttf",
    ("Knewave", "Regular"): "Knewave-Regular.ttf",
    ("Luckiest Guy", "Regular"): "LuckiestGuy-Regular.ttf",
    ("Montserrat", "Black"): "Montserrat-Black.ttf",
    ("Permanent Marker", "Regular"): "PermanentMarker-Regular.ttf",
    ("Poppins", "Bold"): "Poppins-Bold.ttf",
}
RESOLVE_SEES = "/usr/share/fonts/"

_qt_done = False
_found: dict[tuple[str, str], str] = {}


def folder() -> Path:
    return config.DATA / "fonts"


def load_for_qt() -> None:
    """Let the app draw with the shipped fonts without installing them. Needs a running QApplication."""
    global _qt_done
    if _qt_done:
        return
    _qt_done = True
    from PySide6.QtGui import QFontDatabase
    for (family, style), name in BUNDLED.items():
        if style not in QFontDatabase.styles(family):
            QFontDatabase.addApplicationFont(str(SHIPPED / name))


def _keep(src: Path) -> str:
    """Copy a font into CapForge's folder (once) and return the copy."""
    dst = folder() / src.name
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        folder().mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return str(dst)


def _installed(family: str, style: str) -> str | None:
    """Where fontconfig has it (Linux), a place Resolve sees first."""
    try:
        r = subprocess.run(["fc-list", f"{family}:style={style}", "file"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    files = [ln.rstrip().removesuffix(":") for ln in r.stdout.splitlines() if ln.strip()]
    return min(files, key=lambda f: (not f.startswith(RESOLVE_SEES), f), default=None)


def for_resolve(family: str, style: str) -> str | None:
    """The file Resolve can load this font from, or None (then it has to know the font itself)."""
    key = (family, style)
    if key not in _found:
        path = _installed(family, style) if sys.platform.startswith("linux") else None
        try:
            if path and not path.startswith(RESOLVE_SEES):
                path = _keep(Path(path))
            elif not path and key in BUNDLED:
                path = _keep(SHIPPED / BUNDLED[key])
        except OSError:
            path = None
        if not path:
            return None
        _found[key] = path
    return _found[key]


def set_up(fusion_dir: Path) -> None:
    """Put the shipped fonts in CapForge's folder and add it to Fusion's font path. Resolve reads that when it starts."""
    for name in BUNDLED.values():
        _keep(SHIPPED / name)
    if sys.platform.startswith("linux"):  # only tested there; elsewhere Connect loads them (see resolve_link)
        add_to_font_path(fusion_dir / "Profiles" / "Default" / "Fusion.prefs", folder())


def add_to_font_path(prefs: Path, fonts: Path) -> bool:
    """Add `fonts` to the "Fonts:" line of Fusion's settings. Nothing else in the file is touched."""
    where = fonts.as_posix()
    if re.search(r'["\\;\n]', where):
        return False
    if not prefs.exists():  # a new Resolve: Fusion fills in everything that isn't there
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text('{\n\tGlobal = {\n\t\tPaths = {\n\t\t\tMap = {\n\t\t\t\t["Fonts:"] = "SystemFonts:;'
                         + where + '"\n\t\t\t}\n\t\t}\n\t}\n}\n', encoding="utf-8")
        return True
    old = prefs.read_bytes()
    m = re.search(rb'(\["Fonts:"\]\s*=\s*")([^"]*)(")', old)
    if not m or where.encode() in m[2].split(b";"):
        return False
    new = old[:m.end(2)] + b";" + where.encode() + old[m.end(2):]
    backup = prefs.with_name(prefs.name + ".before-capforge")
    if not backup.exists():
        shutil.copyfile(prefs, backup)
    tmp = prefs.with_name(prefs.name + ".capforge-tmp")
    tmp.write_bytes(new)
    tmp.replace(prefs)
    return True
