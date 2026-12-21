"""Tab „Achievements“: Achievements als Kacheln mit Pixelbild, Titel und Spruch bzw. vagem Tipp.

Filter (Taste F oder Klick auf die Kopfzeile): Erhaltene (Standard) → Alle → Noch nicht erhalten.
Noch nicht erhaltene zeigen ein gemeinsames Platzhalterbild, geheime zusätzlich „???“.

Gezeichnet wird alles in ein einziges ``Static`` (statt hunderter Widgets), neu bei
Filterwechsel, neuem Achievement und Grössenänderung – und nur, wenn der Tab sichtbar ist.
"""

from __future__ import annotations

import textwrap
from datetime import datetime

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.content import Content
from textual.message import Message
from textual.widgets import Static

from creme.achievements import FILTER_LABEL, FILTERS, Achievement, AchievementEngine, placeholder_icon
from creme.i18n import tr

TILE_WIDTH = 26
GAP = 2
ROW_GAP = 2  # Leerzeilen zwischen Kachelreihen: Text gehört sichtbar zum Bild darüber
BODY_LINES = 3


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _pad(line: Content, width: int) -> Content:
    missing = width - line.cell_length
    return line + Content(" " * missing) if missing > 0 else line


def _center(line: Content, width: int) -> Content:
    """Mittig in die Kachel setzen (wie das Bild darüber)."""
    left = max(0, (width - line.cell_length) // 2)
    return _pad(Content(" " * left) + line, width)


def _wrap(text: str, width: int, lines: int) -> list[str]:
    wrapped = textwrap.wrap(text, width) or [""]
    if len(wrapped) > lines:
        wrapped = wrapped[:lines]
        wrapped[-1] = _fit(wrapped[-1] + " …",
                           width) if len(wrapped[-1]) + 2 <= width else _fit(wrapped[-1], width - 1) + "…"
    return wrapped


def tile(achievement: Achievement, unlocked_at: str | None, width: int = TILE_WIDTH) -> list[Content]:
    """Eine Kachel als gleich breite Zeilen (Bild, Leerzeile, Titel, Spruch/Tipp – Text zentriert)."""
    earned = unlocked_at is not None
    icon = achievement.icon if earned else placeholder_icon()
    lines: list[Content] = []
    indent = Content(" " * max(0, (width - icon.size) // 2))
    for markup in icon.markup().split("\n"):
        lines.append(indent + Content.from_markup(markup))
    lines.append(Content(""))
    icon_rows = len(lines)
    if earned:
        lines.append(Content.styled(_fit(f"★ {achievement.title}", width), "bold $accent"))
        body = _wrap(achievement.text, width, BODY_LINES - 1)
        lines += [Content.styled(t, "italic") for t in body]
        lines += [Content("")] * (BODY_LINES - 1 - len(body))
        try:
            when = datetime.fromisoformat(unlocked_at).strftime(tr("%Y-%m-%d"))  # type: ignore[arg-type]
        except ValueError:
            when = "?"
        lines.append(Content.styled(tr("earned {when}", when=when), "$text-muted"))
    else:
        title = "???" if achievement.secret else achievement.title
        lines.append(Content.styled(_fit(f"☆ {title}", width), "bold $text-muted"))
        body = _wrap(tr("Hint: {tip}", tip=achievement.tip), width, BODY_LINES)
        lines += [Content.styled(t, "$text-muted") for t in body]
        lines += [Content("")] * (BODY_LINES - len(body))
    return [_pad(line, width) for line in lines[:icon_rows]] + [_center(line, width) for line in lines[icon_rows:]]


def grid(engine: AchievementEngine, width: int, filter_: str | None = None) -> Content:
    """Alle Kacheln des Filters, so viele nebeneinander wie Platz haben."""
    items = engine.visible(filter_)
    cols = max(1, (width + GAP) // (TILE_WIDTH + GAP))
    rows: list[Content] = []
    for start in range(0, len(items), cols):
        tiles = [tile(a, engine.unlocked.get(a.id)) for a in items[start:start + cols]]
        for parts in zip(*tiles):
            rows.append(Content(" " * GAP).join(parts))
        rows += [Content("")] * ROW_GAP
    return Content("\n").join(rows)


def header(engine: AchievementEngine) -> Content:
    earned, count = len(engine.unlocked.keys() & engine.catalog.keys()), len(engine.catalog)
    parts = [Content.styled(tr("★ {earned} of {count} earned", earned=earned, count=count),
                            "bold $accent"), Content("   ")]
    for f in FILTERS:
        label = f" {FILTER_LABEL[f]} "
        parts.append(Content.styled(label, "bold reverse $primary" if f == engine.filter else "$text-muted"))
    parts.append(Content.styled(tr("   F = filter"), "$text-muted"))
    return Content("").join(parts)


EMPTY = {
    "earned": tr("No achievements yet. Just use cremetui – some things happen all by themselves.\nF shows "
                 "everything there is to earn."),
    "open": tr("Everything earned. Really everything. Respect – or boredom?"),
    "all": tr("No achievements available."),
}


class TrophyCase(VerticalScroll):
    """Inhalt des Tabs „Achievements“. Der Name kollidiert bewusst mit keinem Textual-Widget."""

    can_focus = True
    BINDINGS = [Binding("f", "cycle_filter", tr("Change filter"))]

    class FilterRequested(Message):
        """Nutzer möchte den nächsten Filter – die App schaltet um (gilt für alle Sessions)."""

    def __init__(self) -> None:
        super().__init__(id="trophies")
        self.engine: AchievementEngine | None = None
        self.stale = True

    def compose(self) -> ComposeResult:
        yield Static(id="trophy-head")
        yield Static(id="trophy-grid")

    def bind_engine(self, engine: AchievementEngine) -> None:
        self.engine = engine
        self.refresh_view()

    def refresh_view(self, force: bool = False) -> None:
        """Neu zeichnen, wenn sichtbar – sonst beim nächsten Anzeigen."""
        self.stale = True
        if self.engine is None or not self.is_mounted:
            return
        if not force and not self.is_on_screen:
            return
        self.stale = False
        self.query_one("#trophy-head", Static).update(header(self.engine))
        width = max(TILE_WIDTH, self.scrollable_content_region.width - 2)
        body = grid(self.engine, width) if self.engine.visible() else Content.styled(
            EMPTY.get(self.engine.filter, ""), "$text-muted")
        self.query_one("#trophy-grid", Static).update(body)

    def on_show(self) -> None:
        if self.stale:
            self.refresh_view(force=True)

    def on_resize(self, _event: events.Resize) -> None:
        self.refresh_view()

    def action_cycle_filter(self) -> None:
        self.post_message(self.FilterRequested())

    def on_click(self, event: events.Click) -> None:
        if event.widget is not None and event.widget.id == "trophy-head":
            event.stop()
            self.post_message(self.FilterRequested())
