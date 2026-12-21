"""Tab „Trigger“ (Liste mit Knöpfen) und Dialog zum Anlegen und Bearbeiten eines Triggers.

Beides zeigt nur an und meldet Wünsche. Speichern und Ausführen macht die App.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, RadioButton, RadioSet, Static

from creme.i18n import tr
from creme.schedule import CRON, EXIT, PRESETS, START, Cron, Trigger, describe_cron, format_time, normalize

PREVIEW_RUNS = 3


class TriggerPanel(Vertical):
    """Trigger des gewählten Befehls, mit ``F`` die Trigger aller Befehle."""

    BINDINGS = [
        Binding("n", "ask('new')", tr("New trigger")),
        Binding("e", "ask('edit')", tr("Edit")),
        Binding("space", "ask('toggle')", tr("On/off")),
        Binding("r", "ask('run')", tr("Run now"), show=False),
        Binding("delete", "ask('delete')", tr("Delete")),
        Binding("f", "show_all", tr("All/selected")),
    ]

    COLUMNS = (tr("Active"), tr("Action"), tr("Trigger"), tr("Next run"))

    class Requested(Message):
        """Nutzer möchte etwas tun: ``new``, ``edit``, ``toggle``, ``run`` oder ``delete``."""

        def __init__(self, what: str, trigger_id: str | None) -> None:
            super().__init__()
            self.what = what
            self.trigger_id = trigger_id

    def __init__(self) -> None:
        super().__init__(id="triggers")
        self.all_commands = False
        self.reload: Callable[[], None] = lambda: None  # setzt die App: Inhalt neu bestimmen

    def compose(self) -> ComposeResult:
        yield Static(id="trigger-head")
        with Horizontal(id="trigger-buttons"):
            for what, label in (("new", tr("+ New")), ("edit", tr("Edit")), ("toggle", tr("On/off")),
                                ("run", tr("Now")), ("delete", tr("Delete")), ("all", tr("All"))):
                yield Button(label, id=f"trigger-{what}", compact=True,
                             variant="primary" if what == "new" else "default")
        yield DataTable(id="trigger-table", cursor_type="row", zebra_stripes=True)

    def show(self, triggers: list[Trigger], title_of: Callable[[str], str], command_title: str | None,
             total: int, now: datetime, note: str = "") -> None:
        """Liste zeichnen. ``command_title`` ist der gewählte Befehl (``None`` = keiner, der Trigger kann)."""
        table = self.query_one("#trigger-table", DataTable)
        keep, cursor = self.selected_id, table.cursor_row
        rows = []
        for t in triggers:
            when = t.next_run(now)
            rows.append((Text("✔", "bold") if t.enabled else Text("·", "dim"), Text(title_of(t.command)),
                         Text(t.describe()), Text(format_time(when) if when else "–")))
        # Breiten selbst bestimmen: DataTable misst neue Zeilen erst verzögert und übersieht beim
        # schnellen Neuzeichnen einzelne, dann wäre Text abgeschnitten.
        table.clear(columns=True)
        for x, label in enumerate(self.COLUMNS):
            table.add_column(label, width=max(len(label), *(row[x].cell_len for row in rows), 0))
        for t, row in zip(triggers, rows):
            table.add_row(*row, key=t.id)
        ids = [t.id for t in triggers]
        if ids:
            table.move_cursor(row=ids.index(keep) if keep in ids else min(cursor, len(ids) - 1))
        if self.all_commands:
            head = tr("All triggers ({total})", total=total)
        elif command_title:
            head = tr("Triggers for “{command_title}” ({count} of {total} in total)",
                      command_title=command_title, count=len(triggers), total=total)
        else:
            head = tr("Select an action on the left to create triggers ({total} in total)", total=total)
        hint = note or tr("Schedules run as long as cremetui is open.")
        self.query_one("#trigger-head", Static).update(Text.assemble((head, "bold"), "\n", (hint, "dim")))
        self.query_one("#trigger-new", Button).disabled = command_title is None
        toggle = self.query_one("#trigger-all", Button)
        toggle.label = tr("Selected") if self.all_commands else tr("All")
        # Button.label löst kein neues Layout aus: Mit width: auto bliebe der Knopf so breit wie die alte
        # Beschriftung („Gewä“ statt „Gewählte“)
        toggle.refresh(layout=True)
        for what in ("edit", "toggle", "run", "delete"):
            self.query_one(f"#trigger-{what}", Button).disabled = not triggers

    @property
    def selected_id(self) -> str | None:
        table = self.query_one("#trigger-table", DataTable)
        if not table.is_valid_row_index(table.cursor_row):
            return None
        return table.ordered_rows[table.cursor_row].key.value

    def action_ask(self, what: str) -> None:
        if what == "new" or self.selected_id is not None:
            self.post_message(self.Requested(what, None if what == "new" else self.selected_id))

    def action_show_all(self) -> None:
        self.all_commands = not self.all_commands
        self.reload()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        what = (event.button.id or "").removeprefix("trigger-")
        if what == "all":
            self.action_show_all()
        else:
            self.action_ask(what)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.action_ask("edit")


class TriggerDialog(ModalScreen[Trigger | None]):
    """Wann soll der Befehl laufen? Vorlage wählen oder Cron-Ausdruck eingeben."""

    BINDINGS = [
        Binding("escape", "cancel", tr("Cancel")),
        Binding("ctrl+s", "save", tr("Save"), priority=True),
    ]

    CUSTOM = "custom"

    def __init__(self, title: str, trigger: Trigger, now: Callable[[], datetime] = datetime.now,
                 has_params: bool = False) -> None:
        super().__init__(classes="dialog-screen")
        self.title_text = title
        self.trigger = trigger
        self.now = now
        self.has_params = has_params
        # (Wert, Text): Wert ist ein Cron-Ausdruck, START, EXIT oder CUSTOM
        self.options = [(cron, label) for label, cron in PRESETS] + [
            (self.CUSTOM, tr("Custom schedule (cron)")),
            (START, tr("When cremetui starts")),
            (EXIT, tr("When cremetui quits")),
        ]

    def _option_for(self, kind: str, cron: str) -> str:
        if kind != CRON:
            return kind
        return cron if any(cron == value for value, _ in self.options) else self.CUSTOM

    def compose(self) -> ComposeResult:
        chosen = self._option_for(self.trigger.kind, self.trigger.cron)
        with Vertical(classes="dialog settings"):
            yield Label(tr("Trigger · {title}", title=self.title_text), classes="dialog-title")
            with VerticalScroll(classes="settings-fields"):
                yield Label(tr("When should it run?"), classes="field-label")
                yield RadioSet(*(RadioButton(label, value=value == chosen) for value, label in self.options),
                               id="trigger-when")
                yield Label(tr("Cron expression"), classes="field-label")
                yield Input(self.trigger.cron, id="trigger-cron", placeholder="z.B. */30 8-17 * * 1-5",
                            disabled=self.trigger.kind != CRON)
                yield Static(tr("Minute hour day month weekday (0 or 7 = Sunday). Example: “*/30 8-17 * * 1-5” = "
                                "every half hour from 8:00 to 17:30 on weekdays."),
                             classes="field-hint")
                yield Static(id="trigger-preview", classes="field-hint")
                yield Static(id="trigger-error", classes="field-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button(tr("Continue to the parameters") if self.has_params else tr("Save (Ctrl+S)"),
                             variant="primary", id="save")
                yield Button(tr("Cancel"), id="cancel")

    def on_mount(self) -> None:
        self._preview()
        self.query_one("#trigger-when").focus()

    @property
    def chosen(self) -> str:
        return self.options[max(0, self.query_one("#trigger-when", RadioSet).pressed_index)][0]

    def _current(self) -> Trigger:
        """Trigger aus den Feldern. Wirft ``ValueError`` bei ungültigem Zeitplan."""
        if self.chosen in (START, EXIT):
            return replace(self.trigger, kind=self.chosen, cron="")
        cron = Cron.parse(self.query_one("#trigger-cron", Input).value)
        return replace(self.trigger, kind=CRON, cron=cron.text)

    def _preview(self) -> None:
        text, error = "", ""
        try:
            trigger = self._current()
            if trigger.kind == START:
                text = tr("Runs every time cremetui has started (also after a restart).")
            elif trigger.kind == EXIT:
                text = (tr("cremetui waits for the action to finish before quitting. Ctrl+Q again quits "
                           "immediately. If only the terminal window is closed, the action does not run."))
            else:
                cron, when, runs = Cron.parse(trigger.cron), self.now(), []
                while len(runs) < PREVIEW_RUNS and (when := cron.next_after(when)) is not None:
                    runs.append(format_time(when))
                text = tr("{schedule} · next runs: {runs}", schedule=describe_cron(trigger.cron), runs=', '.join(runs))
        except ValueError as exc:
            error = str(exc)
        self.query_one("#trigger-preview", Static).update(Text(text))
        self.query_one("#trigger-error", Static).update(Text(error))

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        field = self.query_one("#trigger-cron", Input)
        chosen = self.chosen
        field.disabled = chosen in (START, EXIT)
        if chosen not in (START, EXIT, self.CUSTOM) and normalize(field.value) != chosen:
            field.value = chosen
        self._preview()

    def on_input_changed(self, event: Input.Changed) -> None:
        # Nur wenn wirklich getippt wird (Fokus): Die Vorlage gilt dann nicht mehr
        if event.input.has_focus and self.chosen not in (START, EXIT, self.CUSTOM, normalize(event.value)):
            index = next(i for i, (value, _label) in enumerate(self.options) if value == self.CUSTOM)
            list(self.query(RadioButton))[index].value = True
        self._preview()

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        self.action_save()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.action_save()
        else:
            self.dismiss(None)

    def action_save(self) -> None:
        try:
            trigger = self._current()
        except ValueError:
            self._preview()
            field = self.query_one("#trigger-cron", Input)
            field.disabled = False
            field.focus()
            return
        self.dismiss(trigger)

    def action_cancel(self) -> None:
        self.dismiss(None)
