"""Benachrichtigungen: Tab „Meldungen“ (nur lesend) und Einstellungs-Dialog.

Der Tab zeigt, was eingeschaltet ist, und meldet nur den Wunsch, etwas einzustellen. Der Dialog
listet alle Befehle nach Plugin gruppiert, eine Zeile pro Befehl, mit Filter.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import replace

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.coordinate import Coordinate
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Static

from creme.api import Plugin
from creme.i18n import tr
from creme.notifications import EVENTS, OFF, Rule

TITLE_WIDTH = 28
COLUMNS = ((tr("Action"), TITLE_WIDTH), *((label, max(width, len(label))) for label, width in (
    (tr("Success"), 6), (tr("Warnings"), 9), (tr("Errors"), 6), (tr("Any"), 5), ("Plugin", 6), (tr("Display"), 8))))
COL_ALL, COL_PLUGIN, COL_STICKY = 4, 5, 6
ALL = frozenset(EVENTS)
HINT = tr("Plugin = the action's own notifications · short = disappears by itself")
EVENT_LABEL = {"ok": tr("Success"), "warn": tr("Warnings"), "error": tr("Errors")}


def describe_rule(rule: Rule) -> str:
    """Worüber gemeldet wird, z.B. ``Erfolg, Fehler, eigene Meldungen``."""
    parts = [tr("Everything")] if rule.on == ALL else [EVENT_LABEL[e] for e in EVENTS if e in rule.on]
    if rule.plugin:
        parts.append(tr("own notifications"))
    return ", ".join(parts) or tr("off")


class NotifyPanel(Vertical):
    """Eingeschaltete Benachrichtigungen, dazu immer der links gewählte Befehl. Bearbeitet wird im Dialog."""

    BINDINGS = [
        Binding("e", "ask", tr("Set up")),
        Binding("a", "ask(True)", tr("Set up all")),
    ]

    COLUMNS = (tr("Action"), tr("Notifies on"), tr("Display"))

    class Requested(Message):
        """Einstellungen öffnen, gefiltert auf ``command_id`` (``None`` = alle)."""

        def __init__(self, command_id: str | None) -> None:
            super().__init__()
            self.command_id = command_id

    def __init__(self) -> None:
        super().__init__(id="notifications")
        self.chosen: str | None = None  # links gewählter Befehl beim letzten Zeichnen

    def compose(self) -> ComposeResult:
        yield Static(id="notifications-head")
        with Horizontal(id="notifications-buttons"):
            yield Button(tr("Set up"), id="notifications-edit", variant="primary", compact=True)
            yield Button(tr("Set up all"), id="notifications-all", compact=True)
        yield DataTable(id="notifications-table", cursor_type="row", zebra_stripes=True)

    def show(self, entries: list[tuple[str, str, Rule]], chosen: str | None) -> None:
        """Liste ``(Befehl, Titel, Regel)`` zeichnen. Wechselt die Auswahl links, folgt der Cursor."""
        table = self.query_one("#notifications-table", DataTable)
        keep, cursor = self.selected_id, table.cursor_row
        if chosen != self.chosen:
            self.chosen = keep = chosen
        rows = []
        for _id, title, rule in entries:
            style = "" if rule.active else "dim"
            shown = (tr("stays") if rule.sticky else tr("short")) if rule.active else "–"
            rows.append((Text(title, style), Text(describe_rule(rule), style), Text(shown, style)))
        # Breiten selbst bestimmen, siehe TriggerPanel.show
        table.clear(columns=True)
        for x, label in enumerate(self.COLUMNS):
            table.add_column(label, width=max(len(label), *(row[x].cell_len for row in rows), 0))
        ids = [command_id for command_id, _title, _rule in entries]
        for command_id, row in zip(ids, rows):
            table.add_row(*row, key=command_id)
        if ids:
            table.move_cursor(row=ids.index(keep) if keep in ids else min(cursor, len(ids) - 1))
        count = sum(rule.active for _id, _title, rule in entries)
        head = tr("Switched-on notifications ({count})", count=count)
        self.query_one("#notifications-head", Static).update(Text.assemble(
            (head, "bold"), "\n", (tr("Display only. Enter opens the settings of the selected action."), "dim")))
        self.query_one("#notifications-edit", Button).disabled = not ids

    @property
    def selected_id(self) -> str | None:
        table = self.query_one("#notifications-table", DataTable)
        if not table.is_valid_row_index(table.cursor_row):
            return None
        return table.ordered_rows[table.cursor_row].key.value

    def action_ask(self, everything: bool = False) -> None:
        if everything or self.selected_id is not None:
            self.post_message(self.Requested(None if everything else self.selected_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.action_ask(event.button.id == "notifications-all")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        self.action_ask()


class NotifyTable(DataTable):
    BINDINGS = [Binding("space", "select_cursor", tr("Toggle"), show=False)]

    def on_click(self, event: events.Click) -> None:
        """Ein Klick auf ein Häkchen schaltet sofort um.

        DataTable meldet eine Auswahl nur, wenn die Zelle schon markiert ist. Darum hier zuerst
        markieren; der Handler der Basisklasse läuft danach. Ein Klick auf den Namen markiert nur.
        """
        row, column = event.style.meta.get("row", -1), event.style.meta.get("column", -1)
        if row >= 0 and column > 0 and not event.style.meta.get("out_of_bounds"):
            self.move_cursor(row=row, column=column)


class NotifyDialog(ModalScreen[dict[str, Rule] | None]):
    """Pro Befehl: worüber und wie das Betriebssystem benachrichtigt. Ctrl+S speichert, Esc bricht ab.

    Die Zeile eines Plugins schaltet alle seine sichtbaren Befehle gemeinsam: Was der Filter
    ausblendet, ändert sich nie. Ergebnis sind die Regeln aller Befehle der geladenen Plugins.
    """

    BINDINGS = [
        Binding("escape", "cancel", tr("Cancel")),
        Binding("ctrl+s", "save", tr("Save"), priority=True),
        Binding("t", "try_out", tr("Test")),
        Binding("f", "focus_filter", "Filter"),
    ]

    def __init__(self, plugins: Iterable[Plugin], rules: Mapping[str, Rule],
                 test: Callable[[bool], Awaitable[str | None]], selected: str | None = None,
                 filter_text: str = "") -> None:
        super().__init__(classes="dialog-screen")
        self.rules: dict[str, Rule] = {}
        self.notifies: dict[str, str] = {}  # Befehle mit eigenen Meldungen → was sie melden
        self.send_test = test  # (bleibend) → Fehlermeldung oder None
        self.selected = selected
        self.filter_text = filter_text
        # Plugin-Zeile und ihre Befehle: (ID, Zeilentext, durchsuchbarer Text)
        self.groups: list[tuple[str, list[tuple[str, str, str]]]] = []
        for p in plugins:
            if not p.commands:
                continue
            self.rules.update({c.full_id: rules.get(c.full_id, OFF) for c in p.commands})
            self.notifies.update({c.full_id: c.notifies for c in p.commands if c.notifies})
            self.groups.append((f"{p.icon} {p.name}", [
                (c.full_id, f"  {c.title}", " ".join((p.name, c.title, c.full_id, *c.aliases)).casefold())
                for c in p.commands]))
        self.rows = self._matching(filter_text)

    def _matching(self, text: str) -> list[tuple[str, list[str], bool]]:
        """Sichtbare Zeilen: (Text, betroffene Befehle, ist Plugin-Zeile).

        Alle Wörter müssen vorkommen. Eine vollständige Befehls-ID trifft nur genau diesen Befehl.
        """
        text = text.strip()
        words = text.casefold().split()
        rows: list[tuple[str, list[str], bool]] = []
        for head, commands in self.groups:
            hits = [(cid, title) for cid, title, haystack in commands
                    if (cid == text if text in self.rules else all(w in haystack for w in words))]
            if hits:
                rows.append((head, [cid for cid, _title in hits], True))
                rows += [(title, [cid], False) for cid, title in hits]
        return rows

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog settings"):
            yield Label(tr("♪ Notifications – settings"), classes="dialog-title")
            yield Static(tr("Operating system notification when an action has finished. Arrow keys move; Space, "
                            "Enter or a click toggles. A plugin's row applies to all of its actions."),
                         classes="dialog-text")
            yield Input(self.filter_text, id="notify-filter", compact=True,
                        placeholder=tr("Filter (F): action, plugin or ID"))
            yield NotifyTable(id="notify-table", cursor_type="cell")
            yield Static(HINT, id="notify-hint", classes="field-hint")
            with Horizontal(classes="dialog-buttons"):
                yield Button(tr("Test (T)"), id="test")
                yield Button(tr("All off"), id="all-off")
                yield Button(tr("Save (Ctrl+S)"), variant="primary", id="save")
                yield Button(tr("Cancel"), id="cancel")

    def on_mount(self) -> None:
        table = self.query_one(NotifyTable)
        for label, width in COLUMNS:
            table.add_column(label, width=width)
        self._fill()
        table.focus()

    def _fill(self) -> None:
        """Zeilen neu aufbauen (Start und Filter)."""
        table = self.query_one(NotifyTable)
        table.clear()
        for row in self.rows:
            table.add_row(*self._cells(row))
        # Cursor auf den gerade gewählten Befehl, sonst auf den ersten
        start = next((i for i, (_text, ids, head) in enumerate(self.rows)
                      if not head and ids == [self.selected]), 1)
        if self.rows:
            table.move_cursor(row=start, column=1)
        filtered = bool(self.filter_text.strip())
        self.query_one("#all-off", Button).label = tr("Shown ones off") if filtered else tr("All off")
        self.query_one("#notify-hint", Static).update(HINT if self.rows else tr("No action matches the filter."))

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        if event.value != self.filter_text:
            self.filter_text = event.value
            self.rows = self._matching(event.value)
            self._fill()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.query_one(NotifyTable).focus()

    def on_key(self, event: events.Key) -> None:
        if event.key == "down" and self.focused is self.query_one("#notify-filter"):
            event.stop()
            self.query_one(NotifyTable).focus()

    def action_focus_filter(self) -> None:
        self.query_one("#notify-filter").focus()

    def _cells(self, row: tuple[str, list[str], bool]) -> list[Text]:
        title, ids, head = row
        rules = [self.rules[i] for i in ids]

        def mark(hits: list[bool]) -> Text:
            if not hits:  # kein Befehl hier hat eigene Meldungen
                return Text("")
            if all(hits):
                return Text("✔", "bold", justify="center")
            return Text("–" if any(hits) else "·", "dim", justify="center")

        label = Text(title, "bold" if head else "", no_wrap=True)
        label.truncate(TITLE_WIDTH, overflow="ellipsis")
        sticky = {r.sticky for r in rules}
        shown = tr("mixed") if len(sticky) > 1 else (tr("stays") if sticky == {True} else tr("short"))
        active = any(r.active for r in rules)
        return [label, *(mark([e in r.on for r in rules]) for e in EVENTS), mark([r.on == ALL for r in rules]),
                mark([self.rules[i].plugin for i in ids if i in self.notifies]),
                Text(shown, "" if active else "dim")]

    def _refresh_cells(self) -> None:
        table = self.query_one(NotifyTable)
        for y, row in enumerate(self.rows):
            for x, cell in enumerate(self._cells(row)):
                table.update_cell_at(Coordinate(y, x), cell)

    def toggle(self, row: int, column: int) -> None:
        """Umschalten. Mehrere Werte auf einmal: ausgeschaltet wird erst, wenn alle an sind."""
        ids = self.rows[row][1]
        if column == COL_STICKY:
            sticky = not all(self.rules[i].sticky for i in ids)
            for i in ids:
                self.rules[i] = replace(self.rules[i], sticky=sticky)
        elif column == COL_PLUGIN:
            ids = [i for i in ids if i in self.notifies]
            on = not all(self.rules[i].plugin for i in ids)
            for i in ids:
                self.rules[i] = replace(self.rules[i], plugin=on)
        else:
            events = ALL if column in (0, COL_ALL) else frozenset({EVENTS[column - 1]})
            off = all(events <= self.rules[i].on for i in ids)
            for i in ids:
                on = self.rules[i].on
                self.rules[i] = replace(self.rules[i], on=on - events if off else on | events)
        self._refresh_cells()

    def on_data_table_cell_selected(self, event: DataTable.CellSelected) -> None:
        event.stop()
        self.toggle(event.coordinate.row, event.coordinate.column)

    def on_data_table_cell_highlighted(self, event: DataTable.CellHighlighted) -> None:
        """Unter der Tabelle steht, was die Aktion der markierten Zeile selbst meldet."""
        event.stop()
        if event.coordinate.row >= len(self.rows):  # Meldung von vor dem Filtern
            return
        _text, ids, head = self.rows[event.coordinate.row]
        what = "" if head else self.notifies.get(ids[0], "")
        self.query_one("#notify-hint", Static).update(Text(tr("Plugin reports: {what}", what=what) if what else HINT))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.action_save()
        elif event.button.id == "test":
            self.action_try_out()
        elif event.button.id == "all-off":
            self.rules.update({i: OFF for _text, ids, _head in self.rows for i in ids})
            self._refresh_cells()
        else:
            self.dismiss(None)

    def action_try_out(self) -> None:
        self.run_worker(self._try_out(), group="notify-test", exclusive=True, exit_on_error=False)

    async def _try_out(self) -> None:
        """Testmeldung in der Form (kurz/bleibend) der markierten Zeile."""
        if not self.rows:
            return
        sticky = all(self.rules[i].sticky for i in self.rows[self.query_one(NotifyTable).cursor_row][1])
        hint = self.query_one("#notify-hint", Static)
        hint.update(tr("Sending test notification …"))
        error = await self.send_test(sticky)
        form = tr("stays") if sticky else tr("short")
        # Text statt Markup: Fehlermeldungen des Systems können eckige Klammern enthalten
        hint.update(Text(tr("✖ Not shown: {error}", error=error) if error else
                         tr("✔ Test notification sent ({form}). Nothing to see? Check “Do not disturb”.", form=form)))

    def action_save(self) -> None:
        self.dismiss(dict(self.rules))

    def action_cancel(self) -> None:
        self.dismiss(None)
