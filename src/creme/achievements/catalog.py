"""Der Achievement-Katalog. IDs sind stabil (hängen an achievements.json) – nie umbenennen.

Neue Achievements: ``ach(...)`` mit eindeutiger ID, Titel, Spruch (nach Erhalt), vagem Tipp
(vorher), Bild (``badge(form, rand, symbol)``) und Regel. ``check_catalog`` (Tests) meldet
Doppelungen bei ID, Titel, Spruch, Tipp und Bild.

Formen: ``medal`` = echter Erfolg, ``tile`` = Blödsinn, ``shield`` = geheim/besonders.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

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
    ("medal", "silver", "bee"), total("run.ok", 100), on="run.end", kind="real")

ach("gluecksstraehne", "Glückssträhne", "Zehn am Stück. Bloss nichts anfassen.",
    "Wer nicht stolpert, kommt weit.",
    ("medal", "bronze", "clover"), streak("ok", 10), on="run.end", kind="real")

ach("weltenbummler", "Weltenbummler", "Einmal um die ganze Theme-Welt.",
    "Die Welt ist bunt – hast du schon alles gesehen?",
    ("medal", "plain", "globe"),
    lambda e, s: bool(s.info.get("theme_count")) and len(s.seen("themes")) >= s.info["theme_count"],
    on="theme.change", kind="real")


# --------------------------------------------------------------------------- weitere Bausteine

# eingebaute Plugins mit Befehlen – alles andere gilt als „Eigenbau“ (auch Coding und Obsidian Notes,
# seit sie in einer eigenen Sammlung liegen)
BUILTIN_PLUGINS = {"creme", "system", "werkstatt"}
SEASONS = ({12, 1, 2}, {3, 4, 5}, {6, 7, 8}, {9, 10, 11})
KONAMI = ["up", "up", "down", "down", "left", "right", "left", "right"]
F_KEYS = {f"f{i}" for i in range(1, 13)}


def ok(test: Callable[[AppEvent], bool] | None = None) -> Check:
    return run("ok", test)


def date_is(month: int, day: int) -> Check:
    return lambda e, s: (e.at.month, e.at.day) == (month, day)


def dur(e: AppEvent) -> float:
    return float(e.get("duration") or 0)


def today(s: Stats, prefix: str, e: AppEvent) -> float:
    return s.count(f"{prefix}@{e.at.date().isoformat()}")


def since_start(e: AppEvent, s: Stats) -> float:
    starts = s.recent.get("app.start")
    return (e.at - starts[-1]).total_seconds() if starts else 0.0


def last(s: Stats, name: str, n: int) -> list:
    seq = list(s.info.get(name, ()))
    return seq[-n:] if len(seq) >= n else []


def moon_age(when: datetime) -> float:
    """Mondalter in Tagen (0 = Neumond, ~14,8 = Vollmond), auf einen Tag genau."""
    return ((when - datetime(2000, 1, 6, 18, 14)).total_seconds() / 86400) % 29.530588853


def year_span(s: Stats) -> int:
    days = sorted(s.seen("days"))
    if len(days) < 2:
        return 0
    return (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days


def tiers(base: str, symbol: str, counter: str, on: str | tuple[str, ...], kind: str, shape: str,
          steps: list[tuple[float, str, str, str]]) -> None:
    """Bis zu drei Stufen (Bronze, Silber, Gold) für denselben Zähler."""
    for (n, title, text, tip), rim in zip(steps, ("bronze", "silver", "gold")):
        ach(f"{base}_{int(n)}", title, text, tip, (shape, rim, symbol), total(counter, n), on=on, kind=kind)


# --------------------------------------------------------------------------- Läufe

tiers("erfolge", "bee", "run.ok", "run.end", "real", "medal", [
    (25, "Summ, summ", "Fünfundzwanzig Mal erledigt.", "Ein Bienchen fliegt nicht nur einmal aus."),
])
ach("erfolge_1000", "Bienenkönigin", "Tausend Erfolge. Der Stock gehört dir.",
    "Ein Volk baut man nicht an einem Tag.", ("medal", "gold", "bee"), total("run.ok", 1000),
    on="run.end", kind="real")
ach("unaufhaltsam", "Unaufhaltsam", "25 Erfolge ohne einen einzigen Fehler.",
    "Das Glück bleibt, wenn man es nicht stört.", ("medal", "silver", "clover"), streak("ok", 25),
    on="run.end", kind="real")
ach("unfehlbar", "Unfehlbar", "Hundert am Stück. Bist du ein Roboter?",
    "Hundert Mal nicht stolpern. Hintereinander.", ("medal", "gold", "clover"), streak("ok", 100),
    on="run.end", kind="real")
ach("alleskoenner", "Alleskönner", "Jeder Befehl hat mindestens einmal geklappt.",
    "Probier doch mal alles aus. Wirklich alles.", ("medal", "gold", "toolbox"),
    lambda e, s: bool(s.info.get("command_count")) and len(s.seen("commands_ok")) >= s.info["command_count"],
    on="run.end", kind="real")
for n, rim, title, text, tip in (
        (3, "bronze", "Neugierig", "Drei verschiedene Befehle ausprobiert.", "Es gibt mehr als einen Knopf."),
        (8, "silver", "Entdecker", "Acht verschiedene Befehle benutzt.", "Hinter jeder Zeile wartet etwas."),
        (15, "gold", "Kartograf", "Fünfzehn Befehle – du kennst die Gegend.", "Die Liste ist länger, als sie aussieht.")):
    ach(f"befehle_{n}", title, text, tip, ("medal", rim, "magnifier"), seen("commands", n), on="run.end",
        kind="real")
ach("querbeet", "Querbeet", "Befehle aus drei Plugins benutzt.",
    "Nicht immer nur im selben Beet graben.", ("medal", "plain", "puzzle"), seen("plugins", 3),
    on="run.end", kind="real")
ach("geduldsfaden", "Geduldsfaden", "Eine Minute gewartet. Ohne Esc!",
    "Manches dauert. Und das ist okay.", ("medal", "bronze", "hourglass"), ok(lambda e: dur(e) >= 60),
    on="run.end", kind="real")
ach("marathon", "Marathon", "Zehn Minuten am Stück. Respekt.",
    "Lange Läufe brauchen lange Geduld.", ("medal", "silver", "hourglass"), ok(lambda e: dur(e) >= 600),
    on="run.end", kind="real")
ach("stundenlohn", "Stundenlohn", "Insgesamt eine Stunde Befehle laufen lassen.",
    "Die Minuten summieren sich.", ("medal", "gold", "hourglass"), total("run.seconds", 3600),
    on="run.end", kind="real")
ach("plaudertasche", "Plaudertasche", "So viel Text. Wer soll das alles lesen?",
    "Manche Befehle reden gern.", ("tile", "fun", "speech"), run(test=lambda e: int(e.get("lines") or 0) >= 500),
    on="run.end")
ach("schweigsam", "Schweigsam", "Erledigt, ohne ein Wort zu sagen.",
    "Stille Wasser sind tief.", ("tile", "fun", "zipper"), ok(lambda e: int(e.get("lines") or 0) == 0),
    on="run.end")
ach("buecherwurm", "Bücherwurm", "Zehntausend Zeilen Ausgabe gesammelt.",
    "Wer viel ausführt, liest viel.", ("medal", "bronze", "book"), total("run.lines", 10_000),
    on="run.end", kind="real")
ach("bibliothekar", "Bibliothekar", "Hunderttausend Zeilen. Ein ganzes Regal.",
    "Irgendwann braucht es ein Archiv.", ("medal", "silver", "book"), total("run.lines", 100_000),
    on="run.end", kind="real")
ach("feinjustierung", "Feinjustierung", "Ein Befehl mit drei oder mehr Parametern.",
    "Viele Regler, ein Ergebnis.", ("medal", "plain", "sliders"), ok(lambda e: int(e.get("params") or 0) >= 3),
    on="run.end", kind="real")
ach("hintergrundrauschen", "Hintergrundrauschen", "Erledigt, während du woanders warst.",
    "Was im Hintergrund passiert, bleibt nicht ungesehen.", ("tile", "fun", "radio"),
    total("run.background", 1), on="run.end")
ach("delegierer", "Delegierer", "25 Erfolge im Hintergrund.",
    "Lass andere Sessions für dich arbeiten.", ("medal", "silver", "radio"), total("run.background", 25),
    on="run.end", kind="real")
ach("multitasker", "Multitasker", "Zwei Befehle gleichzeitig.",
    "Wer sagt, man könne nur eine Sache auf einmal?", ("medal", "plain", "juggle"),
    lambda e, s: int(e.get("busy") or 0) >= 2, on="run.start", kind="real")
ach("jongleur", "Jongleur", "Vier Befehle gleichzeitig in der Luft.",
    "Je mehr Bälle, desto mehr Applaus.", ("medal", "gold", "juggle"),
    lambda e, s: int(e.get("busy") or 0) >= 4, on="run.start", kind="real")
ach("warnschuss", "Warnschuss", "Fünf Warnungen in einem Lauf. Alles gelb.",
    "Gelb ist auch eine Farbe.", ("tile", "fun", "warning"), run(test=lambda e: int(e.get("warnings") or 0) >= 5),
    on="run.end")
ach("rotstift", "Rotstift", "Zehn Fehlerzeilen auf einmal.",
    "Manchmal ist alles rot.", ("tile", "fun", "pencil"), run(test=lambda e: int(e.get("errors") or 0) >= 10),
    on="run.end")
ach("comeback", "Comeback", "Nach drei Fehlern doch noch geschafft.",
    "Hinfallen, aufstehen, Krone richten.", ("medal", "plain", "phoenix"),
    lambda e, s: e.get("status") == "ok" and s.info.get("broken_streak", {}).get("error", 0) >= 3,
    on="run.end", kind="real")
ach("stehaufmaennchen", "Stehaufmännchen", "Zehn Fehler, dann ein Erfolg. Unverwüstlich.",
    "Je tiefer der Fall, desto schöner das Aufstehen.", ("medal", "silver", "phoenix"),
    lambda e, s: e.get("status") == "ok" and s.info.get("broken_streak", {}).get("error", 0) >= 10,
    on="run.end", kind="real")
ach("pechstraehne", "Pechsträhne", "Zehn Fehler in Folge. Schwarze Katze gesehen?",
    "Wenn's mal nicht läuft, dann richtig.", ("tile", "fun", "black_cat"), streak("error", 10), on="run.end")
ach("lieblingsbefehl", "Lieblingsbefehl", "Ein Befehl, fünfzig Mal.",
    "Man hat so seine Favoriten.", ("medal", "bronze", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 50, on="run.end", kind="real")
ach("stammkunde", "Stammkunde", "Derselbe Befehl zweihundert Mal.",
    "Treue wird belohnt. Irgendwann.", ("medal", "silver", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 200, on="run.end", kind="real")
ach("gewohnheitsmensch", "Gewohnheitsmensch", "Tausendmal derselbe Befehl. Tausendmal ist nix passiert.",
    "Tausendmal berührt …", ("medal", "gold", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 1000, on="run.end", kind="real")
ach("tagwerk", "Tagwerk", "Zwanzig Erfolge an einem Tag.",
    "Ein voller Tag hat viele Häkchen.", ("medal", "bronze", "sun"),
    lambda e, s: today(s, "ok", e) >= 20, on="run.end", kind="real")
ach("akkordarbeit", "Akkordarbeit", "Hundert Erfolge an einem einzigen Tag.",
    "Heute wird durchgezogen.", ("medal", "silver", "sun"),
    lambda e, s: today(s, "ok", e) >= 100, on="run.end", kind="real")
ach("weisse_weste", "Weisse Weste", "Zehn Erfolge an einem Tag, kein einziger Fehler.",
    "Ein makelloser Tag ist möglich.", ("medal", "plain", "halo"),
    lambda e, s: e.get("status") == "ok" and today(s, "ok", e) >= 10 and today(s, "err", e) == 0,
    on="run.end", kind="real")
ach("fehlerteufel", "Fehlerteufel", "Zehn Fehler an einem Tag. Der Teufel steckt im Detail.",
    "An manchen Tagen ist der Wurm drin.", ("tile", "fun", "devil"),
    lambda e, s: today(s, "err", e) >= 10, on="run.end")
ach("qualitaetsarbeit", "Qualitätsarbeit", "Zweihundert Erfolge bei unter 5 % Fehlern.",
    "Viel und gut – beides zählt.", ("medal", "gold", "diamond"),
    lambda e, s: s.count("run.ok") >= 200
    and s.count("run.error") < 0.05 * (s.count("run.ok") + s.count("run.error")),
    on="run.end", kind="real")
ach("sauber", "Sauber", "Hundert Läufe ganz ohne Warnung und Fehler.",
    "Kein Gelb, kein Rot, hundertmal.", ("medal", "bronze", "sparkle"), total("run.clean", 100),
    on="run.end", kind="real")
ach("hattrick", "Hattrick", "Drei Erfolge innert einer Minute.",
    "Aller guten Dinge sind drei – schnell.", ("medal", "plain", "soccer"), burst("run.ok", 3, 60),
    on="run.end", kind="real")
ach("fliessband", "Fliessband", "Zehn Erfolge in fünf Minuten.",
    "Im Takt geht alles leichter.", ("medal", "bronze", "chain"), burst("run.ok", 10, 300),
    on="run.end", kind="real")
ach("achterbahn", "Achterbahn", "Erfolg, Fehler, Erfolg, Fehler … Festhalten!",
    "Auf und ab und auf und ab.", ("tile", "fun", "wave"),
    lambda e, s: (lambda q: len(q) == 6 and all(q[i] != q[i + 1] for i in range(5))
                  and set(q) == {"ok", "error"})(last(s, "status_seq", 6)), on="run.end")
ach("unentschlossen", "Unentschlossen", "Fünfmal hintereinander abgebrochen.",
    "Jein.", ("tile", "fun", "shrug"), streak("cancelled", 5), on="run.end")
ach("papagei", "Papagei", "Fünfmal derselbe Befehl hintereinander.",
    "Nochmal. Nochmal. Nochmal.", ("tile", "fun", "parrot"),
    lambda e, s: (lambda q: len(q) == 5 and len(set(q)) == 1)(last(s, "cmd_seq", 5)), on="run.end")
ach("abwechslung", "Abwechslung", "Fünf verschiedene Befehle hintereinander.",
    "Abwechslung macht das Leben süss.", ("medal", "plain", "rainbow"),
    lambda e, s: (lambda q: len(q) == 5 and len(set(q)) == 5)(last(s, "cmd_seq", 5)), on="run.end",
    kind="real")
ach("fehlstart", "Fehlstart", "Gescheitert, bevor es richtig anfing.",
    "Manchmal knallt es sofort.", ("tile", "fun", "bomb"), run("error", lambda e: dur(e) < 0.1),
    on="run.end")
ach("langer_atem", "Langer Atem", "Eine Minute gewartet – für einen Fehler.",
    "Geduld wird nicht immer belohnt.", ("tile", "fun", "balloon"), run("error", lambda e: dur(e) >= 60),
    on="run.end")
ach("echo", "Echo", "Zweimal derselbe Befehl innert drei Sekunden.",
    "Hallo … hallo … hallo …", ("tile", "fun", "twins"),
    lambda e, s: bool(s.info.get("repeat_request")), on="run.request")
ach("draengler", "Drängler", "Einen zweiten Befehl gestartet, obwohl einer läuft.",
    "Eins nach dem anderen. Oder?", ("tile", "fun", "hourglass"), total("run.blocked", 1), on="run.blocked")
ach("die_antwort", "Die Antwort", "Exakt 42 Sekunden. Natürlich.",
    "Die Antwort auf alles dauert ihre Zeit.", ("shield", "secret", "n42"),
    run(test=lambda e: 41.5 <= dur(e) <= 42.5), on="run.end", secret=True)
ach("schnapszahl", "Schnapszahl", "Erfolg Nummer 111, 222, 333 … Prost!",
    "Manche Zahlen sehen einfach gut aus.", ("shield", "secret", "glass"),
    lambda e, s: e.get("status") == "ok" and int(s.count("run.ok")) in {111 * i for i in range(1, 10)},
    on="run.end", secret=True)

# --------------------------------------------------------------------------- Uhrzeiten

ach("fruehaufsteher", "Frühaufsteher", "Vor sieben Uhr schon fleissig.",
    "Der frühe Vogel …", ("tile", "fun", "rooster"), run(test=hour_between(5, 7)), on="run.end")
ach("mahlzeit", "Mahlzeit", "Über Mittag gearbeitet. Wer hat dir das erlaubt?",
    "Zwischen zwölf und eins wird gegessen. Eigentlich.", ("tile", "fun", "fork_knife"),
    run(test=hour_between(12, 13)), on="run.end")
ach("feierabend", "Feierabend? Nie gehört", "Freitagabend, nach sechs. Wirklich?",
    "Am Ende der Woche, am Ende des Tages …", ("tile", "fun", "briefcase"),
    run(test=lambda e: e.at.weekday() == 4 and e.at.hour >= 18), on="run.end")
ach("wochenendkrieger", "Wochenendkrieger", "Am Wochenende gearbeitet. Die Hängematte weint.",
    "Samstag, Sonntag – Ruhetag?", ("tile", "fun", "hammock"),
    run(test=lambda e: e.at.weekday() >= 5), on="run.end")
ach("montagsmodell", "Montagsmodell", "Ein Fehler am Montag. Klassiker.",
    "Der erste Tag der Woche hat es in sich.", ("tile", "fun", "rain_cloud"),
    run("error", lambda e: e.at.weekday() == 0), on="run.end")
ach("geisterstunde", "Geisterstunde", "Um Mitternacht unterwegs. Buh!",
    "Wenn die Uhr zwölfmal schlägt …", ("tile", "fun", "ghost"), run(test=hour_between(0, 1)), on="run.end")
ach("morgenmuffel", "Morgenmuffel", "Fehler vor acht Uhr. Erst mal Kaffee.",
    "Vor dem ersten Kaffee geht gar nichts.", ("tile", "fun", "grumpy"),
    run("error", hour_between(4, 8)), on="run.end")
ach("nachtschicht", "Nachtschicht", "Zehn Läufe zwischen 22 und 5 Uhr.",
    "Die Nacht hat viele Stunden.", ("tile", "bronze", "owl"), total("run.night", 10), on="run.end")
ach("uhu", "Uhu", "Fünfzig Läufe in der Nacht. Schuhu!",
    "Wer nachts arbeitet, sieht gut im Dunkeln.", ("tile", "silver", "owl"), total("run.night", 50),
    on="run.end")
ach("uhrwerk", "Uhrwerk", "In sechs verschiedenen Stunden erfolgreich.",
    "Jede Stunde hat ihre Aufgabe.", ("medal", "bronze", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 6, on="run.end", kind="real")
ach("schichtarbeiter", "Schichtarbeiter", "In zwölf verschiedenen Stunden erfolgreich.",
    "Der halbe Tag ist schon belegt.", ("medal", "silver", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 12, on="run.end", kind="real")
ach("rund_um_die_uhr", "Rund um die Uhr", "In allen 24 Stunden mindestens ein Erfolg.",
    "Jede Stunde zählt. Wirklich jede.", ("medal", "gold", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 24, on="run.end", kind="real")
ach("elite", "Elite", "Um 13:37. Du weisst, was das heisst.",
    "Manche Uhrzeiten sind cooler als andere.", ("shield", "secret", "leet"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (13, 37)), on="run.end", secret=True)
ach("pi_moment", "Pi-Moment", "3,14 – irrational gut.",
    "Kreise haben ihre eigene Zeit.", ("shield", "secret", "pi"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (3, 14) or (e.at.month, e.at.day) == (3, 14)),
    on="run.end", secret=True)
ach("punkt_mittag", "Punkt Mittag", "Genau um 12:00. Die Glocken läuten.",
    "Wenn beide Zeiger nach oben zeigen …", ("shield", "secret", "bell"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (12, 0)), on="run.end", secret=True)

# --------------------------------------------------------------------------- Kalender

ach("silvester", "Silvester", "Am letzten Tag des Jahres. Guten Rutsch!",
    "Das Jahr endet nicht ohne dich.", ("tile", "fun", "firework"), date_is(12, 31), on="app.start")
ach("gute_vorsaetze", "Gute Vorsätze", "Am Neujahrstag am Werk. Der Vorsatz hält!",
    "Ein neues Jahr, ein neuer Anfang.", ("tile", "fun", "sparkle"), date_is(1, 1), on="app.start")
ach("weihnachtself", "Weihnachtself", "Über Weihnachten fleissig. Der Samichlaus sieht alles.",
    "Auch an Festtagen wird geklickt.", ("tile", "fun", "tree"),
    lambda e, s: e.at.month == 12 and 24 <= e.at.day <= 26, on="app.start")
ach("aprilscherz", "Aprilscherz", "Am 1. April. Dieses Achievement ist echt. Ehrlich.",
    "Nicht alles, was glänzt, ist ernst gemeint.", ("tile", "fun", "jester"), date_is(4, 1), on="app.start")
ach("schaltjahr", "Schaltjahr", "Am 29. Februar. Den gibt's nicht oft.",
    "Manche Tage kommen nur alle vier Jahre.", ("shield", "secret", "frog"), date_is(2, 29),
    on="app.start", secret=True)
ach("nationalfeiertag", "Bundesfeier", "Am 1. August. Höhenfeuer an!",
    "Mitten im Sommer wird gefeiert.", ("tile", "fun", "cross"), date_is(8, 1), on="app.start")
ach("halloween", "Süsses oder Saures", "An Halloween unterwegs. Buh!",
    "Ende Oktober wird's gruselig.", ("tile", "fun", "pumpkin"), date_is(10, 31), on="app.start")
ach("handtuchtag", "Handtuchtag", "Am 25. Mai – hoffentlich mit Handtuch.",
    "Ein Handtuch ist das Nützlichste überhaupt.", ("shield", "secret", "towel"), date_is(5, 25),
    on="app.start", secret=True)
ach("kaffeetag", "Kaffeetag", "Am Tag des Kaffees. Prost mit Tasse.",
    "Anfang Oktober ehrt man die Bohne.", ("tile", "fun", "coffee"), date_is(10, 1), on="app.start")
ach("programmierertag", "Tag der Programmierer", "Tag 256 des Jahres. 0x100!",
    "Ein Tag, der in ein Byte nicht mehr passt.", ("shield", "secret", "chip"),
    lambda e, s: e.at.timetuple().tm_yday == 256, on="app.start", secret=True)
ach("freitag_13", "Freitag der 13.", "Heute bloss nichts riskieren …",
    "Manche Freitage sind unheimlicher als andere.", ("shield", "secret", "black_cat"),
    lambda e, s: e.at.weekday() == 4 and e.at.day == 13, on="app.start", secret=True)
ach("vollmond", "Mondsüchtig", "Bei Vollmond gestartet. Auuuuu!",
    "Schau mal nach oben, wenn es draussen hell ist in der Nacht.", ("shield", "secret", "moon_full"),
    lambda e, s: 13.8 <= moon_age(e.at) <= 15.8, on="app.start", secret=True)
ach("sonnenwende", "Längster Tag", "Zur Sommersonnenwende. So viel Licht!",
    "Im Juni steht die Sonne am höchsten.", ("tile", "fun", "sun"), date_is(6, 21), on="app.start")
ach("wintersonnenwende", "Längste Nacht", "Zur Wintersonnenwende. Ab jetzt wird's heller.",
    "Im Dezember ist die Nacht am längsten.", ("tile", "fun", "snowman"), date_is(12, 21), on="app.start")

# --------------------------------------------------------------------------- Tage & Starts

ach("willkommen", "Willkommen", "Schön, dass du da bist.",
    "Am Anfang steht ein Start.", ("medal", "plain", "wave_hand"), total("app.start", 1), on="app.start",
    kind="real")
for n, rim, title, text, tip in (
        (10, "bronze", "Zündung", "Zehnmal gestartet.", "Ohne Start keine Landung."),
        (100, "silver", "Abheben", "Hundert Starts. Die Rampe glüht.", "Startet man oft genug, hebt man ab."),
        (500, "gold", "Umlaufbahn", "Fünfhundert Starts. Du bist im Orbit.", "Irgendwann kreist man um cremetui.")):
    ach(f"starts_{n}", title, text, tip, ("medal", rim, "rocket"), total("app.start", n), on="app.start",
        kind="real")
for n, rim, title, text, tip in (
        (7, "bronze", "Stammgast", "An sieben Tagen dabei gewesen.", "Komm doch öfter vorbei."),
        (30, "silver", "Inventar", "Dreissig Tage. Du gehörst zum Mobiliar.", "Wer bleibt, wird Teil der Einrichtung."),
        (100, "gold", "Möbelstück", "Hundert Tage cremetui. Unverrückbar.", "Manche gehen nie wieder.")):
    ach(f"tage_{n}", title, text, tip, ("medal", rim, "door"), seen("days", n), on="app.start", kind="real")
for n, rim, title, text, tip in (
        (5, "bronze", "Gewohnheitstier", "Fünf Tage in Folge.", "Jeden Tag ein bisschen."),
        (14, "silver", "Durchgezogen", "Zwei Wochen ohne Pause.", "Bloss keinen Tag auslassen."),
        (30, "gold", "Eiserner Wille", "Dreissig Tage am Stück. Unglaublich.", "Ein Monat ist lang. Jeden Tag.")):
    ach(f"serie_{n}", title, text, tip, ("medal", rim, "flame"), streak("days", n), on="app.start", kind="real")
ach("jahreszeiten", "Vier Jahreszeiten", "In allen Jahreszeiten dabei.",
    "Frühling, Sommer, Herbst und …", ("medal", "plain", "leaf"),
    lambda e, s: all(season & {int(m) for m in s.seen("months")} for season in SEASONS), on="app.start",
    kind="real")
ach("alle_wochentage", "Montag bis Sonntag", "An jedem Wochentag einmal da.",
    "Jeder Tag hat einen Namen.", ("medal", "plain", "calendar"), seen("weekdays", 7), on="app.start",
    kind="real")
ach("jubilaeum", "Jubiläum", "Ein Jahr mit cremetui. Kuchen!",
    "Die Erde dreht sich einmal um die Sonne.", ("medal", "gold", "cake"),
    lambda e, s: year_span(s) >= 365, on="app.start", kind="real")
ach("neustart_fan", "Neustart-Fan", "Zehnmal an einem Tag gestartet. Ist alles okay?",
    "Aus und an hilft immer. Oder?", ("tile", "fun", "power"),
    lambda e, s: today(s, "start", e) >= 10, on="app.start")
ach("kurzbesuch", "Kurzbesuch", "Kaum da, schon wieder weg.",
    "Nur mal kurz reingeschaut?", ("tile", "fun", "dash"),
    lambda e, s: since_start(e, s) < 10, on="app.quit")
ach("prokrastination", "Prokrastination", "Fünf Minuten offen, nichts ausgeführt. Meisterhaft.",
    "Man kann cremetui auch einfach anschauen.", ("tile", "fun", "sofa"),
    lambda e, s: since_start(e, s) >= 300 and s.now("run.end") == 0, on="app.quit")
ach("dauerbrenner", "Dauerbrenner", "Acht Stunden am Stück offen.",
    "Ein ganzer Arbeitstag in einem Fenster.", ("medal", "bronze", "battery"),
    lambda e, s: since_start(e, s) >= 8 * 3600, on=("run.end", "app.quit"), kind="real")
ach("wiederkehrer", "Bumerang", "Nach einem Monat Pause zurück. Hallo!",
    "Wer weggeht, kann auch wiederkommen.", ("tile", "fun", "boomerang"),
    lambda e, s: (s.info.get("gap_days") or 0) >= 30, on="app.start")
ach("wieder_da", "Wieder da?", "Eine halbe Stunde nichts, dann eine Taste. Willkommen zurück.",
    "Pausen sind erlaubt.", ("tile", "fun", "snail"),
    lambda e, s: (lambda t: len(t) >= 2 and (t[-1] - t[-2]).total_seconds() >= 1800)(s.recent.get("key", [])),
    on="key")

# --------------------------------------------------------------------------- Themes

ach("dekorateur", "Dekorateur", "Fünfzigmal das Theme gewechselt.",
    "Neue Farben, neues Glück.", ("tile", "bronze", "paintbrush"), total("theme.change", 50),
    on="theme.change")
ach("innenarchitekt", "Innenarchitekt", "250 Theme-Wechsel. Die Wände sind schon ganz bunt.",
    "Irgendwann passt jede Farbe.", ("tile", "silver", "paintbrush"), total("theme.change", 250),
    on="theme.change")
ach("tag_und_nacht", "Tag und Nacht", "Hell und dunkel ausprobiert.",
    "Jedes Theme hat zwei Gesichter.", ("medal", "plain", "yin_yang"),
    lambda e, s: {"dark", "light"} <= s.seen("variants"), on=("theme.change", "app.start"), kind="real")
ach("reiselustig", "Reiselustig", "Fünf Theme-Welten besucht.",
    "Pack die Koffer, es gibt viel zu sehen.", ("medal", "bronze", "globe"), seen("families", 5),
    on=("theme.change", "app.start"), kind="real")
ach("vielflieger", "Vielflieger", "Zehn Theme-Welten besucht.",
    "Meilen sammeln, Länder sammeln.", ("medal", "silver", "globe"), seen("families", 10),
    on=("theme.change", "app.start"), kind="real")
ach("zufallsprinzip", "Zufallsprinzip", "Das Theme hat heute der Würfel gewählt.",
    "Lass den Zufall entscheiden.", ("tile", "fun", "dice"), total("app.start.random", 1), on="app.start")
ach("wuerfelglueck", "Würfelglück", "Dreissigmal dem Zufall vertraut.",
    "Wer oft würfelt, sieht viel.", ("tile", "bronze", "dice"), total("app.start.random", 30), on="app.start")
ach("lichtgestalt", "Lichtgestalt", "25 Erfolge im hellen Theme.",
    "Manche mögen's hell.", ("tile", "fun", "sunglasses"),
    lambda e, s: s.count("okvar:light") >= 25, on="run.end")
ach("dunkelmunkel", "Dunkelmunkel", "25 Erfolge im dunklen Theme.",
    "Im Dunkeln ist gut munkeln.", ("tile", "fun", "moon"),
    lambda e, s: s.count("okvar:dark") >= 25, on="run.end")
ach("wirbelwind", "Wirbelwind", "Fünf Theme-Wechsel in einer halben Minute.",
    "Dreh dich, dreh dich, dreh dich.", ("tile", "fun", "swirl"), burst("theme.change", 5, 30),
    on="theme.change")

for family, title, symbol_name, text, tip in (
        ("faultier", "Faultierflüsterer", "sloth", "Zehn Erfolge mit dem Faultier. Gaaanz entspannt.",
         "Manche Freunde hängen einfach nur rum."),
        ("spaghetti", "Nudelgläubig", "noodle", "Zehnmal vom Nudelarm berührt.", "Ramen."),
        ("teekanne", "Teetrinker", "teapot", "Zehn Erfolge – bewiesen ist damit trotzdem nichts.",
         "Im Orbit gibt es Tee."),
        ("einhorn", "Einhorn-Sichter", "unicorn", "Zehn Erfolge mit jemandem, den man nicht sieht.",
         "Was man nicht sieht, kann trotzdem helfen."),
        ("island", "Lundi-Liebhaber", "puffin", "Zehn Fänge mit dem Papageitaucher.",
         "Im hohen Norden gibt es bunte Schnäbel."),
        ("australien", "Beuteltier", "kangaroo", "Zehn Sprünge durchs Outback.", "Down Under wird gehüpft."),
        ("neuseeland", "Kiwi-Kumpel", "kiwi", "Zehnmal im Farn gestochert.", "Manche Vögel fliegen nicht."),
        ("thisisfine", "Feuerfest", "dog", "Zehn Erfolge in einem brennenden Raum. Alles gut.",
         "Bleib ruhig, auch wenn es raucht."),
        ("schottland", "Hochland-Fan", "cow", "Zehn Erfolge mit Fransen vor den Augen.",
         "Im Nebel steht jemand Zotteliges."),
        ("lappland", "Schlittenhund", "husky", "Zehn Fahrten unter dem Nordlicht.", "Mush!"),
        ("malediven", "Riffbewohner", "fish", "Zehn Erfolge unter Wasser.", "Blubb."),
        ("norwegen", "Stockfisch-Kenner", "stockfish", "Zehn Erfolge, luftgetrocknet.",
         "Manche hängen gern im Wind."),
        ("palast", "Hofstaat", "cat", "Ihre Hoheit war zehnmal zufrieden.", "Majestäten wollen bedient werden."),
):
    ach(f"freund_{family}", title, text, tip, ("tile", "fun", symbol_name),
        (lambda fam: lambda e, s: s.count(f"okfam:{fam}") >= 10)(family), on="run.end")

# --------------------------------------------------------------------------- Sessions

ach("zweigleisig", "Zweigleisig", "Eine zweite Session geöffnet.",
    "Warum nur eine, wenn es mehrere gibt?", ("medal", "plain", "tabs"),
    lambda e, s: int(e.get("count") or 0) >= 2, on="session.new", kind="real")
ach("neun_auf_einen_streich", "Neun auf einen Streich", "Alle neun Sessions offen.",
    "Das tapfere Schneiderlein hätte es auch geschafft.", ("medal", "silver", "tabs"),
    lambda e, s: int(e.get("count") or 0) >= 9, on="session.new", kind="real")
ach("sardinenbuechse", "Sardinenbüchse", "Eine zehnte Session? Es ist voll.",
    "Irgendwann passt nichts mehr hinein.", ("tile", "fun", "sardine"), total("session.limit", 1),
    on="session.limit")
ach("ordnungsliebe", "Ordnungsliebe", "Zehn Sessions geschlossen.",
    "Wer öffnet, muss auch schliessen.", ("tile", "bronze", "trash"), total("session.close", 10),
    on="session.close")
ach("ruecksichtslos", "Rücksichtslos", "Eine Session mitten im Lauf geschlossen.",
    "Schere schlägt Papier – und laufende Befehle.", ("tile", "fun", "scissors"),
    where(busy=True), on="session.close")
ach("pendler", "Pendler", "Fünfzigmal zwischen Sessions gewechselt.",
    "Hin und her macht auch Spass.", ("tile", "bronze", "arrows"), total("session.switch", 50),
    on="session.switch")
ach("ueberraschung", "Überraschung!", "Im Hintergrund fertig geworden – und es hat geklappt.",
    "Manchmal wartet in einem anderen Tab etwas Gutes.", ("medal", "plain", "gift"),
    where(outcome="ok"), on="session.outcome_seen", kind="real")
ach("schreck_im_hintergrund", "Schreck im Hintergrund", "Ein Fehler hat im anderen Tab gewartet.",
    "Nicht jede Überraschung ist schön.", ("tile", "fun", "alarm"), where(outcome="error"),
    on="session.outcome_seen")

# --------------------------------------------------------------------------- Dialoge & Einstellungen

ach("doch_nicht", "Doch nicht", "Parameter-Dialog geöffnet und wieder zu.",
    "Es ist erlaubt, es sich anders zu überlegen.", ("tile", "fun", "undo"), total("cancel:param", 1),
    on="dialog.cancel")
ach("kalte_fuesse", "Kalte Füsse", "Dreimal bei der Sicherheitsabfrage gekniffen.",
    "Vorsicht ist die Mutter der Porzellankiste.", ("tile", "fun", "snowflake"), total("cancel:confirm", 3),
    on="dialog.cancel")
ach("mutprobe", "Mutprobe", "Eine Sicherheitsabfrage mit Ja beantwortet.",
    "Wer wagt, gewinnt. Meistens.", ("medal", "plain", "sword"), total("confirm.yes", 1), on="confirm.yes",
    kind="real")
ach("ohne_mich", "Ohne mich", "Die Erstkonfiguration abgebrochen.",
    "Nicht jeder mag Formulare.", ("tile", "fun", "stop"), total("cancel:setup", 1), on="dialog.cancel")
ach("notbremse", "Notbremse", "Zehnmal Esc während eines Laufs.",
    "Manchmal muss man einfach anhalten.", ("tile", "bronze", "skid"), total("run.cancel", 10),
    on="run.cancel")
ach("bremsklotz", "Bremsklotz", "Fünfzigmal abgebrochen. Die Bremse qualmt.",
    "Bremsen ist auch eine Fahrtechnik.", ("tile", "silver", "skid"), total("run.cancel", 50),
    on="run.cancel")
ach("eingerichtet", "Eingerichtet", "Erste Einstellungen gespeichert.",
    "Ctrl+E öffnet Türen.", ("medal", "plain", "wrench"), total("settings.save", 1), on="settings.save",
    kind="real")
ach("feinmechaniker", "Feinmechaniker", "Zehnmal Einstellungen gespeichert.",
    "Noch eine Schraube, noch eine …", ("medal", "bronze", "wrench"), total("settings.save", 10),
    on="settings.save", kind="real")
ach("einrichtungsberater", "Einrichtungsberater", "Drei Plugins eingerichtet.",
    "Jedes Plugin hat seine Vorlieben.", ("medal", "silver", "wrench"), seen("configured", 3),
    on="settings.save", kind="real")
ach("stilfrage", "Stilfrage", "Die Darstellung eingestellt.",
    "Über Geschmack lässt sich streiten.", ("tile", "fun", "bowtie"), total("appearance.save", 1),
    on="appearance.save")
ach("unsichtbar", "Inkognito", "Achievements ausgeschaltet – und trotzdem eins bekommen.",
    "Was passiert, wenn man nicht hinschaut?", ("shield", "secret", "eye_closed"),
    where(achievements=False), on="appearance.save", secret=True)

# --------------------------------------------------------------------------- Hilfe, Palette, Tasten

ach("rettungsschwimmer", "Rettungsschwimmer", "Zehnmal die Hilfe geöffnet.",
    "F1 ist immer für dich da.", ("tile", "bronze", "lifebuoy"), total("help.open", 10), on="help.open")
ach("stammgast_hilfe", "Hilfe-Abonnent", "Fünfzigmal in der Hilfe. Inzwischen kennst du sie auswendig.",
    "Lesen bildet.", ("tile", "silver", "lifebuoy"), total("help.open", 50), on="help.open")
for n, rim, title, text, tip in (
        (10, "bronze", "Suchender", "Zehnmal die Befehlssuche geöffnet.", "Ctrl+P findet fast alles."),
        (100, "silver", "Palettenprofi", "Hundertmal gesucht und gefunden.", "Wer sucht, der findet."),
        (1000, "gold", "Power-User", "Tausendmal Ctrl+P. Die Maus fühlt sich vernachlässigt.",
         "Die Tastatur ist schneller als die Maus.")):
    ach(f"palette_{n}", title, text, tip, ("medal", rim, "cmdk"), total("palette.open", n),
        on="palette.open", kind="real")
for n, rim, title, text, tip in (
        (1000, "bronze", "Tippse", "Tausend Tasten gedrückt.", "Klack, klack, klack."),
        (10_000, "silver", "Klaviervirtuose", "Zehntausend Tasten. Fast ein Konzert.", "Übung macht Musik."),
        (100_000, "gold", "Tastaturkrieger", "Hunderttausend Tasten. Die Tastatur bittet um Gnade.",
         "Irgendwann sind die Buchstaben abgewetzt.")):
    ach(f"tasten_{n}", title, text, tip, ("medal", rim, "keyboard"), total("key", n), on="key", kind="real")
ach("f_tasten", "Volle F-Reihe", "Alle zwölf F-Tasten gedrückt. Warum auch immer.",
    "Ganz oben auf der Tastatur gibt es eine ganze Reihe.", ("tile", "fun", "fkey"),
    lambda e, s: F_KEYS <= s.seen("keys"), on="key")
ach("pfeilschnell", "Pfeilschnell", "Fünfhundertmal ↑ oder ↓ gedrückt.",
    "Rauf und runter, immer wieder.", ("tile", "fun", "updown"),
    lambda e, s: s.count("key:up") + s.count("key:down") >= 500, on="key")
ach("houdini", "Houdini", "Hundertmal Esc. Du entkommst allem.",
    "Es gibt immer einen Ausweg.", ("tile", "fun", "padlock"), lambda e, s: s.count("key:escape") >= 100,
    on="key")
ach("konami", "Oben, oben, unten, unten …", "… links, rechts, links, rechts. Du weisst Bescheid.",
    "Ein uralter Code mit Pfeilen.", ("shield", "secret", "gamepad"),
    lambda e, s: last(s, "keys_seq", 8) == KONAMI, on="key", secret=True)
ach("speedtyper", "Flinke Finger", "Dreissig Tasten in drei Sekunden.",
    "Schneller, als das Auge folgen kann.", ("tile", "fun", "lightning"), burst("key", 30, 3), on="key")

# --------------------------------------------------------------------------- Zwischenablage

ach("copy_paste", "Copy & Paste", "Zum ersten Mal etwas kopiert.",
    "Manche Befehle legen etwas für dich bereit.", ("medal", "plain", "clipboard"), total("clipboard.ok", 1),
    on="clipboard.copy", kind="real")
ach("kopierer", "Kopiergerät", "25 Mal in die Zwischenablage.",
    "Strg+V wartet schon.", ("medal", "bronze", "clipboard"), total("clipboard.ok", 25), on="clipboard.copy",
    kind="real")
ach("wohin_damit", "Wohin damit?", "Kopieren ging nicht. Die Zwischenablage streikt.",
    "Nicht jedes Terminal hat eine Ablage.", ("tile", "fun", "clipboard"), total("clipboard.fail", 1),
    on="clipboard.copy")
ach("romanautor", "Romanautor", "Über zehntausend Zeichen auf einmal kopiert.",
    "Grosse Texte brauchen grosse Ablagen.", ("tile", "fun", "scroll"),
    lambda e, s: int(e.get("size") or 0) >= 10_000, on="clipboard.copy")

# --------------------------------------------------------------------------- Ausgabe & Verlauf

ach("fruehjahrsputz", "Frühjahrsputz", "25 Mal die Ausgabe geleert.",
    "Ctrl+L macht Platz.", ("tile", "silver", "broom"), total("output.clear", 25), on="output.clear")
ach("archaeologe", "Archäologe", "Einen Lauf angeschaut, der älter als ein Monat ist.",
    "Im Verlauf liegen alte Schätze.", ("tile", "fun", "bone"),
    lambda e, s: int(e.get("age_days") or 0) >= 30, on="history.view")
ach("nostalgiker", "Nostalgiker", "Zehnmal im Verlauf gestöbert.",
    "Früher war alles … ähnlich.", ("medal", "bronze", "rewind"), total("history.view", 10),
    on="history.view", kind="real")
ach("detektiv", "Detektiv", "Einen fehlgeschlagenen Lauf nochmals angeschaut.",
    "Wer Fehler versteht, macht sie seltener.", ("medal", "plain", "magnifier"), where(status="error"),
    on="history.view", kind="real")
ach("tab_tourist", "Tab-Tourist", "Hundertmal die Tabs gewechselt.",
    "Ausgabe, Verlauf, Trigger, Meldungen, Plugins, Achievements – und wieder von vorn.", ("tile", "fun", "tabs"),
    total("tab.switch", 100), on="tab.switch")
ach("plugin_tourist", "Plugin-Tourist", "Fünfmal im Tab „Plugins“ vorbeigeschaut.",
    "Was steckt eigentlich alles drin?", ("tile", "fun", "puzzle"),
    lambda e, s: s.count("tab:tab-plugins") >= 5, on="tab.switch")

# --------------------------------------------------------------------------- Achievements (Meta)

for n, rim, title, text, tip in (
        (10, "bronze", "Trophäenjäger", "Zehn Achievements gesammelt.", "Eins kommt selten allein."),
        (25, "silver", "Sammler", "25 Achievements. Das Regal füllt sich.", "Sammeln macht süchtig."),
        (50, "gold", "Vitrine", "50 Achievements. Zeit für eine Vitrine.", "Glanz braucht Platz.")):
    ach(f"trophaeen_{n}", title, text, tip, ("medal", rim, "trophy"),
        (lambda k: lambda e, s: int(e.get("count") or 0) >= k)(n), on="achievement.unlocked", kind="real")
ach("legende", "Legende", "Hundert Achievements. Man erzählt sich von dir.",
    "Legenden entstehen nicht über Nacht.", ("medal", "gold", "crown"),
    lambda e, s: int(e.get("count") or 0) >= 100, on="achievement.unlocked", kind="real")
ach("komplettist", "Komplettist", "Alles. Wirklich alles. Was machst du eigentlich beruflich?",
    "Der letzte Stern fehlt noch.", ("shield", "gold", "star"),
    lambda e, s: int(e.get("count") or 0) >= len(CATALOG) - 1, on="achievement.unlocked", kind="real")
ach("blitzsammler", "Blitzsammler", "Drei Achievements innert einer Minute.",
    "Manchmal regnet es Achievements.", ("shield", "secret", "lightning"), burst("achievement.unlocked", 3, 60),
    on="achievement.unlocked", secret=True)
ach("schaufensterbummel", "Schaufensterbummel", "25 Mal die Achievements bewundert.",
    "Anschauen kostet nichts.", ("tile", "fun", "binoculars"),
    lambda e, s: s.count("tab:tab-trophies") >= 25, on="tab.switch")
ach("spoiler", "Spoiler-Alarm", "Nachgeschaut, was noch fehlt.",
    "Neugier ist keine Schande.", ("tile", "fun", "eye"), where(filter="open"), on="trophies.filter")

# --------------------------------------------------------------------------- Maskottchen

ach("schlafmuetze", "Schlafmütze", "Das Maskottchen ist eingeschlafen. Bei dir.",
    "Wer nichts tut, langweilt andere.", ("tile", "fun", "zzz"),
    lambda e, s: s.count("mascot:sleep") >= 1, on="mascot.state")
ach("dornroeschen", "Dornröschen", "25 Mal das Maskottchen einschlafen lassen.",
    "Hundert Jahre sind es noch nicht.", ("tile", "bronze", "zzz"),
    lambda e, s: s.count("mascot:sleep") >= 25, on="mascot.state")
ach("kitzlig", "Kitzlig", "Zehnmal den Spezialauftritt erzwungen.",
    "Es macht jedes Mal wieder Spass.", ("tile", "bronze", "finger"), total("mascot.special", 10),
    on="mascot.special")
ach("groupie", "Groupie", "Spezialauftritte in fünf verschiedenen Themes gesehen.",
    "Jede Figur hat ihre eigene Show.", ("tile", "silver", "finger"), seen("special_themes", 5),
    on="mascot.special")
ach("jubelperser", "Jubelperser", "Das Maskottchen hat hundertmal gejubelt.",
    "Erfolge machen gute Laune.", ("tile", "fun", "confetti"),
    lambda e, s: s.count("mascot:success") >= 100, on="mascot.state")
ach("sorgenkind", "Sorgenkind", "Fünfzigmal hat das Maskottchen mitgelitten.",
    "Auch Maskottchen brauchen manchmal ein Pflaster.", ("tile", "fun", "bandage"),
    lambda e, s: s.count("mascot:error") >= 50, on="mascot.state")

# --------------------------------------------------------------------------- Fenster

ach("breitbild", "Breitbild", "Über 200 Spalten breit. Kino!",
    "Grösser ist manchmal besser.", ("tile", "fun", "wide"),
    lambda e, s: int(e.get("width") or 0) >= 200, on="resize")
ach("briefschlitz", "Briefschlitz", "Das Fenster ist winzig. Siehst du überhaupt noch was?",
    "Klein, kleiner, cremetui.", ("tile", "fun", "mailslot"),
    lambda e, s: 0 < int(e.get("width") or 0) <= 70 or 0 < int(e.get("height") or 0) <= 18, on="resize")
ach("ziehharmonika", "Ziehharmonika", "Zwanzigmal die Fenstergrösse in zehn Sekunden geändert.",
    "Auseinander, zusammen, auseinander …", ("tile", "fun", "accordion"), burst("resize", 20, 10),
    on="resize")

# --------------------------------------------------------------------------- Plugins & Updates

ach("frisch_gestrichen", "Frisch gestrichen", "cremetui aktualisiert. Riecht nach neu.",
    "Manchmal gibt es oben in der Liste etwas Neues.", ("medal", "plain", "arrow_up"),
    ok(lambda e: e.get("command") == "creme.update"), on="run.end", kind="real")
ach("notizensammler", "Notizensammler", "Zehnmal Notes hochgeladen.",
    "Gedanken gehören gesichert.", ("medal", "bronze", "notebook"),
    lambda e, s: s.count("okcmd:obsidian.push") >= 10, on="run.end", kind="real")
ach("archivar", "Archivar", "Hundertmal Notes hochgeladen.",
    "Ein Gedanke nach dem anderen.", ("medal", "silver", "notebook"),
    lambda e, s: s.count("okcmd:obsidian.push") >= 100, on="run.end", kind="real")
ach("friedensstifter", "Friedensstifter", "Einen Konflikt gelöst.",
    "Wenn zwei sich streiten, hilft ein Dritter.", ("medal", "plain", "handshake"),
    ok(lambda e: e.get("command") == "obsidian.fix"), on="run.end", kind="real")
ach("lagebericht", "Lagebericht", "25 Mal den Status abgefragt. Alles beim Alten?",
    "Nachschauen beruhigt.", ("tile", "fun", "radar"),
    lambda e, s: s.count("okcmd:obsidian.status") >= 25, on="run.end")
ach("hacker", "Hacker", "Fünfzig Coding-Befehle ausgeführt.",
    "Im Terminal ist es gemütlich.", ("medal", "bronze", "terminal"),
    lambda e, s: sum(v for k, v in s.total.items() if k.startswith("okcmd:coding.")) >= 50,
    on="run.end", kind="real")
ach("baumeister", "Baumeister", "Einen Worktree angelegt.",
    "Ein Baum mit vielen Ästen.", ("medal", "plain", "tree_branch"),
    ok(lambda e: e.get("command") == "coding.worktree"), on="run.end", kind="real")
ach("kapitaen", "Kapitän", "Fünfmal ins Logbuch geschaut.",
    "Jedes Schiff hat ein Logbuch.", ("tile", "fun", "anchor"),
    lambda e, s: s.count("okcmd:system.logs") >= 5, on="run.end")
ach("schrauber", "Schrauber", "Fünfmal die Konfiguration geöffnet.",
    "Unter der Haube ist es spannend.", ("tile", "fun", "gear"),
    lambda e, s: s.count("okcmd:system.config") >= 5, on="run.end")
ach("misstrauisch", "Misstrauisch", "Zehnmal selbst nach Updates gesucht.",
    "Vertrauen ist gut, Kontrolle ist besser.", ("tile", "fun", "telescope"),
    lambda e, s: s.count("cmd:system.updates") >= 10, on="run.end")
ach("eigenbau", "Eigenbau", "Einen Befehl aus einem eigenen Plugin ausgeführt.",
    "cremetui kann mehr, als es mitbringt.", ("medal", "plain", "hammer"),
    lambda e, s: str(e.get("plugin")) not in BUILTIN_PLUGINS and e.get("status") == "ok", on="run.end",
    kind="real")


# --------------------------------------------------------------------------- Trigger, Meldungen, Neustart, KI


def _rare_cron(e: AppEvent, _s: Stats) -> bool:
    """Tag und Monat festgelegt: läuft nur an ganz wenigen Tagen im Jahr."""
    cron = str(e.get("cron") or "")
    parts = cron.split()
    return cron in ("@yearly", "@annually") or (len(parts) == 5 and "*" not in parts[2] + parts[3])


ach("autopilot", "Autopilot", "Der erste Trigger. Ab jetzt arbeitet cremetui auch ohne dich.",
    "Man muss nicht alles selber drücken.", ("medal", "plain", "robot"), total("trigger.save", 1),
    on="trigger.save", kind="real")
ach("heinzelmaennchen", "Heinzelmännchen", "25 Mal heimlich erledigt. Bloss nicht hinschauen!",
    "Wer erledigt das eigentlich alles, wenn niemand schaut?", ("medal", "bronze", "robot"),
    total("trigger.ok", 25), on="trigger.run", kind="real")
ach("weltherrschaft", "Weltherrschaft", "Tausend automatische Läufe. Sie brauchen dich nicht mehr.",
    "Erst übernehmen sie die kleinen Aufgaben …", ("medal", "gold", "robot"), total("trigger.ok", 1000),
    on="trigger.run", kind="real")
ach("cronjuwelen", "Cronjuwelen", "Einen eigenen Cron-Ausdruck geschliffen. Fünf Felder, reinstes Karat.",
    "Die Vorlagen sind nur Modeschmuck.", ("medal", "plain", "crown"), where(custom=True), on="trigger.save",
    kind="real")
ach("sind_wir_schon_da", "Sind wir schon da?", "Ein Trigger, jede Minute. Sind wir jetzt da? Und jetzt?",
    "Auf langen Autofahrten fragt jemand immer dasselbe.", ("tile", "fun", "metronome"),
    lambda e, s: e.get("cron") in ("* * * * *", "*/1 * * * *"), on="trigger.save")
ach("alle_jubeljahre", "Alle Jubeljahre", "Dieser Trigger läuft so selten, dass ihn bis dahin alle vergessen haben.",
    "Manche Termine sind sehr, sehr weit weg.", ("tile", "fun", "calendar"), _rare_cron, on="trigger.save")
ach("schlafwandler", "Schlafwandler", "Mitten in der Nacht lief etwas. Du warst es nicht.",
    "Nachts, wenn alles schläft, tippt trotzdem jemand.", ("tile", "fun", "bed"),
    lambda e, s: e.get("source") == "cron" and 1 <= e.at.hour < 5, on="trigger.run")
ach("stau", "Stau am Gotthard", "Der nächste Trigger kam, da war der letzte noch nicht durch.",
    "Wer zu dicht auffährt, steht.", ("tile", "fun", "cone"), total("trigger.skip", 1), on="trigger.skip")
ach("letzte_worte", "Letzte Worte", "Schnell noch etwas erledigt, dann Licht aus.",
    "Beim Gehen fällt einem immer noch etwas ein.", ("tile", "fun", "candle"),
    where(source="exit", status="ok"), on="trigger.run")
ach("ich_muss_los", "Ich muss los!", "cremetui wollte noch aufräumen. Du hattest es eiliger.",
    "Einmal Beenden ist höflich, zweimal ist deutlich.", ("tile", "fun", "door"), total("quit.impatient", 1),
    on="quit.impatient")
ach("perpetuum_mobile", "Perpetuum mobile", "Beim Starten neu starten, beim Starten neu starten … Netter Versuch.",
    "Was passiert, wenn der Anfang wieder der Anfang ist?", ("shield", "secret", "infinity"),
    total("trigger.loop", 1), on="trigger.loop", secret=True)
ach("ding_dong", "Ding, dong!", "Die erste Meldung ausserhalb von cremetui. Post ist da.",
    "cremetui kann auch anklopfen.", ("medal", "plain", "bell"), total("notify.sent", 1), on="notify.sent",
    kind="real")
ach("klebezettel", "Klebezettel", "Eine Meldung, die nicht weggeht, bis man sie abkratzt.",
    "Was klebt, wird nicht vergessen.", ("tile", "fun", "sticky_note"), where(sticky=True), on="notify.sent")
ach("dauerbeschallung", "Dauerbeschallung", "Jede Aktion meldet einfach alles. Viel Spass mit den Nachbarn.",
    "Mehr Häkchen passen nicht in die Tabelle.", ("tile", "fun", "megaphone"), where(everything=True),
    on="notify.save")
ach("it_support", "IT-Support", "Haben Sie es schon mit Aus- und Einschalten versucht? Ja.",
    "Die erste Frage jeder Hotline.", ("tile", "fun", "headset"), total("app.restart", 1), on="app.restart")
ach("orakel", "Das Orakel spricht", "Die KI hat geantwortet. Ob es stimmt, ist eine andere Frage.",
    "Frag jemanden, der auf alles eine Antwort hat.", ("tile", "fun", "crystal_ball"), total("ai.answer", 1),
    on="ai.answer")
