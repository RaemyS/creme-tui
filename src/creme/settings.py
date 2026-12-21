"""Speicher für Plugin-Einstellungen (settings.json) – atomar geschrieben, fehlertolerant."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from creme import paths
from creme.i18n import tr
from creme.logs import get_logger

log = get_logger("settings")
FILE_NAME = "settings.json"


class SettingsStore:
    """{plugin_id: {key: value}}. Ein Eintrag existiert, sobald ein Plugin einmal konfiguriert wurde."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.home_dir() / FILE_NAME
        self.error: str | None = None
        self._data: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        self.error = None
        if not self.path.exists():
            self._data = {}
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(tr("The root is not an object"))
            self._data = {k: v for k, v in data.items() if isinstance(v, dict)}
        except (OSError, ValueError) as exc:
            backup = self.path.with_suffix(".json.bak")
            try:
                self.path.replace(backup)
            except OSError:
                backup = None  # type: ignore[assignment]
            self._data = {}
            self.error = tr("settings.json unreadable ({exc}) – backed up as {backup}", exc=exc,
                            backup=backup) if backup else str(exc)
            log.error(self.error)

    def get(self, plugin_id: str) -> dict[str, Any] | None:
        entry = self._data.get(plugin_id)
        return dict(entry) if entry is not None else None

    def set(self, plugin_id: str, values: dict[str, Any]) -> None:
        self._data[plugin_id] = dict(values)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        log.info("Einstellungen gespeichert: %s", ", ".join(self._data))
