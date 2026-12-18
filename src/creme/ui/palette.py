"""Command-Palette (Ctrl+P): durchsucht Titel, Aliase, IDs aller Plugin-Befehle und Themes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.command import DiscoveryHit, Hit, Hits, Provider

if TYPE_CHECKING:
    from creme.app import CremeApp


class CommandsProvider(Provider):
    def _entries(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        for cmd in app.registry.commands.values():
            assert cmd.plugin is not None
            key = app.registry.key_for(cmd.full_id)
            text = f"{cmd.plugin.icon} {cmd.title} · {cmd.plugin.name}"
            help_text = cmd.description + (f"  [{key.upper()}]" if key else "")
            yield text, help_text, cmd.full_id, cmd.aliases

    async def discover(self) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        for text, help_text, full_id, _aliases in self._entries():
            yield DiscoveryHit(text, lambda f=full_id: app.request_run(f), help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, full_id, aliases in self._entries():
            # Aliase (frühere Shell-Namen) bleiben suchbar, werden aber nicht angezeigt
            text_score = matcher.match(text)
            hidden = max([matcher.match(full_id), *(matcher.match(a) for a in aliases)])
            score = max(text_score, hidden)
            if score > 0:
                display = matcher.highlight(text) if text_score >= hidden else text
                yield Hit(score, display, lambda f=full_id: app.request_run(f), text=text, help=help_text)


class ThemesProvider(Provider):
    def _entries(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        for spec in app.registry.themes.values():
            mark = " ●" if app.theme == spec.name else ""
            yield f"Theme: {spec.label}{mark}", spec.description, spec.name

    async def discover(self) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        for text, help_text, name in self._entries():
            yield DiscoveryHit(text, lambda n=name: app.apply_theme(n), help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, name in self._entries():
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), lambda n=name: app.apply_theme(n),
                          text=text, help=help_text)


class SettingsProvider(Provider):
    def _entries(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        for loaded in app.registry.plugins.values():
            p = loaded.plugin
            if p.settings:
                state = " (noch nicht eingerichtet)" if app.registry.needs_setup(p.id) else ""
                yield f"Einstellungen: {p.icon} {p.name}{state}", ", ".join(s.label for s in p.settings), p.id

    async def discover(self) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        for text, help_text, pid in self._entries():
            yield DiscoveryHit(text, lambda i=pid: app.action_settings(i), help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, pid in self._entries():
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), lambda i=pid: app.action_settings(i),
                          text=text, help=help_text)
