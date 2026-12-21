"""Sprachen: Texte stehen im Code auf Englisch, ein Sprachpaket ist eine JSON-Datei {englisch: übersetzt}.

* Kern: ``tr("Text mit {name}", name=…)`` bzw. ``trn("{n} file", "{n} files", n)``, Pakete in ``locales/<code>.json``.
* Plugins: ``Plugin(..., translations=…)``, dazu ``plugin.t()``/``ctx.t()`` (siehe ``creme.api``).

Fehlt eine Übersetzung, erscheint der englische Text. Die Sprache steht in settings.json (Einstellungen:
Darstellung) und gilt ab dem nächsten Start: Viele Texte entstehen schon beim Import. ``CREME_LANGUAGE``
hat Vorrang, z.B. für Tests. Neue Sprache: ``locales/<code>.json`` anlegen, mehr braucht es im Kern nicht.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from creme import paths

DEFAULT = "en"
NAME_KEY = "@language"  # Name der Sprache in ihrer eigenen Sprache
FOLDER = Path(__file__).parent / "locales"

_language: str | None = None
_catalog: dict[str, str] | None = None


def load_catalog(folder: Path, code: str) -> dict[str, str]:
    """``<folder>/<code>.json``. Fehlt sie oder ist sie kaputt: leer. Wirft nie."""
    try:
        data = json.loads((folder / f"{code}.json").read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def languages() -> list[tuple[str, str]]:
    """Verfügbare Sprachen als (Code, Name), Englisch zuerst."""
    found = [(p.stem, load_catalog(FOLDER, p.stem).get(NAME_KEY, p.stem)) for p in sorted(FOLDER.glob("*.json"))]
    return [(DEFAULT, "English"), *found]


def _configured() -> str:
    """Eingestellte Sprache. Liest settings.json selbst: Texte braucht es schon vor dem SettingsStore."""
    if code := os.environ.get("CREME_LANGUAGE"):
        return code
    try:
        data = json.loads((paths.home_dir() / "settings.json").read_text(encoding="utf-8"))
        return str(data["creme"]["language"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT


def language() -> str:
    """Code der Sprache, die in diesem Prozess gilt. Unbekanntes wird zu Englisch."""
    global _language
    if _language is None:
        code = _configured()
        known = code == DEFAULT or (code.isalnum() and (FOLDER / f"{code}.json").is_file())
        _language = code if known else DEFAULT
    return _language


def use(code: str | None) -> None:
    """Sprache für diesen Prozess setzen (Tests). ``None``: neu aus den Einstellungen bestimmen."""
    global _language, _catalog
    _language, _catalog = code, None


def fill(text: str, translated: str, values: Mapping[str, Any]) -> str:
    """Platzhalter ersetzen. Passt die Übersetzung nicht zu den Werten, gilt der englische Text."""
    if not values:
        return translated
    try:
        return translated.format(**values)
    except (KeyError, IndexError, ValueError):
        return text.format(**values)


def tr(text: str, /, **values: Any) -> str:
    """Text des Kerns in der eingestellten Sprache."""
    global _catalog
    if _catalog is None:
        _catalog = load_catalog(FOLDER, language())
    return fill(text, _catalog.get(text, text), values)


def trn(one: str, many: str, n: int, /, **values: Any) -> str:
    """Wie :func:`tr`, mit Ein- und Mehrzahl. ``{n}`` ist die Anzahl."""
    return tr(one if n == 1 else many, n=n, **values)
