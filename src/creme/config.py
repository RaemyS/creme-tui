"""Konfiguration aus config.toml – fehlertolerant, mit Defaults."""

from __future__ import annotations

import copy
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from creme import paths
from creme.logs import get_logger

log = get_logger("config")

TEMPLATE = """\
# cremetui – Konfiguration
# Änderungen werden beim nächsten Start übernommen.

# Aktives Theme (siehe Befehl "Theme wechseln", Ctrl+T)
theme = "faultier"

# Kleine Animationen (Maskottchen, Logo). false = ruhige Oberfläche.
animations = true

# Animierter Startbildschirm (ca. 6 s, jede Taste überspringt). Standard: wie "animations".
# splash = false

# Beim Start im Hintergrund prüfen, ob origin/main neuer ist (nur bei Installation aus git).
# Dann erscheint oben in der Befehlsliste „cremetui aktualisieren“.
[update]
check = true

[plugins]
# Plugin-IDs, die nicht geladen werden sollen, z.B. ["system"]
disabled = []

# Tastenkürzel überschreiben: "<plugin>.<befehl>" = "<taste>"  (leer = keins)
[hotkeys]
# "obsidian.pull" = "f5"

# Plugin-Einstellungen bitte über cremetui selbst setzen (Ctrl+E bzw. Erstkonfiguration).
# Sie liegen in settings.json. Optional können hier Werte vorbelegt werden:
# [plugins.obsidian]
# repo_path = 'C:\\Projects\\git\\Obsidian\\Notes'
"""


@dataclass
class Config:
    data: dict[str, Any] = field(default_factory=dict)
    path: Path | None = None
    error: str | None = None  # Ladefehler, wird in der UI angezeigt

    @property
    def theme(self) -> str:
        value = self.data.get("theme", "faultier")
        return value if isinstance(value, str) else "faultier"

    @property
    def animations(self) -> bool:
        return bool(self.data.get("animations", True))

    @property
    def splash(self) -> bool:
        return bool(self.data.get("splash", self.animations))

    @property
    def update_check(self) -> bool:
        value = self.data.get("update", {})
        return bool(value.get("check", True)) if isinstance(value, dict) else True

    @property
    def disabled_plugins(self) -> set[str]:
        value = self.data.get("plugins", {}).get("disabled", [])
        return {str(v) for v in value} if isinstance(value, list) else set()

    @property
    def hotkeys(self) -> dict[str, str]:
        value = self.data.get("hotkeys", {})
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    def plugin_config(self, plugin_id: str, defaults: dict[str, Any]) -> dict[str, Any]:
        user = self.data.get("plugins", {}).get(plugin_id, {})
        merged = copy.deepcopy(defaults)
        if isinstance(user, dict):
            merged.update(user)
        return merged


def load_config(path: Path | None = None) -> Config:
    path = path or paths.config_file()
    if not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(TEMPLATE, encoding="utf-8")
            log.info("Standard-Konfiguration angelegt: %s", path)
        except OSError as exc:
            log.warning("Konfiguration konnte nicht angelegt werden: %s", exc)
            return Config(path=path, error=f"Konfiguration nicht anlegbar: {exc}")
    try:
        with open(path, "rb") as fh:
            return Config(tomllib.load(fh), path)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        log.error("Konfiguration fehlerhaft (%s): %s", path, exc)
        return Config(path=path, error=f"config.toml fehlerhaft – Defaults aktiv: {exc}")
