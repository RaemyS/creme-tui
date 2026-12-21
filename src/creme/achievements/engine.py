"""Achievement-Kern: Ereignisse, Statistik, Regeln, Speicherung.

Grundsatz: Das Achievement-System ist **reiner Zuschauer**. Die App meldet Ereignisse über
:meth:`AchievementBus.emit`; das ist synchron, billig und wirft nie. Ausgewertet wird später
(``schedule``, in der App ``call_later``), gespeichert entprellt in einer eigenen Datei
(``achievements.json``). Ein Fehler in einer Regel legt nur diese Regel still, nie die App.

Ereignisse sind unveränderlich (:class:`AppEvent`) und enthalten nur einfache Werte
(``str``, ``int``, ``float``, ``bool``, ``None`` und Tupel davon), nie Widgets oder Objekte der App.
"""

from __future__ import annotations

import json
import os
from collections import Counter, deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

from creme import paths
from creme.api import pixel_art
from creme.i18n import tr
from creme.logs import get_logger

log = get_logger("achievements")

FILE_NAME = "achievements.json"
FILTERS = ("earned", "all", "open")
FILTER_LABEL = {"earned": tr("Earned"), "all": tr("All"), "open": tr("Open")}
_PRIMITIVES = (str, int, float, bool, type(None))


# --------------------------------------------------------------------------- Ereignisse


def _freeze(value: Any) -> Any:
    """Nur einfache Werte gelangen ins Ereignis – alles andere wird zu (gekürztem) Text."""
    if isinstance(value, _PRIMITIVES):
        return value
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_freeze(v) for v in value)
    return str(value)[:200]


@dataclass(frozen=True)
class AppEvent:
    """Etwas ist in der App passiert, z.B. ``run.end`` mit ``status="ok"``."""

    kind: str
    at: datetime
    data: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    @classmethod
    def make(cls, kind: str, at: datetime, **data: Any) -> AppEvent:
        return cls(str(kind), at, MappingProxyType({str(k): _freeze(v) for k, v in data.items()}))

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)


# --------------------------------------------------------------------------- Statistik


class Stats:
    """Zähler, Mengen und Serien, aus denen die Regeln lesen.

    ``total``/``sets``/``streak``/``best`` werden gespeichert, ``session``/``recent``/``info``
    gelten nur für den aktuellen Programmlauf.
    """

    RECENT = 30  # so viele Zeitpunkte pro Ereignisart für „schnell hintereinander“

    def __init__(self) -> None:
        self.total: Counter[str] = Counter()
        self.session: Counter[str] = Counter()
        self.sets: dict[str, set[str]] = {}
        self.streak: Counter[str] = Counter()
        self.best: dict[str, float] = {}
        self.recent: dict[str, deque[datetime]] = {}
        self.info: dict[str, Any] = {}

    # ---- Lesen (für Regeln)

    def count(self, key: str) -> float:
        return self.total.get(key, 0)

    def now(self, key: str) -> float:
        """Zähler seit dem Start von cremetui."""
        return self.session.get(key, 0)

    def seen(self, name: str) -> set[str]:
        return self.sets.get(name, set())

    def burst(self, kind: str, n: int, seconds: float) -> bool:
        """Kam ``kind`` mindestens ``n``-mal innert ``seconds`` Sekunden (inkl. jetzt)?"""
        times = self.recent.get(kind)
        if not times or len(times) < n:
            return False
        return (times[-1] - times[-n]).total_seconds() <= seconds

    # ---- Schreiben (nur über track)

    def add(self, key: str, amount: float = 1) -> None:
        self.total[key] += amount
        self.session[key] += amount

    def put(self, name: str, value: Any) -> bool:
        """Fügt ``value`` zur Menge ``name`` hinzu. True, wenn es neu war."""
        bucket = self.sets.setdefault(name, set())
        value = str(value)
        if value in bucket:
            return False
        bucket.add(value)
        return True

    def high(self, key: str, value: float) -> None:
        if value > self.best.get(key, float("-inf")):
            self.best[key] = value

    def to_json(self) -> dict[str, Any]:
        return {
            "total": dict(self.total),
            "sets": {k: sorted(v) for k, v in self.sets.items()},
            "streak": dict(self.streak),
            "best": dict(self.best),
        }

    @classmethod
    def from_json(cls, data: Any) -> Stats:
        stats = cls()
        if not isinstance(data, dict):
            return stats
        for key, value in (data.get("total") or {}).items():
            if isinstance(value, (int, float)):
                stats.total[str(key)] = value
        for key, values in (data.get("sets") or {}).items():
            if isinstance(values, list):
                stats.sets[str(key)] = {str(v) for v in values}
        for key, value in (data.get("streak") or {}).items():
            if isinstance(value, int):
                stats.streak[str(key)] = value
        for key, value in (data.get("best") or {}).items():
            if isinstance(value, (int, float)):
                stats.best[str(key)] = float(value)
        return stats


STREAK_RESETS = {"ok": ("error", "cancelled"), "error": ("ok",), "cancelled": ()}
SEQ = 12  # so viele letzte Werte merken (Status, Befehle, Tasten) – nur für diesen Programmlauf


def _seq(stats: Stats, name: str, value: Any) -> None:
    stats.info.setdefault(name, deque(maxlen=SEQ)).append(value)


def track(stats: Stats, event: AppEvent) -> None:
    """Überträgt ein Ereignis in die Statistik. Regeln lesen danach nur noch ``stats``.

    Zusätzlich zu den Zählern pro Ereignisart (``total[art]``) entstehen hier abgeleitete Werte,
    z.B. ``run.ok``, ``cmd:<befehl>``, ``ok@<datum>``, ``key:<taste>`` und Serien.
    """
    kind, at = event.kind, event.at
    stats.add(kind)
    stats.recent.setdefault(kind, deque(maxlen=Stats.RECENT)).append(at)

    if kind == "app.start":
        today = at.date()
        days = stats.seen("days")
        last = max(days) if days else None
        stats.info["gap_days"] = (today - date.fromisoformat(last)).days if last else None
        if stats.put("days", today.isoformat()):
            yesterday = (today - timedelta(days=1)).isoformat()
            stats.streak["days"] = stats.streak["days"] + 1 if yesterday in stats.seen("days") else 1
            stats.high("days_in_row", stats.streak["days"])
        stats.put("weekdays", at.weekday())
        stats.put("months", at.month)
        stats.add(f"start@{today.isoformat()}")
        if event.get("random"):
            stats.add("app.start.random")
        stats.info.update(event.data)
        if event.get("theme"):
            stats.put("themes", event.get("theme"))
            stats.put("families", event.get("family"))
            stats.put("variants", event.get("variant"))
    elif kind == "run.request":
        command = event.get("command")
        prev = stats.info.get("last_request")
        stats.info["repeat_request"] = bool(prev and prev[0] == command
                                            and (at - prev[1]).total_seconds() <= 3)
        stats.info["last_request"] = (command, at)
    elif kind == "run.start":
        stats.put("start_hours", at.hour)
    elif kind == "run.end":
        _track_run(stats, event)
    elif kind == "trigger.run":
        # bewusst getrennt von run.*: Automatik zählt nicht als eigene Leistung
        if event.get("source") != "hand":
            stats.add(f"trigger.{event.get('status')}")
    elif kind == "theme.change":
        stats.put("themes", event.get("theme"))
        stats.put("families", event.get("family"))
        stats.put("variants", event.get("variant"))
        stats.info.update(theme=event.get("theme"), family=event.get("family"), variant=event.get("variant"))
    elif kind == "key":
        key = str(event.get("key"))
        stats.put("keys", key)
        stats.add(f"key:{key}")
        if key != "char":
            _seq(stats, "keys_seq", key)
    elif kind == "tab.switch":
        stats.put("tabs", event.get("tab"))
        stats.add(f"tab:{event.get('tab')}")
    elif kind == "settings.save":
        stats.put("configured", event.get("plugin"))
    elif kind == "mascot.state":
        stats.add(f"mascot:{event.get('state')}")
    elif kind == "mascot.special":
        stats.put("special_themes", event.get("theme"))
    elif kind == "dialog.cancel":
        stats.add(f"cancel:{event.get('what')}")
    elif kind == "clipboard.copy":
        stats.add("clipboard.ok" if event.get("ok") else "clipboard.fail")
    elif kind == "session.new":
        stats.high("sessions", float(event.get("count") or 0))


def _track_run(stats: Stats, event: AppEvent) -> None:
    at = event.at
    status = str(event.get("status", "?"))
    command = str(event.get("command", "?"))
    day = at.date().isoformat()
    stats.add(f"run.{status}")
    stats.add(f"cmd:{command}")
    stats.recent.setdefault(f"run.{status}", deque(maxlen=Stats.RECENT)).append(at)
    stats.info["broken_streak"] = {other: stats.streak[other] for other in STREAK_RESETS.get(status, ())}
    stats.streak[status] += 1
    for other in STREAK_RESETS.get(status, ()):
        stats.streak[other] = 0
    stats.high(f"streak.{status}", stats.streak[status])
    _seq(stats, "status_seq", status)
    _seq(stats, "cmd_seq", command)
    stats.put("commands", command)
    stats.put("plugins", event.get("plugin", "?"))
    stats.put("hours", at.hour)
    if at.hour >= 22 or at.hour < 5:
        stats.add("run.night")
    if status == "ok":
        stats.put("commands_ok", command)
        stats.put("ok_days", day)
        stats.put("ok_hours", at.hour)
        stats.add(f"okcmd:{command}")
        stats.add(f"ok@{day}")
        stats.add(f"okfam:{stats.info.get('family')}")
        stats.add(f"okvar:{stats.info.get('variant')}")
        if event.get("background"):
            stats.add("run.background")
        if not event.get("warnings") and not event.get("errors"):
            stats.add("run.clean")
    elif status == "error":
        stats.add(f"err@{day}")
    duration = float(event.get("duration") or 0)
    stats.add("run.seconds", duration)
    stats.add("run.lines", int(event.get("lines") or 0))
    stats.high("duration", duration)


# --------------------------------------------------------------------------- Achievements


@dataclass(frozen=True)
class Icon:
    """Quadratisches Pixelbild (gleich viele Zeilen wie Spalten), Farben als Theme-Variablen."""

    rows: tuple[str, ...]
    palette: Mapping[str, str]
    key: str = ""  # Bauplan (Form/Rand/Symbol), um doppelte Bilder zu erkennen

    @property
    def size(self) -> int:
        return len(self.rows)

    def markup(self) -> str:
        return pixel_art(list(self.rows), dict(self.palette))


Check = Callable[[AppEvent, Stats], bool]


@dataclass(frozen=True)
class Achievement:
    """Ein Abzeichen. ``check`` entscheidet nach jedem passenden Ereignis, ob es erreicht ist.

    ``on``: Ereignisarten, nach denen ``check`` läuft (leer = nach jedem Ereignis).
    ``text`` erscheint nach dem Erhalt, ``tip`` (bewusst vage) davor.
    """

    id: str
    title: str
    text: str
    tip: str
    icon: Icon
    check: Check
    on: frozenset[str] = frozenset()
    kind: str = "fun"  # fun = Blödsinn, real = echter Erfolg
    secret: bool = False


class AchievementEngine:
    """Hält Statistik und erreichte Achievements; lädt und speichert ``achievements.json``."""

    def __init__(self, catalog: Iterable[Achievement], path: Path | None = None) -> None:
        self.catalog: dict[str, Achievement] = {}
        self._by_kind: dict[str, list[Achievement]] = {}
        for a in catalog:
            self.catalog[a.id] = a
            for kind in a.on or ("*",):
                self._by_kind.setdefault(kind, []).append(a)
        self.path = path or paths.home_dir() / FILE_NAME
        self.stats = Stats()
        self.unlocked: dict[str, str] = {}  # id → Zeitpunkt (ISO)
        self.filter = "earned"
        self.broken: set[str] = set()
        self.dirty = False
        self.load()

    # ---- Auswertung

    def process(self, event: AppEvent) -> list[Achievement]:
        """Ereignis verbuchen und neu erreichte Achievements liefern. Wirft nie."""
        try:
            track(self.stats, event)
        except Exception:  # noqa: BLE001
            log.exception("Ereignis %s konnte nicht verbucht werden", event.kind)
            return []
        self.dirty = True
        new: list[Achievement] = []
        for a in self._by_kind.get(event.kind, []) + self._by_kind.get("*", []):
            if a.id in self.unlocked or a.id in self.broken:
                continue
            try:
                reached = bool(a.check(event, self.stats))
            except Exception:  # noqa: BLE001 – eine kaputte Regel legt nur sich selbst still
                self.broken.add(a.id)
                log.exception("Achievement %s: Regel fehlerhaft – deaktiviert", a.id)
                continue
            if reached:
                self.unlocked[a.id] = event.at.isoformat(timespec="seconds")
                new.append(a)
        return new

    def reset(self) -> None:
        """Alles zurück auf Anfang: erhaltene Achievements und alle Zähler (sofort gespeichert).

        Nur die Laufzeit-Infos (z.B. Anzahl Themes, aktuelles Theme) bleiben, damit Regeln wie
        „Weltenbummler“ weiter wissen, worauf sie zählen. Der Filter bleibt ebenfalls.
        """
        info = self.stats.info
        self.stats = Stats()
        self.stats.info = info
        self.unlocked.clear()
        self.broken.clear()
        self.dirty = True
        self.save()

    def is_unlocked(self, achievement_id: str) -> bool:
        return achievement_id in self.unlocked

    def visible(self, filter_: str | None = None) -> list[Achievement]:
        """Achievements gemäss Filter: erhaltene (neueste zuerst), alle oder noch offene."""
        filter_ = filter_ or self.filter
        items = list(self.catalog.values())
        if filter_ == "earned":
            earned = [a for a in items if a.id in self.unlocked]
            return sorted(earned, key=lambda a: self.unlocked[a.id], reverse=True)
        if filter_ == "open":
            return [a for a in items if a.id not in self.unlocked]
        return sorted(items, key=lambda a: a.id not in self.unlocked)

    def cycle_filter(self) -> str:
        self.filter = FILTERS[(FILTERS.index(self.filter) + 1) % len(FILTERS)]
        self.dirty = True
        return self.filter

    # ---- Datei

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(tr("The root is not an object"))
        except (OSError, ValueError) as exc:
            backup = self.path.with_suffix(".json.bak")
            try:
                self.path.replace(backup)
            except OSError:
                pass
            log.warning("achievements.json unlesbar (%s) – neu begonnen, alte Datei: %s", exc, backup)
            return
        unlocked = data.get("unlocked")
        if isinstance(unlocked, dict):
            self.unlocked = {str(k): str(v) for k, v in unlocked.items()}
        self.stats = Stats.from_json(data.get("stats"))
        if data.get("filter") in FILTERS:
            self.filter = data["filter"]

    def save(self) -> None:
        """Atomar speichern. Fehler werden geloggt, nie weitergereicht."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            payload = {"version": 1, "unlocked": self.unlocked, "filter": self.filter,
                       "stats": self.stats.to_json()}
            tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False
        except Exception:  # noqa: BLE001
            log.exception("achievements.json konnte nicht gespeichert werden")


# --------------------------------------------------------------------------- Bus


class AchievementBus:
    """Entkoppelt App und Achievements.

    * ``emit`` legt das Ereignis nur in eine begrenzte Warteschlange und plant die Auswertung.
    * ``schedule(fn)`` führt ``fn`` später aus (App: ``call_later``); ohne ``schedule`` sofort.
    * ``timer(delay, fn)`` für entprelltes Speichern (App: ``set_timer``); ohne sofort.
    * ``on_unlock(list[Achievement])`` wird nach der Auswertung aufgerufen.
    """

    MAX_QUEUE = 500
    SAVE_DELAY = 2.0

    def __init__(
        self,
        engine: AchievementEngine,
        *,
        schedule: Callable[[Callable[[], None]], Any] | None = None,
        timer: Callable[[float, Callable[[], None]], Any] | None = None,
        on_unlock: Callable[[list[Achievement]], None] | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.engine = engine
        self.schedule = schedule
        self.timer = timer
        self.on_unlock = on_unlock
        self.clock = clock
        self.queue: deque[AppEvent] = deque(maxlen=self.MAX_QUEUE)
        self._pending = False
        self._draining = False
        self._save_pending = False

    def emit(self, kind: str, **data: Any) -> None:
        """Ereignis melden. Synchron, ohne Rückwirkung auf den Aufrufer, wirft nie.

        Werte dürfen Funktionen ohne Argumente sein (``sessions=lambda: len(...)``): Sie werden
        hier abgesichert ausgewertet, damit ein Fehler beim Sammeln nie den Aufrufer trifft.
        """
        try:
            values = {k: (v() if callable(v) else v) for k, v in data.items()}
            self.queue.append(AppEvent.make(kind, self.clock(), **values))
            if self._pending:
                return
            self._pending = True
            if self.schedule is None:
                self.drain()
            else:
                self.schedule(self.drain)
        except Exception:  # noqa: BLE001
            self._pending = False
            log.exception("Ereignis %s nicht angenommen", kind)

    def drain(self) -> list[Achievement]:
        """Warteschlange auswerten. Liefert alle neu erreichten Achievements."""
        self._pending = False
        if self._draining:
            return []
        self._draining = True
        unlocked: list[Achievement] = []
        try:
            while self.queue:
                event = self.queue.popleft()
                try:
                    new = self.engine.process(event)
                except Exception:  # noqa: BLE001 – nie bis in die Event-Loop durchreichen
                    log.exception("Achievement-Auswertung von %s fehlgeschlagen", event.kind)
                    continue
                unlocked.extend(new)
                for a in new:
                    try:
                        # Meta-Ereignis, damit z.B. „10 Achievements“ selbst ein Achievement sein kann
                        self.queue.append(AppEvent.make("achievement.unlocked", event.at, id=a.id,
                                                        category=a.kind, count=len(self.engine.unlocked)))
                    except Exception:  # noqa: BLE001
                        log.exception("Meta-Ereignis für %s fehlgeschlagen", a.id)
        finally:
            self._draining = False
        if unlocked and self.on_unlock is not None:
            try:
                self.on_unlock(unlocked)
            except Exception:  # noqa: BLE001
                log.exception("Anzeige neuer Achievements fehlgeschlagen")
        self._schedule_save()
        return unlocked

    def _schedule_save(self) -> None:
        if not self.engine.dirty or self._save_pending:
            return
        if self.timer is None:
            self.engine.save()
            return
        try:
            self._save_pending = True
            self.timer(self.SAVE_DELAY, self._save_now)
        except Exception:  # noqa: BLE001
            self._save_pending = False
            log.exception("Speichern konnte nicht geplant werden")
            self.engine.save()

    def _save_now(self) -> None:
        self._save_pending = False
        if self.engine.dirty:
            self.engine.save()

    def flush(self) -> None:
        """Alles Ausstehende auswerten und sofort speichern (z.B. beim Beenden)."""
        self.drain()
        if self.engine.dirty:
            self.engine.save()


# --------------------------------------------------------------------------- Prüfung


def check_catalog(catalog: Iterable[Achievement]) -> list[str]:
    """Prüft den Katalog: Pflichtfelder, quadratische Bilder, keine Doppelungen."""
    from textual.content import Content

    from creme.api import ID_RE

    problems: list[str] = []
    seen: dict[str, dict[str, str]] = {"id": {}, "title": {}, "tip": {}, "text": {}, "icon": {}}
    for a in catalog:
        where = f"Achievement {a.id!r}"
        if not ID_RE.match(a.id):
            problems.append(tr("{where}: invalid ID", where=where))
        for name, value in (("title", a.title), ("text", a.text), ("tip", a.tip)):
            if not str(value).strip():
                problems.append(tr("{where}: {name} is missing", where=where, name=name))
        if a.kind not in ("fun", "real"):
            problems.append(tr("{where}: kind must be 'fun' or 'real'", where=where))
        rows = a.icon.rows
        if not rows or any(len(r) != len(rows) for r in rows):
            problems.append(tr("{where}: picture is not square", where=where))
        else:
            try:
                markup = a.icon.markup()
                for line in Content.from_markup(markup).plain.split("\n"):
                    if Content(line).cell_length > len(rows):
                        problems.append(tr("{where}: picture is too wide", where=where))
            except Exception as exc:  # noqa: BLE001
                problems.append(tr("{where}: invalid picture – {exc}", where=where, exc=exc))
        keys = {"id": a.id, "title": a.title.lower(), "tip": a.tip.lower(), "text": a.text.lower(),
                "icon": a.icon.key or "\n".join(rows)}
        for name, value in keys.items():
            other = seen[name].get(value)
            if other is not None:
                problems.append(tr("{where}: duplicate {name} (same as {other!r})",
                                   where=where, name=name, other=other))
            seen[name][value] = a.id
    return problems
