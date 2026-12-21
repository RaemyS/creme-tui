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


# Unterordner, die nie Plugins enthalten (Tests, Sprachpakete, Caches …)
NOT_PLUGINS = {"tests", "test", "locales", "__pycache__", "node_modules", "venv", ".venv"}


def plugin_entries(folder: Path) -> list[Path]:
    """Plugins direkt in ``folder``: ``*.py`` oder Pakete (Ordner mit ``__init__.py``).

    Namen mit ``_`` oder ``.`` am Anfang zählen nicht. Sortiert nach Name, wirft nie.
    """
    try:
        entries = sorted(folder.iterdir(), key=lambda e: e.name.lower())
    except OSError:
        return []
    return [e for e in entries if not e.name.startswith(("_", "."))
            and ((e.is_file() and e.suffix == ".py") or (e.is_dir() and (e / "__init__.py").is_file()))]


def plugin_collections(folder: Path | None = None) -> list[Path]:
    """Sammlungen im Benutzer-Plugin-Ordner: Unterordner ohne ``__init__.py`` (z.B. je ein Git-Repo).

    Ihre Plugins werden geladen wie die im Hauptordner. Nicht berücksichtigt: Namen mit ``_``/``.``
    am Anfang und Ordner wie ``tests`` oder ``__pycache__``.
    """
    folder = folder or user_plugin_dir()
    try:
        entries = sorted(folder.iterdir(), key=lambda e: e.name.lower())
    except OSError:
        return []
    return [e for e in entries if e.is_dir() and not e.name.startswith(("_", "."))
            and e.name.lower() not in NOT_PLUGINS and not (e / "__init__.py").exists()]


def user_plugin_entries(folder: Path | None = None) -> list[tuple[Path | None, Path]]:
    """Alle Benutzer-Plugins als (Sammlung oder None für den Hauptordner, Pfad)."""
    folder = folder or user_plugin_dir()
    found: list[tuple[Path | None, Path]] = [(None, p) for p in plugin_entries(folder)]
    for collection in plugin_collections(folder):
        found += [(collection, p) for p in plugin_entries(collection)]
    return found


def source_repo() -> Path | None:
    """Repo-Wurzel, falls cremetui aus einem git-Klon läuft (src/creme/paths.py → ../..), sonst None."""
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists() and (root / "pyproject.toml").is_file():
        return root
    return None


GUIDE_MARKER = "<!-- creme-guide v2"


def ensure_dirs() -> None:
    for d in (home_dir(), log_dir(), user_plugin_dir()):
        d.mkdir(parents=True, exist_ok=True)
    install_user_guide()


def install_user_guide() -> None:
    """Legt den KI-/Entwickler-Leitfaden (AGENTS.md) im Benutzer-Plugin-Ordner ab bzw. aktualisiert ihn.

    Eine Datei ohne creme-guide-Marker gilt als vom Nutzer erstellt und wird nie überschrieben. In
    Sammlungen (Unterordnern) wird eine vorhandene, von cremetui verwaltete Kopie ebenfalls
    aktualisiert, aber nie neu angelegt. Ausgenommen sind Sammlungen mit eigenem Git-Repo: Dort
    pflegt das Repo die Datei, eine Änderung durch cremetui würde ``git pull`` im Update blockieren.
    """
    from importlib.resources import files

    try:
        guide = files("creme.guides").joinpath("user_plugins.md").read_text(encoding="utf-8")
    except OSError:
        return
    targets = [(user_plugin_dir() / "AGENTS.md", True)]
    targets += [(c / "AGENTS.md", False) for c in plugin_collections() if not (c / ".git").exists()]
    for target, create in targets:
        try:
            if target.exists():
                current = target.read_text(encoding="utf-8")
                if not current.startswith("<!-- creme-guide") or current == guide:
                    continue
            elif not create:
                continue
            target.write_text(guide, encoding="utf-8")
        except OSError:
            pass  # Leitfaden ist hilfreich, aber nie ein Grund für einen Fehlstart
