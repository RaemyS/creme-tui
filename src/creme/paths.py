"""Ablageorte für Konfiguration, Logs und Benutzer-Plugins."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def home_dir() -> Path:
    """Basisverzeichnis: $CREME_HOME, sonst %APPDATA%\\creme bzw. ~/.config/creme."""
    override = os.environ.get("CREME_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "creme"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / "creme"


def config_file() -> Path:
    return home_dir() / "config.toml"


def log_dir() -> Path:
    return home_dir() / "logs"


def user_plugin_dir() -> Path:
    return home_dir() / "plugins"


def source_repo() -> Path | None:
    """Repo-Wurzel, falls creme aus einem git-Klon läuft (src/creme/paths.py → ../..), sonst None."""
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists() and (root / "pyproject.toml").is_file():
        return root
    return None


GUIDE_MARKER = "<!-- creme-guide v1"


def ensure_dirs() -> None:
    for d in (home_dir(), log_dir(), user_plugin_dir()):
        d.mkdir(parents=True, exist_ok=True)
    install_user_guide()


def install_user_guide() -> None:
    """Legt den KI-/Entwickler-Leitfaden (AGENTS.md) im Benutzer-Plugin-Ordner ab bzw. aktualisiert ihn.

    Eine Datei ohne creme-Marker gilt als vom Nutzer erstellt und wird nie überschrieben.
    """
    from importlib.resources import files

    target = user_plugin_dir() / "AGENTS.md"
    try:
        guide = files("creme.guides").joinpath("user_plugins.md").read_text(encoding="utf-8")
        if target.exists():
            current = target.read_text(encoding="utf-8")
            if not current.startswith("<!-- creme-guide") or current == guide:
                return
        target.write_text(guide, encoding="utf-8")
    except OSError:
        pass  # Leitfaden ist hilfreich, aber nie ein Grund für einen Fehlstart
