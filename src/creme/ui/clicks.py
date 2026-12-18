"""Easter Egg: 5 schnelle Klicks aufs Maskottchen erzwingen dessen Spezialauftritt."""

from __future__ import annotations


class ClickCounter:
    """Meldet, wenn ``count`` Klicks hintereinander kamen, jeweils höchstens ``gap`` Sekunden
    nach dem vorherigen. Danach beginnt die Zählung von vorn."""

    def __init__(self, count: int = 5, gap: float = 0.8) -> None:
        self.count = count
        self.gap = gap
        self._clicks = 0
        self._last: float | None = None

    def reset(self) -> None:
        self._clicks, self._last = 0, None

    def feed(self, now: float) -> bool:
        """Ein Klick zum Zeitpunkt ``now``. True = genug Klicks hintereinander."""
        if self._last is None or now - self._last > self.gap:
            self._clicks = 0
        self._clicks += 1
        self._last = now
        if self._clicks >= self.count:
            self.reset()
            return True
        return False
