"""Startbildschirm: kurzer, animierter „Bootvorgang“ wie bei einem Betriebssystem.

Ablauf (ca. 6 s, jede Taste oder ein Klick überspringt):

1. **POST**: Zeilen wie beim BIOS- bzw. systemd-Start, mit den echten Plugins (`[  OK  ]`,
   `[ AUS  ]`, `[FEHLER]`).
2. **Logo**: Das grosse cremetui-Logo baut sich spaltenweise auf, mit leuchtender Vorderkante,
   danach läuft ein Schimmer darüber. Darunter füllt sich der Ladebalken.
3. **Ausblenden**: Alle Farben laufen in den Hintergrund aus, dann erscheint die Hauptansicht.

Alle Farben kommen aus dem aktiven Theme. Die Darstellung hängt nur vom Schritt ab
(`show_step`), damit sie sich deterministisch testen lässt.
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.color import Color
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import Static

from creme import __version__
from creme.i18n import tr, trn

if TYPE_CHECKING:
    from creme.registry import Registry

STEP = 0.04  # Sekunden pro Animationsschritt (25 Bilder/s)

LOGO = [  # „creme“ in der Akzentfarbe, „tui“ (ab TUI_COL) in der Hauptfarbe
    " ██████ ██████  ███████ ███    ███ ███████ ████████ ██    ██ ██",
    "██      ██   ██ ██      ████  ████ ██         ██    ██    ██ ██",
    "██      ██████  █████   ██ ████ ██ █████      ██    ██    ██ ██",
    "██      ██   ██ ██      ██  ██  ██ ██         ██    ██    ██ ██",
    " ██████ ██   ██ ███████ ██      ██ ███████    ██     ██████  ██",
]
TUI_COL = 43
LOGO_WIDTH = max(len(r) for r in LOGO)
TAGLINE = tr("Your toolset for the terminal")
BAR_WIDTH = 40
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
STAGES = [  # (ab Fortschritt, Meldung)
    (0.0, tr("Loading plugins …")),
    (0.2, tr("Registering themes …")),
    (0.4, tr("Waking the mascot …")),
    (0.6, tr("Sorting commands …")),
    (0.8, tr("Brewing coffee …")),
    (1.0, tr("Ready.")),
]

# Schritte pro Phase (bei STEP = 0.04 s)
REVEAL, LOAD, HOLD, FADE = 24, 44, 12, 10
POST_WEIGHT = {"head": 4, "info": 4, "ok": 2, "off": 2, "fail": 3, "start": 8}


@dataclass(frozen=True)
class PostLine:
    kind: str  # head | info | ok | off | fail | start
    text: str
    detail: str = ""


def post_lines(registry: Registry | None, theme_label: str = "") -> list[PostLine]:
    """Zeilen des Startprotokolls aus den tatsächlich geladenen Plugins."""
    lines = [
        PostLine("head", f"cremetui BIOS v{__version__}"),
        PostLine("info", f"Python {platform.python_version()} · {platform.system() or sys.platform}"),
        PostLine("info", tr("Coffee machine"), "vorgeheizt"),
        PostLine("info", tr("Looking for plugins …")),
    ]
    if registry is not None:
        for loaded in sorted(registry.plugins.values(), key=lambda lp: lp.plugin.id):
            p = loaded.plugin
            parts = []
            if p.commands:
                parts.append(trn("{n} command", "{n} commands", len(p.commands)))
            if p.themes:
                parts.append(tr("{count} themes", count=len(p.themes)))
            lines.append(PostLine("ok", p.id, " · ".join([p.name, *parts])))
        lines += [PostLine("off", pid, tr("disabled")) for pid in sorted(registry.skipped)]
        lines += [PostLine("fail", err.source, err.message) for err in registry.errors]
    if theme_label:
        lines.append(PostLine("info", tr("Theme"), theme_label))
    lines.append(PostLine("start", tr("Starting cremetui …")))
    return lines


def post_steps(lines: list[PostLine]) -> list[int]:
    """Schritt, ab dem jede Zeile sichtbar ist (kumuliert nach Gewicht)."""
    out, t = [], 0
    for line in lines:
        out.append(t)
        t += POST_WEIGHT.get(line.kind, 1)
    out.append(t)  # Ende der POST-Phase
    return out


def progress_bar(frac: float, width: int = BAR_WIDTH) -> tuple[str, str]:
    """(gefüllter Teil, leerer Teil) eines Balkens aus ``━``, mit ``╸`` als Spitze."""
    frac = min(max(frac, 0.0), 1.0)
    filled = int(frac * width)
    if filled >= width:
        return "━" * width, ""
    return "━" * filled + "╸", "━" * (width - filled - 1)


def stage_text(frac: float) -> str:
    text = STAGES[0][1]
    for start, msg in STAGES:
        if frac >= start:
            text = msg
    return text


class BootScreen(Screen[None]):
    """Startbildschirm. Mit ``autoplay=False`` steht er still (Tests, Snapshots)."""

    DEFAULT_CSS = """
    BootScreen {
        background: $background;
        align: center middle;
    }
    BootScreen #boot-post {
        width: 100%;
        height: 100%;
        padding: 1 2;
    }
    BootScreen #boot-logo {
        width: auto;
        height: auto;
    }
    """

    def __init__(self, registry: Registry | None = None, theme_label: str = "",
                 autoplay: bool = True) -> None:
        super().__init__()
        self.lines = post_lines(registry, theme_label)
        self.line_steps = post_steps(self.lines)
        self.post_end = self.line_steps[-1]
        self.total_steps = self.post_end + REVEAL + LOAD + HOLD + FADE
        self.step = 0
        self.autoplay = autoplay
        self.finished = False
        self._timer: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Static(id="boot-post")
        yield Static(id="boot-logo")

    def on_mount(self) -> None:
        self.show_step(0)
        if self.autoplay:
            self._timer = self.set_interval(STEP, self.advance)

    # ------------------------------------------------------------------ Ablauf

    def advance(self) -> None:
        if self.step + 1 >= self.total_steps:
            self.finish()
            return
        self.show_step(self.step + 1)

    def stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        self.stop_timer()
        self.dismiss(None)

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self.finish()

    def on_mouse_down(self, event: events.MouseDown) -> None:
        event.stop()
        self.finish()

    # ------------------------------------------------------------------ Darstellung

    def _palette(self, fade: float = 0.0) -> dict[str, Color]:
        variables = self.app.get_css_variables()
        bg = Color.parse(variables.get("background", "#000000"))
        out = {"background": bg}
        for name, fallback in (("primary", "#4EA1FF"), ("accent", "#FFB86B"), ("foreground", "#E0E0E0"),
                               ("panel", "#303030"), ("success", "#50C878"), ("warning", "#E6B450"),
                               ("error", "#F07070"), ("secondary", "#A07BE0")):
            try:
                color = Color.parse(variables.get(name, fallback))
            except Exception:  # noqa: BLE001 – unlesbare Variable: Ersatzfarbe
                color = Color.parse(fallback)
            out[name] = color.blend(bg, fade) if fade else color
        out["muted"] = out["foreground"].blend(bg, 0.45)
        return out

    def show_step(self, step: int) -> None:
        self.step = step
        post, logo = self.query_one("#boot-post", Static), self.query_one("#boot-logo", Static)
        in_post = step < self.post_end
        post.display, logo.display = in_post, not in_post
        if in_post:
            post.update(self.post_text(step))
        else:
            logo.update(self.logo_text(step - self.post_end))

    def post_text(self, step: int) -> Text:
        c = self._palette()
        text = Text()
        tags = {"ok": ("  OK  ", c["success"]), "off": (f"{tr('OFF'):^6}", c["warning"]), "fail": (f"{tr('FAILED'):^6}", c["error"])}
        visible = [ln for ln, start in zip(self.lines, self.line_steps) if start <= step]
        for i, line in enumerate(visible):
            if i:
                text.append("\n")
            if line.kind == "head":
                text.append(line.text, Style(color=c["primary"].rich_color, bold=True))
                text.append("\n" + "─" * 44, Style(color=c["panel"].rich_color))
            elif line.kind in tags:
                tag, color = tags[line.kind]
                text.append("[", Style(color=c["muted"].rich_color))
                text.append(tag, Style(color=color.rich_color, bold=True))
                text.append("] ", Style(color=c["muted"].rich_color))
                text.append(f"{line.text:<12}", Style(color=c["foreground"].rich_color))
                text.append(line.detail, Style(color=c["muted"].rich_color))
            elif line.kind == "start":
                cursor = "█" if (step // 4) % 2 == 0 else " "
                text.append("\n" + line.text + " ", Style(color=c["accent"].rich_color, bold=True))
                text.append(cursor, Style(color=c["accent"].rich_color))
            else:
                text.append(line.text, Style(color=c["foreground"].rich_color))
                if line.detail:
                    dots = "." * max(3, 26 - len(line.text))
                    text.append(f" {dots} ", Style(color=c["muted"].rich_color))
                    text.append(line.detail, Style(color=c["success"].rich_color, bold=True))
        return text

    def logo_text(self, t: int) -> Text:
        """Logo-Phase, ``t`` = Schritte seit Ende des POST."""
        fade = max(0, t - (REVEAL + LOAD + HOLD)) / FADE
        c = self._palette(min(fade, 1.0))
        reveal_col = LOGO_WIDTH * min(t / REVEAL, 1.0)
        shimmer = -10.0
        if REVEAL <= t < REVEAL + LOAD:  # Schimmer läuft während des Ladens einmal durch
            shimmer = (t - REVEAL) / LOAD * (LOGO_WIDTH + 16) - 8
        text = Text(justify="center")
        for row, line in enumerate(LOGO):
            for col, ch in enumerate(line.ljust(LOGO_WIDTH)):
                if col > reveal_col or ch == " ":
                    text.append(" ")
                    continue
                color = c["accent"] if col < TUI_COL else c["primary"]
                if reveal_col - col < 2 and t < REVEAL:  # leuchtende Vorderkante
                    color = c["foreground"]
                elif abs(col - row - shimmer) < 2.5:
                    color = color.blend(c["foreground"], 0.6)
                text.append(ch, Style(color=color.rich_color, bold=True))
            text.append("\n")
        text.append("\n")
        # Feste Einzüge statt Zentrieren pro Zeile: So wandert beim Einblenden nichts
        version = f"  v{__version__}"
        bar_indent = " " * ((LOGO_WIDTH - BAR_WIDTH - 6) // 2)  # 6 = " 100 %"
        text.append(" " * ((LOGO_WIDTH - len(TAGLINE + version)) // 2))
        tag_visible = int(len(TAGLINE) * min(max(t - REVEAL // 2, 0) / (REVEAL // 2), 1.0))
        text.append(TAGLINE[:tag_visible].ljust(len(TAGLINE)), Style(color=c["muted"].rich_color, italic=True))
        text.append(f"{version}\n\n", Style(color=c["muted"].rich_color))
        frac = min(max(t - REVEAL, 0) / LOAD, 1.0)
        done, rest = progress_bar(frac)
        text.append(bar_indent)
        text.append(done, Style(color=c["primary"].rich_color))
        text.append(rest, Style(color=c["panel"].rich_color))
        text.append(f" {int(frac * 100):>3} %\n", Style(color=c["muted"].rich_color))
        spin = "✔" if frac >= 1.0 else SPINNER[t % len(SPINNER)]
        spin_color = c["success"] if frac >= 1.0 else c["accent"]
        text.append(bar_indent)
        text.append(spin + " ", Style(color=spin_color.rich_color, bold=True))
        text.append(stage_text(frac).ljust(24), Style(color=c["foreground"].rich_color))
        return text
