"""Plugin-Erkennung und -Registrierung.

Quellen (in dieser Reihenfolge):
1. eingebaute Plugins   – Module in ``creme.plugins``
2. installierte Pakete  – Entry-Point-Gruppe ``creme.plugins``
3. Benutzer-Plugins     – ``<CREME_HOME>/plugins/*.py`` oder Pakete mit ``__init__.py``, dazu
                          dasselbe in Sammlungen: Unterordnern ohne ``__init__.py`` (z.B. je ein
                          eigenes Git-Repo), siehe :func:`creme.paths.plugin_collections`

Ein fehlerhaftes Plugin wird übersprungen und protokolliert; cremetui startet trotzdem.
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import re
import sys
import traceback
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from types import ModuleType
from typing import Any

from creme import paths
from creme.api import Command, Plugin, ThemeSpec
from creme.config import Config
from creme.i18n import tr
from creme.logs import get_logger
from creme.settings import SettingsStore
from creme.themes import validate_families

log = get_logger("plugins")
ENTRY_POINT_GROUP = "creme.plugins"


@dataclass
class LoadError:
    source: str
    message: str
    details: str = ""
    path: Path | None = None  # Datei bzw. Ordner eines eigenen Plugins


@dataclass
class LoadedPlugin:
    plugin: Plugin
    source: str
    config: dict[str, Any]  # wirksame Werte: Defaults < config.toml < settings.json
    toml: dict[str, Any] = field(default_factory=dict)
    path: Path | None = None  # Datei bzw. Ordner eines eigenen Plugins
    external: bool = False    # nicht mit cremetui ausgeliefert (eigenes Plugin oder Paket)


@dataclass
class Registry:
    plugins: dict[str, LoadedPlugin] = field(default_factory=dict)
    commands: dict[str, Command] = field(default_factory=dict)
    themes: dict[str, ThemeSpec] = field(default_factory=dict)
    hotkeys: dict[str, str] = field(default_factory=dict)  # Taste -> full_id
    errors: list[LoadError] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # deaktivierte Plugin-IDs
    store: SettingsStore = field(default_factory=SettingsStore)

    def _effective(self, plugin: Plugin, toml: dict[str, Any]) -> dict[str, Any]:
        merged = plugin.defaults
        merged.update(toml)
        merged.update(self.store.get(plugin.id) or {})
        return merged

    def needs_setup(self, plugin_id: str) -> bool:
        loaded = self.plugins.get(plugin_id)
        if loaded is None:  # z.B. der Update-Befehl des Kerns, kein geladenes Plugin
            return False
        return loaded.plugin.needs_setup(self.store.get(plugin_id), loaded.config)

    def update_settings(self, plugin_id: str, values: dict[str, Any]) -> None:
        """Speichert Einstellungen dauerhaft und aktualisiert die wirksame Konfiguration."""
        loaded = self.plugins[plugin_id]
        keys = {st.key for st in loaded.plugin.settings}
        self.store.set(plugin_id, {k: v for k, v in values.items() if k in keys})
        loaded.config = self._effective(loaded.plugin, loaded.toml)

    def config_for(self, command: Command) -> dict[str, Any]:
        assert command.plugin is not None
        loaded = self.plugins.get(command.plugin.id)
        return loaded.config if loaded else dict(command.plugin.defaults)

    def add(self, plugin: Plugin, source: str, config: Config, path: Path | None = None,
            external: bool = False) -> None:
        if plugin.id in config.disabled_plugins:
            self.skipped.append(plugin.id)
            log.info("Plugin %s deaktiviert (config)", plugin.id)
            return
        if plugin.id in self.plugins:
            raise ValueError(
                tr("Plugin ID {id!r} already loaded from {source}",
                   id=plugin.id, source=self.plugins[plugin.id].source)
            )
        theme_names = [t.name for t in plugin.themes]
        clash = [n for n in theme_names if n in self.themes]
        if clash:
            raise ValueError(tr("Theme name(s) already taken: {names}", names=', '.join(clash)))

        plugin.localize()
        # Nur vollständige Theme-Familien (hell + dunkel) werden registriert. Unvollständige
        # werden gemeldet, die übrigen Bestandteile des Plugins bleiben nutzbar.
        valid_themes, theme_problems = validate_families(plugin.themes)
        known_families = {s.family for s in self.themes.values()}
        for family in {s.family for s in valid_themes} & known_families:
            theme_problems.append(tr("Theme family {family!r} is already taken by another plugin.", family=family))
            valid_themes = [s for s in valid_themes if s.family != family]
        for message in theme_problems:
            log.error("Plugin %s (%s): %s", plugin.id, source, message)
            self.errors.append(LoadError(f"{source} (Theme)", message))

        toml = config.plugin_config(plugin.id, {})
        self.plugins[plugin.id] = LoadedPlugin(plugin, source, self._effective(plugin, toml), toml, path, external)
        for cmd in plugin.commands:
            self.commands[cmd.full_id] = cmd
        for spec in valid_themes:
            self.themes[spec.name] = spec
        log.info(
            "Plugin %s v%s geladen (%s): %d Befehle, %d Theme-Varianten",
            plugin.id, plugin.version, source, len(plugin.commands), len(valid_themes),
        )

    def resolve_hotkeys(self, overrides: dict[str, str]) -> None:
        self.hotkeys.clear()
        for full_id, cmd in self.commands.items():
            key = overrides.get(full_id, cmd.hotkey)
            if not key:
                continue
            if key in self.hotkeys:
                self.errors.append(
                    LoadError(full_id, tr("Key {key} is already used by {command}", key=key, command=self.hotkeys[key]))
                )
                continue
            self.hotkeys[key] = full_id
        for full_id in overrides:
            if full_id not in self.commands:
                self.errors.append(LoadError("config [hotkeys]", tr("Unknown command {full_id}", full_id=full_id)))

    def key_for(self, full_id: str) -> str | None:
        return next((k for k, v in self.hotkeys.items() if v == full_id), None)


def _plugins_from_module(module: ModuleType | Any) -> list[Plugin]:
    if isinstance(module, Plugin):
        return [module]
    found: list[Plugin] = []
    candidate = getattr(module, "plugin", None)
    if isinstance(candidate, Plugin):
        found.append(candidate)
    many = getattr(module, "plugins", None)
    if isinstance(many, (list, tuple)):
        found.extend(p for p in many if isinstance(p, Plugin))
    if not found:
        raise ValueError(tr("Module provides no variable 'plugin' (creme.api.Plugin)"))
    return found


def _load_into(registry: Registry, source: str, loader: Any, config: Config, path: Path | None = None,
               external: bool = False) -> None:
    try:
        module = loader()
        for plugin in _plugins_from_module(module):
            registry.add(plugin, source, config, path, external)
    except Exception as exc:  # noqa: BLE001 – Plugins dürfen den Start nie verhindern
        details = traceback.format_exc()
        log.error("Plugin aus %s nicht geladen: %s\n%s", source, exc, details)
        registry.errors.append(LoadError(source, f"{type(exc).__name__}: {exc}", details, path))


def _import_file(path: Path, collection: Path | None = None) -> ModuleType:
    stem = path.stem if path.is_file() else path.name
    prefix = re.sub(r"\W", "_", collection.name) + "." if collection is not None else ""
    name = f"creme_user_plugins.{prefix}{stem}"
    target = path if path.is_file() else path / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        name, target, submodule_search_locations=[str(path)] if path.is_dir() else None
    )
    if spec is None or spec.loader is None:
        raise ImportError(tr("Cannot import {path}", path=path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def discover(config: Config, user_dir: Path | None = None, store: SettingsStore | None = None) -> Registry:
    registry = Registry(store=store or SettingsStore())
    if registry.store.error:
        registry.errors.append(LoadError("settings.json", registry.store.error))

    import creme.plugins as builtin

    for info in sorted(pkgutil.iter_modules(builtin.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        mod_name = f"{builtin.__name__}.{info.name}"
        _load_into(registry, tr("built-in:{name}", name=info.name), lambda m=mod_name: importlib.import_module(m),
                   config)

    try:
        eps = entry_points(group=ENTRY_POINT_GROUP)
    except Exception as exc:  # noqa: BLE001
        registry.errors.append(LoadError("entry points", str(exc)))
        eps = []
    for ep in eps:
        _load_into(registry, tr("package:{value}", value=ep.value), ep.load, config, external=True)

    for collection, path in paths.user_plugin_entries(user_dir or paths.user_plugin_dir()):
        where = f"{collection.name}/{path.name}" if collection is not None else path.name
        _load_into(registry, tr("user:{where}", where=where), lambda p=path, c=collection: _import_file(p, c), config,
                   path, external=True)

    registry.resolve_hotkeys(config.hotkeys)
    return registry
