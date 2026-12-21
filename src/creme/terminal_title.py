"""Titel des Terminal-Tabs: „cremetui“, mit Anzeige links davon, solange eine Aktion läuft.

Der Titel geht als Escape-Sequenz (OSC 0) ans Terminal, das verstehen praktisch alle unter Windows,
Linux und macOS. Die Anzeige hängt vom Terminal ab:

* Windows Terminal (PowerShell, cmd, WSL): der eingebaute Fortschrittsring im Tab (OSC 9;4).
* Alle anderen: ein ``●`` vor dem Titel. OSC 9 ist dort teils eine Benachrichtigung, deshalb nur auf
  Verdacht senden wäre falsch.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping

TITLE = "cremetui"
MARK = "●"
RING_ON, RING_OFF = "\x1b]9;4;3;0\x07", "\x1b]9;4;0;0\x07"
PUSH_TITLE, POP_TITLE = "\x1b[22;0t", "\x1b[23;0t"  # Titel im Terminal merken/zurückholen (xterm)


def has_ring(env: Mapping[str, str]) -> bool:
    """Windows Terminal? ``WT_SESSION`` wird vererbt: tmux und andere Terminals darin ausschliessen."""
    return bool(env.get("WT_SESSION")) and not env.get("TMUX") and not env.get("TERM_PROGRAM")


def title_sequence(title: str) -> str:
    return f"\x1b]0;{''.join(c for c in title if c.isprintable())}\x07"


def console_title() -> str | None:
    """Bisheriger Titel. ``None`` = nicht abfragbar (ausser unter Windows)."""
    if sys.platform != "win32":
        return None
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetConsoleTitleW(buffer, len(buffer))
    return buffer.value


class TerminalTitle:
    """Setzt den Titel und stellt am Ende den vorherigen wieder her."""

    def __init__(self, write: Callable[[str], None], env: Mapping[str, str] | None = None) -> None:
        self._write = write
        self._ring = has_ring(os.environ if env is None else env)
        self._before: str | None = None
        self._running: bool | None = None  # None = nicht aktiv

    def start(self) -> None:
        self._before = console_title()
        self._running = False
        self._write(("" if self._before is not None else PUSH_TITLE) + title_sequence(TITLE))

    def show(self, running: bool) -> None:
        if self._running is None or running == self._running:
            return
        self._running = running
        if self._ring:
            self._write(RING_ON if running else RING_OFF)
        else:
            self._write(title_sequence(f"{MARK} {TITLE}" if running else TITLE))

    def stop(self) -> None:
        if self._running is None:
            return
        self._running = None
        self._write((RING_OFF if self._ring else "")
                    + (POP_TITLE if self._before is None else title_sequence(self._before)))
