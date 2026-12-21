"""Trigger: Befehle nach Zeitplan (Cron) oder beim Starten/Beenden von cremetui ausführen.

Reine Logik ohne UI. Die Oberfläche (Tab „Trigger“, Dialog) liegt in ``ui/triggers.py``, der Ablauf
in ``app.py``. Grundsätze:

* Zeitpläne laufen nur, solange cremetui offen ist. Verpasstes wird beim nächsten Start nicht nachgeholt.
  War der Rechner im Standby, wird höchstens **ein** Lauf je Trigger nachgeholt.
* Sind mehrere cremetui-Fenster offen, führt nur eines die Zeitpläne aus (:class:`InstanceLock`).
* Gleichzeitig fällige Trigger laufen nacheinander (:func:`run_queue`), damit sie z.B. dieselbe API nicht
  alle auf einmal belasten. Ein langer Lauf hält die anderen aber nicht beliebig auf.
* Trigger liegen in ``triggers.json``, nicht in ``settings.json``: Jede Änderung liest die Datei zuerst
  neu. So überschreiben sich mehrere Fenster nicht, und Änderungen gelten sofort in allen.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any

from creme import paths
from creme.i18n import tr
from creme.logs import get_logger

log = get_logger("schedule")

FILE_NAME = "triggers.json"
LOCK_NAME = "scheduler.lock"
CRON, START, EXIT = "cron", "start", "exit"
KINDS = (CRON, START, EXIT)
QUEUE_WAIT = 30.0  # Sekunden: so lange wartet der Zweite in der Warteschlange höchstens

# --------------------------------------------------------------------------- Cron

MACROS = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0",
          "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *"}
_MONTHS = {n: i for i, n in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DAYS = {n: i for i, n in enumerate(("sun", "mon", "tue", "wed", "thu", "fri", "sat"))}
_FIELDS = ((tr("Minute"), 0, 59, {}), (tr("Hour"), 0, 23, {}), (tr("Day"), 1, 31, {}), (tr("Month"), 1, 12, _MONTHS),
           (tr("Weekday"), 0, 7, _DAYS))
MAX_DAYS = 366 * 8 + 1  # 29. Februar: höchstens acht Jahre bis zum nächsten (z.B. um 2100)


def _parse_field(text: str, name: str, low: int, high: int, names: dict[str, int]) -> frozenset[int]:
    def number(part: str) -> int:
        value = names.get(part.lower())
        if value is None:
            if not re.fullmatch(r"[0-9]{1,2}", part):
                raise ValueError(tr("{name}: “{part}” is invalid.", name=name, part=part))
            value = int(part)
        if not low <= value <= high:
            raise ValueError(tr("{name}: {value} is not between {low} and {high}.",
                                name=name, value=value, low=low, high=high))
        return value

    values: set[int] = set()
    for item in text.split(","):
        base, slash, step_text = item.partition("/")
        if slash and (not re.fullmatch(r"[0-9]{1,2}", step_text) or int(step_text) == 0):
            raise ValueError(tr("{name}: step “{step}” is invalid.", name=name, step=step_text))
        step = int(step_text) if slash else 1
        if base == "*":
            first, last = low, high
        elif "-" in base:
            left, _, right = base.partition("-")
            first, last = number(left), number(right)
            if first > last:
                raise ValueError(tr("{name}: range “{base}” is the wrong way round.", name=name, base=base))
        else:
            first = number(base)
            last = high if slash else first
        values.update(range(first, last + 1, step))
    return frozenset(values)


@dataclass(frozen=True)
class Cron:
    """Cron-Ausdruck mit fünf Feldern: Minute Stunde Tag Monat Wochentag (0 und 7 = Sonntag)."""

    text: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    any_day: bool
    any_weekday: bool

    @classmethod
    def parse(cls, text: str) -> Cron:
        """Wirft ``ValueError`` mit Klartext-Meldung."""
        text = normalize(text)
        if not text:
            raise ValueError(tr("Schedule is missing."))
        if text.startswith("@") and text.lower() not in MACROS:
            raise ValueError(tr("“{text}” is unknown. Possible: {macros}.", text=text, macros=', '.join(MACROS)))
        parts = MACROS.get(text.lower(), text).split(" ")
        if len(parts) != 5:
            raise ValueError(tr("Five fields needed (minute hour day month weekday), got {count}.", count=len(parts)))
        minutes, hours, days, months, weekdays = (
            _parse_field(part, *spec) for part, spec in zip(parts, _FIELDS))
        cron = cls(text, minutes, hours, days, months, frozenset(d % 7 for d in weekdays),
                   parts[2].startswith("*"), parts[4].startswith("*"))
        if cron.next_after(datetime(2024, 1, 1)) is None:
            raise ValueError(tr("This point in time never occurs."))
        return cron

    def _day_matches(self, day: datetime) -> bool:
        if day.month not in self.months:
            return False
        by_day, by_weekday = day.day in self.days, (day.weekday() + 1) % 7 in self.weekdays
        # Wie bei cron üblich: Sind Tag und Wochentag beide eingeschränkt, genügt einer davon
        if not self.any_day and not self.any_weekday:
            return by_day or by_weekday
        return by_day and by_weekday

    def next_after(self, when: datetime) -> datetime | None:
        """Nächster Zeitpunkt nach der Minute von ``when`` (Ortszeit), ``None`` = kommt nie vor."""
        start = when.replace(second=0, microsecond=0) + timedelta(minutes=1)
        day = start.replace(hour=0, minute=0)
        for _ in range(MAX_DAYS):
            if self._day_matches(day):
                for hour in sorted(self.hours):
                    for minute in sorted(self.minutes):
                        candidate = day.replace(hour=hour, minute=minute)
                        if candidate >= start:
                            return candidate
            day += timedelta(days=1)
        return None


def normalize(text: str) -> str:
    return " ".join(str(text or "").split())


# (Text, Cron) – Vorlagen im Dialog
PRESETS: tuple[tuple[str, str], ...] = (
    (tr("Every 5 minutes"), "*/5 * * * *"),
    (tr("Every quarter of an hour"), "*/15 * * * *"),
    (tr("Every half hour"), "*/30 * * * *"),
    (tr("Hourly"), "0 * * * *"),
    (tr("Daily at 08:00"), "0 8 * * *"),
    (tr("Weekdays at 08:00"), "0 8 * * 1-5"),
    (tr("Mondays at 08:00"), "0 8 * * 1"),
    (tr("Monthly on the 1st at 08:00"), "0 8 1 * *"),
)
WEEKDAYS = (tr("Sun"), tr("Mon"), tr("Tue"), tr("Wed"), tr("Thu"), tr("Fri"), tr("Sat"))


def describe_cron(text: str) -> str:
    """Gebräuchliche Zeitpläne in Worten, alle anderen als Cron-Ausdruck."""
    text = normalize(text)
    for label, cron in PRESETS:
        if cron == text:
            return label
    if match := re.fullmatch(r"\*/(\d+) \* \* \* \*", text):
        # „alle n Minuten“ stimmt nur, wenn die Stunde aufgeht (*/25 springt am Stundenende)
        if 60 % int(match[1]) == 0:
            return tr("Every {minutes} minutes", minutes=match[1])
    if match := re.fullmatch(r"(\d+) \* \* \* \*", text):
        return tr("Hourly at minute {minute}", minute=int(match[1]))
    if match := re.fullmatch(r"(\d+) (\d+) \* \* (\*|1-5|[0-7](?:,[0-7])*)", text):
        at = tr("at {hour:02}:{minute:02}", hour=int(match[2]), minute=int(match[1]))
        if match[3] == "*":
            return tr("Daily {at}", at=at)
        if match[3] == "1-5":
            return tr("Weekdays {at}", at=at)
        return f"{', '.join(WEEKDAYS[int(d) % 7] for d in match[3].split(','))} {at}"
    return f"Cron: {text}"


def format_time(when: datetime) -> str:
    return f"{WEEKDAYS[(when.weekday() + 1) % 7]} {when.strftime(tr('%Y-%m-%d %H:%M'))}"


# --------------------------------------------------------------------------- Trigger


@dataclass(frozen=True)
class Trigger:
    command: str  # z.B. "obsidian.pull"
    kind: str = CRON
    cron: str = ""
    # Nur Werte, die vom Standard abweichen. Der Rest wird bei jedem Lauf neu bestimmt.
    params: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def describe(self) -> str:
        if self.kind == START:
            return tr("When cremetui starts")
        if self.kind == EXIT:
            return tr("When cremetui quits")
        return describe_cron(self.cron)

    def next_run(self, now: datetime) -> datetime | None:
        if self.kind != CRON or not self.enabled:
            return None
        return Cron.parse(self.cron).next_after(now)


def _from_json(raw: Any) -> Trigger | None:
    """Ein Eintrag aus der Datei. Ungültiges wird übersprungen (und geloggt)."""
    try:
        params = raw.get("params")
        trigger = Trigger(str(raw["command"]), str(raw["kind"]), normalize(raw.get("cron", "")),
                          dict(params) if isinstance(params, dict) else {}, raw.get("enabled") is not False,
                          str(raw["id"]))
        if trigger.kind not in KINDS:
            raise ValueError(f"kind {trigger.kind!r}")
        if trigger.kind == CRON:
            Cron.parse(trigger.cron)
        return trigger
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        log.warning("Ungültiger Trigger übersprungen (%s): %r", exc, raw)
        return None


class TriggerStore:
    """``triggers.json``: liest nur bei Änderungen neu, schreibt atomar."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.home_dir() / FILE_NAME
        self.error: str | None = None
        self._stamp: tuple[int, int] | None = None
        self._triggers: list[Trigger] = []
        self._invalid: list[Any] = []  # unlesbare Einträge beim Speichern nicht wegwerfen
        self.all()

    def all(self) -> list[Trigger]:
        try:
            stat = self.path.stat()
        except OSError:
            self._stamp, self._triggers, self._invalid = None, [], []
            return []
        stamp = (stat.st_mtime_ns, stat.st_size)
        if stamp != self._stamp:
            try:
                items = json.loads(self.path.read_text(encoding="utf-8"))["triggers"]
                if not isinstance(items, list):
                    raise ValueError(tr("“triggers” is not a list"))
            except OSError as exc:  # z.B. kurz gesperrt: beim nächsten Mal wieder versuchen
                log.warning("triggers.json gerade nicht lesbar: %s", exc)
                return list(self._triggers)
            except (ValueError, KeyError, TypeError) as exc:
                self._set_aside(exc)
                return []
            parsed = [(raw, _from_json(raw)) for raw in items]
            self._triggers = [t for _raw, t in parsed if t is not None]
            self._invalid = [raw for raw, t in parsed if t is None]
            self._stamp = stamp
        return list(self._triggers)

    def _set_aside(self, exc: Exception) -> None:
        backup = self.path.with_suffix(".json.bak")
        try:
            self.path.replace(backup)
            self.error = tr("triggers.json unreadable ({exc}) – backed up as {backup}", exc=exc, backup=backup)
        except OSError:
            self.error = tr("triggers.json unreadable ({exc})", exc=exc)
        self._stamp, self._triggers, self._invalid = None, [], []
        log.error(self.error)

    def _write(self, triggers: Iterable[Trigger]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"triggers": [asdict(t) for t in triggers] + self._invalid}
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self._stamp = None  # beim nächsten Zugriff neu lesen

    def put(self, trigger: Trigger) -> None:
        """Hinzufügen oder (gleiche ID) ersetzen. Wirft ``OSError``."""
        triggers = self.all()
        if any(t.id == trigger.id for t in triggers):
            self._write(trigger if t.id == trigger.id else t for t in triggers)
        else:
            self._write([*triggers, trigger])

    def remove(self, trigger_id: str) -> None:
        self._write([t for t in self.all() if t.id != trigger_id])

    def toggle(self, trigger_id: str) -> None:
        self._write([replace(t, enabled=not t.enabled) if t.id == trigger_id else t for t in self.all()])


def due(triggers: Iterable[Trigger], last: datetime, now: datetime) -> list[Trigger]:
    """Zeitplan-Trigger, die zwischen ``last`` und ``now`` fällig wurden, jeder höchstens einmal."""
    result = []
    for trigger in triggers:
        when = trigger.next_run(last)
        if when is not None and when <= now:
            result.append(trigger)
    return result


async def run_queue(triggers: Iterable[Trigger], run: Callable[[Trigger], Awaitable[None]],
                    max_wait: float | None = None) -> None:
    """Gleichzeitig fällige Trigger nacheinander ausführen. Kehrt zurück, wenn alle fertig sind.

    ``run`` umfasst den ganzen Lauf. Der nächste Trigger startet, sobald keiner aus dieser Warteschlange
    mehr läuft, spätestens aber ``max_wait`` Sekunden nach dem Start des vorherigen (dann parallel dazu).
    """
    async def guarded(trigger: Trigger) -> None:
        try:
            await run(trigger)
        except Exception:  # noqa: BLE001 – ein Fehler darf die anderen nicht aufhalten
            log.exception("Trigger %s (%s) fehlgeschlagen", trigger.id, trigger.command)

    running: set[asyncio.Task[None]] = set()
    try:
        for trigger in triggers:
            if running:
                _done, running = await asyncio.wait(running, timeout=QUEUE_WAIT if max_wait is None else max_wait)
                if running:
                    log.info("Trigger %s (%s) startet parallel: Der vorherige läuft noch", trigger.id,
                             trigger.command)
            running.add(asyncio.create_task(guarded(trigger)))
        if running:
            await asyncio.wait(running)
    finally:  # nur beim Abbruch (cremetui endet) läuft hier noch etwas
        for task in running:
            task.cancel()


# --------------------------------------------------------------------------- Nur ein Fenster


class InstanceLock:
    """Sperre über alle cremetui-Fenster desselben Benutzers. Das System gibt sie frei, wenn cremetui endet
    (auch nach einem Absturz), danach übernimmt das nächste Fenster."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.home_dir() / LOCK_NAME
        self._file: IO[bytes] | None = None

    def acquire(self) -> bool:
        if self._file is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            file = open(self.path, "a+b")  # noqa: SIM115 – bleibt bewusst offen, solange die Sperre gilt
        except OSError as exc:
            log.warning("Sperrdatei nicht nutzbar: %s", exc)
            return False
        try:
            if os.name == "nt":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover – nur unter Linux/macOS
                import fcntl

                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            return False
        self._file = file
        return True

    def release(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
