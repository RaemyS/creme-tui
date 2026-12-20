"""Command-Palette (Ctrl+P): durchsucht Titel, Aliase, IDs aller Plugin-Befehle und Themes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.content import Content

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
        yield DiscoveryHit("Theme: Zufall & Ausschlüsse …", app.action_appearance,
                           help="Einstellungen: Zufälliges Theme beim Start, Varianten, Ausschlüsse")

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        matcher = self.matcher(query)
        for text, help_text, name in self._entries():
            score = matcher.match(text)
            if score > 0:
                yield Hit(score, matcher.highlight(text), lambda n=name: app.apply_theme(n),
                          text=text, help=help_text)
        extra = "Theme: Zufall & Ausschlüsse …"
        if (score := matcher.match(extra)) > 0:
            yield Hit(score * 0.9, matcher.highlight(extra), app.action_appearance, text=extra,
                      help="Einstellungen: Zufälliges Theme beim Start, Varianten, Ausschlüsse")


class SettingsProvider(Provider):
    def _entries(self):
        app: CremeApp = self.app  # type: ignore[assignment]
        yield ("Einstellungen: ◐ Darstellung (Zufalls-Theme)",
               "Zufälliges Theme bei jedem Start, Varianten (hell/dunkel), Themes ausschliessen", "creme")
        yield ("Einstellungen: λ Coding-Agents",
               "Standard-Agent, Terminal, Shell offen lassen, Zusatzargumente (gilt für alle Plugins)",
               "creme.agents")
        yield ("Einstellungen: ✦ KI-Funktionen",
               "Optionale KI, nur lesend: Backends (strata, LM Studio, …), Fallback, Modell je Funktion",
               "creme.ai")
        for loaded in app.registry.plugins.values():
            p = loaded.plugin
            if p.settings:
                state = " (noch nicht eingerichtet)" if app.registry.needs_setup(p.id) else ""
                yield f"Einstellungen: {p.icon} {p.name}{state}", ", ".join(s.label for s in p.settings), p.id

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
        else:
            app.action_settings(plugin_id)


AI_BADGE = "[bold $background on $accent] ✦ KI [/]"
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
        if app.ai.feature_on("explain"):
            yield ("Letzten Fehler erklären", "Die KI erklärt den letzten fehlgeschlagenen Lauf anhand von "
                   "Ausgabe und Log. Nur ein Vorschlag, nichts wird ausgeführt.", app.action_ai_explain)
        if app.ai.feature_on("history"):
            yield ("Verlauf auswerten", "Die KI sucht Muster in den letzten Läufen (Fehler, Dauer, "
                   "Häufigkeit). Ändert nichts.", app.action_ai_history)
        if app.ai.enabled:
            yield ("Backends prüfen", "Zeigt, welche KI-Backends erreichbar sind und welche Modelle sie "
                   "melden. Ändert nichts.", app.action_ai_check)

    async def discover(self) -> Hits:
        for title, help_text, action in self._functions():
            yield DiscoveryHit(ai_label(title), action, text=f"KI: {title}", help=help_text)

    async def search(self, query: str) -> Hits:
        app: CremeApp = self.app  # type: ignore[assignment]
        wish = " ".join(query.split())
        if len(wish.split()) >= self.MIN_WORDS and app.ai.feature_on("command"):
            text = f"KI: „{wish}“ als Befehl verstehen"
            yield Hit(self.WISH_SCORE, ai_label(f"„{wish}“ als Befehl verstehen"),
                      lambda w=wish: app.action_ai_command(w), text=text,
                      help="Die KI schlägt einen passenden Befehl samt Parametern vor. Du prüfst und "
                           "bestätigst im normalen Dialog.")
        matcher = self.matcher(query)
        for title, help_text, action in self._functions():
            score = max(matcher.match(f"KI: {title}"), matcher.match(title))
            if score > 0:
                yield Hit(score, ai_label(matcher.highlight(title)), action, text=f"KI: {title}", help=help_text)
