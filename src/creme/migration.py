"""Migrationsanleitungen für Breaking Changes (``guides/migrations/<version>.md``, für Coding-Agents geschrieben).

Abgehakt wird im Plugin selbst: ``Plugin(core="2.0.0")`` heisst „an cremetui 2.0.0 angepasst“. Offen ist eine
Anleitung also, solange ein eigenes Plugin eine ältere (oder keine) Angabe hat. So braucht es keinen lokalen
Versionsverlauf: Ohne eigene Plugins ist nichts offen, und ein auf einem anderen Gerät migriertes Plugin-Repo
bringt seinen Haken mit. Ist etwas offen, bietet die App oben in der Liste „Breaking Changes migrieren“ an.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import creme
from creme import paths
from creme.api import Command, CommandContext, Plugin, agent_param
from creme.i18n import tr

if TYPE_CHECKING:
    from creme.registry import Registry

MIGRATE_ID = "creme.migrate"
GUIDES = Path(__file__).parent / "guides" / "migrations"
CURRENT = creme.__version__
_CORE = re.compile(r"""\bcore\s*=\s*["']([\d.]+)["']""")


def parse_version(text: str) -> tuple[int, ...]:
    """``"2.0.0"`` → ``(2, 0, 0)``. Leeres oder Unlesbares zählt als uralt."""
    numbers = re.findall(r"\d+", str(text or ""))[:3]
    return tuple(int(n) for n in numbers) + (0,) * (3 - len(numbers))


@dataclass(frozen=True)
class Outdated:
    """Ein eigenes Plugin, das noch nicht an alle Breaking Changes angepasst ist."""

    name: str  # Datei bzw. Plugin-ID
    path: Path | None  # None: installiertes Paket
    core: str


@dataclass(frozen=True)
class Migration:
    guides: tuple[Path, ...]  # älteste zuerst
    plugins: tuple[Outdated, ...]

    @property
    def version(self) -> str:
        return self.guides[-1].stem


def guides(current: str | None = None) -> list[Path]:
    """Anleitungen bis und mit der laufenden Version, älteste zuerst."""
    limit = parse_version(current or CURRENT)
    found = [p for p in GUIDES.glob("*.md") if parse_version(p.stem) <= limit]
    return sorted(found, key=lambda p: parse_version(p.stem))


def _static_core(path: Path) -> str:
    """``core=`` aus dem Quelltext, für Plugins, die sich nicht laden lassen."""
    try:
        file = path / "__init__.py" if path.is_dir() else path
        match = _CORE.search(file.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return match.group(1) if match else ""


def find(registry: Registry) -> Migration | None:
    """Offene Migration für die eigenen Plugins, sonst ``None``."""
    available = guides()
    if not available:
        return None
    newest = parse_version(available[-1].stem)
    own = [Outdated(loaded.path.name if loaded.path else loaded.plugin.id, loaded.path, loaded.plugin.core)
           for loaded in registry.plugins.values() if loaded.external]
    known = {o.path for o in own}
    own += [Outdated(err.path.name, err.path, _static_core(err.path))
            for err in registry.errors if err.path is not None and err.path not in known]
    outdated = tuple(o for o in own if parse_version(o.core) < newest)
    if not outdated:
        return None
    oldest = min(parse_version(o.core) for o in outdated)
    return Migration(tuple(g for g in available if parse_version(g.stem) > oldest), outdated)


def _listing(plugins: Iterable[Outdated]) -> str:
    """Betroffene Plugins nach Ordner: ``C:\\…\\common: a.py, b.py; …``"""
    folders: dict[str, list[str]] = {}
    for p in plugins:
        folders.setdefault(str(p.path.parent) if p.path else tr("installed package"), []).append(p.name)
    return "; ".join(f"{folder}: {', '.join(names)}" for folder, names in folders.items())


def build_prompt(migration: Migration) -> str:
    """Erste Nachricht an den Coding-Agent."""
    return "\n".join([
        tr("Adapt my cremetui plugins to cremetui {version}. cremetui has breaking changes for plugins.",
           version=migration.version),
        tr("First read the migration guides completely and work through them in this order: {guides}.",
           guides=", ".join(str(g) for g in migration.guides)),
        tr("Affected plugins: {plugins}.", plugins=_listing(migration.plugins)),
        tr("The general rules are in {guide}. Skip steps a plugin has already done (see its core= value).",
           guide=paths.user_plugin_dir() / "AGENTS.md"),
        tr("Only change files of the affected plugins and their tests, not the cremetui repo. Finally set "
           "core=\"{version}\" in every migrated plugin, that ticks off the migration.", version=migration.version),
        tr("If a folder is a Git repo: show me the changes at the end and ask before you commit or push."),
    ])


def make_command(migration: Migration) -> Command:
    """Befehl „Breaking Changes migrieren“ (wird nur angezeigt, solange etwas offen ist)."""
    plugin = Plugin(id="creme", name=tr("Breaking changes"), icon="⇪", version=creme.__version__,
                    description=tr("Adapts your own plugins to the current cremetui version."))

    @plugin.command(
        "migrate", tr("Migrate breaking changes"),
        tr("cremetui {version} has breaking changes, {count} of your plugins are not adapted yet: {names}. Opens a "
           "coding agent with the migration guide. cremetui itself does not change any files. The entry disappears "
           "after a restart as soon as all plugins are adapted.",
           version=migration.version, count=len(migration.plugins), names=", ".join(p.name for p in migration.plugins)),
        aliases=["migrate", "migration"], params=[agent_param(prompt=True)])
    async def migrate(ctx: CommandContext) -> None:
        agent = ctx.find_agent(ctx.params.get("agent"))
        await ctx.launch_agent(agent.id, paths.user_plugin_dir(), prompt=build_prompt(migration),
                               title=tr("Migration to {version} · {agent}", version=migration.version,
                                        agent=agent.name))
        ctx.info(tr("When the agent is done, restart cremetui."))

    return plugin.commands[0]
