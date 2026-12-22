"""Widgets der Hauptansicht."""

from __future__ import annotations

import random
import time
from collections import deque
from collections.abc import Iterable
from datetime import datetime
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.color import Color
from textual.content import Content
from textual.message import Message
from textual.geometry import Offset
from textual.selection import SELECT_ALL, Selection
from textual.strip import Strip
from textual.containers import Horizontal
from textual.timer import Timer
from rich.table import Table
from textual.widgets import OptionList, RichLog, Static
from textual.widgets.option_list import Option

from creme import __version__
from creme.api import Command, Mascot
from creme.i18n import tr
from creme.runner import OutputLine, RunRecord
from creme.ui.clicks import ClickCounter

if TYPE_CHECKING:
    from creme.registry import Registry


# Stile des zuletzt benutzten Themes: (Theme, Variablen, fertige Stile). ``get_css_variables`` berechnet die
# ganze Palette bei jedem Aufruf neu, das wäre bei viel Ausgabe der grösste Teil der Laufzeit.
_styles: tuple[Any, dict[str, str], dict[tuple[str, bool, bool, bool], Style]] | None = None


def theme_style(widget, var: str, *, bold: bool = False, dim: bool = False, italic: bool = False) -> Style:
    """Rich-Style aus einer Theme-Variablen (z.B. 'success')."""
    global _styles
    app = widget.app
    theme = app.current_theme
    if _styles is None or _styles[0] is not theme:
        _styles = (theme, app.get_css_variables(), {})
    _theme, variables, styles = _styles
    key = (var, bold, dim, italic)
    style = styles.get(key)
    if style is None:
        try:
            color = Color.parse(variables[var]).rich_color
        except Exception:  # noqa: BLE001 – unbekannte Variable: neutraler Stil
            color = None
        style = styles[key] = Style(color=color, bold=bold, dim=dim, italic=italic)
    return style


@lru_cache(maxsize=256)
def _parse_markup(markup: str) -> Content:
    """Maskottchen-Bilder wiederholen sich ständig: nur einmal parsen (Farben löst erst das Zeichnen auf)."""
    return Content.from_markup(markup)


# --------------------------------------------------------------------------- Kopfzeile


class TopBar(Horizontal):
    """Logo (mit gelegentlichem Schimmer) samt Version, Statuszeile, KI-Anzeige (nur wenn KI an), Uhr."""

    class AiClicked(Message):
        """Klick auf die KI-Anzeige – die App öffnet die KI-Einstellungen."""

    SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    LOGO = ("creme", "tui")  # zweifarbig: Akzent- und Hauptfarbe

    def __init__(self, animations: bool = True) -> None:
        super().__init__(id="topbar")
        self.animations = animations
        self._status = tr("ready")
        self._busy = False
        self._tick = 0
        self._shimmer = -1
        self._clock_text = Text()
        self._ai: tuple[str, str] | None = None  # (Text, Theme-Variable); None = ausgeblendet

    def compose(self):
        yield Static(id="logo")
        yield Static(id="status")
        ai = Static(id="ai-status")
        ai.display = False
        ai.tooltip = tr("AI backend · click: settings")
        yield ai
        yield Static(id="clock")

    def set_ai(self, status) -> None:
        """KI-Anzeige: ``None`` bzw. ausgeschaltet = unsichtbar, sonst Backend · Modell oder offline."""
        if status is None or not status.enabled:
            self._ai = None
        elif status.online:
            where = tr("local") if status.local else "remote"
            self._ai = (f"✦ {status.backend} · {status.model} ({where})", "success")
        else:
            self._ai = (tr("✦ AI offline"), "warning")
        self._render_ai()

    @property
    def ai_text(self) -> str:
        return self._ai[0] if self._ai else ""

    def _render_ai(self) -> None:
        widget = self.query_one("#ai-status", Static)
        widget.display = self._ai is not None
        if self._ai:
            widget.update(Text(self._ai[0] + "  ", theme_style(self, self._ai[1])))

    def on_click(self, event: events.Click) -> None:
        if event.widget is not None and event.widget.id == "ai-status":
            self.post_message(self.AiClicked())

    def on_mount(self) -> None:
        self._render_logo()
        self._render_status()
        self._render_clock()
        self.set_interval(0.12, self._tick_animation)
        self.set_interval(1, self._render_clock)
        if self.animations:
            self.set_interval(9, self._start_shimmer)

    def set_status(self, text: str, busy: bool = False) -> None:
        self._status, self._busy = text, busy
        self._render_status()

    def _start_shimmer(self) -> None:
        if self._shimmer < 0:
            self._shimmer = 0

    def _tick_animation(self) -> None:
        self._tick += 1
        if self._shimmer >= 0:
            self._shimmer += 1
            if self._shimmer > len("".join(self.LOGO)) + 2:
                self._shimmer = -1
            self._render_logo()
        if self._busy:
            self._render_status()

    def _render_logo(self) -> None:
        text = Text(" 🦥 ")
        accent, primary = theme_style(self, "accent", bold=True), theme_style(self, "primary", bold=True)
        glow = theme_style(self, "foreground", bold=True)
        first, second = self.LOGO
        for i, ch in enumerate(first + second):
            base = accent if i < len(first) else primary
            text.append(ch, glow if i == self._shimmer - 1 else base)
        text.append(f" v{__version__}", theme_style(self, "foreground", dim=True))
        self.query_one("#logo", Static).update(text)

    def _render_status(self) -> None:
        if self._busy:
            spin = self.SPINNER[self._tick % len(self.SPINNER)] if self.animations else "…"
            text = Text(f"{spin} {self._status}", theme_style(self, "warning"))
        else:
            text = Text(self._status, theme_style(self, "foreground", dim=True))
        self.query_one("#status", Static).update(text)

    WEEKDAYS = (tr("Mon"), tr("Tue"), tr("Wed"), tr("Thu"), tr("Fri"), tr("Sat"), tr("Sun"))

    def _render_clock(self) -> None:
        now = datetime.now()
        text = Text(f"{self.WEEKDAYS[now.weekday()]} {now.strftime(tr('%Y-%m-%d'))}  ",
                    theme_style(self, "foreground", dim=True))
        text.append(f"{now:%H:%M} ", theme_style(self, "foreground"))
        if text != self._clock_text or text.spans != self._clock_text.spans:  # sonst jede Sekunde neues Layout
            self._clock_text = text
            self.query_one("#clock", Static).update(text)

    def refresh_theme(self) -> None:
        self._render_logo()
        self._render_status()
        self._render_ai()
        self._render_clock()


# --------------------------------------------------------------------------- Maskottchen


class MascotView(Static):
    """Animiertes Maskottchen mit Sprechblase. Schläft nach längerer Inaktivität ein."""

    SLEEP_AFTER = 90.0
    HOLD = {"success": 6.0, "error": 8.0}
    SPECIAL_CLICKS = 5  # Easter Egg: so oft schnell hintereinander klicken → Spezialauftritt

    class SpecialRequested(Message):
        """Easter Egg ausgelöst – die App entscheidet, ob es gerade passt (nicht während Befehlen)."""

    class StateChanged(Message):
        """Zustand gewechselt (z.B. eingeschlafen) – nur zur Information, z.B. für Achievements."""

        def __init__(self, state: str) -> None:
            super().__init__()
            self.state = state

    def __init__(self, mascot: Mascot | None, animations: bool = True) -> None:
        super().__init__(id="mascot")
        self.mascot = mascot
        self.animations = animations
        self.state = "idle"
        self._frame = 0
        self._timer: Timer | None = None
        self._state_since = time.monotonic()
        self._last_poke = time.monotonic()
        self._quip = ""
        self._shape: tuple[Any, ...] | None = None  # bestimmt die Höhe des zuletzt gezeichneten Bilds
        self._pending_cheer: str | None = None  # Achievement-Jubel, der auf Ruhe wartet
        self._clicks = ClickCounter(self.SPECIAL_CLICKS)
        self._clock = time.monotonic  # für Tests austauschbar

    def on_click(self, event: events.Click) -> None:
        self.poke()
        if self._clicks.feed(self._clock()):
            self.post_message(self.SpecialRequested())

    def on_mount(self) -> None:
        self.set_interval(5, self._check_sleep)
        self.set_state("idle")

    def set_mascot(self, mascot: Mascot | None) -> None:
        self.mascot = mascot
        self.set_state(self.state)

    def poke(self) -> None:
        self._last_poke = time.monotonic()
        if self.state == "sleep":
            self.set_state("idle")

    def set_state(self, state: str) -> None:
        if state == "idle" and self._pending_cheer:  # wartender Achievement-Jubel statt Ruhe
            quip, self._pending_cheer = self._pending_cheer, None
            self.set_state("success")
            self._quip = quip
            self._draw()
            return
        if state != self.state:
            self.post_message(self.StateChanged(state))
        self.state = state
        self._frame = 0
        self._state_since = time.monotonic()
        quips = self.mascot.quips.get(state, []) if self.mascot and state != "special" else []
        self._quip = random.choice(quips) if quips else ""
        if self._timer:
            self._timer.stop()
            self._timer = None
        if self.animations and self.mascot:
            self._timer = self.set_interval(self.mascot.interval_for(state), self._next_frame)
        elif state == "special" and self.mascot and self.mascot.special:
            # ohne Animationen: erster Frame, aber gleich lange sichtbar wie animiert
            self._timer = self.set_timer(self.special_duration(), lambda: self.set_state("idle"))
        self._draw()

    def celebrate(self, quip: str) -> None:
        """Kurz jubeln (Zustand ``success``) mit festem Spruch, z.B. für ein neues Achievement.

        Arbeit, Fehleranzeige, Schlaf und Spezialauftritt haben Vorrang: Dann wartet der Jubel,
        bis das Maskottchen wieder in Ruhe ist (der neueste gewinnt).
        """
        if self.state in ("working", "special", "error", "sleep"):
            self._pending_cheer = quip
            return
        self._pending_cheer = None
        self.set_state("success")
        self._quip = quip
        self._draw()

    def say(self, quip: str, state: str) -> bool:
        """Spruch nachreichen (z.B. von der KI), aber nur, wenn der Zustand noch ``state`` ist.

        Kam die Antwort zu spät (Maskottchen schon wieder in Ruhe oder bei der Arbeit), bleibt
        alles, wie es ist. True, wenn der Spruch erscheint.
        """
        if self.state != state or not quip:
            return False
        self._quip = quip
        self._draw()
        return True

    def special_duration(self) -> float:
        """So lange dauert ein Spezialauftritt (Frames × Wiederholungen × Intervall)."""
        special = self.mascot.special if self.mascot else None
        if not special:
            return 0.0
        return len(special.frames) * max(1, special.repeats) * special.interval

    def _check_sleep(self) -> None:
        now = time.monotonic()
        if self.state in self.HOLD and now - self._state_since > self.HOLD[self.state]:
            self.set_state("idle")
        elif self.state == "idle" and now - self._last_poke > self.SLEEP_AFTER:
            self.set_state("sleep")

    def play_special(self, force: bool = False) -> bool:
        """Spezialauftritt zeigen. Normal nur aus dem Ruhezustand; ``force`` (Easter Egg) auch aus
        Schlaf, Erfolg und Fehler – nie während der Arbeit. Dauer wie beim zufälligen Auftritt.
        True, wenn er startet."""
        special = self.mascot.special if self.mascot else None
        allowed = ("idle", "special", "sleep", "success", "error") if force else ("idle", "special")
        if not special or not special.frames or self.state not in allowed:
            return False
        self.set_state("special")
        return True

    def _next_frame(self) -> None:
        self._frame += 1
        mascot = self.mascot
        if mascot and self.state == "special" and mascot.special:
            if self._frame >= len(mascot.special.frames) * max(1, mascot.special.repeats):
                self.set_state("idle")
                return
        elif mascot and self.state == "idle" and mascot.special:
            # nach jedem vollständigen idle-Durchlauf: selten ein Spezialauftritt
            if self._frame % len(mascot.frames_for("idle")) == 0 and random.random() < mascot.special.chance:
                self.play_special()
                return
        self._draw()

    def _draw(self) -> None:
        if not self.mascot:
            self._shape = None
            self.update(self._quip)
            return
        frames = self.mascot.frames_for(self.state)
        art = frames[self._frame % len(frames)]
        quip = self.mascot.quip_for(self.state, self._frame) or self._quip
        bubble = f"\n\n[$text-muted]»[/] [italic]{quip}[/]" if quip else ""
        # Neues Layout nur, wenn sich die Höhe ändern kann: gleicher Spruch, gleich viele Zeilen → nicht
        shape = (bubble, art.count("\n"), self.mascot)
        layout, self._shape = shape != self._shape, shape
        try:
            self.update(_parse_markup(art + bubble), layout=layout)
        except Exception:  # noqa: BLE001 – kaputtes Theme-Markup darf nicht crashen
            self.update(Text(art + bubble))


# --------------------------------------------------------------------------- Befehlsliste


class CommandMenu(OptionList):
    """Befehle gruppiert nach Plugin: Abschnittskopf, eingerückte Befehle, Leerzeile dazwischen.

    Kopfzeilen und Abstände sind deaktivierte Einträge – die Navigation überspringt sie.
    Option-ID = full_id des Befehls.

    Die Einträge enthalten bewusst keine Theme-Farben: Farben kommen per CSS aus den
    Theme-Variablen, ein Theme-Wechsel braucht keinen Neuaufbau.

    Achtung Name: NICHT „CommandList“ – so heisst die Ergebnisliste der Textual-Palette.
    CSS-Typselektoren gelten nach Klassenname; deren Regeln (max-height: 70vh …) liessen
    diese Liste nach einem Theme-Wechsel verschwinden.
    """

    def __init__(self) -> None:
        super().__init__(id="commands")
        self.triggered: frozenset[str] = frozenset()  # Befehle mit aktivem Trigger (◷ vor dem Titel)
        self.notifying: frozenset[str] = frozenset()  # Befehle mit eingeschalteter Meldung (♪ davor)
        self._command_rows: dict[str, tuple[str, str]] = {}  # full_id → (Titel, Taste)

    def on_click(self, event: events.Click) -> None:
        """Ein Klick wählt nur aus, wie die Pfeiltasten. Ein Doppelklick führt aus, wie Enter.

        Die Basisklasse würde den Eintrag beim Klick gleich auslösen, deshalb ``prevent_default``.
        """
        event.prevent_default()
        index = event.style.meta.get("option")
        if index is None or self.get_option_at_index(index).disabled:
            return
        # Genau 2: Weitere schnelle Klicks starten nicht nochmals. Beide Klicks müssen denselben
        # Eintrag treffen, dazwischen könnte die Liste gescrollt haben.
        run = event.chain == 2 and index == self.highlighted
        self.highlighted = index
        if run:
            self.action_select()

    def _command_row(self, full_id: str) -> Table:
        title, key = self._command_rows[full_id]
        row = Table.grid(expand=True, padding=0)
        row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        row.add_column(justify="right", no_wrap=True)
        # Zwei feste Spalten vor dem Titel, so bleibt alles bündig
        marks = f"{'♪' if full_id in self.notifying else ' '}{'◷' if full_id in self.triggered else ' '} "
        row.add_row(Text(marks + title), Text(key, "dim"))
        return row

    def mark_triggered(self, command_ids: Iterable[str]) -> None:
        """◷ setzen bzw. entfernen."""
        before, self.triggered = self.triggered, frozenset(command_ids)
        self._redraw_rows(before ^ self.triggered)

    def mark_notifying(self, command_ids: Iterable[str]) -> None:
        """♪ setzen bzw. entfernen."""
        before, self.notifying = self.notifying, frozenset(command_ids)
        self._redraw_rows(before ^ self.notifying)

    def _redraw_rows(self, command_ids: Iterable[str]) -> None:
        """Nur geänderte Zeilen austauschen, Auswahl und Position bleiben."""
        for full_id in command_ids:
            if full_id in self._command_rows:
                self.replace_option_prompt(full_id, self._command_row(full_id))

    AI_HEADER_ID = "plugin:creme.ai"

    def populate(self, registry: Registry, update: Command | None = None,
                 ai: list[tuple[str, str]] | None = None, migrate: Command | None = None) -> None:
        """``update``: verfügbares Update, erscheint hervorgehoben zuoberst (und wird ausgewählt).

        ``migrate``: offene Migration, ebenfalls zuoberst, aber nie von selbst ausgewählt.

        Ausnahme zur Farbregel oben: Diese Einträge sind in der Warnfarbe des Themes gefärbt,
        die App baut die Liste bei einem Theme-Wechsel deshalb neu auf.
        """
        keep = self.selected_id
        options: list[Option] = []
        if update is not None:
            options.append(Option(Text(tr("⬆  UPDATE AVAILABLE")), id="plugin:creme", disabled=True))
            options.append(Option(Text(f"   {update.title}", theme_style(self, "warning", bold=True)),
                                  id=update.full_id))
            keep = update.full_id
        if migrate is not None:
            if options:
                options.append(Option("", disabled=True))
            options.append(Option(Text(tr("⇪  BREAKING CHANGES")), id="plugin:migrate", disabled=True))
            options.append(Option(Text(f"   {migrate.title}", theme_style(self, "warning", bold=True)),
                                  id=migrate.full_id))
        if ai:  # KI-Funktionen (nur wenn eingeschaltet): eigenes Abzeichen, klar getrennt von Plugins
            if options:
                options.append(Option("", disabled=True))
            accent, ground = theme_style(self, "accent").color, theme_style(self, "background").color
            header = Text(tr(" ✦ AI "), Style(bgcolor=accent, color=ground, bold=True))
            header.append(tr("  AI FUNCTIONS"))
            options.append(Option(header, id=self.AI_HEADER_ID, disabled=True))
            options += [Option(Text("   " + title), id=item_id) for item_id, title in ai]
        # Plugins alphabetisch nach Anzeigename, Befehle in der Reihenfolge des Plugins
        self._command_rows.clear()
        by_name = sorted(registry.plugins.values(), key=lambda l: (l.plugin.name.casefold(), l.plugin.id))
        for loaded in by_name:
            plugin = loaded.plugin
            if not plugin.commands:
                continue
            if options:
                options.append(Option("", disabled=True))
            options.append(Option(Text(f"{plugin.icon}  {plugin.name.upper()}"),
                                  id=f"plugin:{plugin.id}", disabled=True))
            for cmd in plugin.commands:
                self._command_rows[cmd.full_id] = (cmd.title, (registry.key_for(cmd.full_id) or "").upper())
                options.append(Option(self._command_row(cmd.full_id), id=cmd.full_id))
        self.set_options(options)
        if not self.select_command(keep or ""):
            # Start auf dem ersten Plugin-Befehl, nicht auf Migration oder KI-Abschnitt (die stehen nur zuoberst)
            first = next((i for i, o in enumerate(options)
                          if not o.disabled and not (o.id or "").startswith(("ai:", "creme."))),
                         next((i for i, o in enumerate(options) if not o.disabled), None))
            if first is not None:
                self.highlighted = first

    @property
    def selected_id(self) -> str | None:
        option = self.highlighted_option
        return option.id if option is not None else None

    def select_command(self, full_id: str) -> bool:
        try:
            index = self.get_option_index(full_id)
        except Exception:  # noqa: BLE001 – unbekannte ID
            return False
        self.highlighted = index
        return True


# --------------------------------------------------------------------------- Ausgabe


class OutputView(RichLog):
    """Ausgabe aller Läufe; merkt sich die Zeilen, um beim Theme-Wechsel neu zu färben.

    Text lässt sich mit der Maus markieren (``RichLog`` kann das von sich aus nicht) und mit Ctrl+C oder Rechtsklick
    kopieren (``CremeApp.on_event``). Doppelklick markiert das Wort, ein dritter Klick alles.
    Kopiert wird der ursprüngliche Text: ohne Symbole und Einrückung am Zeilenanfang und ohne die Umbrüche, die nur
    wegen der Fensterbreite entstanden sind.
    """

    MAX_ENTRIES = 5000
    ICONS = {"info": "› ", "step": "▸ ", "success": "✔ ", "warn": "▲ ", "error": "✖ ", "cmd": "$ "}
    # Markiert Symbol und Einrückung in den gerenderten Zeilen: gehören nicht zum Text
    PREFIX = Style(meta={"creme_prefix": True})
    # Gehört am Rand eines Worts nicht dazu (Doppelklick). Pfade, URLs und Optionen bleiben ganz.
    WORD_EDGES = "\"'`,;:!?()[]{}<>„“”‚‘’«»…│"

    def __init__(self) -> None:
        # Pro Bildschirmzeile: was im Original bis zur nächsten steht ("\n", oder beim Umbruch "" bzw. Leerzeichen)
        self._joins: list[str] = []
        super().__init__(id="output", wrap=True, markup=False, highlight=False, min_width=20)
        self._entries: deque[tuple[str, object]] = deque(maxlen=self.MAX_ENTRIES)

    STYLES: dict[str, tuple[str, dict[str, bool]]] = {
        "info": ("accent", {}),
        "step": ("primary", {"bold": True}),
        "success": ("success", {"bold": True}),
        "warn": ("warning", {}),
        "error": ("error", {"bold": True}),
        "cmd": ("secondary", {"italic": True}),
        "err": ("foreground", {"dim": True}),
    }

    def _style(self, level: str) -> Style:
        found = self.STYLES.get(level)
        return theme_style(self, found[0], **found[1]) if found else Style()

    def _render_entry(self, kind: str, payload: object) -> None:
        if kind == "rule":
            title, when = payload  # type: ignore[misc]
            text = Text("\n")
            text.append(f"━━ {title} ", theme_style(self, "primary", bold=True))
            text.append(f"· {when} ", theme_style(self, "foreground", dim=True))
            text.append("━" * 40, theme_style(self, "panel-lighten-2"))
            self.write(text)
            return
        line: OutputLine = payload  # type: ignore[assignment]
        if line.ansi:
            body = Text.from_ansi(line.text)
        else:
            body = Text(line.text, self._style(line.level))
        prefix = self.ICONS.get(line.level)
        if prefix:
            body = Text.assemble((prefix, self._style(line.level) + self.PREFIX), body)
        elif line.level in ("out", "err"):
            body = Text.assemble(("  ", self.PREFIX), body)
        self.write(body)

    def _add(self, kind: str, payload: object) -> None:
        self._entries.append((kind, payload))
        self._render_entry(kind, payload)

    def write(self, content: Any, width: int | None = None, expand: bool = False, shrink: bool = True,
              scroll_end: bool | None = None, animate: bool = False) -> OutputView:
        # Solange etwas markiert ist, nicht unter der Maus wegscrollen
        if scroll_end is None and self.is_attached and self.text_selection is not None:
            scroll_end = False
        # Verborgen (andere Session, anderer Tab) ist die Breite 0, der Text würde auf min_width umbrochen:
        # zurückstellen wie vor dem ersten Layout, on_show holt es nach
        if self._size_known and not self.scrollable_content_region.width:
            self._size_known = False
        before = len(self.lines)
        super().write(content, width, expand, shrink, scroll_end, animate)
        # Ohne bekannte Breite stellt RichLog zurück und ruft write später nochmals auf (dann keine neuen Zeilen)
        if len(self.lines) > before:
            plain = content.plain if isinstance(content, Text) else str(content)
            self._joins += self._line_joins(plain, [strip.text for strip in self.lines[before:]])
        return self

    def on_show(self) -> None:
        """Wieder sichtbar: Zurückgestelltes schreiben. Bei gleicher Grösse kommt kein ``Resize`` von Textual."""
        if self._size_known or not self.scrollable_content_region.width:
            return
        self._size_known = True
        while self._deferred_renders:
            self.write(*self._deferred_renders.popleft())

    @staticmethod
    def _line_joins(plain: str, rows: list[str]) -> list[str]:
        """Text, der beim Umbrechen von ``plain`` in ``rows`` jeweils nach einer Zeile weggefallen ist."""
        joins = []
        pos = 0
        for i, row in enumerate(rows):
            if not plain.startswith(row, pos):  # unerwartet umgeformt (z.B. Tabs): normale Zeilenumbrüche
                return joins + ["\n"] * (len(rows) - i)
            pos += len(row)
            end = pos
            while end < len(plain) and plain[end] == " ":
                end += 1
            if end < len(plain) and plain[end] == "\n":
                joins.append("\n")
                pos = end + 1
            else:
                following = rows[i + 1] if i + 1 < len(rows) else ""
                # Leerzeichen, mit denen die nächste Zeile beginnt, sind nicht weggefallen
                end -= min(end - pos, len(following) - len(following.lstrip(" ")))
                joins.append(plain[pos:end])
                pos = end
        joins[-1] = "\n"
        return joins

    def clear(self) -> OutputView:
        self._drop_selection()
        self._joins.clear()
        super().clear()
        return self

    def _drop_selection(self) -> None:
        if self.is_attached and self.text_selection is not None:
            self.screen.clear_selection()

    def _prefix_length(self, y: int) -> int:
        """Länge von Symbol bzw. Einrückung am Anfang der Zeile ``y``."""
        length = 0
        for segment in self.lines[y]:
            if segment.style is None or "creme_prefix" not in segment.style.meta:
                break
            length += len(segment.text)
        return length

    def _word_at(self, pos: Offset) -> Selection | None:
        """Das Wort an dieser Stelle, auch wenn es über mehrere Bildschirmzeilen umbricht."""
        first = last = pos.y
        while first > 0 and self._joins[first - 1] == "":
            first -= 1
        while self._joins[last] == "":
            last += 1
        cells = [(char, Offset(x, y)) for y in range(first, last + 1)
                 for x, char in enumerate(self.lines[y].text) if x >= self._prefix_length(y)]
        at = next((i for i, (_, offset) in enumerate(cells) if offset == pos), None)
        if at is None or cells[at][0].isspace():
            return None
        start, end = at, at + 1
        while start > 0 and not cells[start - 1][0].isspace():
            start -= 1
        while end < len(cells) and not cells[end][0].isspace():
            end += 1
        # Satzzeichen am Rand weglassen, ausser es wurde genau eines davon angeklickt
        while start < at and cells[start][0] in self.WORD_EDGES:
            start += 1
        while end - 1 > at and cells[end - 1][0] in self.WORD_EDGES + ".":
            end -= 1
        return Selection(cells[start][1], cells[end - 1][1] + (1, 0))

    def on_click(self, event: events.Click) -> None:
        if event.chain < 2 or event.button != 1:
            return
        event.prevent_default()  # Textual würde schon beim Doppelklick alles markieren
        selection: Selection | None = SELECT_ALL
        if event.chain == 2:
            _widget, pos = self.screen.get_widget_and_offset_at(*event.screen_offset)
            selection = self._word_at(pos) if pos is not None else None
        if selection is not None:
            self.screen.selections = {self: selection}

    def _selection_style(self) -> Style:
        """Text- und Hintergrundfarbe getauscht: in jedem Theme so gut lesbar wie normaler Text (≥ 4,5:1).

        Die Vorgabe von Textual hat eine durchsichtige Schriftfarbe, der Text wäre damit unsichtbar.
        """
        color, bgcolor = theme_style(self, "background").color, theme_style(self, "foreground").color
        if color is None or bgcolor is None or color.is_default or bgcolor.is_default:  # ANSI-Themes
            return self.screen.get_component_rich_style("screen--selection")
        return Style(color=color, bgcolor=bgcolor, dim=False, reverse=False)

    def _selected_span(self, selection: Selection, y: int) -> tuple[int, int] | None:
        """Markierte Zeichen (von, bis) der Zeile ``y``, ohne Symbol und Einrückung."""
        span = selection.get_span(y)
        if span is None:
            return None
        length = len(self.lines[y].text)
        start = max(span[0], self._prefix_length(y))
        end = length if span[1] < 0 else min(span[1], length)
        return (start, end) if start < end else (start, start)

    def render_line(self, y: int) -> Strip:
        strip = super().render_line(y)
        scroll_x, scroll_y = self.scroll_offset
        row = scroll_y + y
        if row >= len(self.lines):
            return strip
        selection = self.text_selection
        span = self._selected_span(selection, row) if selection is not None else None
        if span is not None and span[0] < span[1]:
            text = self.lines[row].text
            width = strip.cell_length
            start, end = (min(max(cell_len(text[:pos]) - scroll_x, 0), width) for pos in span)
            if start < end:
                marked = Strip(Segment.apply_style(strip.crop(start, end), post_style=self._selection_style()),
                               end - start)
                strip = Strip.join([strip.crop(0, start), marked, strip.crop(end, width)])
        # Damit weiss Textual, welches Zeichen unter der Maus liegt
        return strip.apply_offsets(scroll_x, row)

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        parts: list[str] = []
        join = ""
        for y in range(len(self.lines)):
            span = self._selected_span(selection, y)
            if span is None:
                continue
            parts += [join, self.lines[y].text[span[0]:span[1]]]
            join = self._joins[y]
        return ("".join(parts), "\n") if parts else None

    def add_rule(self, title: str, when: datetime) -> None:
        self._drop_selection()  # neuer Lauf: der Ausgabe wieder folgen
        self._add("rule", (title, when.strftime("%H:%M:%S")))

    def add_line(self, line: OutputLine) -> None:
        self._add("line", line)

    def show_record(self, record: RunRecord) -> None:
        self.clear_all()
        self.add_rule(tr("History: {title}", title=record.title), record.started)
        for line in record.lines:
            self.add_line(line)

    def clear_all(self) -> None:
        self._entries.clear()
        self.clear()

    def rerender(self) -> None:
        self.clear()
        for kind, payload in self._entries:
            self._render_entry(kind, payload)
