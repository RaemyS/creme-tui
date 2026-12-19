"""Der Achievement-Katalog. IDs sind stabil (hängen an achievements.json) – nie umbenennen.

Neue Achievements: ``ach(...)`` mit eindeutiger ID, Titel, Spruch (nach Erhalt), vagem Tipp
(vorher), Bild (``badge(form, rand, symbol)``) und Regel. ``check_catalog`` (Tests) meldet
Doppelungen bei ID, Titel, Spruch, Tipp und Bild.

Formen: ``medal`` = echter Erfolg, ``tile`` = Blödsinn, ``shield`` = geheim/besonders.
"""

from __future__ import annotations

from collections.abc import Callable

from creme.achievements.engine import Achievement, AppEvent, Check, Stats
from creme.achievements.icons import badge

CATALOG: list[Achievement] = []


def ach(id: str, title: str, text: str, tip: str, icon: tuple[str, str, str], check: Check,
        on: str | tuple[str, ...] = (), kind: str = "fun", secret: bool = False) -> None:
    kinds = (on,) if isinstance(on, str) else on
    CATALOG.append(Achievement(id, title, text, tip, badge(*icon), check, frozenset(kinds), kind, secret))


# --------------------------------------------------------------------------- Regel-Bausteine


def total(key: str, n: float) -> Check:
    return lambda e, s: s.count(key) >= n


def now(key: str, n: float) -> Check:
    return lambda e, s: s.now(key) >= n


def seen(name: str, n: int) -> Check:
    return lambda e, s: len(s.seen(name)) >= n


def streak(name: str, n: int) -> Check:
    return lambda e, s: s.streak[name] >= n


def burst(kind: str, n: int, seconds: float) -> Check:
    return lambda e, s: s.burst(kind, n, seconds)


def where(**expected) -> Check:
    """Ereignis-Daten entsprechen genau den erwarteten Werten."""
    return lambda e, s: all(e.get(k) == v for k, v in expected.items())


def run(status: str | None = None, test: Callable[[AppEvent], bool] | None = None) -> Check:
    """Ein beendeter Lauf (optional mit Status) erfüllt ``test``."""
    def check(e: AppEvent, s: Stats) -> bool:
        return (status is None or e.get("status") == status) and (test is None or bool(test(e)))
    return check


def hour_between(start: int, end: int) -> Callable[[AppEvent], bool]:
    return lambda e: start <= e.at.hour < end


def all_of(*checks: Check) -> Check:
    return lambda e, s: all(c(e, s) for c in checks)


# --------------------------------------------------------------------------- Erste Auswahl

ach("fehlerkultur", "Fehlerkultur", "Scheitern, aber konsequent.",
    "Übung macht den Meister. Oder eben nicht.",
    ("tile", "fun", "smoke"), streak("error", 3), on="run.end")

ach("reue", "Reue", "Kaum angefangen, schon bereut.",
    "Manchmal ist der erste Gedanke der falsche.",
    ("tile", "fun", "skid"), run("cancelled", lambda e: float(e.get("duration") or 0) < 2), on="run.end")

ach("chamaeleon", "Chamäleon", "Du weisst nicht, was du willst. Wir auch nicht.",
    "Wer bin ich heute? Und jetzt? Und jetzt?",
    ("tile", "fun", "chameleon"), now("theme.change", 10), on="theme.change")

ach("nachteule", "Nachteule", "Geh schlafen.",
    "Die Nacht ist jung. Du nicht.",
    ("tile", "fun", "owl"), run(test=hour_between(2, 4)), on="run.end")

ach("putzteufel", "Putzteufel", "Sauberer als sauber.",
    "Wo nichts ist, kann man trotzdem putzen.",
    ("tile", "fun", "broom"), where(empty=True), on="output.clear")

ach("hallo_hallo", "Hallo? Hallo?", "Das Maskottchen ist kitzlig.",
    "Wer anklopft, dem wird aufgeführt.",
    ("tile", "fun", "finger"), where(forced=True), on="mascot.special")

ach("zeitreisender", "Zeitreisender", "Schneller fertig als angefangen.",
    "Manche Dinge sind vorbei, bevor man blinzelt.",
    ("tile", "fun", "bolt_clock"), run(test=lambda e: float(e.get("duration") or 1) < 0.05), on="run.end")

ach("hilfe", "Hilfe!", "Keine Panik. Steht alles drin.",
    "Wer dreimal ruft …",
    ("tile", "fun", "lifebuoy"), burst("help.open", 3, 10), on="help.open")

ach("erster_schritt", "Erster Schritt", "Der Anfang ist gemacht.",
    "Einfach mal machen.",
    ("medal", "plain", "footprint"), total("run.ok", 1), on="run.end", kind="real")

ach("fleissiges_bienchen", "Fleissiges Bienchen", "Hundert Mal erledigt. Summ.",
    "Viele kleine Taten ergeben einen Honigtopf.",
    ("medal", "gold", "bee"), total("run.ok", 100), on="run.end", kind="real")

ach("gluecksstraehne", "Glückssträhne", "Zehn am Stück. Bloss nichts anfassen.",
    "Wer nicht stolpert, kommt weit.",
    ("medal", "plain", "clover"), streak("ok", 10), on="run.end", kind="real")

ach("weltenbummler", "Weltenbummler", "Einmal um die ganze Theme-Welt.",
    "Die Welt ist bunt – hast du schon alles gesehen?",
    ("medal", "plain", "globe"),
    lambda e, s: bool(s.info.get("theme_count")) and len(s.seen("themes")) >= s.info["theme_count"],
    on="theme.change", kind="real")
