"""Erkennt eine lange gehaltene Ctrl-Taste (Easter Egg: Spezialauftritt erzwingen).

Terminals melden reine Modifier-Tasten normalerweise nicht. Unter Windows liest Textual die
Konsolen-Eingabe aber direkt: Eine gehaltene Ctrl-Taste kommt dort als Strom von Tasten-Ereignissen
mit dem Zeichen NUL an (Textual: ``ctrl+@``), solange die Tastenwiederholung läuft. Reisst der
Strom ab (Taste losgelassen) oder kommt eine andere Taste, beginnt die Zählung neu.
"""

from __future__ import annotations

HOLD_KEYS = frozenset({"ctrl+@", "ctrl+space"})  # beides ist NUL – je nach Textual-Version


class HoldDetector:
    """Meldet genau einmal pro Halten, wenn der Tasten-Strom ``threshold`` Sekunden lang
    nicht länger als ``gap`` Sekunden unterbrochen war."""

    def __init__(self, threshold: float = 5.0, gap: float = 0.7) -> None:
        self.threshold = threshold
        self.gap = gap
        self._start: float | None = None
        self._last: float | None = None
        self._fired = False

    def reset(self) -> None:
        self._start = self._last = None
        self._fired = False

    def feed(self, now: float) -> bool:
        """Ein Ereignis der gehaltenen Taste zum Zeitpunkt ``now``. True = Schwelle erreicht."""
        if self._last is None or now - self._last > self.gap:
            self._start, self._fired = now, False  # neues Halten
        self._last = now
        if not self._fired and self._start is not None and now - self._start >= self.threshold:
            self._fired = True
            return True
        return False
