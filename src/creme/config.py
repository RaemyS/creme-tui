"""App-Einstellungen des Kerns: Animationen, Startbildschirm, Update-Prüfung, deaktivierte Plugins, Tastenkürzel.

Alles liegt in settings.json und ist über Dialoge änderbar (Darstellung, Plugins, Tastenkürzel). Bis 2.1 gab es
dafür config.toml: :func:`adopt_toml` übernimmt eine vorhandene Datei einmalig und löscht sie danach.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from creme import paths
from creme.api import Command, Plugin, Setting
from creme.i18n import tr
from creme.logs import get_logger
from creme.settings import SettingsStore
from creme.themes import APPEARANCE_ID

log = get_logger("config")

PLUGINS_ID = "creme.plugins"   # {"disabled": [plugin-id, …]}
HOTKEYS_ID = "creme.hotkeys"   # {"<plugin>.<befehl>": "f9" | "" (keine Taste)}
NO_KEY = "-"                   # Eingabe im Dialog für „keine Taste“
_F_KEY = re.compile(r"f([2-9]|1[0-2])")


@dataclass
class Config:
    """Wirksame App-Einstellungen. ``data`` hat die Form ``{"animations": …, "splash": …, "update": {"check": …},
    "plugins": {"disabled": […]}, "hotkeys": {…}}``; fehlende Werte gelten als Standard."""

    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None  # Problem beim Übernehmen der alten config.toml, wird in der UI angezeigt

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


def load_config(store: SettingsStore | None = None) -> Config:
    """Einstellungen aus settings.json. Übernimmt vorher eine alte config.toml. Wirft nie."""
    store = store or SettingsStore()
    error = adopt_toml(store)
    look = store.get(APPEARANCE_ID) or {}
    data: dict[str, Any] = {key: bool(look[key]) for key in ("animations", "splash") if key in look}
    if "update_check" in look:
        data["update"] = {"check": bool(look["update_check"])}
    disabled = (store.get(PLUGINS_ID) or {}).get("disabled", [])
    data["plugins"] = {"disabled": [str(p) for p in disabled] if isinstance(disabled, list) else []}
    data["hotkeys"] = dict(store.get(HOTKEYS_ID) or {})
    return Config(data, error)


def adopt_toml(store: SettingsStore) -> str | None:
    """Übernimmt Werte aus einer alten config.toml nach settings.json und löscht die Datei.

    Schon gespeicherte Einstellungen haben Vorrang. Ist die Datei unlesbar, heisst sie danach
    config.toml.bak. Liefert eine Meldung für die UI oder ``None``. Wirft nie.
    """
    path = paths.config_file()
    if not path.exists():
        return None
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        log.error("Alte config.toml unlesbar (%s): %s", path, exc)
        try:
            path.replace(path.with_name("config.toml.bak"))
        except OSError:
            pass
        return tr("The old config.toml could not be read, its values were not taken over ({exc}). It is now called "
                  "config.toml.bak.", exc=exc)
    try:
        look = dict(store.get(APPEARANCE_ID) or {})
        update = data.get("update")
        found = {"animations": data.get("animations"), "splash": data.get("splash"),
                 "update_check": update.get("check") if isinstance(update, dict) else None}
        new = {k: v for k, v in found.items() if isinstance(v, bool) and k not in look}
        if new:
            store.set(APPEARANCE_ID, {**look, **new})
        plugins = data.get("plugins") if isinstance(data.get("plugins"), dict) else {}
        disabled = plugins.get("disabled")
        if isinstance(disabled, list) and disabled and store.get(PLUGINS_ID) is None:
            store.set(PLUGINS_ID, {"disabled": sorted({str(p) for p in disabled})})
        hotkeys = data.get("hotkeys")
        if isinstance(hotkeys, dict) and hotkeys and store.get(HOTKEYS_ID) is None:
            store.set(HOTKEYS_ID, {str(k): str(v).lower() for k, v in hotkeys.items()})
        for plugin_id, values in plugins.items():  # Vorbelegungen [plugins.<id>]
            if plugin_id != "disabled" and isinstance(values, dict) and values and store.get(plugin_id) is None:
                store.set(plugin_id, dict(values))
        path.unlink()
    except OSError as exc:
        log.error("Alte config.toml nicht übernommen: %s", exc)
        return tr("The old config.toml could not be taken over: {exc}", exc=exc)
    log.info("Alte config.toml nach settings.json übernommen und gelöscht")
    return None


# --------------------------------------------------------------------------- Dialoge


def plugins_settings(choices: Callable[[], Iterable[tuple[str, str]]]) -> Plugin:
    """Pseudo-Plugin für den Dialog „Plugins abschalten“. ``choices``: (ID, Anzeigetext) aller Plugins."""
    return Plugin(PLUGINS_ID.replace(".", "-"), tr("Plugins"), tr("Switch plugins off without uninstalling them."),
                  icon="⊞", settings=[
                      Setting("disabled", tr("Switched-off plugins"),
                              tr("They are not loaded from the next start on. Their settings are kept."),
                              kind="multi", default=[], choices=lambda: list(choices()))])


def hotkey_field(full_id: str) -> str:
    """Feldname für einen Befehl (Punkte sind in Widget-IDs nicht erlaubt)."""
    return full_id.replace(".", "__")


def _check_key(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    if not text or text == NO_KEY or _F_KEY.fullmatch(text):
        return None
    return tr("Only F2 to F12, “{none}” for no key or empty for the default.", none=NO_KEY)


def hotkey_settings(commands: Iterable[Command]) -> Plugin:
    """Pseudo-Plugin für den Dialog „Tastenkürzel“: ein Feld pro Befehl, Tabs nach Plugin."""
    settings = []
    for cmd in commands:
        if cmd.plugin is None:
            continue
        default = cmd.hotkey.upper() if cmd.hotkey else tr("none")
        settings.append(Setting(hotkey_field(cmd.full_id), cmd.title,
                                tr("Default: {key}. Empty = default, “{none}” = no key.", key=default, none=NO_KEY),
                                validate=_check_key, group=cmd.plugin.name))
    return Plugin(HOTKEYS_ID.replace(".", "-"), tr("Keyboard shortcuts"),
                  tr("F keys for commands. F1 is reserved for the help."), icon="⌗", settings=settings)


def hotkey_values(saved: Mapping[str, str] | None) -> dict[str, str]:
    """Gespeicherte Belegung → Werte für den Dialog."""
    return {hotkey_field(full_id): key.upper() if key else NO_KEY for full_id, key in (saved or {}).items()}


def hotkeys_from(values: Mapping[str, Any], commands: Iterable[Command]) -> dict[str, str]:
    """Werte aus dem Dialog → gespeicherte Belegung (nur Abweichungen vom Standard)."""
    result = {}
    for cmd in commands:
        text = str(values.get(hotkey_field(cmd.full_id)) or "").strip().lower()
        if text == NO_KEY:
            result[cmd.full_id] = ""
        elif text:
            result[cmd.full_id] = text
    return result
