"""Command-Palette (Ctrl+P): durchsucht Titel, Aliase, IDs aller Plugin-Befehle und Themes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.content import Content

from creme.i18n import tr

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
        for spec in sorted(app.registry.themes.values(), key=lambda s: (s.family_label.lower(), s.variant)):
            mark = " ●" if app.theme == spec.name else ""
            yield f"Theme: {spec.label}{mark}", spec.description, spec.name

    async def discover(self) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        for text, help_text, name in self._entries():
            yield DiscoveryHit(text, lambda n=name: app.apply_theme(n), help=help_text)
        yield DiscoveryHit(tr("Theme: random & exclusions …"), app.action_appearance,
                           help=tr("Settings: random theme on start, variants, exclusions"))

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, name in self._entries():
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), lambda n=name: app.apply_theme(n),
                          text=text, help=help_text)
        extra = tr("Theme: random & exclusions …")
        if (score := matcher.match(extra)) > 0:
            yield Hit(score * 0.9, matcher.highlight(extra), app.action_appearance, text=extra,
                      help=tr("Settings: random theme on start, variants, exclusions"))


class SettingsProvider(Provider):
    def _entries(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        yield (tr("Settings: ◐ General (language, appearance, updates)"),
               tr("Language, animations, start screen, random theme, achievements, update check"), "creme")
        yield (tr("Settings: λ Coding agents"),
               tr("Default agent, terminal, keep the shell open, extra arguments (applies to all plugins)"),
               "creme.agents")
        yield (tr("Settings: ✦ AI functions"),
               tr("Optional AI, read-only: backends (strata, LM Studio, …), fallback, model per function"),
               "creme.ai")
        yield (tr("Settings: ♪ Notifications"),
               tr("Operating system notification after an action: per action, on success, warnings, errors"),
               "creme.notifications")
        yield (tr("Settings: ⊞ Plugins (switch off)"), tr("Switch plugins off and on again, takes effect after a restart"),
               "creme.plugins")
        yield (tr("Settings: ⌗ Keyboard shortcuts"), tr("F keys for commands, by plugin"), "creme.hotkeys")
        for loaded in app.registry.plugins.values():
            p = loaded.plugin
            if p.settings:
                state = tr(" (not set up yet)") if app.registry.needs_setup(p.id) else ""
                yield tr("Settings: {icon} {name}{state}", icon=p.icon, name=p.name,
                         state=state), ", ".join(s.label for s in p.settings), p.id

    async def discover(self) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        for text, help_text, pid in self._entries():
            yield DiscoveryHit(text, lambda i=pid: self._open(i), help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, pid in self._entries():
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), lambda i=pid: self._open(i),
                          text=text, help=help_text)

    def _open(self, plugin_id: str) -> None:
        app: CremeApp = self.app  # type: ignore[assignment]
        if plugin_id == "creme":
            app.action_appearance()
        elif plugin_id == "creme.agents":
            app.action_agent_settings()
        elif plugin_id == "creme.ai":
            app.action_ai_settings()
        elif plugin_id == "creme.notifications":
            app.action_notification_settings()
        elif plugin_id in ("creme.plugins", "creme.hotkeys"):
            app.action_core_settings(plugin_id)
        else:
            app.action_settings(plugin_id)


AI_BADGE = tr("[bold $background on $accent] ✦ AI [/]")
"""Abzeichen vor jeder echten KI-Funktion: so von Plugin-Befehlen (z.B. „KI-Apps“) unterscheidbar."""


def ai_label(text: Content | str) -> Content:
    return Content.assemble(Content.from_markup(AI_BADGE), " ", text)


class AiProvider(Provider):
    """KI-Funktionen in Ctrl+P, jeweils mit Abzeichen ``✦ KI`` (nur was eingeschaltet ist).

    Ab zwei getippten Wörtern erscheint zuoberst „„…“ als Befehl verstehen“: Die KI schlägt einen
    Befehl vor, ausgeführt wird nichts ohne Dialog.
    """

    MIN_WORDS = 2
    # Textual sortiert nach score, und der Fuzzy-Score ist nicht auf 0–1 begrenzt (gute Treffer ≈ 50):
    # deshalb ein Wert, den kein normaler Treffer erreicht → steht immer zuoberst
    WISH_SCORE = 1e9

    def _functions(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        for _key, title, help_text, action in app.ai_functions():
            yield title, help_text, action

    async def discover(self) -> Hits:
        for title, help_text, action in self._functions():
            yield DiscoveryHit(ai_label(title), action, text=tr("AI: {title}", title=title), help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        wish = " ".join(query.split())
        if len(wish.split()) >= self.MIN_WORDS and app.ai.feature_on("command"):
            text = tr("AI: understand “{wish}” as a command", wish=wish)
            yield Hit(self.WISH_SCORE, ai_label(tr("Understand “{wish}” as a command", wish=wish)),
                      lambda w=wish: app.action_ai_command(w), text=text,
                      help=tr("The AI suggests a matching command with parameters. You check and confirm it in the "
                              "normal dialog."))
        matcher = self.matcher(query)
        for title, help_text, action in self._functions():
            score = max(matcher.match(tr("AI: {title}", title=title)), matcher.match(title))
            if score > 0:
                yield Hit(score, ai_label(matcher.highlight(title)), action, text=tr("AI: {title}", title=title),
                          help=help_text)
