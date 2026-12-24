"""Paths, settings and secrets."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def _data_root() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")  # empty = unset


def _conf_root() -> Path:
    if sys.platform in ("win32", "darwin"):
        return _data_root()
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def resolve_home() -> Path:
    """DaVinci Resolve's per-user folder (holds Fusion/Scripts and logs). CAPFORGE_RESOLVE_HOME overrides it."""
    if os.environ.get("CAPFORGE_RESOLVE_HOME"):
        return Path(os.environ["CAPFORGE_RESOLVE_HOME"])
    if sys.platform == "win32":
        return _data_root() / "Blackmagic Design/DaVinci Resolve/Support"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Blackmagic Design/DaVinci Resolve"
    return Path.home() / ".local/share/DaVinciResolve"


def open_folder(path: Path) -> None:
    """Show a folder in the system file manager."""
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606 (Windows only)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


DATA = _data_root() / ("CapForge" if sys.platform in ("win32", "darwin") else "capforge")
CONF = _conf_root() / ("CapForge" if sys.platform in ("win32", "darwin") else "capforge")
if CONF == DATA:
    CONF = DATA / "config"
PROJECTS = DATA / "projects"
KITS = DATA / "kits"
CACHE = DATA / "cache"

DEFAULT_SETTINGS = {
    "engine": "hinglish-local",
    "language": "hinglish",
    "check_first": True,
    "step_scripts": False,  # also install the numbered "CapForge 1-5" scripts (only needed without Connect)
    "restyle_in_place": False,  # Update reuses caption clips that didn't move (faster; off until proven in Resolve)
    "learn_fixes": True,
    "always_on_top": True,
    "glossary": [],
    "video": "short",          # short (9:16) or long (16:9): what the Start page is set up for
    "setup_hidden": False,     # the "Get set up" checklist was dismissed
    "template_ok": False,      # Resolve reported the Text+ template is in the Media Pool
}


def ensure_dirs() -> None:
    for d in (DATA, CONF, PROJECTS, KITS, CACHE):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads((CONF / "settings.json").read_text()))
    except (OSError, ValueError):
        pass
    if s.get("settings_version", 1) < 2:  # v2: the local Hinglish model beat Groq clearly; switch once
        if s.get("engine", "").startswith("groq") and s.get("language") == "hinglish":
            s["engine"] = "hinglish-local"
        s["settings_version"] = 2
    return s


def save_settings(s: dict) -> None:
    ensure_dirs()
    _atomic_write(CONF / "settings.json", json.dumps(s, indent=2, ensure_ascii=False))


def read_groq_key() -> str:
    try:
        return (CONF / "groq_key").read_text().strip()
    except OSError:
        return ""


def write_groq_key(key: str) -> None:
    ensure_dirs()
    p = CONF / "groq_key"
    p.write_text(key.strip() + "\n")
    p.chmod(0o600)


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, json.dumps(data, indent=1, ensure_ascii=False))


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
