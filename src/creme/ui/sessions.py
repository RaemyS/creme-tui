"""Sessions: mehrere unabhängige Arbeitsbereiche, umschaltbar über Tabs.

Jede Session (``SessionView``) hat ihre eigene Befehlsliste, Ausgabe, Verlauf-Ansicht und ihr
eigenes Maskottchen und kann einen eigenen Befehl ausführen. So läuft z.B. ein langer Befehl in
Session 1 weiter, während in Session 2 etwas anderes erledigt wird.

Die Tab-Leiste (``SessionBar``) erscheint erst ab zwei Sessions. Klick auf einen Tab oder
Ctrl+←/→ wechselt, Klick auf ``×`` schliesst.
"""

from __future__ import annotations

import asyncio

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, DataTable, Markdown, Static, Tab, TabbedContent, TabPane

from creme.api import Mascot
from creme.i18n import tr
from creme.schedule import Trigger
from creme.ui.notify import NotifyPanel
from creme.ui.triggers import TriggerPanel
from creme.ui.trophies import TrophyCase
from creme.ui.widgets import CommandMenu, MascotView, OutputView, theme_style

MAX_SESSIONS = 9
TITLE_WIDTH = 20
OUTCOME_MARK = {"ok": "✔", "error": "✖", "cancelled": "■"}
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class RunButton(Button):
    """► neben der Beschreibung: führt den gewählten Befehl aus, wie Enter in der Befehlsliste.

    Nicht fokussierbar: Der Fokus bleibt in der Befehlsliste, Pfeiltasten und Enter gehen weiter.
    """

    can_focus = False

    def __init__(self) -> None:
        super().__init__(tr("► Run"), id="run-button", variant="success")


class SessionView(Horizontal):
    """Ein Arbeitsbereich mit eigenem Zustand (läuft gerade ein Befehl? welcher?)."""

    busy = reactive(False, init=False)      # läuft gerade ein Befehl?
    runnable = reactive(False, init=False)  # ist ein ausführbarer Eintrag gewählt?

    def __init__(self, number: int, mascot: Mascot | None, animations: bool = True) -> None:
        super().__init__(id=f"session-{number}", classes="session")
        self.number = number
        self.mascot = mascot
        self.animations = animations
        self.worker = None
        self.closing = False
        self.trigger: Trigger | None = None  # zuletzt hier gelaufen; gleiche Aktion → gleiche Session
        self.title = ""                  # zuletzt gestarteter Befehl
        self.status = tr("ready")         # Statuszeile, wenn diese Session aktiv ist
        self.status_busy = False
        self.outcome: str | None = None  # Ergebnis, das im Hintergrund fertig wurde (noch ungesehen)

    def compose(self) -> ComposeResult:
        with Vertical(id="sidebar"):
            yield Static(tr("COMMANDS"), classes="section-title")
            yield CommandMenu()
            yield MascotView(self.mascot, animations=self.animations)
        with Vertical(id="main"):
            with Horizontal(id="detail-card"):
                yield Static(id="detail")
                yield RunButton()
            with TabbedContent(id="tabs"):
                with TabPane(tr("Output"), id="tab-output"):
                    yield OutputView()
                with TabPane(tr("History"), id="tab-history"):
                    yield DataTable(id="history", cursor_type="row", zebra_stripes=True)
                with TabPane(tr("Triggers"), id="tab-triggers"):
                    yield TriggerPanel()
                with TabPane(tr("Notifications"), id="tab-notifications"):
                    yield NotifyPanel()
                with TabPane(tr("Plugins"), id="tab-plugins"):
                    yield Markdown(id="plugins-info")
                with TabPane(tr("Achievements"), id="tab-trophies"):
                    yield TrophyCase()

    def follow_tab_widths(self) -> None:
        """Strich unter dem aktiven Tab nachführen, sobald ein Tab wirklich breiter oder schmaler ist.

        Textual misst beim Umbenennen („Meldungen ♪“, „Trigger ◷ 2“) manchmal vor dem neuen Layout und
        korrigiert das nicht mehr. ``Relabelled`` ist seine eigene Nachricht dafür, hier nur nochmals.
        """
        def follow(tab: Tab) -> None:
            self.watch(tab, "virtual_size", lambda: tab.post_message(Tab.Relabelled(tab)), init=False)

        for tab in self.query_one("#tabs", TabbedContent).query(Tab):
            follow(tab)

    def watch_busy(self) -> None:
        self._sync_run_button()

    def watch_runnable(self) -> None:
        self._sync_run_button()

    def _sync_run_button(self) -> None:
        for button in self.query(RunButton):  # leer, solange die Session auf- oder abgebaut wird
            button.disabled = self.busy or not self.runnable
            button.label = tr("… running") if self.busy else tr("► Run")

    def label(self, position: int, tick: int = 0) -> str:
        """Tab-Beschriftung, z.B. ``2 ⠹ Notes holen`` oder ``1 ✔ Status``."""
        title = self.title or tr("New session")
        if len(title) > TITLE_WIDTH:
            title = title[: TITLE_WIDTH - 1] + "…"
        if self.busy:
            mark = SPINNER[tick % len(SPINNER)] if self.animations else "…"
        else:
            mark = OUTCOME_MARK.get(self.outcome or "", "")
        return f"{position} {mark} {title}" if mark else f"{position} {title}"


class SessionClose(Static):
    """Das ``×`` in einem Tab."""

    def __init__(self, number: int) -> None:
        super().__init__("×", classes="session-close")
        self.number = number

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.post_message(SessionBar.CloseRequested(self.number))


class SessionTab(Horizontal):
    def __init__(self, number: int) -> None:
        super().__init__(classes="session-tab", id=f"session-tab-{number}")
        self.number = number

    def compose(self) -> ComposeResult:
        yield Static(classes="session-label")
        yield SessionClose(self.number)

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.post_message(SessionBar.Selected(self.number))


class SessionBar(Horizontal):
    """Tab-Leiste der Sessions, nur sichtbar ab zwei Sessions."""

    class Selected(Message):
        def __init__(self, number: int) -> None:
            super().__init__()
            self.number = number

    class CloseRequested(Message):
        def __init__(self, number: int) -> None:
            super().__init__()
            self.number = number

    def __init__(self, animations: bool = True) -> None:
        super().__init__(id="session-bar")
        self.animations = animations
        self.tick = 0
        self.sessions: list[SessionView] = []
        self.active: int | None = None
        self._tabs_lock = asyncio.Lock()  # gleichzeitige Läufe legen sonst denselben Tab doppelt an
        self.display = False

    def on_mount(self) -> None:
        if self.animations:
            self.set_interval(0.15, self._spin)

    def _spin(self) -> None:
        if any(s.busy for s in self.sessions):
            self.tick += 1
            self.relabel()

    async def show_sessions(self, sessions: list[SessionView], active: int) -> None:
        """Tabs an die offenen Sessions anpassen (hinzufügen, entfernen, beschriften)."""
        self.sessions, self.active = sessions, active
        async with self._tabs_lock:
            wanted = [s.number for s in self.sessions]  # nach dem Warten: neuester Stand
            for tab in list(self.query(SessionTab)):
                if tab.number not in wanted:
                    await tab.remove()
            have = {t.number for t in self.query(SessionTab)}
            for number in wanted:
                if number not in have:
                    await self.mount(SessionTab(number))
        self.display = len(self.sessions) >= 2
        self.relabel()

    def relabel(self) -> None:
        for pos, session in enumerate(self.sessions, 1):
            try:
                tab = self.query_one(f"#session-tab-{session.number}", SessionTab)
                label = tab.query_one(".session-label", Static)
            except Exception:  # noqa: BLE001 – Tab wird gerade aufgebaut
                continue
            active = session.number == self.active
            tab.set_class(active, "-active")
            style = theme_style(self, "error" if session.outcome == "error" else
                                "foreground" if active else "text-muted", bold=active)
            label.update(Text(session.label(pos, self.tick), style))
