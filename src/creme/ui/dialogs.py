"""Modale Dialoge: Parameter-Eingabe, Sicherheitsabfrage, Hilfe."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, Checkbox, Input, Label, Markdown, OptionList, RadioButton, RadioSet,
                             SelectionList, Static, TabbedContent, TabPane, TextArea)
from textual.widgets.option_list import Option

from creme.api import Command, Param, Plugin, Setting
from creme.i18n import tr


def resolve_param_choices(
    command: Command, config: dict[str, Any]
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, str]]:
    """Optionen aller Auswahl-Parameter auflösen (darf blockieren → im Thread aufrufen).

    Liefert (Optionen je Parameter, Fehlermeldung je Parameter). Eine fehlerhafte
    ``choices``-Funktion ergibt eine leere Liste statt eines Absturzes.
    """
    choices: dict[str, list[tuple[str, str]]] = {}
    errors: dict[str, str] = {}
    for p in command.params:
        if p.kind not in ("choice", "multi"):
            continue
        try:
            choices[p.name] = p.resolve_choices(config)
        except Exception as exc:  # noqa: BLE001 – Plugin-Code darf den Dialog nie verhindern
            choices[p.name] = []
            errors[p.name] = tr("Choices could not be loaded: {exc}", exc=exc)
    return choices, errors


FILTER_MIN_OPTIONS = 9
"""Ab so vielen Optionen bekommt eine Auswahl (choice/multi) ein Filterfeld."""


def filter_options(options: list[tuple[str, str]], query: str) -> list[int]:
    """Indizes der Optionen, die zum Filter passen.

    Gross-/Kleinschreibung egal, jeder durch Leerzeichen getrennte Begriff muss im Text oder
    im Wert vorkommen (``"api prod"`` findet „prod-api-server“). Leerer Filter = alle.
    """
    terms = query.casefold().split()
    return [i for i, (value, text) in enumerate(options)
            if all(t in f"{text}\n{value}".casefold() for t in terms)]


class ChoiceFilter(Input):
    """Filterfeld über einer langen Auswahl. ↓ oder Enter springt in die Liste."""

    BINDINGS = [Binding("down", "to_list", tr("To the list"), show=False)]

    def __init__(self, param: str) -> None:
        super().__init__(placeholder=tr("Filter … (↓ or Enter: to the list)"), id=f"f-{param}",
                         classes="choice-filter")
        self.param = param

    def action_to_list(self) -> None:
        self.screen.query_one(f"#p-{self.param}").focus()


class ParamDialog(ModalScreen[dict[str, Any] | None]):
    """Fragt die Parameter eines Befehls ab. Enter im letzten Feld oder Ctrl+S = Ausführen, Esc = Abbrechen."""

    BINDINGS = [
        Binding("escape", "cancel", tr("Cancel")),
        Binding("ctrl+s", "submit", tr("Run"), priority=True),
    ]

    def __init__(
        self,
        command: Command,
        config: dict[str, Any],
        choices: dict[str, list[tuple[str, str]]] | None = None,
        choice_errors: dict[str, str] | None = None,
        prefill: dict[str, Any] | None = None,
        note: str | None = None,
        title: str | None = None,
        submit_label: str = tr("Run ⏎"),
    ) -> None:
        super().__init__(classes="dialog-screen")
        self.command = command
        self.config = config
        self.prefill = prefill or {}  # vorgeschlagene Werte (z.B. von der KI), sichtbar und änderbar
        self.note = note
        self.submit_label = submit_label
        self.title_text = title or command.title  # z.B. mit Plugin davor, wenn die KI vorschlägt
        if choices is None:
            choices, choice_errors = resolve_param_choices(command, config)
        self.choices = choices
        self.choice_errors = choice_errors or {}
        # Mehrfachauswahl mit Filter: Auswahl auch der gerade ausgeblendeten Optionen merken
        self._multi_chosen: dict[str, set[str]] = {}
        self._multi_visible: dict[str, set[str]] = {}

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog params"):
            # Inhalt scrollt, die Buttons bleiben unten angedockt: Auch sehr lange Auswahllisten
            # schieben den Dialog nie aus dem Bild.
            with VerticalScroll(classes="dialog-body"):
                yield Label(self.title_text, classes="dialog-title")
                yield Static(self.command.description, classes="dialog-text")
                if self.note:
                    yield Static(self.note, classes="dialog-note")
                for p in self.command.params:
                    yield from self._field(p, self.prefill.get(p.name, p.default_value(self.config)))
            with Horizontal(classes="dialog-buttons"):
                yield Button(self.submit_label, variant="primary", id="ok")
                yield Button(tr("Cancel"), id="cancel")

    def _field(self, p: Param, default: Any) -> ComposeResult:
        if p.kind == "bool":
            yield Checkbox(p.label, bool(default), id=f"p-{p.name}")
        elif p.kind in ("choice", "multi"):
            options = self.choices.get(p.name, [])
            yield Label(p.label + (" *" if p.required else ""), classes="field-label")
            filtered = len(options) >= FILTER_MIN_OPTIONS
            if filtered:
                yield ChoiceFilter(p.name)
            widget: RadioSet | SelectionList[str]
            if p.kind == "choice":
                widget = RadioSet(*(RadioButton(text, value=(v == str(default))) for v, text in options),
                                  id=f"p-{p.name}", classes="choice-field")
            else:
                chosen = {str(v) for v in (default or [])}
                if filtered:
                    self._multi_chosen[p.name] = {v for v, _ in options if v in chosen}
                    self._multi_visible[p.name] = {v for v, _ in options}
                widget = SelectionList[str](*((text, v, v in chosen) for v, text in options),
                                            id=f"p-{p.name}", classes="multi-field")
            widget.disabled = not options
            yield widget
            if filtered:
                yield Static("", id=f"n-{p.name}", classes="field-hint filter-count")
            if p.name in self.choice_errors:
                yield Static(self.choice_errors[p.name], classes="field-error")
            elif not options:
                yield Static(tr("No choices available."), classes="field-hint")
        else:
            # Leeres Feld = Standardwert (wie ein weggelassenes Argument in der Shell)
            hint = p.placeholder or (tr("Default: {default}", default=default) if default not in (None, "") else "")
            yield Label(p.label + (" *" if p.required else ""), classes="field-label")
            yield Input(
                self._prefill_text(p.name),
                placeholder=hint,
                id=f"p-{p.name}",
                type={"int": "integer", "float": "number"}.get(p.kind, "text"),
            )
        if p.description:
            yield Static(p.description, classes="field-hint")
        yield Static("", id=f"e-{p.name}", classes="field-error")

    def _prefill_text(self, name: str) -> str:
        value = self.prefill.get(name)
        if value is None:
            return ""
        return f"{value:g}" if isinstance(value, float) else str(value)

    def on_mount(self) -> None:
        fields = [w for w in self.query("Input, Checkbox, RadioSet, SelectionList") if not w.disabled]
        (fields[0] if fields else self.query_one("#ok", Button)).focus()

    def _raw(self, p: Param) -> Any:
        widget = self.query_one(f"#p-{p.name}")
        if isinstance(widget, RadioSet):
            options = self.choices.get(p.name, [])
            index = widget.pressed_index
            return options[index][0] if 0 <= index < len(options) else None
        if isinstance(widget, SelectionList):
            if p.name in self._multi_chosen:  # mit Filter: auch ausgeblendete gewählte Optionen
                chosen = self._multi_chosen[p.name]
                return [v for v, _ in self.choices.get(p.name, []) if v in chosen]
            return list(widget.selected)
        return widget.value  # type: ignore[attr-defined]

    # ------------------------------------------------------------ Filter langer Auswahlen
    def _apply_filter(self, name: str, query: str) -> None:
        options = self.choices.get(name, [])
        hits = filter_options(options, query)
        widget = self.query_one(f"#p-{name}")
        if isinstance(widget, RadioSet):
            visible = set(hits)
            for i, button in enumerate(widget.query(RadioButton)):
                button.display = i in visible
                button.disabled = i not in visible  # Pfeiltasten überspringen Ausgeblendetes
            # Markierung auf den ersten Treffer setzen, wenn die bisherige verschwunden ist
            # (RadioSet bietet dafür keine öffentliche API, _selected ist sein Cursor).
            if widget._selected not in visible:
                widget._selected = hits[0] if hits else None
        elif isinstance(widget, SelectionList):
            chosen = self._multi_chosen[name]
            self._multi_visible[name] = {options[i][0] for i in hits}
            widget.clear_options()
            widget.add_options([(options[i][1], options[i][0], options[i][0] in chosen) for i in hits])
        count = self.query_one(f"#n-{name}", Static)
        if not query.strip():
            count.update("")
        elif hits:
            count.update(tr("{count} of {total} entries", count=len(hits), total=len(options)))
        else:
            count.update(tr("No matches."))

    def on_input_changed(self, event: Input.Changed) -> None:
        if isinstance(event.input, ChoiceFilter):
            event.stop()
            self._apply_filter(event.input.param, event.value)

    def on_selection_list_selected_changed(self, event: SelectionList.SelectedChanged) -> None:
        name = (event.selection_list.id or "").removeprefix("p-")
        if name in self._multi_chosen:
            visible = self._multi_visible[name]
            self._multi_chosen[name] = (self._multi_chosen[name] - visible) | set(event.selection_list.selected)

    def _filter_submitted(self, field: ChoiceFilter) -> None:
        """Enter im Filter: ein einziger Treffer einer Einfachauswahl wird gleich gewählt."""
        widget = self.query_one(f"#p-{field.param}")
        if isinstance(widget, RadioSet):
            hits = filter_options(self.choices.get(field.param, []), field.value)
            if len(hits) == 1:
                button = list(widget.query(RadioButton))[hits[0]]
                if not button.value:
                    button.value = True
        widget.focus()

    def _collect(self) -> dict[str, Any] | None:
        values: dict[str, Any] = {}
        ok = True
        for p in self.command.params:
            error = self.query_one(f"#e-{p.name}", Static)
            try:
                value = p.parse(self._raw(p), self.choices.get(p.name) if p.kind in ("choice", "multi") else None)
                if value is None:
                    value = p.default_value(self.config)
                    if value is None and p.required:
                        raise ValueError(tr("“{label}” is required.", label=p.label))
                values[p.name] = value
                error.update("")
            except ValueError as exc:
                error.update(str(exc))
                ok = False
        return values if ok else None

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if isinstance(event.input, ChoiceFilter):
            self._filter_submitted(event.input)
            return
        inputs = [i for i in self.query(Input) if not isinstance(i, ChoiceFilter)]
        if event.input is inputs[-1]:
            self._submit()
        else:
            inputs[inputs.index(event.input) + 1].focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "ok":
            self._submit()
        else:
            self.dismiss(None)

    def _submit(self) -> None:
        values = self._collect()
        if values is not None:
            self.dismiss(values)

    def action_submit(self) -> None:
        self._submit()

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmDialog(ModalScreen[bool]):
    BINDINGS = [
        Binding("escape,n", "answer(False)", tr("No")),
        Binding("j,y", "answer(True)", tr("Yes")),
    ]

    def __init__(self, title: str, message: str, yes: str = tr("Yes, continue (Y)"),
                 no: str = tr("Cancel (N)")) -> None:
        super().__init__(classes="dialog-screen")
        self.title_text = title
        self.message = message
        self.labels = yes, no

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog dialog-warning"):
            yield Label(f"▲ {self.title_text}", classes="dialog-title")
            yield Static(self.message, classes="dialog-text")
            with Horizontal(classes="dialog-buttons"):
                yield Button(self.labels[0], variant="warning", id="yes")
                yield Button(self.labels[1], id="no")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()  # sicherer Default

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)


class SuggestionDialog(ModalScreen[int | None]):
    """Mehrere passende Befehle (z.B. von der KI): einen wählen oder alle verwerfen.

    ``options`` sind (Titelzeile, Erklärung). Ergebnis: Index der Wahl, ``None`` = verworfen.
    Danach folgt der normale Dialog des Befehls – auch hier wird nichts direkt ausgeführt.
    """

    BINDINGS = [Binding("escape", "dismiss_all", tr("Discard"))]

    def __init__(self, title: str, message: str, options: list[tuple[str, str]]) -> None:
        super().__init__(classes="dialog-screen")
        self.title_text = title
        self.message = message
        self.options = options

    def compose(self) -> ComposeResult:
        from rich.text import Text

        with Vertical(classes="dialog suggestions"):
            yield Label(self.title_text, classes="dialog-title")
            yield Static(self.message, classes="dialog-text")
            yield OptionList(*(Option(Text.assemble((head, "bold"), *(("\n   " + why, "dim"),) if why else ()),
                                      id=f"c-{i}") for i, (head, why) in enumerate(self.options)),
                             id="suggestions")
            with Horizontal(classes="dialog-buttons"):
                yield Button(tr("Select ⏎"), variant="primary", id="pick")
                yield Button(tr("Discard all (Esc)"), id="discard")

    def on_mount(self) -> None:
        options = self.query_one("#suggestions", OptionList)
        options.highlighted = 0
        options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option_index)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "pick":
            index = self.query_one("#suggestions", OptionList).highlighted
            self.dismiss(index if index is not None else None)
        else:
            self.dismiss(None)

    def action_dismiss_all(self) -> None:
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape,f1,q", "dismiss", tr("Close"))]

    def __init__(self, markdown: str) -> None:
        super().__init__(classes="dialog-screen")
        self.markdown = markdown

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog help"):
            yield Label(tr("Help · Esc closes"), classes="dialog-title")
            with VerticalScroll():
                yield Markdown(self.markdown)


class SettingsDialog(ModalScreen[dict[str, Any] | None]):
    """Einstellungen eines Plugins bearbeiten. Ctrl+S speichert, Esc bricht ab."""

    BINDINGS = [
        Binding("escape", "cancel", tr("Cancel")),
        Binding("ctrl+s", "save", tr("Save"), priority=True),
    ]

    def __init__(self, plugin: Plugin, values: dict[str, Any], first_run: bool = False) -> None:
        super().__init__(classes="dialog-screen")
        self.plugin = plugin
        self.values = values
        self.first_run = first_run

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog settings"):
            if self.first_run:
                yield Label(tr("{icon} {name} – first-run setup", icon=self.plugin.icon, name=self.plugin.name),
                            classes="dialog-title")
                yield Static(tr("Before you start, this plugin needs a few details. You can change them any time "
                                "with [b]Ctrl+E[/]."), classes="dialog-text")
            else:
                yield Label(tr("{icon} {name} – settings", icon=self.plugin.icon, name=self.plugin.name),
                            classes="dialog-title")
            groups = self.groups()
            if len(groups) > 1:
                with TabbedContent(id="settings-tabs"):
                    for index, (name, items) in enumerate(groups):
                        with TabPane(name, id=f"sg-{index}"):
                            with VerticalScroll(classes="settings-fields"):
                                for st in items:
                                    yield from self._field(st, self.values.get(st.key, st.default))
            else:
                with VerticalScroll(classes="settings-fields"):
                    for st in self.plugin.settings:
                        yield from self._field(st, self.values.get(st.key, st.default))
            with Horizontal(classes="dialog-buttons"):
                yield Button(tr("Defaults"), id="defaults")
                yield Button(tr("Save (Ctrl+S)"), variant="primary", id="save")
                yield Button(tr("Cancel"), id="cancel")

    GENERAL = tr("General")

    def groups(self) -> list[tuple[str, list[Setting]]]:
        """Einstellungen je Tab (``Setting.group``), in der Reihenfolge des ersten Auftretens."""
        result: dict[str, list[Setting]] = {}
        for st in self.plugin.settings:
            result.setdefault(st.group or self.GENERAL, []).append(st)
        return list(result.items())

    def _field(self, st: Setting, value: Any) -> ComposeResult:
        label = st.label + (" *" if st.required else "")
        if st.kind == "bool":
            yield Checkbox(label, bool(value), id=f"s-{st.key}")
        else:
            yield Label(label, classes="field-label")
            if st.kind == "list":
                yield TextArea(st.to_text(value), id=f"s-{st.key}", classes="list-field",
                               show_line_numbers=False, soft_wrap=False)
            elif st.kind == "choice":
                yield RadioSet(*(RadioButton(text, value=(v == value)) for v, text in st.resolve_choices()),
                               id=f"s-{st.key}")
            elif st.kind == "multi":
                chosen = set(value or [])
                options = [(text, v, v in chosen) for v, text in st.resolve_choices()]
                widget = SelectionList[str](*options, id=f"s-{st.key}", classes="multi-field")
                if not options:
                    widget.disabled = True
                yield widget
            else:
                yield Input(st.to_text(value), id=f"s-{st.key}",
                            placeholder=tr("Default: {default}", default=st.to_text(st.default)) if st.default else "")
        if st.description:
            yield Static(st.description, classes="field-hint")
        yield Static("", id=f"se-{st.key}", classes="field-error")

    def on_mount(self) -> None:
        # Mit Tabs sind die Felder beim Mount evtl. noch nicht aufgebaut → nach dem Aufbau fokussieren
        self.call_after_refresh(self._focus_first)

    def _focus_first(self) -> None:
        fields = self.query("Input, TextArea, Checkbox, RadioSet, SelectionList")
        if fields:
            fields.first().focus()

    def _raw(self, st: Setting) -> Any:
        widget = self.query_one(f"#s-{st.key}")
        if isinstance(widget, TextArea):
            return widget.text
        if isinstance(widget, RadioSet):
            index = widget.pressed_index
            choices = st.resolve_choices()
            return choices[index][0] if 0 <= index < len(choices) else None
        if isinstance(widget, SelectionList):
            return list(widget.selected)
        return widget.value  # type: ignore[attr-defined]

    def _set_widget(self, st: Setting, value: Any) -> None:
        widget = self.query_one(f"#s-{st.key}")
        if isinstance(widget, TextArea):
            widget.text = st.to_text(value)
        elif isinstance(widget, Checkbox):
            widget.value = bool(value)
        elif isinstance(widget, RadioSet):
            for button, (v, _text) in zip(widget.query(RadioButton), st.resolve_choices()):
                button.value = v == value
        elif isinstance(widget, SelectionList):
            widget.deselect_all()
            for v in value or []:
                widget.select(v)
        else:
            widget.value = st.to_text(value)  # type: ignore[attr-defined]

    def collect(self) -> dict[str, Any] | None:
        result: dict[str, Any] = {}
        first_bad: Setting | None = None
        for st in self.plugin.settings:
            error = self.query_one(f"#se-{st.key}", Static)
            try:
                result[st.key] = st.parse(self._raw(st))
                error.update("")
            except ValueError as exc:
                error.update(str(exc))
                first_bad = first_bad or st
        if first_bad is not None:
            self._show_tab_of(first_bad)
            return None
        return result

    def _show_tab_of(self, st: Setting) -> None:
        """Fehler in einem verdeckten Tab: dorthin wechseln und das Feld fokussieren.

        Der Fokus muss mit: Textual zeigt sonst wieder den Tab des fokussierten Felds an.
        """
        for index, (_name, items) in enumerate(self.groups()):
            if st in items:
                try:
                    self.query_one("#settings-tabs", TabbedContent).active = f"sg-{index}"
                except Exception:  # noqa: BLE001 – ohne Tabs: nur fokussieren
                    pass
                break
        try:
            self.query_one(f"#s-{st.key}").focus()
        except Exception:  # noqa: BLE001
            pass

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.focus_next()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.action_save()
        elif event.button.id == "defaults":
            for st in self.plugin.settings:
                self._set_widget(st, st.default)
        else:
            self.dismiss(None)

    def action_save(self) -> None:
        values = self.collect()
        if values is not None:
            self.dismiss(values)

    def action_cancel(self) -> None:
        self.dismiss(None)
