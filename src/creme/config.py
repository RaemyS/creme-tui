"""Konfiguration aus config.toml – fehlertolerant, mit Defaults."""

from __future__ import annotations

import copy
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from creme import paths
from creme.i18n import tr
from creme.logs import get_logger

log = get_logger("config")

TEMPLATE = tr("""\
# cremetui – configuration
# Changes take effect on the next start.

# Active theme (see command "Change theme", Ctrl+T)
theme = "faultier"

# Small animations (mascot, logo). false = calm interface.
animations = true

# Animated start screen (about 6 s, any key skips it). Default: same as "animations".
# splash = false

# Check in the background on start whether origin/main is newer (only when installed from git).
# If so, “Update cremetui” appears at the top of the command list.
[update]
check = true

[plugins]
# Plugin IDs that should not be loaded, e.g. ["system"]
disabled = []

# Override keyboard shortcuts: "<plugin>.<command>" = "<key>"  (empty = none)
[hotkeys]
# "obsidian.pull" = "f5"

# Please change plugin settings in cremetui itself (Ctrl+E or the first-run setup).
# They are stored in settings.json. Optionally, values can be preset here:
# [plugins.obsidian]
# repo_path = 'C:\\Projects\\git\\Obsidian\\Notes'
""")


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
            return Config(path=path, error=tr("Configuration cannot be created: {exc}", exc=exc))
    try:
        with open(path, "rb") as fh:
            return Config(tomllib.load(fh), path)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        log.error("Konfiguration fehlerhaft (%s): %s", path, exc)
        return Config(path=path, error=tr("config.toml is faulty – using defaults: {exc}", exc=exc))
