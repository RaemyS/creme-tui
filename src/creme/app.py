"""Die cremetui-Anwendung: Basis, auf die Plugins ihre Befehle und Themes stecken."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from collections.abc import Iterable
from dataclasses import replace
from typing import Any

from textual import events, on, work
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Markdown, OptionList, Static, TabbedContent
from textual.worker import Worker, WorkerError

from creme import __version__, agents, ai, clipboard, notifications, paths, schedule, updater
from creme.achievements import Achievement, AchievementBus, AchievementEngine
from creme.achievements import default_catalog
from creme.api import AiAnswer, Command, CommandError, Notifier, UpdateStatus
from creme.config import Config, load_config
from creme.logs import get_logger, load_history, setup_logging
from creme.registry import Registry, discover
from creme.runner import OutputLine, RunRecord, execute
from creme.terminal_title import TerminalTitle
from creme.themes import APPEARANCE_ID, appearance_settings, appearance_values, pick_random
from creme.ui.dialogs import (ConfirmDialog, HelpScreen, ParamDialog, SettingsDialog, SuggestionDialog,
                              resolve_param_choices)
from creme.ui.splash import BootScreen
from creme.ui.notify import NotifyDialog, NotifyPanel
from creme.ui.palette import AiProvider, CommandsProvider, SettingsProvider, ThemesProvider
from creme.ui.sessions import MAX_SESSIONS, SessionBar, SessionView
from creme.ui.triggers import TriggerDialog, TriggerPanel
from creme.ui.trophies import TrophyCase
from creme.ui.widgets import CommandMenu, MascotView, OutputView, TopBar

log = get_logger("app")

ACHIEVEMENT_TOAST_SECONDS = 9.0  # etwas länger als normale Meldungen (3–5 s)
ACHIEVEMENT_SEVERITY = "achievement"  # Textual macht daraus die CSS-Klasse „-achievement“ am Toast
TOAST_FRAME_INTERVAL = 0.2  # ≥ 0.2 s: dezent (AGENTS.md), eine Runde = 0.8 s
STATUS_LABEL = {"ok": "✔ ok", "error": "✖ Fehler", "cancelled": "■ abgebrochen", "running": "… läuft"}
STATE_FILE = "state.json"
BY_HAND = "Von Hand ausgelöst"  # Trigger über „Jetzt“ gestartet
SCHEDULE_INTERVAL = 5.0  # Sekunden: so genau starten Zeitpläne


def _load_state() -> dict[str, Any]:
    try:
        return json.loads((paths.home_dir() / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(state: dict[str, Any]) -> None:
    try:
        (paths.home_dir() / STATE_FILE).write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        log.exception("Zustand konnte nicht gespeichert werden")



async def _none() -> None:
    """Platzhalter für asyncio.gather, wenn cremetui nicht aus einem git-Klon läuft."""
    return None

class CremeApp(App[int]):
    CSS_PATH = "app.tcss"
    TITLE = "cremetui"
    COMMANDS = App.COMMANDS | {CommandsProvider, SettingsProvider, ThemesProvider, AiProvider}
    COMMAND_PALETTE_BINDING = "ctrl+p"
    BINDINGS = [
        Binding("ctrl+p", "command_palette", "Befehle", show=False, priority=True),
        Binding("enter", "run_selected", "Ausführen", show=True),
        Binding("f1", "help", "Hilfe"),
        Binding("ctrl+e", "settings", "Einstellungen"),
        Binding("ctrl+t", "pick_theme", "Theme"),
        Binding("ctrl+n", "new_session", "Neue Session"),
        Binding("ctrl+left", "previous_session", "Vorherige Session", show=False),
        Binding("ctrl+right", "next_session", "Nächste Session", show=False),
        Binding("escape", "cancel_run", "Abbrechen"),
        Binding("ctrl+l", "clear_output", "Leeren"),
        Binding("ctrl+q", "quit", "Beenden", priority=True),
    ]

    def __init__(self, config: Config | None = None, registry: Registry | None = None) -> None:
        super().__init__()
        paths.ensure_dirs()
        setup_logging()
        self.config = config or load_config()
        self.registry = registry or discover(self.config)
        try:
            if agents.migrate(self.registry.store):
                log.info("Agent-Einstellungen vom Coding-Plugin übernommen")
        except OSError:
            log.exception("Agent-Einstellungen nicht übernommen")
        self.agent_launcher = agents.AgentLauncher(self.agent_values)
        # KI: nur lesend/beratend, standardmässig aus (Ctrl+P → „Einstellungen: KI-Funktionen“)
        self.ai = ai.AiClient(self.ai_values)
        self.ai_access = ai.PluginAiAccess(self.ai)
        self.state = _load_state()
        self.history: list[RunRecord] = []
        self._session_counter = 1
        self.triggers = schedule.TriggerStore()
        self._schedule_lock = schedule.InstanceLock()  # nur ein Fenster führt Zeitpläne aus
        self._schedule_checked = datetime.now()
        self._schedule_shown: tuple[Any, ...] | None = None  # zuletzt gezeichneter Stand
        self._other_schedules = False
        self._trigger_queue: list[schedule.Trigger] = []  # fällig, warten aber noch auf den Start
        self._terminal_title = TerminalTitle(lambda data: self._write_terminal(data))
        self._leaving = False  # wird gerade beendet (Beenden-Trigger laufen)
        self._notify_failed = False  # Fehler der System-Benachrichtigung nur einmal melden
        self._update: Command | None = None  # verfügbares Update (Hintergrund-Prüfung beim Start)
        # Achievements: reiner Zuschauer – Ereignisse werden später ausgewertet, Fehler nur geloggt
        self.trophies = AchievementEngine(default_catalog())
        self.achievements = AchievementBus(
            self.trophies,
            schedule=lambda fn: self.call_later(fn),
            timer=lambda delay, fn: self.set_timer(delay, fn),
            on_unlock=self._on_achievements,
        )
        for spec in self.registry.themes.values():
            self.register_theme(spec.theme)
        self.theme = self._initial_theme()

    # ------------------------------------------------------------------ Aufbau

    def _q(self, selector, expect_type=None):
        """Widget-Abfrage immer auf dem Hauptscreen – auch wenn Dialoge/Palette darüber liegen."""
        stack = self.screen_stack  # öffentliche API; leer während Start/Ende
        if not stack:
            raise NoMatches(f"Kein Screen aktiv – {selector!r} nicht verfügbar")
        base = stack[0]
        session = self._active_session(base)
        for root in ((session, base) if session is not None else (base,)):
            try:
                return root.query_one(selector, expect_type) if expect_type else root.query_one(selector)
            except NoMatches:
                if root is base:
                    raise
        raise NoMatches(selector)  # pragma: no cover – unerreichbar

    # ------------------------------------------------------------------ Sessions

    def _active_session(self, base=None) -> SessionView | None:
        base = base or (self.screen_stack[0] if self.screen_stack else None)
        if base is None:
            return None
        try:
            switcher = base.query_one("#sessions", ContentSwitcher)
            return switcher.query_one(f"#{switcher.current}", SessionView) if switcher.current else None
        except NoMatches:
            return None

    @property
    def session(self) -> SessionView:
        """Die gerade sichtbare Session."""
        session = self._active_session()
        if session is None:
            raise NoMatches("Keine Session aktiv")
        return session

    def sessions(self) -> list[SessionView]:
        try:
            return list(self.screen_stack[0].query_one("#sessions").query_children(SessionView))
        except (NoMatches, IndexError):
            return []

    @property
    def _busy(self) -> bool:
        """Läuft in der sichtbaren Session ein Befehl?"""
        session = self._active_session()
        return bool(session and session.busy)

    @_busy.setter
    def _busy(self, value: bool) -> None:
        self.session.busy = value

    @property
    def _worker(self) -> Worker | None:
        session = self._active_session()
        return session.worker if session else None

    def _init_session(self, session: SessionView) -> None:
        self._populate(session)
        session.follow_tab_widths()
        table = session.query_one("#history", DataTable)
        table.add_columns("Zeit", "Befehl", "Status", "Dauer", "Meldung")
        self._fill_history(table)
        self._fill_plugins_info(session)
        session.query_one(TrophyCase).bind_engine(self.trophies)
        session.query_one(TriggerPanel).reload = lambda: self._refresh_triggers(session)
        if not self._achievements_on:
            session.query_one(TabbedContent).hide_tab("tab-trophies")
        session.query_one(MascotView).display = self.size.height >= self.MASCOT_MIN_HEIGHT
        out = session.query_one(OutputView)
        if session.number == 1:
            out.add_line(OutputLine("step", f"Willkommen bei cremetui {__version__}"))
            out.add_line(OutputLine("info", "↑/↓ oder Klick: wählen · Enter oder ►: ausführen · Ctrl+P suchen · F1 Hilfe"))
        else:
            out.add_line(OutputLine("step", "Neue Session"))
            out.add_line(OutputLine("info", "Läuft unabhängig von den anderen Sessions. Oben per Klick "
                                            "wechseln, × schliesst."))
        if not self.registry.commands:
            out.add_line(OutputLine("warn", "Keine Befehle geladen – siehe Tab „Plugins“."))
        self._update_detail(session)

    async def action_new_session(self) -> None:
        sessions = self.sessions()
        if len(sessions) >= MAX_SESSIONS:
            self.notify(f"Höchstens {MAX_SESSIONS} Sessions gleichzeitig.", severity="warning")
            self._ach("session.limit", count=len(sessions))
            return
        view = await self._open_session()
        await self.switch_session(view.number)
        self._ach("session.new", count=lambda: len(self.sessions()))

    async def _open_session(self) -> SessionView:
        """Neue Session im Hintergrund (Aufrufer prüft :data:`MAX_SESSIONS`)."""
        self._session_counter += 1
        view = SessionView(self._session_counter, self._mascot(), animations=self.config.animations)
        view.display = False
        await self._q("#sessions", ContentSwitcher).mount(view)
        self._init_session(view)
        log.info("Neue Session %d", view.number)
        return view

    async def switch_session(self, number: int) -> None:
        switcher = self._q("#sessions", ContentSwitcher)
        try:
            view = switcher.query_one(f"#session-{number}", SessionView)
        except NoMatches:
            return
        changed = switcher.current != view.id
        switcher.current = view.id
        if changed:
            self._ach("session.switch", outcome=view.outcome)
        if changed and view.outcome:
            self._ach("session.outcome_seen", outcome=view.outcome)
        view.outcome = None
        self._q(TopBar).set_status(view.status, busy=view.status_busy)
        view.query_one(CommandMenu).focus()
        self.refresh_bindings()
        await self._sync_session_bar()

    async def _sync_session_bar(self) -> None:
        session = self._active_session()
        await self._q(SessionBar).show_sessions(self.sessions(), session.number if session else 0)
        self._sync_terminal_title()  # eine geschlossene Session zählt nicht mehr

    def _session_position(self, session: SessionView) -> int:
        return next((i for i, s in enumerate(self.sessions(), 1) if s is session), 0)

    async def action_next_session(self) -> None:
        await self._step_session(+1)

    async def action_previous_session(self) -> None:
        await self._step_session(-1)

    async def _step_session(self, delta: int) -> None:
        """Zur nächsten (+1) bzw. vorherigen (-1) Session, am Ende wieder von vorne."""
        sessions = self.sessions()
        if len(sessions) > 1:
            i = sessions.index(self.session)
            await self.switch_session(sessions[(i + delta) % len(sessions)].number)

    def action_close_session(self, number: int | None = None) -> None:
        sessions = self.sessions()
        if len(sessions) < 2:
            self.notify("Die letzte Session bleibt offen. Ctrl+Q beendet cremetui.", severity="warning")
            return
        target = next((s for s in sessions if s.number == (number or self.session.number)), None)
        if target is not None:
            self._close_flow(target)

    @work(group="sessions", exit_on_error=False)
    async def _close_flow(self, session: SessionView) -> None:
        try:
            if session.busy:
                question = f"In dieser Session läuft noch „{session.title}“. Abbrechen und Session schliessen?"
                if not await self.push_screen_wait(ConfirmDialog("Session schliessen?", question)):
                    return
                if session.busy and session.worker is not None:
                    session.worker.cancel()
            sessions = self.sessions()
            if session not in sessions or len(sessions) < 2:
                return
            was_active = session is self._active_session()
            i = sessions.index(session)
            session.closing = True
            busy = session.busy
            await session.remove()
            log.info("Session %d geschlossen", session.number)
            self._ach("session.close", busy=busy, count=lambda: len(self.sessions()))
            rest = self.sessions()
            if was_active:
                await self.switch_session(rest[min(i, len(rest) - 1)].number)
            else:
                await self._sync_session_bar()
        except Exception:  # noqa: BLE001
            log.exception("Session konnte nicht geschlossen werden")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    async def on_session_bar_selected(self, message: SessionBar.Selected) -> None:
        await self.switch_session(message.number)

    def on_session_bar_close_requested(self, message: SessionBar.CloseRequested) -> None:
        self.action_close_session(message.number)

    def _set_status(self, session: SessionView, text: str, busy: bool = False) -> None:
        """Statuszeile einer Session; sichtbar nur, wenn sie gerade aktiv ist."""
        session.status, session.status_busy = text, busy
        if session is self._active_session():
            self._q(TopBar).set_status(text, busy=busy)
        self._sync_terminal_title()

    def _write_terminal(self, data: str) -> None:
        if self._driver is not None:
            self._driver.write(data)

    def _sync_terminal_title(self) -> None:
        """Terminal-Tab: Anzeige neben „cremetui“, solange in irgendeiner Session etwas läuft."""
        try:
            self._terminal_title.show(any(s.busy and s.status_busy for s in self.sessions()))
        except Exception:  # noqa: BLE001 – reine Zierde; beim Beenden fehlen evtl. schon Widgets
            log.debug("Terminal-Titel nicht gesetzt", exc_info=True)

    @property
    def appearance(self):
        """Darstellungs-Einstellungen (Zufalls-Theme) – Pseudo-Plugin für den Einstellungs-Dialog."""
        return appearance_settings(lambda: self.registry)

    def appearance_values(self) -> dict[str, Any]:
        return appearance_values(self.registry.store.get(APPEARANCE_ID))

    def agent_values(self) -> dict[str, Any]:
        """Gemeinsame Agent-Einstellungen (Ctrl+P → „Einstellungen: Coding-Agents“)."""
        return agents.agent_values(self.registry.store.get(agents.AGENTS_ID))

    def ai_values(self) -> dict[str, Any]:
        """KI-Einstellungen (Ctrl+P → „Einstellungen: KI-Funktionen“)."""
        return ai.ai_values(self.registry.store.get(ai.AI_ID))

    def _initial_theme(self) -> str:
        self._theme_note: tuple[str, str] | None = None
        values = self.appearance_values()
        if values["random_theme"]:
            spec = pick_random(list(self.registry.themes.values()),
                               values["random_variants"], values["random_exclude"])
            if spec is not None:
                log.info("Zufalls-Theme: %s", spec.name)
                self._theme_note = (f"Zufalls-Theme heute: {spec.label}", "information")
                return spec.name
            self._theme_note = ("Zufalls-Theme: keine passende Variante – alle ausgeschlossen? "
                                "Ctrl+P → „Einstellungen: Darstellung“.", "warning")
        for candidate in (self.state.get("theme"), self.config.theme, "faultier"):
            if candidate and candidate in self.registry.themes:
                return candidate
        return next(iter(self.registry.themes), "textual-dark")

    def compose(self) -> ComposeResult:
        anim = self.config.animations
        yield TopBar(animations=anim)
        yield SessionBar(animations=anim)
        with ContentSwitcher(id="sessions", initial="session-1"):
            yield SessionView(1, self._mascot(), animations=anim)
        yield Footer()

    def on_mount(self) -> None:
        self.history = [RunRecord.from_json(r) for r in load_history(200)]
        self._init_session(self.session)
        self._q(CommandMenu).focus()
        self.theme_changed_signal.subscribe(self, self._on_theme_changed)
        spec = self.registry.themes.get(self.theme)
        self._ach("app.start", theme=self.theme, family=spec.family if spec else None,
                  variant=spec.variant if spec else None,
                  random=bool(self._theme_note and self._theme_note[1] == "information"),
                  theme_count=len(self.registry.themes),
                  family_count=lambda: len({s.family for s in self.registry.themes.values()}),
                  command_count=len(self.registry.commands), plugin_count=len(self.registry.plugins),
                  plugin_errors=len(self.registry.errors), version=__version__)
        if self.config.update_check:
            self._check_updates()
        self._tick_ai_status()
        self.set_interval(ai.AiClient.CHECK_INTERVAL, self._tick_ai_status)
        self.set_interval(SCHEDULE_INTERVAL, self._check_schedule)
        try:
            self._terminal_title.start()
        except Exception:  # noqa: BLE001
            log.debug("Terminal-Titel nicht gesetzt", exc_info=True)
        log.info("cremetui %s gestartet (%d Plugins, %d Befehle)",
                 __version__, len(self.registry.plugins), len(self.registry.commands))
        if self.config.splash:
            spec = self.registry.themes.get(self.theme)
            self.push_screen(BootScreen(self.registry, spec.label if spec else self.theme),
                             callback=lambda _: self._startup_notices())
        else:
            self._startup_notices()

    def _startup_notices(self) -> None:
        """Hinweise beim Start – nach dem Startbildschirm, damit sie nicht dahinter verschwinden."""
        self._q(CommandMenu).focus()
        self._fire_start_triggers()
        if self.triggers.error:
            self.notify(self.triggers.error, title="Trigger", severity="error", timeout=12, markup=False)
        if self.config.error:
            self.notify(self.config.error, title="Konfiguration", severity="error", timeout=12)
        if self._theme_note:
            self.notify(self._theme_note[0], severity=self._theme_note[1], timeout=5)  # type: ignore[arg-type]
        if self.registry.errors:
            self.notify(f"{len(self.registry.errors)} Problem(e) beim Laden – siehe Tab „Plugins“.",
                        title="Plugins", severity="warning", timeout=10)

    MASCOT_MIN_HEIGHT = 34  # darunter haben die Befehle Vorrang vor dem Maskottchen

    def on_resize(self, event: events.Resize) -> None:
        self._ach("resize", width=event.size.width, height=event.size.height)
        for session in self.sessions():
            try:
                session.query_one(MascotView).display = event.size.height >= self.MASCOT_MIN_HEIGHT
            except NoMatches:
                pass

    def _mascot(self):
        spec = self.registry.themes.get(self.theme)
        if spec and spec.mascot:
            return spec.mascot
        return next((s.mascot for s in self.registry.themes.values() if s.mascot), None)

    # ------------------------------------------------------------------ Theme

    def apply_theme(self, name: str) -> None:
        if name not in self.available_themes:
            self.notify(f"Unbekanntes Theme: {name}", severity="error")
            return
        self.theme = name
        self.state["theme"] = name
        _save_state(self.state)

    def _on_theme_changed(self, theme) -> None:
        spec = self.registry.themes.get(getattr(theme, "name", ""))
        self._ach("theme.change", theme=getattr(theme, "name", None), family=spec.family if spec else None,
                  variant=spec.variant if spec else None)
        try:
            if not self._q("#detail").is_mounted:
                return
        except NoMatches:
            return
        for session in self.sessions():
            session.mascot = self._mascot()
            session.query_one(MascotView).set_mascot(session.mascot)
            session.query_one(OutputView).rerender()
            session.query_one(TrophyCase).refresh_view()
            self._populate(session)  # Update-Eintrag und KI-Abzeichen sind in Theme-Farben gefärbt
            self._update_detail(session)
        self._q(TopBar).refresh_theme()
        self._q(SessionBar).relabel()

    def action_pick_theme(self) -> None:
        self.action_command_palette()
        # Palette mit Theme-Filter vorbelegen
        self.call_after_refresh(self._prefill_palette, "Theme: ")

    def _prefill_palette(self, text: str) -> None:
        from textual.command import CommandInput

        try:
            box = self.screen.query_one(CommandInput)
            box.value = text
            box.cursor_position = len(text)
        except Exception:  # noqa: BLE001 – Palette nicht offen: egal
            pass

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        yield SystemCommand("Hilfe", "Alle Befehle, Tastenkürzel und Pfade anzeigen (F1)", self.action_help)
        yield SystemCommand("Ausgabe leeren", "Leert die Ausgabe-Ansicht (Ctrl+L)", self.action_clear_output)
        yield SystemCommand("Neue Session", "Weitere Session öffnen, z.B. während ein langer Befehl läuft "
                                            "(Ctrl+N)", self.action_new_session)
        yield SystemCommand("Achievements zurücksetzen", "Löscht alle erhaltenen Achievements und ihre "
                                                       "Zähler (mit Sicherheitsabfrage)",
                            self.action_reset_achievements)
        yield SystemCommand("Trigger anzeigen", "Aktionen nach Zeitplan oder beim Starten/Beenden von cremetui "
                                                "ausführen (Tab „Trigger“)", self.action_triggers)
        yield SystemCommand("Meldungen anzeigen", "Eingeschaltete Benachrichtigungen des Betriebssystems prüfen "
                                                  "(Tab „Meldungen“)", self.action_notifications)
        # KI-Funktionen stehen mit Abzeichen in der Palette (ui/palette.py: AiProvider)
        if self._achievements_on:
            yield SystemCommand("Achievements anzeigen", "Erreichte Achievements und Tipps für die übrigen "
                                                         "(Tab „Achievements“, F wechselt den Filter)",
                                self.action_trophies)
        if len(self.sessions()) > 1:
            yield SystemCommand("Nächste Session", "Zur nächsten offenen Session wechseln (Ctrl+→)",
                                self.action_next_session)
            yield SystemCommand("Vorherige Session", "Zur vorherigen offenen Session wechseln (Ctrl+←)",
                                self.action_previous_session)
            yield SystemCommand("Session schliessen", "Schliesst die aktuelle Session (bricht einen "
                                                      "laufenden Befehl nach Rückfrage ab)",
                                self.action_close_session)
        yield SystemCommand("Beenden", "cremetui beenden (Ctrl+Q)", self.action_quit)

    # ------------------------------------------------------------------ Update

    @work(exclusive=True, group="update", exit_on_error=False)
    async def _check_updates(self) -> None:
        """Hintergrund-Prüfung von cremetui (origin/main) und den Git-Repos im Plugin-Ordner.

        Gibt es Neues, erscheint „cremetui aktualisieren“ bzw. „Plugins aktualisieren“ zuoberst.
        """
        try:
            repo = updater.find_repo()
            info, (plugins, _problems) = await asyncio.gather(
                updater.check(repo) if repo else _none(), updater.check_plugins())
            if info is None and not plugins:
                return
            cmd = self._offer_update(info, plugins)
            n = len(info.commits if info else []) + sum(len(u.commits) for u in plugins)
            self._ach("update.offered", commits=n)
            self.notify(f"{n} neue Änderung{'en' if n != 1 else ''} – oben in der Liste „{cmd.title}“.",
                        title="Update verfügbar", timeout=8)
        except Exception:  # noqa: BLE001 – Update-Prüfung ist nie ein Grund für Fehler
            log.exception("Update-Prüfung fehlgeschlagen")

    def _offer_update(self, info: updater.UpdateInfo | None,
                      plugins: list[updater.PluginRepoUpdate] | None = None) -> Command:
        """Update-Eintrag zuoberst in allen Befehlslisten und in Ctrl+P anbieten."""
        if self._update is not None:
            self.registry.commands.pop(self._update.full_id, None)
        self._update = cmd = updater.make_command(info, plugins)
        self.registry.commands[cmd.full_id] = cmd
        for session in self.sessions():
            self._populate(session)
            self._update_detail(session)
        return cmd

    async def _updates_for_plugin(self) -> UpdateStatus:
        """``ctx.check_for_updates()``: manuelle Prüfung, z.B. über „Nach Updates prüfen“."""
        (info, status), (plugins, problems) = await asyncio.gather(
            updater.check_status(updater.find_repo()), updater.check_plugins())
        if info is not None or plugins:
            self._offer_update(info, plugins)
        return updater.plugin_status(status, plugins, problems)

    async def _after_update(self) -> None:
        """Nach erfolgreichem Update: Eintrag entfernen und Neustart anbieten (im Worker)."""
        if self._update is not None:
            self.registry.commands.pop(self._update.full_id, None)
            self._update = None
            for session in self.sessions():
                self._populate(session)
        if await self.push_screen_wait(ConfirmDialog(
                "Neu starten?", "Das Update ist da. Die Änderungen wirken erst nach einem "
                                "Neustart. Jetzt neu starten?")):
            log.info("Neustart nach Update")
            self._leave(updater.RESTART_CODE)
        else:
            self._q(TopBar).set_status("Aktualisiert – Neustart beim nächsten Öffnen")

    async def _restart(self, session: SessionView) -> None:
        """Neustart auf Wunsch eines Befehls (im Worker). Fragt nach, wenn anderswo noch etwas läuft."""
        busy = [s.title for s in self.sessions() if s.busy and s is not session]
        busy += [f"{self._command_title(t.command)} (wartet)" for t in self._trigger_queue]
        if busy and not await self.push_screen_wait(ConfirmDialog(
                "Trotzdem neu starten?", f"In anderen Sessions läuft noch etwas: {', '.join(busy)}. "
                                         "Ein Neustart bricht das ab.")):
            self._set_status(session, "Neustart abgebrochen")
            return
        log.info("Neustart auf Wunsch")
        self._ach("app.restart")
        self._leave(updater.RESTART_CODE)

    # ------------------------------------------------------------------ Auswahl & Details

    @on(OptionList.OptionHighlighted, "#commands")
    def _on_highlight(self, _event) -> None:
        try:
            self._update_detail()
        except NoMatches:  # z.B. während des Beendens
            pass

    @on(OptionList.OptionSelected, "#commands")
    def _on_select(self, event: OptionList.OptionSelected) -> None:
        data = event.option.id or ""
        if data and not data.startswith("plugin:"):
            self.request_run(data)

    @on(Button.Pressed, "#run-button")
    def _on_run_button(self) -> None:
        self._q(CommandMenu).focus()
        self.action_run_selected()

    def _selected_id(self) -> str | None:
        return self._q(CommandMenu).selected_id

    def _populate(self, session: SessionView) -> None:
        """Befehlsliste einer Session aufbauen: Update, KI-Funktionen (falls an), Plugins."""
        items = [(f"ai:{key}", title) for key, title, _help, _action in self.ai_functions()]
        session.query_one(CommandMenu).populate(self.registry, self._update, ai=items)

    def ai_functions(self) -> list[tuple[str, str, str, Any]]:
        """Eingeschaltete KI-Funktionen als (Schlüssel, Titel, Beschreibung, Aktion) – für die
        Befehlsliste links und Ctrl+P. „Als Befehl verstehen“ gibt es nur in Ctrl+P.
        Ist die KI aus, bleibt nur „Aktivieren …“: auffindbar, aber unaufdringlich."""
        if not self.ai.enabled:
            return [("enable", "Aktivieren …", "Optionale KI, nur lesend und beratend (z.B. Fehler erklären, "
                     "Befehle in Alltagssprache). Öffnet die KI-Einstellungen mit eingeschaltetem Hauptschalter; "
                     "aktiv wird erst, was du speicherst.", self.action_ai_enable)]
        items = []
        if self.ai.feature_on("explain"):
            items.append(("explain", "Letzten Fehler erklären", "Die KI erklärt den letzten fehlgeschlagenen "
                          "Lauf anhand von Ausgabe und Log. Nur ein Vorschlag, nichts wird ausgeführt.",
                          self.action_ai_explain))
        if self.ai.feature_on("history"):
            items.append(("history", "Verlauf auswerten", "Die KI sucht Muster in den letzten Läufen (Fehler, "
                          "Dauer, Häufigkeit). Ändert nichts.", self.action_ai_history))
        if self.ai.enabled:
            items.append(("check", "Backends prüfen", "Zeigt, welche KI-Backends erreichbar sind und welche "
                          "Modelle sie melden. Ändert nichts.", self.action_ai_check))
        return items

    def _update_detail(self, session: SessionView | None = None) -> None:
        session = session or self.session
        self._refresh_triggers(session)
        self._refresh_notify_rules(session)
        detail = session.query_one("#detail", Static)
        sel = session.query_one(CommandMenu).selected_id
        session.runnable = bool(sel) and not sel.startswith("plugin:")
        if not sel:
            detail.update("[$text-muted]Kein Befehl ausgewählt.[/]")
            return
        if sel == CommandMenu.AI_HEADER_ID or sel.startswith("ai:"):
            esc = lambda t: str(t).replace("[", r"\[")  # noqa: E731
            item = next((f for f in self.ai_functions() if f"ai:{f[0]}" == sel), None)
            head = (f"[b $accent]✦ KI · {esc(item[1])}[/]\n{esc(item[2])}" if item else
                    "[b $accent]✦ KI-Funktionen[/]\nOptionale KI, nur lesend und beratend: Antworten werden "
                    "angezeigt, nie ausgeführt.")
            if item and item[0] == "enable":
                hint = "Enter ⏎ Einstellungen öffnen"
            elif item:
                hint = "Enter ⏎ ausführen  ·  Ctrl+E Einstellungen (Backends, Modelle)"
            else:
                hint = "Ctrl+E Einstellungen (Backends, Modelle)"
            detail.update(f"{head}\n[$text-muted]{hint}[/]")
            return
        if sel.startswith("plugin:"):
            loaded = self.registry.plugins.get(sel.removeprefix("plugin:"))
            if loaded:
                p = loaded.plugin
                extra = ""
                if p.settings:
                    state = "[$warning]noch nicht eingerichtet[/]" if self.registry.needs_setup(p.id) else "eingerichtet"
                    extra = f"  ·  Einstellungen: {state} (Ctrl+E)"
                detail.update(f"[b $accent]{p.icon} {p.name}[/]  [$text-muted]v{p.version} · {loaded.source}[/]\n"
                              f"{p.description}\n[$text-muted]{len(p.commands)} Befehle{extra}[/]")
            return
        cmd = self.registry.commands.get(sel)
        if cmd:
            detail.update(self._describe(cmd))

    def _describe(self, cmd: Command) -> str:
        esc = lambda s: str(s).replace("[", r"\[")  # noqa: E731
        lines = [f"[b $accent]{esc(cmd.title)}[/]  [$text-muted]{cmd.full_id}[/]", esc(cmd.description)]
        meta = []
        key = self.registry.key_for(cmd.full_id)
        if key:
            meta.append(f"Taste: [b]{key.upper()}[/]")
        if cmd.params:
            meta.append("Parameter: " + ", ".join(esc(p.label) for p in cmd.params))
        if active := [t for t in self.triggers.all() if t.command == cmd.full_id and t.enabled]:
            meta.append(f"◷ {active[0].describe() if len(active) == 1 else f'{len(active)} Trigger'}")
        if meta:
            lines.append("[$text-muted]" + "  ·  ".join(meta) + "[/]")
        if cmd.confirm:
            lines.append("[$warning]▲ Mit Sicherheitsabfrage[/]")
        hint = "Enter ⏎ ausführen"
        if cmd.plugin and cmd.plugin.settings:
            hint += "  ·  Ctrl+E Einstellungen"
            if self.registry.needs_setup(cmd.plugin.id):
                hint += "  ·  [$warning]Erstkonfiguration beim ersten Start[/]"
        lines.append(f"[$text-muted]{hint}[/]")
        return "\n".join(lines)

    # ------------------------------------------------------------------ Ausführen

    def action_run_selected(self) -> None:
        sel = self._selected_id()
        if sel and not sel.startswith("plugin:"):
            self.request_run(sel)

    def request_run(self, full_id: str, prefill: dict[str, Any] | None = None, note: str | None = None) -> None:
        """Befehl starten. ``prefill``/``note``: Vorschlag (z.B. der KI), der im Dialog bestätigt wird."""
        if full_id.startswith("ai:"):  # KI-Funktion aus der Befehlsliste
            item = next((f for f in self.ai_functions() if f"ai:{f[0]}" == full_id), None)
            if item is not None:
                item[3]()
            return
        cmd = self.registry.commands.get(full_id)
        if cmd is None:
            self.notify(f"Unbekannter Befehl: {full_id}", severity="error")
            return
        session = self.session
        if session.busy:
            self.notify("In dieser Session läuft bereits ein Befehl. Esc bricht ihn ab, "
                        "Ctrl+N öffnet eine neue Session.", severity="warning")
            self._ach("run.blocked", command=full_id)
            return
        self._ach("run.request", command=full_id)
        session.busy = True
        session.worker = self._run_flow(cmd, session, prefill, note)

    async def _ask_before_run(self, cmd: Command, session: SessionView, prefill: dict[str, Any] | None,
                              note: str | None) -> dict[str, Any] | None:
        """Erstkonfiguration, Parameter und Sicherheitsabfrage (im Worker). ``None`` = abgebrochen."""
        assert cmd.plugin is not None
        if self.registry.needs_setup(cmd.plugin.id):
            if not await self._edit_settings(cmd.plugin.id, first_run=True):
                self.notify("Ohne Einstellungen kann der Befehl nicht starten.", severity="warning")
                self._ach("dialog.cancel", what="setup", command=cmd.full_id)
                return None
        config = self.registry.config_for(cmd)
        params: dict[str, Any] = {}
        if cmd.params:
            choices, choice_errors = {}, {}
            if any(p.kind in ("choice", "multi") for p in cmd.params):
                # choices-Funktionen dürfen langsam sein (z.B. Programme fragen) → im Thread
                self._set_status(session, f"{cmd.title}: Auswahl wird geladen …", busy=True)
                choices, choice_errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
                self._set_status(session, "")
            # Vorschlag (KI): Plugin vor dem Titel, damit klar ist, welches Werkzeug gemeint ist
            title = f"{cmd.plugin.icon} {cmd.plugin.name} · {cmd.title}" if note else None
            result = await self.push_screen_wait(ParamDialog(cmd, config, choices, choice_errors,
                                                             prefill=prefill, note=note, title=title))
            if result is None:
                self._ach("dialog.cancel", what="param", command=cmd.full_id)
                return None
            params = result
        elif note and not await self.push_screen_wait(ConfirmDialog(
                f"{cmd.plugin.icon} {cmd.plugin.name} · {cmd.title}", f"{note}\n\nJetzt ausführen?")):
            # Vorschlag ohne Parameter: nie ungefragt starten
            self._ach("dialog.cancel", what="suggestion", command=cmd.full_id)
            return None
        if cmd.confirm and not await self.push_screen_wait(ConfirmDialog(cmd.title, cmd.confirm)):
            self._ach("dialog.cancel", what="confirm", command=cmd.full_id)
            return None
        if cmd.confirm:
            self._ach("confirm.yes", command=cmd.full_id)
        return params

    @work(exclusive=False, group="command", exit_on_error=False)
    async def _run_flow(self, cmd: Command, session: SessionView, prefill: dict[str, Any] | None = None,
                        note: str | None = None, trigger: schedule.Trigger | None = None) -> None:
        """Ablauf eines Befehls. Mit ``trigger`` unbeaufsichtigt, ``note`` ist dann der Auslöser."""
        mascot = session.query_one(MascotView)
        status = lambda text, busy=False: self._set_status(session, text, busy)  # noqa: E731
        try:
            assert cmd.plugin is not None
            if trigger is not None:  # läuft unbeaufsichtigt: keine Dialoge
                cmd, params = await self._prepare_trigger(cmd, trigger)
            else:
                asked = await self._ask_before_run(cmd, session, prefill, note)
                if asked is None:
                    return
                params = asked
            config = self.registry.config_for(cmd)

            self.refresh_bindings()
            out = session.query_one(OutputView)
            if trigger is None or session is not self._active_session():
                session.query_one(TabbedContent).active = "tab-output"  # beim Lesen nicht dazwischenfunken
            out.add_rule(cmd.title, datetime.now())
            if trigger is None:
                session.title = cmd.title
            else:
                out.add_line(OutputLine("info", f"◷ Trigger: {note}"))
            mascot.set_state("working")
            status(f"{cmd.title} läuft …  (Esc bricht ab)", busy=True)
            if trigger is None:
                self._ach("run.start", command=cmd.full_id, plugin=cmd.plugin.id, params=len(params),
                          busy=lambda: sum(1 for s in self.sessions() if s.busy))
            self._q(SessionBar).relabel()

            restarts: list[bool] = []  # Wunsch über ctx.request_restart()
            record = await execute(
                cmd, params, config, lambda _r, line: out.add_line(line), self._copy_for_plugin,
                self._updates_for_plugin, self.agent_launcher, self.ai_access,
                lambda: restarts.append(True), self._notifier_for(cmd),
            )
            source = "" if trigger is None else "hand" if note == BY_HAND else trigger.kind
            self._finish(record, session, triggered=source)
            if record.command_id == updater.UPDATE_ID and record.status == "ok":
                await self._after_update()
            elif restarts and record.status == "ok":
                if trigger is not None and trigger.kind != schedule.CRON:
                    # sonst startete cremetui endlos neu (Start) bzw. liesse sich nicht beenden
                    self._ach("trigger.loop", source=trigger.kind)
                    out.add_line(OutputLine("warn", "Neustart ausgelassen: Der Trigger hängt selbst am "
                                                    "Starten oder Beenden von cremetui."))
                else:
                    await self._restart(session)
        except Exception:  # noqa: BLE001 – UI-Ablauf darf die App nie beenden
            log.exception("Fehler im Ausführungsablauf von %s", cmd.full_id)
            self.notify("Interner Fehler – Details in creme.log", severity="error")
            if not session.closing:
                mascot.set_state("error")
                status("interner Fehler")
        finally:
            session.busy = False
            session.worker = None
            self.refresh_bindings()
            self._sync_terminal_title()
            if not session.closing:
                try:
                    self._q(SessionBar).relabel()
                except NoMatches:  # beim Beenden
                    pass

    async def _copy_for_plugin(self, text: str) -> bool:
        """Zwischenablage für ``ctx.copy_to_clipboard``: Systemprogramm, sonst OSC 52."""
        if await clipboard.copy_native(text):
            self._ach("clipboard.copy", ok=True, size=len(text))
            return True
        if not clipboard.osc52_supported():
            self._ach("clipboard.copy", ok=False, size=len(text))
            return False
        self.copy_to_clipboard(text)
        self._ach("clipboard.copy", ok=True, size=len(text))
        return True

    async def _edit_settings(self, plugin_id: str, first_run: bool = False) -> bool:
        """Zeigt den Einstellungs-Dialog (muss in einem Worker laufen). True = gespeichert."""
        loaded = self.registry.plugins[plugin_id]
        values = await self.push_screen_wait(SettingsDialog(loaded.plugin, loaded.config, first_run))
        if values is None:
            return False
        try:
            self.registry.update_settings(plugin_id, values)
        except OSError as exc:
            log.exception("Einstellungen nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
            return False
        self.notify(f"Einstellungen für {loaded.plugin.name} gespeichert.", timeout=3)
        self._ach("settings.save", plugin=plugin_id, first_run=first_run)
        for session in self.sessions():
            self._update_detail(session)
        self._refresh_plugins_info()
        return True

    async def _edit_appearance(self) -> bool:
        values = await self.push_screen_wait(SettingsDialog(self.appearance, self.appearance_values()))
        if values is None:
            return False
        try:
            self.registry.store.set(APPEARANCE_ID, values)
        except OSError as exc:
            log.exception("Darstellung nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
            return False
        hint = " Das Zufalls-Theme wirkt ab dem nächsten Start." if values.get("random_theme") else ""
        self.notify(f"Darstellung gespeichert.{hint}", timeout=4)
        self._apply_achievements_visibility()
        self._ach("appearance.save", random=bool(values.get("random_theme")),
                  achievements=bool(values.get("achievements", True)))
        return True

    async def _edit_agents(self) -> bool:
        values = await self.push_screen_wait(SettingsDialog(agents.agent_settings(), self.agent_values()))
        if values is None:
            return False
        try:
            self.registry.store.set(agents.AGENTS_ID, agents.agent_values(values))
        except OSError as exc:
            log.exception("Agent-Einstellungen nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
            return False
        self.notify("Einstellungen für Coding-Agents gespeichert.", timeout=3)
        self._ach("settings.save", plugin=agents.AGENTS_ID, first_run=False)
        return True

    async def _edit_notifications(self, only: str | None = None) -> bool:
        """Einstellungs-Dialog. ``only``: vorgefiltert auf diesen Befehl."""
        store = self.registry.store
        saved = notifications.load_rules(store.get(notifications.NOTIFY_ID))

        async def test(sticky: bool) -> str | None:
            return await asyncio.to_thread(notifications.try_send, "cremetui – Test",
                                           "So sehen Benachrichtigungen aus.", "ok", sticky)

        values = await self.push_screen_wait(NotifyDialog(
            (loaded.plugin for loaded in self.registry.plugins.values()), saved, test,
            only or self._selected_id(), filter_text=only or ""))
        if values is None:
            return False
        try:
            # Regeln gerade nicht geladener Plugins (deaktiviert, fehlerhaft) bleiben erhalten
            store.set(notifications.NOTIFY_ID, notifications.dump_rules({**saved, **values}))
        except OSError as exc:
            log.exception("Benachrichtigungen nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
            return False
        self._notify_failed = False
        self._refresh_notify_rules()
        self.notify("Einstellungen für Benachrichtigungen gespeichert.", timeout=3)
        self._ach("settings.save", plugin=notifications.NOTIFY_ID, first_run=False)
        self._ach("notify.save", everything=bool(values) and all(len(r.on) == len(notifications.EVENTS)
                                                                 for r in values.values()))
        return True

    async def _edit_ai(self, enable: bool = False) -> bool:
        current = self.ai_values()
        if enable:  # „Aktivieren …“: Hauptschalter vorbelegt, gespeichert wird erst mit Ctrl+S
            current["enabled"] = True
        values = await self.push_screen_wait(SettingsDialog(ai.ai_settings(), current))
        if values is None:
            return False
        try:
            self.registry.store.set(ai.AI_ID, ai.ai_values(values))
        except OSError as exc:
            log.exception("KI-Einstellungen nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
            return False
        self.notify("Einstellungen für KI-Funktionen gespeichert.", timeout=3)
        self._ach("settings.save", plugin=ai.AI_ID, first_run=False)
        self.ai.forget()
        self._ai_known = False
        self._tick_ai_status()
        for session in self.sessions():  # KI-Abschnitt der Befehlsliste ein-/ausblenden
            self._populate(session)
            self._update_detail(session)
        return True

    def action_ai_enable(self) -> None:
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._ai_enable_flow()

    @work(exclusive=True, group="settings", exit_on_error=False)
    async def _ai_enable_flow(self) -> None:
        try:
            await self._edit_ai(enable=True)
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Einstellungs-Dialog")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def action_ai_settings(self) -> None:
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._settings_flow(ai.AI_ID)

    def on_top_bar_ai_clicked(self, _message: TopBar.AiClicked) -> None:
        self.action_ai_settings()

    def action_appearance(self) -> None:
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._settings_flow(APPEARANCE_ID)

    def action_agent_settings(self) -> None:
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._settings_flow(agents.AGENTS_ID)

    def action_notification_settings(self) -> None:
        # Auch während eines Laufs erlaubt: Gerade dann möchte man die Meldung einschalten
        self._settings_flow(notifications.NOTIFY_ID)

    def on_notify_panel_requested(self, message: NotifyPanel.Requested) -> None:
        self._settings_flow(notifications.NOTIFY_ID, message.command_id)

    def action_notifications(self) -> None:
        self._q(TabbedContent).active = "tab-notifications"
        self._q("#notifications-table").focus()

    def _refresh_notify_rules(self, session: SessionView | None = None) -> None:
        """Benachrichtigungen anzeigen (einer oder aller Sessions): Tab, Beschriftung und ♪ in der Befehlsliste."""
        rules = notifications.load_rules(self.registry.store.get(notifications.NOTIFY_ID))
        active = {command_id for command_id, rule in rules.items() if rule.active}
        plugins = sorted((l.plugin for l in self.registry.plugins.values()), key=lambda p: (p.name.casefold(), p.id))
        commands = [c.full_id for p in plugins for c in p.commands]  # Reihenfolge wie in der Befehlsliste
        for view in [session] if session else self.sessions():
            menu = view.query_one(CommandMenu)
            menu.mark_notifying(active)
            chosen = menu.selected_id
            tab = view.query_one("#tabs", TabbedContent).get_tab("tab-notifications")
            label = "Meldungen ♪" if chosen in active else "Meldungen"
            if tab.label_text != label:
                tab.label = label  # type: ignore[assignment]
            view.query_one(NotifyPanel).show(
                [(c, self._command_title(c), rules.get(c, notifications.OFF)) for c in commands
                 if c in active or c == chosen], chosen)

    def action_settings(self, plugin_id: str | None = None) -> None:
        if plugin_id is None:
            sel = self._selected_id() or ""
            if sel == CommandMenu.AI_HEADER_ID or sel.startswith("ai:"):
                self.action_ai_settings()
                return
            if sel.startswith("plugin:"):
                plugin_id = sel.removeprefix("plugin:")
            elif sel in self.registry.commands:
                plugin_id = self.registry.commands[sel].plugin.id  # type: ignore[union-attr]
        loaded = self.registry.plugins.get(plugin_id or "")
        if loaded is None or not loaded.plugin.settings:
            self.notify("Dieses Plugin hat keine Einstellungen. Ctrl+P → „Einstellungen“ zeigt alle.",
                        severity="warning")
            return
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._settings_flow(loaded.plugin.id)

    @work(exclusive=True, group="settings", exit_on_error=False)
    async def _settings_flow(self, plugin_id: str, only: str | None = None) -> None:
        try:
            if plugin_id == APPEARANCE_ID:
                await self._edit_appearance()
            elif plugin_id == agents.AGENTS_ID:
                await self._edit_agents()
            elif plugin_id == ai.AI_ID:
                await self._edit_ai()
            elif plugin_id == notifications.NOTIFY_ID:
                await self._edit_notifications(only)
            else:
                await self._edit_settings(plugin_id)
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Einstellungs-Dialog")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def _notify_system(self, record: RunRecord) -> None:
        """Benachrichtigung des Betriebssystems, falls für diesen Befehl eingeschaltet. Wirft nie."""
        try:
            kind = notifications.outcome(record)
            rules = notifications.load_rules(self.registry.store.get(notifications.NOTIFY_ID))
            rule = rules.get(record.command_id, notifications.OFF)
            if kind is None or kind not in rule.on:
                return
            loaded = self.registry.plugins.get(record.command_id.split(".")[0])
            title, body = notifications.message_for(record, kind, loaded.plugin.name if loaded else "cremetui")
            # Direkt im Thread-Pool statt in einem Worker: So geht die Meldung auch dann noch hinaus,
            # wenn cremetui gleich danach beendet wird (z.B. „cremetui neu starten“).
            future = asyncio.get_running_loop().run_in_executor(
                None, notifications.try_send, title, body, kind, rule.sticky)
            future.add_done_callback(lambda done: self._after_notify(done, rule.sticky))
        except Exception:  # noqa: BLE001 – darf den Ablauf nie stören
            log.exception("Benachrichtigung fehlgeschlagen")

    def _notifier_for(self, cmd: Command) -> Notifier:
        """``ctx.notify``: Meldung des Plugins, nur wenn der Nutzer sie für diesen Befehl einschaltet."""
        async def notifier(text: str, title: str, kind: str) -> bool:
            # Regel bei jeder Meldung neu lesen: Umschalten wirkt auch während eines langen Laufs
            rules = notifications.load_rules(self.registry.store.get(notifications.NOTIFY_ID))
            rule = rules.get(cmd.full_id, notifications.OFF)
            if not rule.plugin:
                return False
            title, body = notifications.plugin_message(text, title, kind, cmd.plugin.name if cmd.plugin else "cremetui")
            error = await asyncio.to_thread(notifications.try_send, title, body,
                                            "ok" if kind == "info" else kind, rule.sticky)
            self._report_notification(error, rule.sticky)
            return error is None
        return notifier

    def _after_notify(self, future: asyncio.Future[str | None], sticky: bool) -> None:
        if not future.cancelled():
            self._report_notification(future.result(), sticky)

    def _report_notification(self, error: str | None, sticky: bool) -> None:
        if error is None:
            self._ach("notify.sent", sticky=sticky)
        if error and not self._notify_failed and self.is_running:
            self._notify_failed = True
            self.notify(error, title="Benachrichtigung nicht angezeigt", severity="warning", timeout=8,
                        markup=False)

    def _finish(self, record: RunRecord, session: SessionView | None = None, triggered: str = "") -> None:
        """Lauf auswerten. ``triggered``: Auslöser (cron, start, exit, hand), leer = normal gestartet."""
        session = session or self.session
        self.history.append(record)
        self._refresh_history()
        self._notify_system(record)
        # Trigger-Läufe sind ein eigenes Ereignis: Ein Zeitplan verdient keine „Nachteule“
        self._ach("trigger.run" if triggered else "run.end", source=triggered,
                  command=record.command_id, plugin=record.command_id.split(".")[0],
                  status=record.status, duration=record.duration, lines=len(record.lines),
                  errors=sum(1 for l in record.lines if l.level == "error"),
                  warnings=sum(1 for l in record.lines if l.level == "warn"),
                  params=len(record.params), closing=session.closing,
                  background=lambda: session is not self._active_session(),
                  sessions=lambda: len(self.sessions()),
                  busy=lambda: sum(1 for s in self.sessions() if s.busy and s is not session))
        if session.closing:  # Session wurde geschlossen: nur noch im Verlauf festhalten
            return
        dur = f"{record.duration:.1f}s"
        mascot = session.query_one(MascotView)
        background = session is not self._active_session()
        if background:  # im Hintergrund fertig → Markierung im Tab, bis man hinschaut
            session.outcome = record.status
        where = f"Session {self._session_position(session)}: " if background else ""
        if record.status == "ok":
            mascot.set_state("success")
            self._set_status(session, f"✔ {record.title} · {dur}")
            if not triggered:  # Trigger laufen evtl. alle paar Minuten: ✔ im Tab genügt
                self.notify(f"{where}{record.title} – erledigt ({dur})", severity="information", timeout=4)
        elif record.status == "cancelled":
            mascot.set_state("idle")
            self._set_status(session, f"■ {record.title} abgebrochen")
            self.notify(f"{where}{record.title} abgebrochen", severity="warning", timeout=4)
        else:
            mascot.set_state("error")
            self._set_status(session, f"✖ {record.title}: {record.message}")
            self.notify(record.message, title=f"{where}{record.title}", severity="error", timeout=10)
            if self.ai.feature_on("explain"):
                session.query_one(OutputView).add_line(
                    OutputLine("info", "Tipp: Ctrl+P → „KI: Letzten Fehler erklären“"))
        if record.status in ("ok", "error"):
            self._maybe_ai_quip(record, session)

    def action_cancel_run(self) -> None:
        if self._worker and self._busy:
            self._worker.cancel()
            self._ach("run.cancel")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "cancel_run":
            return self._busy
        if action in ("next_session", "previous_session"):
            # nicht hinter Dialogen umschalten; dort springt Ctrl+←/→ in Eingabefeldern wortweise
            return len(self.screen_stack) == 1 and len(self.sessions()) > 1
        if action == "run_selected":
            sel = self._selected_id() if self.is_mounted else None
            return None if not sel or sel.startswith("plugin:") else True
        return True

    # ------------------------------------------------------------------ Trigger

    def _triggerable(self, command_id: str | None) -> Command | None:
        """Befehl, für den es Trigger geben kann (nicht: Update-Eintrag, KI-Funktionen)."""
        cmd = self.registry.commands.get(command_id or "")
        return cmd if cmd and cmd.plugin and cmd.plugin.id in self.registry.plugins else None

    def _command_title(self, command_id: str) -> str:
        cmd = self._triggerable(command_id)
        return f"{cmd.plugin.icon} {cmd.title}" if cmd and cmd.plugin else f"{command_id} (nicht geladen)"

    def _refresh_triggers(self, session: SessionView | None = None) -> None:
        """Trigger anzeigen (einer oder aller Sessions): Tab samt Beschriftung und ◷ in der Befehlsliste."""
        triggers = self.triggers.all()
        active = [t.command for t in triggers if t.enabled]
        note = ("Zeitpläne führt gerade ein anderes cremetui-Fenster aus." if self._other_schedules else "")
        if self._trigger_queue:
            note = f"In der Warteschlange: {', '.join(self._command_title(t.command) for t in self._trigger_queue)}"
        for view in [session] if session else self.sessions():
            panel = view.query_one(TriggerPanel)
            menu = view.query_one(CommandMenu)
            menu.mark_triggered(active)
            cmd = self._triggerable(menu.selected_id)
            count = active.count(cmd.full_id) if cmd else 0
            tab = view.query_one("#tabs", TabbedContent).get_tab("tab-triggers")
            label = f"Trigger ◷ {count}" if count else "Trigger"
            if tab.label_text != label:
                tab.label = label  # type: ignore[assignment]
            shown = triggers if panel.all_commands else [t for t in triggers if cmd and t.command == cmd.full_id]
            panel.show(shown, self._command_title, cmd.title if cmd else None, len(triggers), datetime.now(), note)

    def action_triggers(self) -> None:
        self._q(TabbedContent).active = "tab-triggers"
        self._q("#trigger-table").focus()

    def on_trigger_panel_requested(self, message: TriggerPanel.Requested) -> None:
        self._trigger_request(message.what, message.trigger_id, self._selected_id())

    @work(exclusive=True, group="trigger-edit", exit_on_error=False)
    async def _trigger_request(self, what: str, trigger_id: str | None, selected: str | None) -> None:
        try:
            trigger = next((t for t in self.triggers.all() if t.id == trigger_id), None)
            if what == "new":
                if cmd := self._triggerable(selected):
                    await self._edit_trigger(cmd, schedule.Trigger(cmd.full_id, cron="*/30 * * * *"))
            elif trigger is None:
                pass  # inzwischen (z.B. in einem anderen Fenster) gelöscht
            elif what == "toggle":
                self.triggers.toggle(trigger.id)
            elif what == "delete":
                if await self.push_screen_wait(ConfirmDialog(
                        "Trigger löschen?", f"{self._command_title(trigger.command)} · {trigger.describe()}")):
                    self.triggers.remove(trigger.id)
            elif cmd := self._triggerable(trigger.command):
                if what == "edit":
                    await self._edit_trigger(cmd, trigger)
                else:
                    await self._fire(trigger, BY_HAND)
            else:
                self.notify(f"{trigger.command} ist nicht geladen.", severity="warning")
        except OSError as exc:
            log.exception("Trigger nicht gespeichert")
            self.notify(f"Speichern fehlgeschlagen: {exc}", severity="error")
        except Exception:  # noqa: BLE001
            log.exception("Fehler bei den Triggern")
            self.notify("Interner Fehler – Details in creme.log", severity="error")
        for view in self.sessions():
            self._update_detail(view)  # zeichnet auch den Tab neu

    async def _edit_trigger(self, cmd: Command, trigger: schedule.Trigger) -> None:
        """Anlegen/Bearbeiten: Zeitplan, dann Parameter, dann (falls nötig) die Sicherheitsabfrage."""
        assert cmd.plugin is not None
        if self.registry.needs_setup(cmd.plugin.id) and not await self._edit_settings(cmd.plugin.id, first_run=True):
            self.notify("Ohne Einstellungen kann der Trigger nicht laufen.", severity="warning")
            return
        edited = await self.push_screen_wait(TriggerDialog(cmd.title, trigger, has_params=bool(cmd.params)))
        if edited is None:
            return
        if cmd.params:
            config = self.registry.config_for(cmd)
            choices, errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
            values = await self.push_screen_wait(ParamDialog(
                cmd, config, choices, errors, prefill=edited.params, submit_label="Speichern ⏎",
                note="Diese Werte gelten für jeden Lauf des Triggers. Leere Felder: jeweils der Standardwert."))
            if values is None:
                return
            # Standardwerte nicht einfrieren: Sie werden bei jedem Lauf neu bestimmt (z.B. ein Datum)
            defaults = {p.name: p.default_value(config) for p in cmd.params}
            edited = replace(edited, params={k: v for k, v in values.items() if v != defaults.get(k)})
        if cmd.confirm and not await self.push_screen_wait(ConfirmDialog(
                f"{cmd.title}: ohne Rückfrage ausführen?",
                f"{cmd.confirm}\n\nDer Trigger führt das jedes Mal aus, ohne noch einmal zu fragen.")):
            return
        self.triggers.put(edited)
        self._ach("trigger.save", source=edited.kind, cron=edited.cron,
                  custom=edited.kind == schedule.CRON and all(edited.cron != c for _l, c in schedule.PRESETS))
        self.notify(f"{cmd.title}: {edited.describe()}", title="Trigger gespeichert", timeout=4, markup=False)

    async def _prepare_trigger(self, cmd: Command, trigger: schedule.Trigger) -> tuple[Command, dict[str, Any]]:
        """Parameter eines unbeaufsichtigten Laufs. Geht es nicht ohne Dialog, wird daraus ein
        normaler Fehler-Lauf: So steht er in Ausgabe, Verlauf und (falls an) Benachrichtigung."""
        assert cmd.plugin is not None
        params: dict[str, Any] = {}
        try:
            if self.registry.needs_setup(cmd.plugin.id):
                raise CommandError(f"{cmd.plugin.name} ist noch nicht eingerichtet.",
                                   hint="Mit Ctrl+E die Einstellungen ausfüllen.")
            config = self.registry.config_for(cmd)
            choices, errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
            for p in cmd.params:
                value = trigger.params.get(p.name)
                if value is not None and p.name in errors:
                    raise ValueError(f"„{p.label}“: {errors[p.name]}")
                if value is not None:
                    value = p.parse(value, choices.get(p.name))
                if value is None:
                    value = p.default_value(config)
                if value is None and p.required:
                    raise ValueError(f"„{p.label}“ ist erforderlich.")
                params[p.name] = value
            return cmd, params
        except Exception as exc:  # noqa: BLE001 – auch Plugin-Code (Standardwerte)
            problem = exc if isinstance(exc, CommandError) else CommandError(
                f"Trigger-Parameter ungültig: {exc}", hint="Den Trigger im Tab „Trigger“ bearbeiten.")

            async def fail(_ctx: Any) -> None:
                raise problem
            return replace(cmd, handler=fail), params

    async def _trigger_session(self, trigger: schedule.Trigger) -> SessionView | None:
        """Session für diesen Lauf: Alle Trigger einer Aktion teilen sich eine, sonst eine neue im Hintergrund.

        ``None`` = auslassen: Dieselbe Aktion läuft schon mit denselben Parametern, oder es ist kein
        Platz. Mit anderen Parametern ist es eine andere Arbeit, sie bekommt dann eine eigene Session.
        """
        sessions = self.sessions()
        own = [s for s in sessions if s.trigger and s.trigger.command == trigger.command and not s.closing]
        if any(s.busy and s.trigger.params == trigger.params for s in own):
            return None
        view = next((s for s in own if not s.busy), None)
        if view is not None:
            pass
        elif len(sessions) >= MAX_SESSIONS:
            # Kein Platz: die Session einer anderen, fertigen Aktion übernehmen
            view = next((s for s in sessions if s.trigger and not s.busy and not s.closing
                         and s is not self._active_session()), None)
        else:
            view = await self._open_session()
        if view is not None:
            view.trigger = trigger
        return view

    async def _fire(self, trigger: schedule.Trigger, reason: str) -> Worker | None:
        """Trigger ausführen. Läuft dieselbe Aktion (gleiche Parameter) noch, wird er ausgelassen."""
        cmd = self._triggerable(trigger.command)
        if cmd is None:
            log.warning("Trigger %s: Befehl %s ist nicht geladen", trigger.id, trigger.command)
            return None
        session = await self._trigger_session(trigger)
        if session is None:
            self._skip_trigger(trigger, "Die Session ist noch beschäftigt oder es sind schon alle offen.")
            return None
        log.info("Trigger %s: %s (%s)", trigger.id, trigger.command, reason)
        session.busy = True
        session.title = f"◷ {cmd.title}"
        session.outcome = None
        session.worker = worker = self._run_flow(cmd, session, trigger=trigger, note=reason)
        await self._sync_session_bar()
        return worker

    def _skip_trigger(self, trigger: schedule.Trigger, why: str) -> None:
        log.warning("Trigger %s (%s) ausgelassen: %s", trigger.id, trigger.command, why)
        self._ach("trigger.skip")
        self.notify(f"{self._command_title(trigger.command)} ({trigger.describe()}): {why}",
                    title="Trigger ausgelassen", severity="warning", timeout=6, markup=False)

    def _enqueue(self, triggers: Iterable[schedule.Trigger]) -> list[schedule.Trigger]:
        """Gleichzeitig fällige Trigger vormerken. Wartet dieselbe Aktion (gleiche Parameter) schon, genügt das."""
        added = []
        for trigger in triggers:
            if any(t.command == trigger.command and t.params == trigger.params for t in self._trigger_queue):
                self._skip_trigger(trigger, "Dieselbe Aktion wartet bereits in der Warteschlange.")
            else:
                self._trigger_queue.append(trigger)
                added.append(trigger)
        return added

    def _dequeue(self, trigger: schedule.Trigger) -> None:
        self._trigger_queue = [t for t in self._trigger_queue if t is not trigger]
        try:
            self._refresh_triggers()
        except NoMatches:  # beim Beenden, oder eine Session wird gerade auf- oder abgebaut
            pass

    @work(group="trigger-queue", exit_on_error=False)
    async def _run_triggers(self, triggers: list[schedule.Trigger]) -> None:
        """Vorgemerkte Trigger abarbeiten: nacheinander, nach ``QUEUE_WAIT`` Sekunden parallel."""
        await schedule.run_queue(triggers, self._run_queued)

    async def _run_queued(self, trigger: schedule.Trigger) -> None:
        """Ein Trigger aus der Warteschlange, bis zum Ende seines Laufs."""
        try:
            if self._leaving:
                return
            # Während des Wartens ausgeschaltet oder gelöscht?
            if not any(t.id == trigger.id and t.enabled for t in self.triggers.all()):
                log.info("Trigger %s (%s) entfällt: inzwischen aus oder gelöscht", trigger.id, trigger.command)
                return
            worker = await self._fire(trigger, trigger.describe())
        finally:
            self._dequeue(trigger)
        await self._wait_for(worker)

    @staticmethod
    async def _wait_for(worker: Worker | None) -> None:
        if worker is not None:
            try:
                await worker.wait()
            except WorkerError:  # z.B. mit Esc abgebrochen: weiter zum nächsten
                pass

    async def _check_schedule(self, now: datetime | None = None) -> None:
        """Alle paar Sekunden: fällige Zeitpläne auslösen."""
        now = now or datetime.now()
        last, self._schedule_checked = self._schedule_checked, now
        if self._leaving:
            return
        try:
            triggers = self.triggers.all()
            other = False
            if any(t.kind == schedule.CRON and t.enabled for t in triggers):
                other = not self._schedule_lock.acquire()
            if not other:
                if queued := self._enqueue(schedule.due(triggers, last, now)):
                    self._run_triggers(queued)
            # „Nächster Lauf“ und Änderungen aus anderen Fenstern nachführen
            state = (now.replace(second=0, microsecond=0), triggers, other)
            if state != self._schedule_shown:
                self._schedule_shown, self._other_schedules = state, other
                self._refresh_triggers()
        except Exception:  # noqa: BLE001 – der Zeitplan darf die App nie beenden
            log.exception("Zeitplan konnte nicht geprüft werden")

    def _fire_start_triggers(self) -> None:
        try:
            if queued := self._enqueue(t for t in self.triggers.all() if t.kind == schedule.START and t.enabled):
                self._run_triggers(queued)
        except Exception:  # noqa: BLE001
            log.exception("Start-Trigger fehlgeschlagen")

    async def action_quit(self) -> None:
        self._leave()

    def _leave(self, return_code: int = 0) -> None:
        """cremetui beenden, vorher die Beenden-Trigger ausführen. Ein zweiter Aufruf beendet sofort."""
        if self._leaving:
            self._ach("quit.impatient")
            self.exit(return_code=return_code)
            return
        self._leaving = True
        self._trigger_queue.clear()  # was noch wartet, startet nicht mehr
        triggers = [t for t in self.triggers.all() if t.kind == schedule.EXIT and t.enabled
                    and self._triggerable(t.command)]
        if triggers:
            self._exit_flow(triggers, return_code)
        else:
            self.exit(return_code=return_code)

    @work(group="trigger-exit", exit_on_error=False)
    async def _exit_flow(self, triggers: list[schedule.Trigger], return_code: int) -> None:
        try:
            self.notify("Aktionen beim Beenden laufen noch. Ctrl+Q beendet sofort.", title="cremetui wird beendet",
                        timeout=30)
            await schedule.run_queue(self._enqueue(triggers), self._run_at_exit)
        except Exception:  # noqa: BLE001 – beendet wird in jedem Fall
            log.exception("Beenden-Trigger fehlgeschlagen")
        finally:
            self.exit(return_code=return_code)

    async def _run_at_exit(self, trigger: schedule.Trigger) -> None:
        """Ein Beenden-Trigger, bis zum Ende seines Laufs. Seine Session wird gezeigt."""
        try:
            # Läuft dieselbe Aktion noch (z.B. per Zeitplan), erst abwarten statt auslassen
            for running in [s.worker for s in self.sessions() if s.busy and s.worker and s.trigger
                            and s.trigger.command == trigger.command and s.trigger.params == trigger.params]:
                await self._wait_for(running)
            worker = await self._fire(trigger, trigger.describe())
        finally:
            self._dequeue(trigger)
        if worker is None:
            return
        view = next((s for s in self.sessions() if s.trigger and s.trigger.id == trigger.id), None)
        if view is not None:
            await self.switch_session(view.number)
        await self._wait_for(worker)

    # ------------------------------------------------------------------ Tasten

    def on_key(self, event: events.Key) -> None:
        try:
            self._q(MascotView).poke()
        except Exception:  # noqa: BLE001
            pass
        # nur Namen von Sondertasten, nie getippte Zeichen (könnten z.B. Passwörter sein)
        self._ach("key", key=event.key if len(event.key) > 1 and not event.is_printable else "char")
        if len(self.screen_stack) == 1 and event.key in self.registry.hotkeys:
            event.stop()
            event.prevent_default()
            self.request_run(self.registry.hotkeys[event.key])

    # ------------------------------------------------------------------ Verlauf

    def on_mascot_view_special_requested(self, _message: MascotView.SpecialRequested) -> None:
        self._force_special()

    def _force_special(self) -> None:
        """Spezialauftritt erzwingen – gleich lang wie beim zufälligen Auftreten."""
        if self._busy:
            return
        try:
            view = self._q(MascotView)
        except Exception:  # noqa: BLE001
            return
        view.poke()
        if view.play_special(force=True):
            log.info("Easter Egg: Spezialauftritt erzwungen")
            self._ach("mascot.special", forced=True, theme=self.theme)

    def _refresh_history(self) -> None:
        self.history = self.history[-200:]
        for session in self.sessions():
            self._fill_history(session.query_one("#history", DataTable))

    def _fill_history(self, table: DataTable) -> None:
        table.clear()
        for rec in reversed(self.history):
            table.add_row(
                rec.started.strftime("%d.%m. %H:%M:%S"),
                rec.title,
                STATUS_LABEL.get(rec.status, rec.status),
                f"{rec.duration:.1f}s",
                rec.message[:80],
                key=rec.id or None,
            )

    @on(DataTable.RowSelected, "#history")
    def _on_history_selected(self, event: DataTable.RowSelected) -> None:
        rec = next((r for r in self.history if r.id == event.row_key.value), None)
        if rec:
            self._q(OutputView).show_record(rec)
            self._q(TabbedContent).active = "tab-output"
            self._ach("history.view", status=rec.status, command=rec.command_id,
                      age_days=(datetime.now() - rec.started).days)

    def action_clear_output(self) -> None:
        out = self._q(OutputView)
        empty = not out._entries
        out.clear_all()
        self._ach("output.clear", empty=empty)

    # ------------------------------------------------------------------ Plugins & Hilfe

    def _refresh_plugins_info(self) -> None:
        for session in self.sessions():
            self._fill_plugins_info(session)

    def _fill_plugins_info(self, session: SessionView) -> None:
        md = ["## Geladene Plugins", ""]
        for loaded in self.registry.plugins.values():
            p = loaded.plugin
            parts = []
            if p.commands:
                parts.append(f"{len(p.commands)} Befehle")
            if p.themes:
                parts.append(f"{len(p.themes)} Themes")
            if p.settings:
                parts.append("⚠ noch nicht eingerichtet (Ctrl+E)" if self.registry.needs_setup(p.id)
                             else "eingerichtet")
            md.append(f"- **{p.icon} {p.name}** `{p.id}` v{p.version} – {p.description}  \n"
                      f"  {', '.join(parts) or 'leer'} · Quelle: `{loaded.source}`")
        if self.registry.skipped:
            md += ["", "**Deaktiviert:** " + ", ".join(f"`{s}`" for s in self.registry.skipped)]
        if self.registry.errors:
            md += ["", "## ⚠ Probleme", ""]
            md += [f"- `{e.source}`: {e.message}" for e in self.registry.errors]
            md += ["", "_Details inkl. Traceback in creme.log._"]
        md += [
            "", "## Pfade", "",
            f"- Konfiguration: `{paths.config_file()}`",
            f"- Plugin-Einstellungen: `{self.registry.store.path}`",
            f"- Trigger: `{self.triggers.path}`",
            f"- Eigene Plugins: `{paths.user_plugin_dir()}`",
            f"- Logs & Verlauf: `{paths.log_dir()}`",
        ]
        session.query_one("#plugins-info", Markdown).update("\n".join(md))

    def action_help(self) -> None:
        md = [
            "## Bedienung", "",
            "| Taste | Aktion |", "|---|---|",
            "| ↑ ↓ / Klick | Befehl auswählen (startet ihn noch nicht) |",
            "| Enter / Doppelklick / ► Ausführen | Ausgewählten Befehl ausführen |",
            "| Ctrl+P | Befehle suchen (Titel, Alias wie *nup*, ID) |",
            "| Ctrl+E | Einstellungen des gewählten Plugins |",
            "| Ctrl+P → „Darstellung“ | Zufalls-Theme beim Start, Varianten, Ausschlüsse |",
            "| Ctrl+P → „Coding-Agents“ | Standard-Agent, Terminal, Zusatzargumente (für alle Plugins) |",
            "| Tab „Trigger“ | Aktion nach Zeitplan oder beim Starten/Beenden ausführen (N = neu, F = alle) |",
            "| Ctrl+P → „Benachrichtigungen“ | Meldung des Betriebssystems nach einer Aktion, pro Aktion |",
            "| Ctrl+P → „KI-Funktionen“ | Optionale KI (nur lesend): Backends, Modelle, Fallback |",
            "| Ctrl+T | Theme wechseln |",
            "| Esc | Laufenden Befehl abbrechen / Dialog schliessen |",
            "| Ctrl+L | Ausgabe leeren |",
            "| Ctrl+N | Neue Session (parallel arbeiten, während ein Befehl läuft) |",
            "| Ctrl+← / Ctrl+→ | Zur vorherigen / nächsten Session |",
            "| Klick auf Tab / × | Session wechseln / schliessen (Tabs ab zwei Sessions) |",
            "| Tab | Fokus wechseln (Baum → Tabs → Ausgabe) |",
            "| F (im Tab Achievements) | Filter: erhaltene → alle → noch nicht erhaltene |",
            "| Ctrl+P → „Achievements zurücksetzen“ | Alle Achievements und Zähler löschen (mit Rückfrage) |",
            "| F1 | Diese Hilfe |",
            "| Ctrl+Q | Beenden |",
            "",
        ]
        for loaded in self.registry.plugins.values():
            p = loaded.plugin
            if not p.commands:
                continue
            md += [f"## {p.icon} {p.name}", "", p.description, "",
                   "| Befehl | Alias | Taste | Beschreibung |", "|---|---|---|---|"]
            for c in p.commands:
                key = self.registry.key_for(c.full_id)
                md.append(f"| **{c.title}** | {', '.join(c.aliases)} | {key.upper() if key else ''} | {c.description} |")
            md.append("")
        md += ["## Ausgabe & Logs", "",
               f"Jeder Aufruf wird mit sämtlicher Ausgabe in `{paths.log_dir()}` protokolliert "
               "(`creme.log` und `history.jsonl`). Im Tab **Verlauf** kannst du frühere Läufe erneut ansehen."]
        self.push_screen(HelpScreen("\n".join(md)))
        self._ach("help.open")

    # ------------------------------------------------------------------ KI (nur lesend)

    def _tick_ai_status(self) -> None:
        """Einmal pro Minute: Welches Backend ist erreichbar? (von oben, Wechsel werden gemeldet)

        Ausgeschaltet: unsichtbar, ohne Netzwerk. Während einer KI-Anfrage wird nicht geprüft, die
        Anzeige bleibt beim Backend, das gerade arbeitet.
        """
        try:
            if not self.ai.enabled:
                self._q(TopBar).set_ai(None)
                return
        except Exception:  # noqa: BLE001 – Anzeige ist Nebensache
            return
        if not self.ai.busy:
            self._refresh_ai_status()

    @work(exclusive=True, group="ai-status", exit_on_error=False)
    async def _refresh_ai_status(self) -> None:
        try:
            before = self.ai.active
            status = await self.ai.status()
            self._q(TopBar).set_ai(status)
            self._announce_ai_change(before, self.ai.active)
            self._ai_known = True
        except Exception:  # noqa: BLE001
            log.exception("KI-Status nicht ermittelt")

    def _announce_ai_change(self, before: str | None, after: str | None) -> None:
        """Wechsel des aktiven Backends melden (nicht beim ersten Ermitteln nach Start/Speichern)."""
        if before == after:
            return
        old, new = ai.backend_by_id(before or ""), ai.backend_by_id(after or "")
        known, self._ai_known = self._ai_known, True
        if new is not None and old is None:
            if not known:
                return  # erstes Ermitteln nach Start oder Speichern: nichts zu melden
            self.notify(f"KI wieder erreichbar: {new.name}.", title="KI", timeout=5)
        elif new is not None and old is not None:
            names = [b.id for b in self.ai.order()]
            if after in names and before in names and names.index(after) < names.index(before):
                self.notify(f"KI wechselt auf {new.name} (statt {old.name}).", title="KI", timeout=5)
            else:
                self.notify(f"{old.name} nicht erreichbar – {new.name} übernimmt.", title="KI",
                            severity="warning", timeout=6)
        elif old is not None:
            self.notify(f"{old.name} nicht erreichbar – KI offline.", title="KI", severity="warning", timeout=6)
        log.info("KI-Backend gewechselt: %s → %s", before, after)

    _ai_known = False  # aktives Backend schon einmal ermittelt (sonst ist ein „Wechsel“ nur der Start)

    def _note_ai(self, answer: AiAnswer) -> None:
        """Nach einer Antwort zeigt die Anzeige, wer tatsächlich geantwortet hat."""
        try:
            self._q(TopBar).set_ai(ai.AiStatus(True, answer.backend, answer.model, answer.local))
        except Exception:  # noqa: BLE001
            pass

    def _ai_session(self) -> SessionView | None:
        session = self.session
        if session.busy:
            self.notify("In dieser Session läuft bereits etwas. Ctrl+N öffnet eine neue Session.",
                        severity="warning")
            return None
        return session

    def action_ai_explain(self) -> None:
        rec = next((r for r in reversed(self.history) if r.status == "error"), None)
        if rec is None:
            self.notify("Kein fehlgeschlagener Lauf im Verlauf.", severity="information")
            return
        if (session := self._ai_session()) is not None:
            session.busy = True
            session.worker = self._ai_explain(rec, session)

    @work(exclusive=False, group="ai", exit_on_error=False)
    async def _ai_explain(self, rec: RunRecord, session: SessionView) -> None:
        cmd = self.registry.commands.get(rec.command_id)

        def read_log() -> list[str]:
            try:
                text = (paths.log_dir() / "creme.log").read_text(encoding="utf-8", errors="replace")
            except OSError:
                return []
            return ai.log_tail(text[-400_000:], rec.id)

        lines = [f"[{l.level}] {l.text}" for l in rec.lines]
        try:
            tail = await asyncio.to_thread(read_log)
        except BaseException:  # auch Abbruch (Esc): Session nie belegt zurücklassen
            self._release(session)
            raise
        prompt = ai.explain_prompt(rec.title, rec.command_id, cmd.description if cmd else "", rec.message,
                                   lines, tail)
        await self._ai_answer(session, f"KI · Fehler erklären: {rec.title}", prompt, "explain")

    def _release(self, session: SessionView) -> None:
        session.busy = False
        session.worker = None
        self.refresh_bindings()

    def action_ai_history(self) -> None:
        if not self.history:
            self.notify("Der Verlauf ist noch leer.", severity="information")
            return
        if (session := self._ai_session()) is not None:
            session.busy = True
            session.worker = self._ai_history(session)

    @work(exclusive=False, group="ai", exit_on_error=False)
    async def _ai_history(self, session: SessionView) -> None:
        rows = [f"{r.started:%a %d.%m. %H:%M} | {r.title} ({r.command_id}) | {r.status} | {r.duration:.1f}s | "
                f"{r.message[:100]}" for r in self.history[-80:]]
        await self._ai_answer(session, "KI · Verlauf auswerten", ai.history_prompt(rows), "history")

    async def _ai_answer(self, session: SessionView, title: str, prompt: str, action: str) -> None:
        """Frage stellen, Antwort als reinen Text in die Ausgabe schreiben. Läuft im Worker."""
        out = session.query_one(OutputView)
        try:
            session.query_one(TabbedContent).active = "tab-output"
            out.add_rule(title, datetime.now())
            self._set_status(session, "KI denkt nach …  (Esc bricht ab)", busy=True)
            self.refresh_bindings()
            try:
                answer = await self.ai.ask(prompt, system=ai.ADVISORY, action=action)
                self._ach("ai.answer", action=action)
            except CommandError as exc:
                out.add_line(OutputLine("error", str(exc)))
                if exc.hint:
                    out.add_line(OutputLine("info", f"Tipp: {exc.hint}"))
                self._set_status(session, f"✖ KI: {exc}")
                return
            for line in answer.text.splitlines():
                out.add_line(OutputLine("out", line))
            where = "lokal" if answer.local else "remote"
            out.add_line(OutputLine("info", f"KI-Antwort von {answer.backend} · {answer.model} ({where}). "
                                            "Nur ein Vorschlag, nichts wurde ausgeführt."))
            self._note_ai(answer)
            self._set_status(session, f"✦ {title.removeprefix('KI · ')}")
        except asyncio.CancelledError:
            out.add_line(OutputLine("warn", "Abgebrochen."))
            self._set_status(session, "■ KI-Anfrage abgebrochen")
            raise
        except Exception:  # noqa: BLE001
            log.exception("KI-Anfrage fehlgeschlagen")
            self.notify("Interner Fehler – Details in creme.log", severity="error")
        finally:
            self._release(session)

    def action_ai_check(self) -> None:
        if (session := self._ai_session()) is not None:
            self._ai_check(session)

    @work(exclusive=True, group="ai-check", exit_on_error=False)
    async def _ai_check(self, session: SessionView) -> None:
        try:
            out = session.query_one(OutputView)
            session.query_one(TabbedContent).active = "tab-output"
            out.add_rule("KI · Backends prüfen", datetime.now())
            results = await self.ai.describe()
            if not results:
                out.add_line(OutputLine("warn", "Kein Backend eingetragen (Einstellungen: KI-Funktionen)."))
            for backend, probe in results:
                where = "lokal" if self.ai.is_local(backend) else "remote"
                if probe.ok:
                    models = ", ".join(probe.models[:8]) or "keine gemeldet"
                    model = self.ai.configured_model(backend) or (probe.models[0] if probe.models else "?")
                    out.add_line(OutputLine("success", f"{backend.name} ({where}): erreichbar · Modell {model}"))
                    out.add_line(OutputLine("out", f"Gemeldete Modelle: {models}"))
                else:
                    out.add_line(OutputLine("warn", f"{backend.name} ({where}): {probe.error}"))
            self._q(TopBar).set_ai(await self.ai.status())
        except Exception:  # noqa: BLE001
            log.exception("KI-Backends nicht geprüft")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def action_ai_command(self, wish: str) -> None:
        """Wunsch in Alltagssprache → Befehl samt Parametern vorschlagen (Bestätigung im Dialog)."""
        if (session := self._ai_session()) is not None:
            self._ai_command_flow(wish, session)

    def _command_catalog(self) -> tuple[str, dict[str, dict[str, list[tuple[str, str]]]]]:
        """Katalog aller Befehle für die KI (blockiert: choices-Funktionen → im Thread aufrufen)."""
        entries, choices = [], {}
        for cmd in self.registry.commands.values():
            try:
                resolved, _errors = resolve_param_choices(cmd, self.registry.config_for(cmd))
            except Exception:  # noqa: BLE001 – ein kaputtes Plugin verhindert den Katalog nie
                resolved = {}
            choices[cmd.full_id] = resolved
            entries.append(ai.catalog_entry(cmd, resolved))
        return "\n".join(entries), choices

    @work(exclusive=True, group="ai-command", exit_on_error=False)
    async def _ai_command_flow(self, wish: str, session: SessionView) -> None:
        try:
            self._set_status(session, "KI sucht den passenden Befehl …", busy=True)
            try:
                catalog, choices = await asyncio.to_thread(self._command_catalog)
                answer = await self.ai.ask(ai.command_prompt(wish, catalog), system=ai.ADVISORY, action="command")
                self._ach("ai.answer", action="command")
            except CommandError as exc:
                self.notify(f"{exc}" + (f"\n{exc.hint}" if exc.hint else ""), title="KI", severity="error",
                            timeout=8)
                self._set_status(session, f"✖ KI: {exc}")
                return
            self._note_ai(answer)
            found, reason = ai.validate_suggestions(answer.text, self.registry.commands, choices)
            self._set_status(session, "bereit")
            if not found:
                self.notify(f"Kein passender Befehl gefunden ({reason}).", title="KI",
                            severity="warning", timeout=6)
                return
            suggestion = found[0]
            if len(found) > 1:  # mehrdeutig: auswählen lassen (oder alles verwerfen)
                index = await self.push_screen_wait(SuggestionDialog(
                    "✦ Mehrere Befehle passen", f"„{wish}“ ist nicht eindeutig. Welcher Befehl ist gemeint?",
                    [self._suggestion_option(s) for s in found]))
                if index is None:
                    self._ach("dialog.cancel", what="suggestions", command=None)
                    return
                suggestion = found[index]
            note = ("✦ Vorschlag der KI" + (f": {suggestion.reason}" if suggestion.reason else "")
                    + ". Bitte prüfen.")
            self.request_run(suggestion.command, prefill=suggestion.params, note=note)
        except Exception:  # noqa: BLE001
            log.exception("KI-Befehlsvorschlag fehlgeschlagen")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def _suggestion_option(self, s: ai.Suggestion) -> tuple[str, str]:
        """Eine Zeile der Auswahl: Plugin · Befehl, darunter Grund und vorgeschlagene Werte."""
        cmd = self.registry.commands[s.command or ""]
        head = f"{cmd.plugin.icon} {cmd.plugin.name} · {cmd.title}" if cmd.plugin else cmd.title
        labels = {p.name: p.label for p in cmd.params}
        def show(v: Any) -> str:
            if isinstance(v, list):
                return ", ".join(map(str, v))
            return f"{v:g}" if isinstance(v, float) else str(v)

        values = ", ".join(f"{labels.get(k, k)}: {show(v)}" for k, v in s.params.items())
        why = " · ".join(x for x in (s.reason, values) if x)
        return head, why

    def _maybe_ai_quip(self, record: RunRecord, session: SessionView) -> None:
        """Nach einem Lauf: Spruch per KI, nur mit Persona im Theme. Feste Sprüche bleiben Fallback."""
        mascot = session.mascot
        if mascot is None or not getattr(mascot, "persona", None) or not self.ai.feature_on("mascot"):
            return
        self._ai_quip(record, session, "success" if record.status == "ok" else "error")

    @work(exclusive=False, group="ai-mascot", exit_on_error=False)
    async def _ai_quip(self, record: RunRecord, session: SessionView, state: str) -> None:
        mascot = session.mascot
        try:
            system = (f"{mascot.persona}\n\nDu bist das Maskottchen in cremetui, einem Terminal-UI. Antworte mit "
                      "genau einem kurzen Satz in deiner Rolle, ohne Markdown.")
            answer = await self.ai.ask(ai.mascot_prompt(state, record.title, record.message), system=system,
                                       action="mascot", timeout=15)
        except CommandError as exc:
            log.info("KI-Spruch nicht erhalten: %s", exc)
            return
        except Exception:  # noqa: BLE001
            log.exception("KI-Spruch fehlgeschlagen")
            return
        if not session.closing:
            session.query_one(MascotView).say(ai.one_line(answer.text, 60), state)

    # ------------------------------------------------------------------ Achievements

    def _ach(self, kind: str, **data: Any) -> None:
        """Ereignis an die Achievements melden – wirft nie, wirkt nie auf den Ablauf zurück."""
        self.achievements.emit(kind, **data)

    @property
    def _achievements_on(self) -> bool:
        """Toasts, Maskottchen-Sprüche und Tab „Achievements“ anzeigen? (Darstellung → Achievements)"""
        try:
            return bool(self.appearance_values().get("achievements", True))
        except Exception:  # noqa: BLE001
            return True

    def _on_achievements(self, new: list[Achievement]) -> None:
        """Neu erreichte Achievements: Achievements-Tabs aktualisieren, melden, Maskottchen jubeln lassen."""
        for session in self.sessions():
            session.query_one(TrophyCase).refresh_view()
        if not self._achievements_on:
            return
        for a in new[:3]:
            self._achievement_toast(f"{a.title} – {a.text}", "★ Achievement erhalten")
        if len(new) > 3:
            self._achievement_toast(f"… und {len(new) - 3} weitere. Siehe Tab „Achievements“.", "★ Achievements")
        session = self._active_session()
        if session is None or session.busy:
            return
        quips = session.mascot.quips.get("achievement", []) if session.mascot else []
        if quips:
            import random

            quip = random.choice(quips).replace("{title}", new[0].title)
            session.query_one(MascotView).celebrate(quip)

    def _achievement_toast(self, message: str, title: str) -> None:
        """Toast im Achievement-Stil: länger sichtbar, mit umlaufendem Licht (falls Animationen an)."""
        self.notify(message, title=title, severity=ACHIEVEMENT_SEVERITY,  # type: ignore[arg-type]
                    timeout=ACHIEVEMENT_TOAST_SECONDS)
        if self.config.animations and self._toast_timer is None:
            self._toast_frame = 0
            self._toast_timer = self.set_interval(TOAST_FRAME_INTERVAL, self._animate_achievement_toasts)

    _toast_timer = None
    _toast_frame = 0

    def _animate_achievement_toasts(self) -> None:
        """Ein Lichtpunkt wandert im Uhrzeigersinn um den Rahmen (oben → rechts → unten → links).

        Textual-Rahmen haben eine Farbe pro Seite: Die führende Seite leuchtet (Warnfarbe ≈ Gold),
        dahinter klingt es über Akzent und Primär- zur Sekundärfarbe ab. Läuft nur, solange ein
        Achievement-Toast offen ist; Fehler beenden die Animation still.
        """
        try:
            toasts = self.achievement_toasts()
            if not toasts:
                self._stop_toast_animation()
                return
            from textual.color import Color

            css = self.get_css_variables()
            trail = [Color.parse(css[name]) for name in ("warning", "accent", "primary", "secondary")]
            self._toast_frame += 1
            lead = self._toast_frame % 4
            for toast in toasts:
                edges = {}
                for edge_index, edge in enumerate(("top", "right", "bottom", "left")):
                    edges[edge] = ("round", trail[(lead - edge_index) % 4])
                toast.styles.border_top = edges["top"]
                toast.styles.border_right = edges["right"]
                toast.styles.border_bottom = edges["bottom"]
                toast.styles.border_left = edges["left"]
        except Exception:  # noqa: BLE001 – Dekoration darf nie stören
            log.exception("Toast-Animation fehlgeschlagen")
            self._stop_toast_animation()

    def achievement_toasts(self) -> list:
        """Offene Achievement-Toasts des aktuellen Screens (Textual hält sie in einer eigenen
        ToastRack ausserhalb des normalen Widget-Baums – ``screen.query`` findet sie nicht)."""
        from textual.widgets._toast import Toast, ToastRack

        try:
            rack = self.screen.get_child_by_type(ToastRack)
        except NoMatches:
            return []
        return [t for t in rack.query(Toast) if t.has_class(f"-{ACHIEVEMENT_SEVERITY}")]

    def _stop_toast_animation(self) -> None:
        if self._toast_timer is not None:
            self._toast_timer.stop()
            self._toast_timer = None

    def _apply_achievements_visibility(self) -> None:
        on = self._achievements_on
        for session in self.sessions():
            tabs = session.query_one(TabbedContent)
            if on:
                tabs.show_tab("tab-trophies")
            else:
                if tabs.active == "tab-trophies":
                    tabs.active = "tab-output"
                tabs.hide_tab("tab-trophies")

    def action_trophies(self) -> None:
        if not self._achievements_on:
            return
        self._q(TabbedContent).active = "tab-trophies"
        case = self._q(TrophyCase)
        case.focus()
        self.call_after_refresh(case.refresh_view, True)

    def action_reset_achievements(self) -> None:
        self._reset_achievements_flow()

    @work(exclusive=True, group="achievements", exit_on_error=False)
    async def _reset_achievements_flow(self) -> None:
        try:
            n = len(self.trophies.unlocked)
            question = (f"Alle {n} erhaltenen Achievements und sämtliche Zähler dafür werden gelöscht. "
                        "Das lässt sich nicht rückgängig machen. Fortfahren?")
            if not await self.push_screen_wait(ConfirmDialog("Achievements zurücksetzen?", question)):
                return
            self.achievements.queue.clear()  # Ereignisse von vorher nicht mehr verbuchen
            self.trophies.reset()
            for session in self.sessions():
                session.query_one(TrophyCase).refresh_view()
            log.info("Achievements zurückgesetzt (%d entfernt)", n)
            self.notify("Alle Achievements zurückgesetzt. Auf ein Neues!", title="★ Achievements", timeout=5)
        except Exception:  # noqa: BLE001
            log.exception("Achievements konnten nicht zurückgesetzt werden")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def on_trophy_case_filter_requested(self, _message: TrophyCase.FilterRequested) -> None:
        self.trophies.cycle_filter()
        for session in self.sessions():
            session.query_one(TrophyCase).refresh_view()
        self._ach("trophies.filter", filter=self.trophies.filter)

    @on(TabbedContent.TabActivated, "#tabs")
    def _on_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self._ach("tab.switch", tab=event.pane.id if event.pane is not None else None)

    def on_mascot_view_state_changed(self, message: MascotView.StateChanged) -> None:
        self._ach("mascot.state", state=message.state)

    def action_command_palette(self) -> None:
        self._ach("palette.open")
        super().action_command_palette()

    def on_unmount(self) -> None:
        try:
            self._terminal_title.stop()
        except Exception:  # noqa: BLE001
            log.debug("Terminal-Titel nicht zurückgesetzt", exc_info=True)
        self._schedule_lock.release()
        self._ach("app.quit")
        try:
            self.achievements.schedule = None  # Event-Loop endet: direkt auswerten und speichern
            self.achievements.timer = None
            self.achievements.flush()
        except Exception:  # noqa: BLE001
            log.exception("Achievements konnten beim Beenden nicht gespeichert werden")
