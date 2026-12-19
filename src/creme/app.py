"""Die creme-Anwendung: Basis, auf die Plugins ihre Befehle und Themes stecken."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from collections.abc import Iterable
from typing import Any

from textual import events, on, work
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Markdown, OptionList, Static, TabbedContent, TabPane
from textual.worker import Worker

from creme import __version__, clipboard, paths, updater
from creme.api import Command
from creme.config import Config, load_config
from creme.logs import get_logger, load_history, setup_logging
from creme.registry import Registry, discover
from creme.runner import OutputLine, RunRecord, execute
from creme.themes import APPEARANCE_ID, appearance_settings, appearance_values, pick_random
from creme.ui.dialogs import ConfirmDialog, HelpScreen, ParamDialog, SettingsDialog, resolve_param_choices
from creme.ui.splash import BootScreen
from creme.ui.palette import CommandsProvider, SettingsProvider, ThemesProvider
from creme.ui.widgets import CommandMenu, MascotView, OutputView, TopBar

log = get_logger("app")

STATUS_LABEL = {"ok": "✔ ok", "error": "✖ Fehler", "cancelled": "■ abgebrochen", "running": "… läuft"}
STATE_FILE = "state.json"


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


class CremeApp(App[int]):
    CSS_PATH = "app.tcss"
    TITLE = "creme"
    COMMANDS = App.COMMANDS | {CommandsProvider, SettingsProvider, ThemesProvider}
    COMMAND_PALETTE_BINDING = "ctrl+p"
    BINDINGS = [
        Binding("ctrl+p", "command_palette", "Befehle", show=False, priority=True),
        Binding("enter", "run_selected", "Ausführen", show=True),
        Binding("f1", "help", "Hilfe"),
        Binding("ctrl+e", "settings", "Einstellungen"),
        Binding("ctrl+t", "pick_theme", "Theme"),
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
        self.state = _load_state()
        self.history: list[RunRecord] = []
        self._worker: Worker | None = None
        self._busy = False
        self._update: Command | None = None  # verfügbares Update (Hintergrund-Prüfung beim Start)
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
        return base.query_one(selector, expect_type) if expect_type else base.query_one(selector)

    @property
    def appearance(self):
        """Darstellungs-Einstellungen (Zufalls-Theme) – Pseudo-Plugin für den Einstellungs-Dialog."""
        return appearance_settings(lambda: self.registry)

    def appearance_values(self) -> dict[str, Any]:
        return appearance_values(self.registry.store.get(APPEARANCE_ID))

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
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Static("BEFEHLE", classes="section-title")
                yield CommandMenu()
                yield MascotView(self._mascot(), animations=anim)
            with Vertical(id="main"):
                yield Static(id="detail")
                with TabbedContent(id="tabs"):
                    with TabPane("Ausgabe", id="tab-output"):
                        yield OutputView()
                    with TabPane("Verlauf", id="tab-history"):
                        yield DataTable(id="history", cursor_type="row", zebra_stripes=True)
                    with TabPane("Plugins", id="tab-plugins"):
                        yield Markdown(id="plugins-info")
        yield Footer()

    def on_mount(self) -> None:
        commands = self._q(CommandMenu)
        commands.populate(self.registry)
        commands.focus()
        table = self._q("#history", DataTable)
        table.add_columns("Zeit", "Befehl", "Status", "Dauer", "Meldung")
        self.history = [RunRecord.from_json(r) for r in load_history(200)]
        self._refresh_history()
        self._refresh_plugins_info()
        self.theme_changed_signal.subscribe(self, self._on_theme_changed)
        self._show_welcome()
        if self.config.update_check:
            self._check_updates()
        log.info("creme %s gestartet (%d Plugins, %d Befehle)",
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
        if self.config.error:
            self.notify(self.config.error, title="Konfiguration", severity="error", timeout=12)
        if self._theme_note:
            self.notify(self._theme_note[0], severity=self._theme_note[1], timeout=5)  # type: ignore[arg-type]
        if self.registry.errors:
            self.notify(f"{len(self.registry.errors)} Problem(e) beim Laden – siehe Tab „Plugins“.",
                        title="Plugins", severity="warning", timeout=10)

    MASCOT_MIN_HEIGHT = 34  # darunter haben die Befehle Vorrang vor dem Maskottchen

    def on_resize(self, event: events.Resize) -> None:
        try:
            self._q(MascotView).display = event.size.height >= self.MASCOT_MIN_HEIGHT
        except NoMatches:
            pass

    def _show_welcome(self) -> None:
        out = self._q(OutputView)
        out.add_line(OutputLine("step", f"Willkommen bei creme {__version__}"))
        out.add_line(OutputLine("info", "↑/↓ Befehl wählen · Enter ausführen · Ctrl+P suchen · F1 Hilfe"))
        if not self.registry.commands:
            out.add_line(OutputLine("warn", "Keine Befehle geladen – siehe Tab „Plugins“."))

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

    def _on_theme_changed(self, _theme) -> None:
        try:
            if not self._q("#detail").is_mounted:
                return
        except NoMatches:
            return
        self._q(MascotView).set_mascot(self._mascot())
        self._q(OutputView).rerender()
        self._q(TopBar).refresh_theme()
        if self._update is not None:  # Update-Eintrag ist in Theme-Farbe gefärbt
            self._q(CommandMenu).populate(self.registry, self._update)
        self._update_detail()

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
        yield SystemCommand("Beenden", "creme beenden (Ctrl+Q)", self.action_quit)

    # ------------------------------------------------------------------ Update

    @work(exclusive=True, group="update", exit_on_error=False)
    async def _check_updates(self) -> None:
        """Hintergrund-Prüfung: Ist origin/main neuer, erscheint „creme aktualisieren“ zuoberst."""
        try:
            repo = updater.find_repo()
            info = await updater.check(repo) if repo else None
            if info is None:
                return
            self._update = cmd = updater.make_command(info)
            self.registry.commands[cmd.full_id] = cmd  # auch über Ctrl+P auffindbar
            self._q(CommandMenu).populate(self.registry, cmd)
            self._update_detail()
            n = len(info.commits)
            self.notify(f"{n} neue Änderung{'en' if n != 1 else ''} – oben in der Liste „{cmd.title}“.",
                        title="Update verfügbar", timeout=8)
        except Exception:  # noqa: BLE001 – Update-Prüfung ist nie ein Grund für Fehler
            log.exception("Update-Prüfung fehlgeschlagen")

    async def _after_update(self) -> None:
        """Nach erfolgreichem Update: Eintrag entfernen und Neustart anbieten (im Worker)."""
        if self._update is not None:
            self.registry.commands.pop(self._update.full_id, None)
            self._update = None
            self._q(CommandMenu).populate(self.registry)
        if await self.push_screen_wait(ConfirmDialog(
                "Neu starten?", "creme wurde aktualisiert. Die Änderungen wirken erst nach einem "
                                "Neustart. Jetzt neu starten?")):
            log.info("Neustart nach Update")
            self.exit(return_code=updater.RESTART_CODE)
        else:
            self._q(TopBar).set_status("Aktualisiert – Neustart beim nächsten Öffnen")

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

    def _selected_id(self) -> str | None:
        return self._q(CommandMenu).selected_id

    def _update_detail(self) -> None:
        detail = self._q("#detail", Static)
        sel = self._selected_id()
        if not sel:
            detail.update("[$text-muted]Kein Befehl ausgewählt.[/]")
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

    def request_run(self, full_id: str) -> None:
        cmd = self.registry.commands.get(full_id)
        if cmd is None:
            self.notify(f"Unbekannter Befehl: {full_id}", severity="error")
            return
        if self._busy:
            self.notify("Es läuft bereits ein Befehl. Esc bricht ihn ab.", severity="warning")
            return
        self._busy = True
        self._worker = self._run_flow(cmd)

    @work(exclusive=False, group="command", exit_on_error=False)
    async def _run_flow(self, cmd: Command) -> None:
        mascot = self._q(MascotView)
        topbar = self._q(TopBar)
        try:
            assert cmd.plugin is not None
            if self.registry.needs_setup(cmd.plugin.id):
                if not await self._edit_settings(cmd.plugin.id, first_run=True):
                    self.notify("Ohne Einstellungen kann der Befehl nicht starten.", severity="warning")
                    return
            config = self.registry.config_for(cmd)
            params: dict[str, Any] = {}
            if cmd.params:
                choices, choice_errors = {}, {}
                if any(p.kind in ("choice", "multi") for p in cmd.params):
                    # choices-Funktionen dürfen langsam sein (z.B. Programme fragen) → im Thread
                    topbar.set_status(f"{cmd.title}: Auswahl wird geladen …", busy=True)
                    choices, choice_errors = await asyncio.to_thread(resolve_param_choices, cmd, config)
                    topbar.set_status("")
                result = await self.push_screen_wait(ParamDialog(cmd, config, choices, choice_errors))
                if result is None:
                    return
                params = result
            if cmd.confirm and not await self.push_screen_wait(ConfirmDialog(cmd.title, cmd.confirm)):
                return

            self.refresh_bindings()
            out = self._q(OutputView)
            self._q(TabbedContent).active = "tab-output"
            out.add_rule(cmd.title, datetime.now())
            mascot.set_state("working")
            topbar.set_status(f"{cmd.title} läuft …  (Esc bricht ab)", busy=True)

            record = await execute(
                cmd, params, config, lambda _r, line: out.add_line(line), self._copy_for_plugin
            )
            self._finish(record)
            if record.command_id == updater.UPDATE_ID and record.status == "ok":
                await self._after_update()
        except Exception:  # noqa: BLE001 – UI-Ablauf darf die App nie beenden
            log.exception("Fehler im Ausführungsablauf von %s", cmd.full_id)
            self.notify("Interner Fehler – Details in creme.log", severity="error")
            mascot.set_state("error")
            topbar.set_status("interner Fehler")
        finally:
            self._busy = False
            self._worker = None
            self.refresh_bindings()

    async def _copy_for_plugin(self, text: str) -> bool:
        """Zwischenablage für ``ctx.copy_to_clipboard``: Systemprogramm, sonst OSC 52."""
        if await clipboard.copy_native(text):
            return True
        if not clipboard.osc52_supported():
            return False
        self.copy_to_clipboard(text)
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
        self._update_detail()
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
        return True

    def action_appearance(self) -> None:
        if self._busy:
            self.notify("Bitte warten, bis der laufende Befehl fertig ist.", severity="warning")
            return
        self._settings_flow(APPEARANCE_ID)

    def action_settings(self, plugin_id: str | None = None) -> None:
        if plugin_id is None:
            sel = self._selected_id() or ""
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
    async def _settings_flow(self, plugin_id: str) -> None:
        try:
            if plugin_id == APPEARANCE_ID:
                await self._edit_appearance()
            else:
                await self._edit_settings(plugin_id)
        except Exception:  # noqa: BLE001
            log.exception("Fehler im Einstellungs-Dialog")
            self.notify("Interner Fehler – Details in creme.log", severity="error")

    def _finish(self, record: RunRecord) -> None:
        self.history.append(record)
        self._refresh_history()
        dur = f"{record.duration:.1f}s"
        mascot = self._q(MascotView)
        topbar = self._q(TopBar)
        if record.status == "ok":
            mascot.set_state("success")
            topbar.set_status(f"✔ {record.title} · {dur}")
            self.notify(f"{record.title} – erledigt ({dur})", severity="information", timeout=4)
        elif record.status == "cancelled":
            mascot.set_state("idle")
            topbar.set_status(f"■ {record.title} abgebrochen")
            self.notify(f"{record.title} abgebrochen", severity="warning", timeout=4)
        else:
            mascot.set_state("error")
            topbar.set_status(f"✖ {record.title}: {record.message}")
            self.notify(record.message, title=record.title, severity="error", timeout=10)

    def action_cancel_run(self) -> None:
        if self._worker and self._busy:
            self._worker.cancel()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "cancel_run":
            return self._busy
        if action == "run_selected":
            sel = self._selected_id() if self.is_mounted else None
            return None if not sel or sel.startswith("plugin:") else True
        return True

    # ------------------------------------------------------------------ Tasten

    def on_key(self, event: events.Key) -> None:
        try:
            self._q(MascotView).poke()
        except Exception:  # noqa: BLE001
            pass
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

    def _refresh_history(self) -> None:
        self.history = self.history[-200:]
        table = self._q("#history", DataTable)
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

    def action_clear_output(self) -> None:
        self._q(OutputView).clear_all()

    # ------------------------------------------------------------------ Plugins & Hilfe

    def _refresh_plugins_info(self) -> None:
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
            f"- Eigene Plugins: `{paths.user_plugin_dir()}`",
            f"- Logs & Verlauf: `{paths.log_dir()}`",
        ]
        self._q("#plugins-info", Markdown).update("\n".join(md))

    def action_help(self) -> None:
        md = [
            "## Bedienung", "",
            "| Taste | Aktion |", "|---|---|",
            "| ↑ ↓ / Maus | Befehl auswählen |",
            "| Enter | Ausgewählten Befehl ausführen |",
            "| Ctrl+P | Befehle suchen (Titel, Alias wie *nup*, ID) |",
            "| Ctrl+E | Einstellungen des gewählten Plugins |",
            "| Ctrl+P → „Darstellung“ | Zufalls-Theme beim Start, Varianten, Ausschlüsse |",
            "| Ctrl+T | Theme wechseln |",
            "| Esc | Laufenden Befehl abbrechen / Dialog schliessen |",
            "| Ctrl+L | Ausgabe leeren |",
            "| Tab | Fokus wechseln (Baum → Tabs → Ausgabe) |",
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
