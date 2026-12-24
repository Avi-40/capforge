"""Keep tests away from the real CapForge data/config folders, the bridge folder and Resolve's Scripts folder."""
import pytest

from capforge import config, resolve_link


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    for name in ("DATA", "CONF", "PROJECTS", "KITS", "CACHE"):
        if hasattr(config, name):
            monkeypatch.setattr(config, name, tmp_path / "capforge" / name.lower())
    monkeypatch.setattr(resolve_link, "BRIDGE_DIR", tmp_path / "capforge" / "bridge")
    monkeypatch.setattr(resolve_link, "SCRIPTS_DIR", tmp_path / "Scripts" / "Utility")
