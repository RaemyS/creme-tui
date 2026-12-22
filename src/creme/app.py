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

from creme import __version__, agents, ai, clipboard, i18n, migration, notifications, paths, schedule, updater
from creme.achievements import Achievement, AchievementBus, AchievementEngine
from creme.achievements import default_catalog
from creme.api import AiAnswer, Command, CommandError, Notifier, UpdateStatus
from creme import config as app_config
from creme.config import Config, load_config
from creme.i18n import tr, trn
from creme.logs import get_logger, load_history, setup_logging
from creme.registry import Registry, discover
from creme.runner import OutputLine, RunRecord, execute
from creme.settings import SettingsStore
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
STATUS_LABEL = {"ok": tr("✔ ok"), "error": tr("✖ error"), "cancelled": tr("■ cancelled"), "running": tr("… running")}
STATE_FILE = "state.json"
MIGRATION_DECLINED = "migration_declined"  # Schlüssel in state.json: Version, für die „Nein“ gewählt wurde
# ctx.open_settings(): Bereich → Einstellungs-Dialog des Kerns
SETTINGS_IDS = {"general": APPEARANCE_ID, "appearance": APPEARANCE_ID, "agents": agents.AGENTS_ID, "ai": ai.AI_ID,
                "notifications": notifications.NOTIFY_ID, "plugins": app_config.PLUGINS_ID,
                "hotkeys": app_config.HOTKEYS_ID}
BY_HAND = tr("Started by hand")  # Trigger über „Jetzt“ gestartet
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
        Binding("ctrl+p", "command_palette", tr("Commands"), show=False, priority=True),
        Binding("enter", "run_selected", tr("Run"), show=True),
        Binding("f1", "help", tr("Help")),
        Binding("ctrl+e", "settings", tr("Settings")),
        Binding("ctrl+t", "pick_theme", tr("Theme")),
        Binding("ctrl+n", "new_session", tr("New session")),
        Binding("ctrl+left", "previous_session", tr("Previous session"), show=False),
        Binding("ctrl+right", "next_session", tr("Next session"), show=False),
        Binding("escape", "cancel_run", tr("Cancel")),
        Binding("ctrl+l", "clear_output", tr("Clear")),
        Binding("ctrl+q", "quit", tr("Quit"), priority=True),
    ]

    def __init__(self, config: Config | None = None, registry: Registry | None = None) -> None:
        super().__init__()
        self._right_click_copied = False  # zugehöriges Loslassen ebenfalls schlucken
        paths.ensure_dirs()
        setup_logging()
        store = registry.store if registry is not None else SettingsStore()
        self.config = config or load_config(store)
        self.registry = registry or discover(self.config, store=store)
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
        self._migration = migration.find(self.registry)  # Breaking Changes, an die eigene Plugins anzupassen sind
        self._migrate = migration.make_command(self._migration) if self._migration else None
        if self._migrate:
            self.registry.commands[self._migrate.full_id] = self._migrate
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
            raise NoMatches(f"No active screen – {selector!r} is not available")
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
            raise NoMatches("No active session")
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
        table.add_columns(tr("Time"), tr("Command"), tr("Status"), tr("Duration"), tr("Message"))
        self._fill_history(table)
        self._fill_plugins_info(session)
        session.query_one(TrophyCase).bind_engine(self.trophies)
        session.query_one(TriggerPanel).reload = lambda: self._refresh_triggers(session)
        if not self._achievements_on:
            session.query_one(TabbedContent).hide_tab("tab-trophies")
        session.query_one(MascotView).display = self.size.height >= self.MASCOT_MIN_HEIGHT
        out = session.query_one(OutputView)
        if session.number == 1:
            out.add_line(OutputLine("step", tr("Welcome to cremetui {version}", version=__version__)))
            out.add_line(OutputLine("info", tr("↑/↓ or click: select · Enter or ►: run · Ctrl+P search · F1 help")))
        else:
            out.add_line(OutputLine("step", tr("New session")))
            out.add_line(OutputLine("info", tr("Runs independently of the other sessions. Click above to switch, × "
                                               "closes.")))
        if not self.registry.commands:
            out.add_line(OutputLine("warn", tr("No commands loaded – see the “Plugins” tab.")))
        self._update_detail(session)

    async def action_new_session(self) -> None:
        sessions = self.sessions()
        if len(sessions) >= MAX_SESSIONS:
            self.notify(tr("At most {max} sessions at a time.", max=MAX_SESSIONS), severity="warning")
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
            self.notify(tr("The last session stays open. Ctrl+Q quits cremetui."), severity="warning")
            return
        target = next((s for s in sessions if s.number == (number or self.session.number)), None)
        if target is not None:
            self._close_flow(target)

    @work(group="sessions", exit_on_error=False)
    async def _close_flow(self, session: SessionView) -> None:
        try:
            if session.busy:
                question = tr("“{title}” is still running in this session. Cancel it and close the session?",
                              title=session.title)
                if not await self.push_screen_wait(ConfirmDialog(tr("Close session?"), question)):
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
            self.notify(tr("Internal error – details in creme.log"), severity="error")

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
                self._theme_note = (tr("Today's random theme: {label}", label=spec.label), "information")
                return spec.name
            self._theme_note = (tr("Random theme: no matching variant – all excluded? Ctrl+P → “Settings: "
                                   "General”."), "warning")
        for candidate in (self.state.get("theme"), "faultier"):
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
            self.notify(self.triggers.error, title=tr("Triggers"), severity="error", timeout=12, markup=False)
        if self.config.error:
            self.notify(self.config.error, title=tr("Configuration"), severity="error", timeout=12)
        if self._theme_note:
            self.notify(self._theme_note[0], severity=self._theme_note[1], timeout=5)  # type: ignore[arg-type]
        if self.registry.errors:
            self.notify(tr("{count} problem(s) while loading – see the “Plugins” tab.",
                           count=len(self.registry.errors)),
                        title=tr("Plugins"), severity="warning", timeout=10)
        if self._migration and self.state.get(MIGRATION_DECLINED) != self._migration.version:
            self._ask_migration(self._migration)

    @work(group="migration", exit_on_error=False)
    async def _ask_migration(self, found: migration.Migration) -> None:
        """Fragt nach dem Start, ob jetzt migriert werden soll. Ein Nein gilt für diese Version."""
        if await self.push_screen_wait(ConfirmDialog(
                tr("Migrate breaking changes?"),
                tr("cremetui {version} has breaking changes for plugins. Not adapted yet: {names}.\n\nMigrate now "
                   "with a coding agent? “No” is at your own risk of incompatibilities. You can catch up at any time with "
                   "“{title}” at the top of the list.", version=found.version,
                   names=", ".join(p.name for p in found.plugins), title=tr("Migrate breaking changes")),
                tr("Yes (Y)"), tr("No (N)"))):
            self.request_run(migration.MIGRATE_ID)
            return
        self.state[MIGRATION_DECLINED] = found.version
        _save_state(self.state)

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
            self.notify(tr("Unknown theme: {name}", name=name), severity="error")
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
        yield SystemCommand(tr("Help"), tr("Show all commands, keyboard shortcuts and paths (F1)"), self.action_help)
        yield SystemCommand(tr("Clear output"), tr("Clears the output view (Ctrl+L)"), self.action_clear_output)
        yield SystemCommand(tr("New session"),
                            tr("Open another session, e.g. while a long command is running (Ctrl+N)"),
                            self.action_new_session)
        yield SystemCommand(tr("Reset achievements"), tr("Deletes all earned achievements and their counters "
                                                            "(asks for confirmation)"),
                            self.action_reset_achievements)
        yield SystemCommand(tr("Show triggers"), tr("Run actions on a schedule or when cremetui starts/quits "
                                                   "(“Triggers” tab)"), self.action_triggers)
        yield SystemCommand(tr("Show notifications"), tr("Check which operating system notifications are switched on "
                                                     "(“Notifications” tab)"), self.action_notifications)
        # KI-Funktionen stehen mit Abzeichen in der Palette (ui/palette.py: AiProvider)
        if self._achievements_on:
            yield SystemCommand(tr("Show achievements"), tr("Earned achievements and hints for the rest "
                                                            "(“Achievements” tab, F changes the filter)"),
                                self.action_trophies)
        if len(self.sessions()) > 1:
            yield SystemCommand(tr("Next session"), tr("Switch to the next open session (Ctrl+→)"),
                                self.action_next_session)
            yield SystemCommand(tr("Previous session"), tr("Switch to the previous open session (Ctrl+←)"),
                                self.action_previous_session)
            yield SystemCommand(tr("Close session"), tr("Closes the current session (cancels a running command "
                                                         "after asking)"),
                                self.action_close_session)
        yield SystemCommand(tr("Quit"), tr("Quit cremetui (Ctrl+Q)"), self.action_quit)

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
            self.notify(trn("{n} new change – “{title}” at the top of the list.",
                            "{n} new changes – “{title}” at the top of the list.", n, title=cmd.title),
                        title=tr("Update available"), timeout=8)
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
                tr("Restart?"), tr("The update is here. The changes only take effect after a restart. Restart now?"))):
            log.info("Neustart nach Update")
            self._leave(updater.RESTART_CODE)
        else:
            self._q(TopBar).set_status(tr("Updated – restart next time you open it"))

    async def _restart(self, session: SessionView) -> None:
        """Neustart auf Wunsch eines Befehls (im Worker). Fragt nach, wenn anderswo noch etwas läuft."""
        busy = [s.title for s in self.sessions() if s.busy and s is not session]
        busy += [tr("{command} (waiting)", command=self._command_title(t.command)) for t in self._trigger_queue]
        if busy and not await self.push_screen_wait(ConfirmDialog(
                tr("Restart anyway?"), tr("Something is still running in other sessions: {titles}. A restart "
                                            "cancels it.",
                                            titles=', '.join(busy)))):
            self._set_status(session, tr("Restart cancelled"))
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
        session.query_one(CommandMenu).populate(self.registry, self._update, ai=items, migrate=self._migrate)

    def ai_functions(self) -> list[tuple[str, str, str, Any]]:
        """Eingeschaltete KI-Funktionen als (Schlüssel, Titel, Beschreibung, Aktion) – für die
        Befehlsliste links und Ctrl+P. „Als Befehl verstehen“ gibt es nur in Ctrl+P.
        Ist die KI aus, bleibt nur „Aktivieren …“: auffindbar, aber unaufdringlich."""
        if not self.ai.enabled:
            return [("enable", tr("Enable …"), tr("Optional AI, read-only and advisory (e.g. explain errors, "
                                                  "commands in plain language). Opens the AI settings with the "
                                                  "main switch turned on; nothing is active until you save."),
                     self.action_ai_enable)]
        items = []
        if self.ai.feature_on("explain"):
            items.append(("explain", tr("Explain last error"), tr("The AI explains the last failed run based on its "
                                                                   "output and log. Just a suggestion, nothing is "
                                                                   "executed."),
                          self.action_ai_explain))
        if self.ai.feature_on("history"):
            items.append(("history", tr("Analyse history"), tr("The AI looks for patterns in the latest runs "
                                                             "(errors, duration, frequency). Changes nothing."),
                          self.action_ai_history))
        if self.ai.enabled:
            items.append(("check", tr("Check backends"), tr("Shows which AI backends are reachable and which models "
                                                         "they report. Changes nothing."), self.action_ai_check))
        return items

    def _update_detail(self, session: SessionView | None = None) -> None:
        session = session or self.session
        self._refresh_triggers(session)
        self._refresh_notify_rules(session)
        detail = session.query_one("#detail", Static)
        sel = session.query_one(CommandMenu).selected_id
        session.runnable = bool(sel) and not sel.startswith("plugin:")
        if not sel:
            detail.update(tr("[$text-muted]No command selected.[/]"))
            return
        if sel == CommandMenu.AI_HEADER_ID or sel.startswith("ai:"):
            esc = lambda t: str(t).replace("[", r"\[")  # noqa: E731
            item = next((f for f in self.ai_functions() if f"ai:{f[0]}" == sel), None)
            head = (tr("[b $accent]✦ AI · {title}[/]\n{help}", title=esc(item[1]), help=esc(item[2])) if item else
                    tr("[b $accent]✦ AI functions[/]\nOptional AI, read-only and advisory: answers are displayed, "
                       "never executed."))
            if item and item[0] == "enable":
                hint = tr("Enter ⏎ open settings")
            elif item:
                hint = tr("Enter ⏎ run  ·  Ctrl+E settings (backends, models)")
            else:
                hint = tr("Ctrl+E settings (backends, models)")
            detail.update(f"{head}\n[$text-muted]{hint}[/]")
            return
        if sel.startswith("plugin:"):
            loaded = self.registry.plugins.get(sel.removeprefix("plugin:"))
            if loaded:
                p = loaded.plugin
                extra = ""
                if p.settings:
                    state = tr("[$warning]not set up yet[/]") if self.registry.needs_setup(p.id) else tr("set up")
                    extra = tr("  ·  Settings: {state} (Ctrl+E)", state=state)
                detail.update(tr("[b $accent]{icon} {name}[/]  [$text-muted]v{version} · {source}[/]\n{description}\n"
                                 "[$text-muted]{commands}{extra}[/]",
                                 icon=p.icon, name=p.name, version=p.version, source=loaded.source,
                                 description=p.description,
                                 commands=trn("{n} command", "{n} commands", len(p.commands)), extra=extra))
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
            meta.append(tr("Key: [b]{key}[/]", key=key.upper()))
        if cmd.params:
            meta.append(tr("Parameters: ") + ", ".join(esc(p.label) for p in cmd.params))
        if active := [t for t in self.triggers.all() if t.command == cmd.full_id and t.enabled]:
            meta.append(f"◷ {active[0].describe() if len(active) == 1 else tr('{n} triggers', n=len(active))}")
        if meta:
            lines.append("[$text-muted]" + "  ·  ".join(meta) + "[/]")
        if cmd.confirm:
            lines.append(tr("[$warning]▲ Asks for confirmation[/]"))
        hint = tr("Enter ⏎ run")
        if cmd.plugin and cmd.plugin.settings:
            hint += tr("  ·  Ctrl+E settings")
            if self.registry.needs_setup(cmd.plugin.id):
                hint += tr("  ·  [$warning]Setup on first start[/]")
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
            self.notify(tr("Unknown command: {full_id}", full_id=full_id), severity="error")
            return
        session = self.session
        if session.busy:
            self.notify(tr("A command is already running in this session. Esc cancels it, Ctrl+N opens a new session."),
                        severity="warning")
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
                self.notify(tr("The command cannot start without its settings."), severity="warning")
                self._ach("dialog.cancel", what="setup", command=cmd.full_id)
                return None
        config = self.registry.config_for(cmd)
        params: dict[str, Any] = {}
        if cmd.params:
            choices, choice_errors = {}, {}
            if any(p.kind in ("choice", "multi") for p in cmd.params):
                # choices-Funktionen dürfen langsam sein (z.B. Programme fragen) → im Thread
                self._set_status(session, tr("{title}: loading choices …", title=cmd.title), busy=True)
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
                f"{cmd.plugin.icon} {cmd.plugin.name} · {cmd.title}", tr("{note}\n\nRun it now?", note=note))):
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
                out.add_line(OutputLine("info", tr("◷ Trigger: {note}", note=note)))
            mascot.set_state("working")
            status(tr("{title} is running …  (Esc cancels)", title=cmd.title), busy=True)
            if trigger is None:
                self._ach("run.start", command=cmd.full_id, plugin=cmd.plugin.id, params=len(params),
                          busy=lambda: sum(1 for s in self.sessions() if s.busy))
            self._q(SessionBar).relabel()

            restarts: list[bool] = []  # Wunsch über ctx.request_restart()
            opened: list[str] = []  # Wunsch über ctx.open_settings()
            record = await execute(
                cmd, params, config, lambda _r, line: out.add_line(line), self._copy_for_plugin,
                self._updates_for_plugin, self.agent_launcher, self.ai_access,
                lambda: restarts.append(True), self._notifier_for(cmd), opened.append,
            )
            source = "" if trigger is None else "hand" if note == BY_HAND else trigger.kind
            self._finish(record, session, triggered=source)
            if record.command_id == updater.UPDATE_ID and record.status == "ok":
                await self._after_update()
            elif restarts and record.status == "ok":
                if trigger is not None and trigger.kind != schedule.CRON:
                    # sonst startete cremetui endlos neu (Start) bzw. liesse sich nicht beenden
                    self._ach("trigger.loop", source=trigger.kind)
                    out.add_line(OutputLine("warn", tr("Restart skipped: the trigger itself fires when cremetui "
                                                       "starts or quits.")))
                else:
                    await self._restart(session)
            elif opened and record.status == "ok" and trigger is None:  # unbeaufsichtigt nie ein Dialog
                area = opened[-1]
                self._settings_flow(SETTINGS_IDS.get(area) or cmd.plugin.id)
        except Exception:  # noqa: BLE001 – UI-Ablauf darf die App nie beenden
            log.exception("Fehler im Ausführungsablauf von %s", cmd.full_id)
            self.notify(tr("Internal error – details in creme.log"), severity="error")
            if not session.closing:
                mascot.set_state("error")
                status(tr("internal error"))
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
        """Zwischenablage für ``ctx.copy_to_clipboard``."""
        ok = await self._write_clipboard(text)
        self._ach("clipboard.copy", ok=ok, size=len(text))
        return ok

    async def _write_clipboard(self, text: str) -> bool:
        """Systemprogramm, sonst OSC 52."""
        if await clipboard.copy_native(text):
            return True
        if not clipboard.osc52_supported():
            return False
        super().copy_to_clipboard(text)
        return True

    async def on_event(self, event: events.Event) -> None:
        """Rechtsklick kopiert den markierten Text und hebt die Markierung auf, wie in vielen Terminals.

        Muss hier passieren: Textual hebt die Markierung bei jedem Klick auf, bevor ein Widget davon erfährt.
        Ohne Markierung bleibt der Rechtsklick ein normaler Klick.
        """
        if isinstance(event, (events.MouseDown, events.MouseUp)) and event.button == 3 and not event.is_forwarded:
            if isinstance(event, events.MouseDown):
                text = self.screen.get_selected_text()
                self._right_click_copied = bool(text)
                if text:
                    self.copy_to_clipboard(text)
                    self.screen.clear_selection()
                    return
            elif self._right_click_copied:
                self._right_click_copied = False
                return
        await super().on_event(event)

    def copy_to_clipboard(self, text: str) -> None:
        """Ctrl+C und Rechtsklick (markierter Text), Eingabefelder: gleicher Weg wie bei Plugins, mit Rückmeldung."""
        if not text:
            return
        self._clipboard = text  # Ctrl+V in den Eingabefeldern von Textual liest von hier

        async def copy() -> None:
            if await self._write_clipboard(text):
                self.notify(tr("Copied to the clipboard."), timeout=2)
            else:
                self.notify(tr("Copying did not work: no clipboard available."), severity="warning")

        self.run_worker(copy(), group="clipboard")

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
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self.notify(tr("Settings for {name} saved.", name=loaded.plugin.name), timeout=3)
        self._ach("settings.save", plugin=plugin_id, first_run=first_run)
        for session in self.sessions():
            self._update_detail(session)
        self._refresh_plugins_info()
        return True

    async def _edit_appearance(self) -> bool:
        before = self.appearance_values()
        values = await self.push_screen_wait(SettingsDialog(self.appearance, self.appearance_values()))
        if values is None:
            return False
        try:
            self.registry.store.set(APPEARANCE_ID, values)
        except OSError as exc:
            log.exception("Darstellung nicht gespeichert")
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        hint = tr(" The random theme takes effect on the next start.") if values.get("random_theme") else ""
        self.notify(tr("Settings saved.{hint}", hint=hint), timeout=4)
        self._apply_achievements_visibility()
        self._ach("appearance.save", random=bool(values.get("random_theme")),
                  achievements=bool(values.get("achievements", True)))
        self.config.data["update"] = {"check": bool(values.get("update_check", True))}
        if any(values.get(key, before[key]) != before[key] for key in ("language", "animations")):
            # Texte entstehen teils beim Import, Animationen beim Aufbau: beides gilt erst nach einem Neustart
            await self._offer_restart(tr("The change takes effect after a restart. Restart now?"))
        return True

    async def _edit_plugins(self) -> bool:
        """Plugins abschalten. Gilt beim nächsten Start (abgeschaltete werden gar nicht geladen)."""
        def choices() -> list[tuple[str, str]]:
            loaded = sorted(self.registry.plugins.values(), key=lambda l: (l.plugin.name.casefold(), l.plugin.id))
            found = [(l.plugin.id, f"{l.plugin.icon} {l.plugin.name} ({l.plugin.id})") for l in loaded]
            return found + [(pid, pid) for pid in sorted(self.registry.skipped)]

        before = sorted(self.config.disabled_plugins)
        values = await self.push_screen_wait(SettingsDialog(app_config.plugins_settings(choices),
                                                            {"disabled": before}))
        if values is None:
            return False
        disabled = sorted(values.get("disabled") or [])
        try:
            self.registry.store.set(app_config.PLUGINS_ID, {"disabled": disabled})
        except OSError as exc:
            log.exception("Abgeschaltete Plugins nicht gespeichert")
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self.config.data["plugins"] = {"disabled": disabled}
        self.notify(tr("Plugins saved."), timeout=3)
        if disabled != before:
            await self._offer_restart(tr("Switched-off plugins take effect after a restart. Restart now?"))
        return True

    def _hotkey_commands(self) -> list[Command]:
        """Befehle in der Reihenfolge der Befehlsliste (ohne Update und Migration)."""
        plugins = sorted(self.registry.plugins.values(), key=lambda l: (l.plugin.name.casefold(), l.plugin.id))
        return [c for loaded in plugins for c in loaded.plugin.commands]

    async def _edit_hotkeys(self) -> bool:
        commands = self._hotkey_commands()
        saved = self.registry.store.get(app_config.HOTKEYS_ID) or {}
        values = await self.push_screen_wait(SettingsDialog(app_config.hotkey_settings(commands),
                                                            app_config.hotkey_values(saved)))
        if values is None:
            return False
        keep = {k: v for k, v in saved.items() if k not in self.registry.commands}  # Plugin gerade abgeschaltet
        hotkeys = {**keep, **app_config.hotkeys_from(values, commands)}
        try:
            self.registry.store.set(app_config.HOTKEYS_ID, hotkeys)
        except OSError as exc:
            log.exception("Tastenkürzel nicht gespeichert")
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self.config.data["hotkeys"] = hotkeys
        errors = list(self.registry.errors)
        self.registry.resolve_hotkeys(hotkeys)
        clashes = [e.message for e in self.registry.errors[len(errors):]]
        self.registry.errors[:] = errors  # Kollisionen sind kein Ladefehler, nur ein Hinweis
        for session in self.sessions():
            self._populate(session)
            self._update_detail(session)
        if clashes:
            self.notify("\n".join(clashes), title=tr("Keyboard shortcuts"), severity="warning", timeout=8)
        else:
            self.notify(tr("Keyboard shortcuts saved."), timeout=3)
        return True

    async def _offer_restart(self, text: str) -> None:
        """Neustart anbieten, wenn eine Einstellung erst beim nächsten Start wirkt."""
        if any(s.busy for s in self.sessions()):
            text += " " + tr("Running commands will be cancelled.")
        if await self.push_screen_wait(ConfirmDialog(tr("Restart?"), text, tr("Yes (Y)"), tr("No (N)"))):
            log.info("Neustart nach geänderter Einstellung")
            self._leave(updater.RESTART_CODE)

    async def _edit_agents(self) -> bool:
        values = await self.push_screen_wait(SettingsDialog(agents.agent_settings(), self.agent_values()))
        if values is None:
            return False
        try:
            self.registry.store.set(agents.AGENTS_ID, agents.agent_values(values))
        except OSError as exc:
            log.exception("Agent-Einstellungen nicht gespeichert")
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self.notify(tr("Settings for coding agents saved."), timeout=3)
        self._ach("settings.save", plugin=agents.AGENTS_ID, first_run=False)
        return True

    async def _edit_notifications(self, only: str | None = None) -> bool:
        """Einstellungs-Dialog. ``only``: vorgefiltert auf diesen Befehl."""
        store = self.registry.store
        saved = notifications.load_rules(store.get(notifications.NOTIFY_ID))

        async def test(sticky: bool) -> str | None:
            return await asyncio.to_thread(notifications.try_send, tr("cremetui – test"),
                                           tr("This is what notifications look like."), "ok", sticky)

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
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self._notify_failed = False
        self._refresh_notify_rules()
        self.notify(tr("Notification settings saved."), timeout=3)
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
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
            return False
        self.notify(tr("Settings for AI functions saved."), timeout=3)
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
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
            return
        self._ai_enable_flow()

    @work(exclusive=True, group="settings", exit_on_error=False)
    async def _ai_enable_flow(self) -> None:
        try:
            await self._edit_ai(enable=True)
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Einstellungs-Dialog")
            self.notify(tr("Internal error – details in creme.log"), severity="error")

    def action_ai_settings(self) -> None:
        if self._busy:
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
            return
        self._settings_flow(ai.AI_ID)

    def on_top_bar_ai_clicked(self, _message: TopBar.AiClicked) -> None:
        self.action_ai_settings()

    def action_appearance(self) -> None:
        if self._busy:
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
            return
        self._settings_flow(APPEARANCE_ID)

    def action_core_settings(self, settings_id: str) -> None:
        """Einstellungs-Dialog des Kerns, z.B. ``creme.plugins`` (Palette)."""
        if self._busy:
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
            return
        self._settings_flow(settings_id)

    def action_agent_settings(self) -> None:
        if self._busy:
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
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
            label = tr("Notifications ♪") if chosen in active else tr("Notifications")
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
            self.notify(tr("This plugin has no settings. Ctrl+P → “Settings” shows all of them."),
                        severity="warning")
            return
        if self._busy:
            self.notify(tr("Please wait until the running command has finished."), severity="warning")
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
            elif plugin_id == app_config.PLUGINS_ID:
                await self._edit_plugins()
            elif plugin_id == app_config.HOTKEYS_ID:
                await self._edit_hotkeys()
            else:
                await self._edit_settings(plugin_id)
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Einstellungs-Dialog")
            self.notify(tr("Internal error – details in creme.log"), severity="error")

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
            self.notify(error, title=tr("Notification not shown"), severity="warning", timeout=8,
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
        where = tr("Session {number}: ", number=self._session_position(session)) if background else ""
        if record.status == "ok":
            mascot.set_state("success")
            self._set_status(session, f"✔ {record.title} · {dur}")
            if not triggered:  # Trigger laufen evtl. alle paar Minuten: ✔ im Tab genügt
                self.notify(tr("{where}{title} – done ({dur})", where=where, title=record.title, dur=dur),
                            severity="information", timeout=4)
        elif record.status == "cancelled":
            mascot.set_state("idle")
            self._set_status(session, tr("■ {title} cancelled", title=record.title))
            self.notify(tr("{where}{title} cancelled", where=where, title=record.title), severity="warning", timeout=4)
        else:
            mascot.set_state("error")
            self._set_status(session, f"✖ {record.title}: {record.message}")
            self.notify(record.message, title=f"{where}{record.title}", severity="error", timeout=10)
            if self.ai.feature_on("explain"):
                session.query_one(OutputView).add_line(
                    OutputLine("info", tr("Tip: Ctrl+P → “AI: Explain last error”")))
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
        return f"{cmd.plugin.icon} {cmd.title}" if cmd and cmd.plugin else tr("{command_id} (not loaded)",
                                                                              command_id=command_id)

    def _refresh_triggers(self, session: SessionView | None = None) -> None:
        """Trigger anzeigen (einer oder aller Sessions): Tab samt Beschriftung und ◷ in der Befehlsliste."""
        triggers = self.triggers.all()
        active = [t.command for t in triggers if t.enabled]
        note = (tr("Another cremetui window is currently running the schedules.") if self._other_schedules else "")
        if self._trigger_queue:
            note = tr("In the queue: {titles}",
                      titles=', '.join(self._command_title(t.command) for t in self._trigger_queue))
        for view in [session] if session else self.sessions():
            panel = view.query_one(TriggerPanel)
            menu = view.query_one(CommandMenu)
            menu.mark_triggered(active)
            cmd = self._triggerable(menu.selected_id)
            count = active.count(cmd.full_id) if cmd else 0
            tab = view.query_one("#tabs", TabbedContent).get_tab("tab-triggers")
            label = tr("Triggers ◷ {count}", count=count) if count else tr("Triggers")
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
                        tr("Delete trigger?"), f"{self._command_title(trigger.command)} · {trigger.describe()}")):
                    self.triggers.remove(trigger.id)
            elif cmd := self._triggerable(trigger.command):
                if what == "edit":
                    await self._edit_trigger(cmd, trigger)
                else:
                    await self._fire(trigger, BY_HAND)
            else:
                self.notify(tr("{command} is not loaded.", command=trigger.command), severity="warning")
        except OSError as exc:
            log.exception("Trigger nicht gespeichert")
            self.notify(tr("Saving failed: {exc}", exc=exc), severity="error")
        except Exception:  # noqa: BLE001
            log.exception("Fehler bei den Triggern")
            self.notify(tr("Internal error – details in creme.log"), severity="error")
        for view in self.sessions():
            self._update_detail(view)  # zeichnet auch den Tab neu

    async def _edit_trigger(self, cmd: Command, trigger: schedule.Trigger) -> None:
        """Anlegen/Bearbeiten: Zeitplan, dann Parameter, dann (falls nötig) die Sicherheitsabfrage."""
        assert cmd.plugin is not None
        if self.registry.needs_setup(cmd.plugin.id) and not await self._edit_settings(cmd.plugin.id, first_run=True):
            self.notify(tr("The trigger cannot run without the settings."), severity="warning")
            return
        edited = await self.push_screen_wait(TriggerDialog(cmd.title, trigger, has_params=bool(cmd.params)))
        if edited is None:
            return
        if cmd.params:
            config = self.registry.config_for(cmd)
            choices, errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
            values = await self.push_screen_wait(ParamDialog(
                cmd, config, choices, errors, prefill=edited.params, submit_label=tr("Save ⏎"),
                note=tr("These values apply to every run of the trigger. Empty fields: the default value each time.")))
            if values is None:
                return
            # Standardwerte nicht einfrieren: Sie werden bei jedem Lauf neu bestimmt (z.B. ein Datum)
            defaults = {p.name: p.default_value(config) for p in cmd.params}
            edited = replace(edited, params={k: v for k, v in values.items() if v != defaults.get(k)})
        if cmd.confirm and not await self.push_screen_wait(ConfirmDialog(
                tr("{title}: run without asking?", title=cmd.title),
                tr("{confirm}\n\nThe trigger does this every time without asking again.", confirm=cmd.confirm))):
            return
        self.triggers.put(edited)
        self._ach("trigger.save", source=edited.kind, cron=edited.cron,
                  custom=edited.kind == schedule.CRON and all(edited.cron != c for _l, c in schedule.PRESETS))
        self.notify(f"{cmd.title}: {edited.describe()}", title=tr("Trigger saved"), timeout=4, markup=False)

    async def _prepare_trigger(self, cmd: Command, trigger: schedule.Trigger) -> tuple[Command, dict[str, Any]]:
        """Parameter eines unbeaufsichtigten Laufs. Geht es nicht ohne Dialog, wird daraus ein
        normaler Fehler-Lauf: So steht er in Ausgabe, Verlauf und (falls an) Benachrichtigung."""
        assert cmd.plugin is not None
        params: dict[str, Any] = {}
        try:
            if self.registry.needs_setup(cmd.plugin.id):
                raise CommandError(tr("{name} is not set up yet.", name=cmd.plugin.name),
                                   hint=tr("Fill in the settings with Ctrl+E."))
            config = self.registry.config_for(cmd)
            choices, errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
            for p in cmd.params:
                value = trigger.params.get(p.name)
                if value is not None and p.name in errors:
                    raise ValueError(tr("“{label}”: {problem}", label=p.label, problem=errors[p.name]))
                if value is not None:
                    value = p.parse(value, choices.get(p.name))
                if value is None:
                    value = p.default_value(config)
                if value is None and p.required:
                    raise ValueError(tr("“{label}” is required.", label=p.label))
                params[p.name] = value
            return cmd, params
        except Exception as exc:  # noqa: BLE001 – auch Plugin-Code (Standardwerte)
            problem = exc if isinstance(exc, CommandError) else CommandError(
                tr("Invalid trigger parameters: {exc}", exc=exc), hint=tr("Edit the trigger in the “Triggers” tab."))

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
            self._skip_trigger(trigger, tr("The session is still busy, or all sessions are already open."))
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
                    title=tr("Trigger skipped"), severity="warning", timeout=6, markup=False)

    def _enqueue(self, triggers: Iterable[schedule.Trigger]) -> list[schedule.Trigger]:
        """Gleichzeitig fällige Trigger vormerken. Wartet dieselbe Aktion (gleiche Parameter) schon, genügt das."""
        added = []
        for trigger in triggers:
            if any(t.command == trigger.command and t.params == trigger.params for t in self._trigger_queue):
                self._skip_trigger(trigger, tr("The same action is already waiting in the queue."))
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
            self.notify(tr("Actions on quit are still running. Ctrl+Q quits immediately."),
                        title=tr("cremetui is quitting"),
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
                rec.started.strftime(tr("%m-%d %H:%M:%S")),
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
        md = [tr("## Loaded plugins"), ""]
        for loaded in self.registry.plugins.values():
            p = loaded.plugin
            parts = []
            if p.commands:
                parts.append(trn("{n} command", "{n} commands", len(p.commands)))
            if p.themes:
                parts.append(trn("{n} theme", "{n} themes", len(p.themes)))
            if p.settings:
                parts.append(tr("⚠ not set up yet (Ctrl+E)") if self.registry.needs_setup(p.id)
                             else tr("set up"))
            md.append(f"- **{p.icon} {p.name}** `{p.id}` v{p.version} – {p.description}  \n"
                      f"  {', '.join(parts) or tr('empty')} · {tr('Source')}: `{loaded.source}`")
        if self.registry.skipped:
            md += ["", tr("**Disabled:** ") + ", ".join(f"`{s}`" for s in self.registry.skipped)]
        md += ["", tr("Switch plugins off or on: Ctrl+P → “Settings: Plugins”.")]
        if self.registry.errors:
            md += ["", tr("## ⚠ Problems"), ""]
            md += [f"- `{e.source}`: {e.message}" for e in self.registry.errors]
            md += ["", tr("_Details including traceback in creme.log._")]
        md += [
            "", tr("## Paths"), "",
            # Seit 2.2 stehen alle Einstellungen in settings.json, eine config.toml gibt es nicht mehr
            tr("- Settings: `{path}`", path=self.registry.store.path),
            tr("- Triggers: `{path}`", path=self.triggers.path),
            tr("- Your own plugins: `{path}`", path=paths.user_plugin_dir()),
            tr("- Logs & history: `{path}`", path=paths.log_dir()),
        ]
        session.query_one("#plugins-info", Markdown).update("\n".join(md))

    def action_help(self) -> None:
        md = [
            tr("## Usage"), "",
            tr("| Key | Action |"), "|---|---|",
            tr("| ↑ ↓ / click | Select a command (does not start it yet) |"),
            tr("| Enter / double-click / ► Run | Run the selected command |"),
            tr("| Ctrl+P | Search commands (title, alias such as *nup*, ID) |"),
            tr("| Ctrl+E | Settings of the selected plugin |"),
            tr("| Ctrl+P → “Settings: General” | Language, appearance, random theme, achievements, updates |"),
            tr("| Ctrl+P → “Coding agents” | Default agent, terminal, extra arguments (for all plugins) |"),
            tr("| “Triggers” tab | Run an action on a schedule or when starting/quitting (N = new, F = all) |"),
            tr("| Ctrl+P → “Notifications” | Operating system notification after an action, per action |"),
            tr("| Ctrl+P → “AI functions” | Optional AI (read-only): backends, models, fallback |"),
            tr("| Ctrl+T | Change theme |"),
            tr("| Esc | Cancel the running command / close a dialog |"),
            tr("| Drag with the mouse, then Ctrl+C or right-click | Select and copy output (double-click: word, "
               "third click: everything) |"),
            tr("| Ctrl+L | Clear output |"),
            tr("| Ctrl+N | New session (work in parallel while a command is running) |"),
            tr("| Ctrl+← / Ctrl+→ | Previous / next session |"),
            tr("| Click on a tab / × | Switch / close a session (tabs appear from two sessions) |"),
            tr("| Tab | Move the focus (commands → tabs → output) |"),
            tr("| F (in the Achievements tab) | Filter: earned → all → not earned yet |"),
            tr("| Ctrl+P → “Reset achievements” | Delete all achievements and counters (asks first) |"),
            tr("| F1 | This help |"),
            tr("| Ctrl+Q | Quit |"),
            "",
        ]
        for loaded in self.registry.plugins.values():
            p = loaded.plugin
            if not p.commands:
                continue
            md += [f"## {p.icon} {p.name}", "", p.description, "",
                   tr("| Command | Alias | Key | Description |"), "|---|---|---|---|"]
            for c in p.commands:
                key = self.registry.key_for(c.full_id)
                md.append(f"| **{c.title}** | {', '.join(c.aliases)} | {key.upper() if key else ''} | {c.description} |")
            md.append("")
        md += [tr("## Output & logs"), "",
               tr("Every run is logged with its complete output in `{path}` (`creme.log` and `history.jsonl`). The "
                  "**History** tab lets you view earlier runs again.", path=paths.log_dir())]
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
            self.notify(tr("AI reachable again: {name}.", name=new.name), title=tr("AI"), timeout=5)
        elif new is not None and old is not None:
            names = [b.id for b in self.ai.order()]
            if after in names and before in names and names.index(after) < names.index(before):
                self.notify(tr("AI switches to {name} (instead of {previous}).", name=new.name, previous=old.name),
                            title=tr("AI"), timeout=5)
            else:
                self.notify(tr("{name} not reachable – {successor} takes over.", name=old.name, successor=new.name),
                            title=tr("AI"),
                            severity="warning", timeout=6)
        elif old is not None:
            self.notify(tr("{name} not reachable – AI offline.", name=old.name), title=tr("AI"), severity="warning",
                        timeout=6)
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
            self.notify(tr("Something is already running in this session. Ctrl+N opens a new session."),
                        severity="warning")
            return None
        return session

    def action_ai_explain(self) -> None:
        rec = next((r for r in reversed(self.history) if r.status == "error"), None)
        if rec is None:
            self.notify(tr("No failed run in the history."), severity="information")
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
        await self._ai_answer(session, tr("AI · Explain error: {title}", title=rec.title), prompt, "explain")

    def _release(self, session: SessionView) -> None:
        session.busy = False
        session.worker = None
        self.refresh_bindings()

    def action_ai_history(self) -> None:
        if not self.history:
            self.notify(tr("The history is still empty."), severity="information")
            return
        if (session := self._ai_session()) is not None:
            session.busy = True
            session.worker = self._ai_history(session)

    @work(exclusive=False, group="ai", exit_on_error=False)
    async def _ai_history(self, session: SessionView) -> None:
        rows = [f"{r.started:%a %Y-%m-%d %H:%M} | {r.title} ({r.command_id}) | {r.status} | {r.duration:.1f}s | "
                f"{r.message[:100]}" for r in self.history[-80:]]
        await self._ai_answer(session, tr("AI · Analyse history"), ai.history_prompt(rows), "history")

    async def _ai_answer(self, session: SessionView, title: str, prompt: str, action: str) -> None:
        """Frage stellen, Antwort als reinen Text in die Ausgabe schreiben. Läuft im Worker."""
        out = session.query_one(OutputView)
        try:
            session.query_one(TabbedContent).active = "tab-output"
            out.add_rule(title, datetime.now())
            self._set_status(session, tr("AI is thinking …  (Esc cancels)"), busy=True)
            self.refresh_bindings()
            try:
                answer = await self.ai.ask(prompt, system=ai.ADVISORY, action=action)
                self._ach("ai.answer", action=action)
            except CommandError as exc:
                out.add_line(OutputLine("error", str(exc)))
                if exc.hint:
                    out.add_line(OutputLine("info", tr("Tip: {hint}", hint=exc.hint)))
                self._set_status(session, tr("✖ AI: {exc}", exc=exc))
                return
            for line in answer.text.splitlines():
                out.add_line(OutputLine("out", line))
            where = tr("local") if answer.local else "remote"
            out.add_line(OutputLine("info", tr("AI answer from {backend} · {model} ({where}). Just a suggestion, "
                                               "nothing was executed.",
                                               backend=answer.backend, model=answer.model, where=where)))
            self._note_ai(answer)
            self._set_status(session, f"✦ {title.partition(' · ')[2] or title}")
        except asyncio.CancelledError:
            out.add_line(OutputLine("warn", tr("Cancelled.")))
            self._set_status(session, tr("■ AI request cancelled"))
            raise
        except Exception:  # noqa: BLE001
            log.exception("KI-Anfrage fehlgeschlagen")
            self.notify(tr("Internal error – details in creme.log"), severity="error")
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
            out.add_rule(tr("AI · Check backends"), datetime.now())
            results = await self.ai.describe()
            if not results:
                out.add_line(OutputLine("warn", tr("No backend configured (Settings: AI functions).")))
            for backend, probe in results:
                where = tr("local") if self.ai.is_local(backend) else "remote"
                if probe.ok:
                    models = ", ".join(probe.models[:8]) or tr("none reported")
                    model = self.ai.configured_model(backend) or (probe.models[0] if probe.models else "?")
                    out.add_line(OutputLine("success", tr("{name} ({where}): reachable · model {model}",
                                                          name=backend.name, where=where, model=model)))
                    out.add_line(OutputLine("out", tr("Reported models: {models}", models=models)))
                else:
                    out.add_line(OutputLine("warn", f"{backend.name} ({where}): {probe.error}"))
            self._q(TopBar).set_ai(await self.ai.status())
        except Exception:  # noqa: BLE001
            log.exception("KI-Backends nicht geprüft")
            self.notify(tr("Internal error – details in creme.log"), severity="error")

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
            self._set_status(session, tr("AI is looking for the right command …"), busy=True)
            try:
                catalog, choices = await asyncio.to_thread(self._command_catalog)
                answer = await self.ai.ask(ai.command_prompt(wish, catalog), system=ai.ADVISORY, action="command")
                self._ach("ai.answer", action="command")
            except CommandError as exc:
                self.notify(f"{exc}" + (f"\n{exc.hint}" if exc.hint else ""), title=tr("AI"), severity="error",
                            timeout=8)
                self._set_status(session, tr("✖ AI: {exc}", exc=exc))
                return
            self._note_ai(answer)
            found, reason = ai.validate_suggestions(answer.text, self.registry.commands, choices)
            self._set_status(session, tr("ready"))
            if not found:
                self.notify(tr("No matching command found ({reason}).", reason=reason), title=tr("AI"),
                            severity="warning", timeout=6)
                return
            suggestion = found[0]
            if len(found) > 1:  # mehrdeutig: auswählen lassen (oder alles verwerfen)
                index = await self.push_screen_wait(SuggestionDialog(
                    tr("✦ Several commands match"), tr("“{wish}” is ambiguous. Which command do you mean?", wish=wish),
                    [self._suggestion_option(s) for s in found]))
                if index is None:
                    self._ach("dialog.cancel", what="suggestions", command=None)
                    return
                suggestion = found[index]
            note = (tr("✦ AI suggestion") + (f": {suggestion.reason}" if suggestion.reason else "")
                    + tr(". Please check."))
            self.request_run(suggestion.command, prefill=suggestion.params, note=note)
        except Exception:  # noqa: BLE001
            log.exception("KI-Befehlsvorschlag fehlgeschlagen")
            self.notify(tr("Internal error – details in creme.log"), severity="error")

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
            system = (tr("{persona}\n\nYou are the mascot in cremetui, a terminal UI. Reply in English with exactly "
                         "one short sentence in character, without Markdown.",
                         persona=mascot.persona))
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
            self._achievement_toast(f"{a.title} – {a.text}", tr("★ Achievement earned"))
        if len(new) > 3:
            self._achievement_toast(tr("… and {count} more. See the “Achievements” tab.", count=len(new) - 3),
                                    tr("★ Achievements"))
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
            question = (tr("All {n} earned achievements and all their counters will be deleted. This cannot be "
                           "undone. Continue?", n=n))
            if not await self.push_screen_wait(ConfirmDialog(tr("Reset achievements?"), question)):
                return
            self.achievements.queue.clear()  # Ereignisse von vorher nicht mehr verbuchen
            self.trophies.reset()
            for session in self.sessions():
                session.query_one(TrophyCase).refresh_view()
            log.info("Achievements zurückgesetzt (%d entfernt)", n)
            self.notify(tr("All achievements reset. Here's to a fresh start!"), title=tr("★ Achievements"), timeout=5)
        except Exception:  # noqa: BLE001
            log.exception("Achievements konnten nicht zurückgesetzt werden")
            self.notify(tr("Internal error – details in creme.log"), severity="error")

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
