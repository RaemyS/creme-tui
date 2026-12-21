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
from creme.i18n import tr

CATALOG: list[Achievement] = []


def ach(id: str, title: str, text: str, tip: str, icon: tuple[str, str, str], check: Check,
        on: str | tuple[str, ...] = (), kind: str = "fun", secret: bool = False) -> None:
    kinds = (on,) if isinstance(on, str) else on
    CATALOG.append(Achievement(id, tr(title), tr(text), tr(tip), badge(*icon), check, frozenset(kinds), kind,
                               secret))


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

ach("fehlerkultur", "Error culture", "Failing, but consistently.",
    "Practice makes perfect. Or it doesn't.",
    ("tile", "fun", "smoke"), streak("error", 3), on="run.end")

ach("reue", "Remorse", "Barely started, already regretted.",
    "Sometimes the first thought is the wrong one.",
    ("tile", "fun", "skid"), run("cancelled", lambda e: float(e.get("duration") or 0) < 2), on="run.end")

ach("chamaeleon", "Chameleon", "You don't know what you want. Neither do we.",
    "Who am I today? And now? And now?",
    ("tile", "fun", "chameleon"), now("theme.change", 10), on="theme.change")

ach("nachteule", "Night owl", "Go to sleep.",
    "The night is young. You are not.",
    ("tile", "fun", "owl"), run(test=hour_between(2, 4)), on="run.end")

ach("putzteufel", "Neat freak", "Cleaner than clean.",
    "Where there is nothing, you can still clean.",
    ("tile", "fun", "broom"), where(empty=True), on="output.clear")

ach("hallo_hallo", "Hello? Hello?", "The mascot is ticklish.",
    "Knock, and the show shall begin.",
    ("tile", "fun", "finger"), where(forced=True), on="mascot.special")

ach("zeitreisender", "Time traveller", "Finished faster than it started.",
    "Some things are over before you blink.",
    ("tile", "fun", "bolt_clock"), run(test=lambda e: float(e.get("duration") or 1) < 0.05), on="run.end")

ach("hilfe", "Help!", "Don't panic. It's all in there.",
    "Whoever calls three times …",
    ("tile", "fun", "lifebuoy"), burst("help.open", 3, 10), on="help.open")

ach("erster_schritt", "First step", "A start has been made.",
    "Just do it already.",
    ("medal", "plain", "footprint"), total("run.ok", 1), on="run.end", kind="real")

ach("fleissiges_bienchen", "Busy bee", "Done a hundred times. Buzz.",
    "Many small deeds make a pot of honey.",
    ("medal", "silver", "bee"), total("run.ok", 100), on="run.end", kind="real")

ach("gluecksstraehne", "Lucky streak", "Ten in a row. Don't touch anything.",
    "Those who don't stumble get far.",
    ("medal", "bronze", "clover"), streak("ok", 10), on="run.end", kind="real")

ach("weltenbummler", "Globetrotter", "Once around the entire theme world.",
    "The world is colourful – have you seen it all yet?",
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
    (25, "Buzz, buzz", "Done twenty-five times.", "A bee doesn't fly out just once."),
])
ach("erfolge_1000", "Queen bee", "A thousand successes. The hive is yours.",
    "A colony isn't built in a day.", ("medal", "gold", "bee"), total("run.ok", 1000),
    on="run.end", kind="real")
ach("unaufhaltsam", "Unstoppable", "25 successes without a single error.",
    "Luck stays if you don't disturb it.", ("medal", "silver", "clover"), streak("ok", 25),
    on="run.end", kind="real")
ach("unfehlbar", "Infallible", "A hundred in a row. Are you a robot?",
    "Don't stumble a hundred times. In a row.", ("medal", "gold", "clover"), streak("ok", 100),
    on="run.end", kind="real")
ach("alleskoenner", "Jack of all trades", "Every command has worked at least once.",
    "Why not try everything? Really everything.", ("medal", "gold", "toolbox"),
    lambda e, s: bool(s.info.get("command_count")) and len(s.seen("commands_ok")) >= s.info["command_count"],
    on="run.end", kind="real")
for n, rim, title, text, tip in (
        (3, "bronze", "Curious", "Tried three different commands.", "There is more than one button."),
        (8, "silver", "Explorer", "Used eight different commands.", "Something waits behind every line."),
        (15, "gold", "Cartographer", "Fifteen commands – you know your way around.",
         "The list is longer than it looks.")):
    ach(f"befehle_{n}", title, text, tip, ("medal", rim, "magnifier"), seen("commands", n), on="run.end",
        kind="real")
ach("querbeet", "All over the garden", "Used commands from three plugins.",
    "Don't always dig in the same flower bed.", ("medal", "plain", "puzzle"), seen("plugins", 3),
    on="run.end", kind="real")
ach("geduldsfaden", "The patience of a saint", "Waited a minute. Without Esc!",
    "Some things take time. And that's okay.", ("medal", "bronze", "hourglass"), ok(lambda e: dur(e) >= 60),
    on="run.end", kind="real")
ach("marathon", "Marathon", "Ten minutes straight. Respect.",
    "Long runs need long patience.", ("medal", "silver", "hourglass"), ok(lambda e: dur(e) >= 600),
    on="run.end", kind="real")
ach("stundenlohn", "Hourly wage", "Kept commands running for an hour in total.",
    "The minutes add up.", ("medal", "gold", "hourglass"), total("run.seconds", 3600),
    on="run.end", kind="real")
ach("plaudertasche", "Chatterbox", "So much text. Who is supposed to read all this?",
    "Some commands love to talk.", ("tile", "fun", "speech"), run(test=lambda e: int(e.get("lines") or 0) >= 500),
    on="run.end")
ach("schweigsam", "Silent type", "Done without saying a word.",
    "Still waters run deep.", ("tile", "fun", "zipper"), ok(lambda e: int(e.get("lines") or 0) == 0),
    on="run.end")
ach("buecherwurm", "Bookworm", "Collected ten thousand lines of output.",
    "Those who run a lot read a lot.", ("medal", "bronze", "book"), total("run.lines", 10_000),
    on="run.end", kind="real")
ach("bibliothekar", "Librarian", "A hundred thousand lines. A whole shelf.",
    "At some point you need an archive.", ("medal", "silver", "book"), total("run.lines", 100_000),
    on="run.end", kind="real")
ach("feinjustierung", "Fine tuning", "A command with three or more parameters.",
    "Many knobs, one result.", ("medal", "plain", "sliders"), ok(lambda e: int(e.get("params") or 0) >= 3),
    on="run.end", kind="real")
ach("hintergrundrauschen", "Background noise", "Finished while you were elsewhere.",
    "What happens in the background does not go unseen.", ("tile", "fun", "radio"),
    total("run.background", 1), on="run.end")
ach("delegierer", "Delegator", "25 successes in the background.",
    "Let other sessions work for you.", ("medal", "silver", "radio"), total("run.background", 25),
    on="run.end", kind="real")
ach("multitasker", "Multitasker", "Two commands at the same time.",
    "Who says you can only do one thing at a time?", ("medal", "plain", "juggle"),
    lambda e, s: int(e.get("busy") or 0) >= 2, on="run.start", kind="real")
ach("jongleur", "Juggler", "Four commands in the air at once.",
    "The more balls, the more applause.", ("medal", "gold", "juggle"),
    lambda e, s: int(e.get("busy") or 0) >= 4, on="run.start", kind="real")
ach("warnschuss", "Warning shot", "Five warnings in one run. All yellow.",
    "Yellow is a colour, too.", ("tile", "fun", "warning"), run(test=lambda e: int(e.get("warnings") or 0) >= 5),
    on="run.end")
ach("rotstift", "Red pen", "Ten error lines at once.",
    "Sometimes everything is red.", ("tile", "fun", "pencil"), run(test=lambda e: int(e.get("errors") or 0) >= 10),
    on="run.end")
ach("comeback", "Comeback", "Made it after three errors after all.",
    "Fall down, get up, straighten your crown.", ("medal", "plain", "phoenix"),
    lambda e, s: e.get("status") == "ok" and s.info.get("broken_streak", {}).get("error", 0) >= 3,
    on="run.end", kind="real")
ach("stehaufmaennchen", "Roly-poly", "Ten errors, then a success. Indestructible.",
    "The deeper the fall, the sweeter the rise.", ("medal", "silver", "phoenix"),
    lambda e, s: e.get("status") == "ok" and s.info.get("broken_streak", {}).get("error", 0) >= 10,
    on="run.end", kind="real")
ach("pechstraehne", "Losing streak", "Ten errors in a row. Seen a black cat?",
    "When it rains, it pours.", ("tile", "fun", "black_cat"), streak("error", 10), on="run.end")
ach("lieblingsbefehl", "Favourite command", "One command, fifty times.",
    "We all have our favourites.", ("medal", "bronze", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 50, on="run.end", kind="real")
ach("stammkunde", "Regular customer", "The same command two hundred times.",
    "Loyalty pays off. Eventually.", ("medal", "silver", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 200, on="run.end", kind="real")
ach("gewohnheitsmensch", "Creature of habit", "The same command a thousand times. And still going.",
    "A thousand times touched …", ("medal", "gold", "repeat"),
    lambda e, s: s.count(f"cmd:{e.get('command')}") >= 1000, on="run.end", kind="real")
ach("tagwerk", "A day's work", "Twenty successes in one day.",
    "A full day has many ticks.", ("medal", "bronze", "sun"),
    lambda e, s: today(s, "ok", e) >= 20, on="run.end", kind="real")
ach("akkordarbeit", "Piecework", "A hundred successes in a single day.",
    "Today we power through.", ("medal", "silver", "sun"),
    lambda e, s: today(s, "ok", e) >= 100, on="run.end", kind="real")
ach("weisse_weste", "Clean slate", "Ten successes in one day, not a single error.",
    "A spotless day is possible.", ("medal", "plain", "halo"),
    lambda e, s: e.get("status") == "ok" and today(s, "ok", e) >= 10 and today(s, "err", e) == 0,
    on="run.end", kind="real")
ach("fehlerteufel", "Gremlin", "Ten errors in one day. The devil is in the detail.",
    "Some days are just jinxed.", ("tile", "fun", "devil"),
    lambda e, s: today(s, "err", e) >= 10, on="run.end")
ach("qualitaetsarbeit", "Quality work", "Two hundred successes with less than 5 % errors.",
    "Plenty and good – both count.", ("medal", "gold", "diamond"),
    lambda e, s: s.count("run.ok") >= 200
    and s.count("run.error") < 0.05 * (s.count("run.ok") + s.count("run.error")),
    on="run.end", kind="real")
ach("sauber", "Squeaky clean", "A hundred runs with no warning and no error at all.",
    "No yellow, no red, a hundred times.", ("medal", "bronze", "sparkle"), total("run.clean", 100),
    on="run.end", kind="real")
ach("hattrick", "Hat-trick", "Three successes within a minute.",
    "All good things come in threes – quickly.", ("medal", "plain", "soccer"), burst("run.ok", 3, 60),
    on="run.end", kind="real")
ach("fliessband", "Assembly line", "Ten successes in five minutes.",
    "Everything is easier in rhythm.", ("medal", "bronze", "chain"), burst("run.ok", 10, 300),
    on="run.end", kind="real")
ach("achterbahn", "Roller coaster", "Success, error, success, error … Hold on tight!",
    "Up and down and up and down.", ("tile", "fun", "wave"),
    lambda e, s: (lambda q: len(q) == 6 and all(q[i] != q[i + 1] for i in range(5))
                  and set(q) == {"ok", "error"})(last(s, "status_seq", 6)), on="run.end")
ach("unentschlossen", "Undecided", "Cancelled five times in a row.",
    "Yes and no.", ("tile", "fun", "shrug"), streak("cancelled", 5), on="run.end")
ach("papagei", "Parrot", "The same command five times in a row.",
    "Again. Again. Again.", ("tile", "fun", "parrot"),
    lambda e, s: (lambda q: len(q) == 5 and len(set(q)) == 1)(last(s, "cmd_seq", 5)), on="run.end")
ach("abwechslung", "Variety", "Five different commands in a row.",
    "Variety is the spice of life.", ("medal", "plain", "rainbow"),
    lambda e, s: (lambda q: len(q) == 5 and len(set(q)) == 5)(last(s, "cmd_seq", 5)), on="run.end",
    kind="real")
ach("fehlstart", "False start", "Failed before it really began.",
    "Sometimes it goes bang right away.", ("tile", "fun", "bomb"), run("error", lambda e: dur(e) < 0.1),
    on="run.end")
ach("langer_atem", "Staying power", "Waited a minute – for an error.",
    "Patience is not always rewarded.", ("tile", "fun", "balloon"), run("error", lambda e: dur(e) >= 60),
    on="run.end")
ach("echo", "Echo", "The same command twice within three seconds.",
    "Hello … hello … hello …", ("tile", "fun", "twins"),
    lambda e, s: bool(s.info.get("repeat_request")), on="run.request")
ach("draengler", "Queue jumper", "Started a second command while one is running.",
    "One thing at a time. Right?", ("tile", "fun", "hourglass"), total("run.blocked", 1), on="run.blocked")
ach("die_antwort", "The answer", "Exactly 42 seconds. Of course.",
    "The answer to everything takes its time.", ("shield", "secret", "n42"),
    run(test=lambda e: 41.5 <= dur(e) <= 42.5), on="run.end", secret=True)
ach("schnapszahl", "Repdigit", "Success number 111, 222, 333 … Cheers!",
    "Some numbers just look good.", ("shield", "secret", "glass"),
    lambda e, s: e.get("status") == "ok" and int(s.count("run.ok")) in {111 * i for i in range(1, 10)},
    on="run.end", secret=True)

# --------------------------------------------------------------------------- Uhrzeiten

ach("fruehaufsteher", "Early riser", "Busy before seven in the morning.",
    "The early bird …", ("tile", "fun", "rooster"), run(test=hour_between(5, 7)), on="run.end")
ach("mahlzeit", "Lunch break", "Worked through lunch. Who allowed you to do that?",
    "Between twelve and one, we eat. Usually.", ("tile", "fun", "fork_knife"),
    run(test=hour_between(12, 13)), on="run.end")
ach("feierabend", "Closing time? Never heard of it", "Friday evening, after six. Really?",
    "At the end of the week, at the end of the day …", ("tile", "fun", "briefcase"),
    run(test=lambda e: e.at.weekday() == 4 and e.at.hour >= 18), on="run.end")
ach("wochenendkrieger", "Weekend warrior", "Worked at the weekend. The hammock is crying.",
    "Saturday, Sunday – day of rest?", ("tile", "fun", "hammock"),
    run(test=lambda e: e.at.weekday() >= 5), on="run.end")
ach("montagsmodell", "A case of the Mondays", "An error on a Monday. Classic.",
    "The first day of the week is a tough one.", ("tile", "fun", "rain_cloud"),
    run("error", lambda e: e.at.weekday() == 0), on="run.end")
ach("geisterstunde", "Witching hour", "Out and about at midnight. Boo!",
    "When the clock strikes twelve …", ("tile", "fun", "ghost"), run(test=hour_between(0, 1)), on="run.end")
ach("morgenmuffel", "Morning grouch", "An error before eight. Coffee first.",
    "Nothing works before the first coffee.", ("tile", "fun", "grumpy"),
    run("error", hour_between(4, 8)), on="run.end")
ach("nachtschicht", "Night shift", "Ten runs between 10 pm and 5 am.",
    "The night has many hours.", ("tile", "bronze", "owl"), total("run.night", 10), on="run.end")
ach("uhu", "Eagle owl", "Fifty runs at night. Hoo-hoo!",
    "Those who work at night see well in the dark.", ("tile", "silver", "owl"), total("run.night", 50),
    on="run.end")
ach("uhrwerk", "Clockwork", "Successful in six different hours.",
    "Every hour has its task.", ("medal", "bronze", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 6, on="run.end", kind="real")
ach("schichtarbeiter", "Shift worker", "Successful in twelve different hours.",
    "Half the day is already taken.", ("medal", "silver", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 12, on="run.end", kind="real")
ach("rund_um_die_uhr", "Around the clock", "At least one success in each of the 24 hours.",
    "Every hour counts. Really every one.", ("medal", "gold", "clock"),
    lambda e, s: len(s.seen("ok_hours")) >= 24, on="run.end", kind="real")
ach("elite", "Elite", "At 13:37. You know what that means.",
    "Some times of day are cooler than others.", ("shield", "secret", "leet"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (13, 37)), on="run.end", secret=True)
ach("pi_moment", "Pi moment", "3.14 – irrationally good.",
    "Circles have their own time.", ("shield", "secret", "pi"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (3, 14) or (e.at.month, e.at.day) == (3, 14)),
    on="run.end", secret=True)
ach("punkt_mittag", "High noon", "Exactly 12:00. The bells are ringing.",
    "When both hands point upwards …", ("shield", "secret", "bell"),
    run(test=lambda e: (e.at.hour, e.at.minute) == (12, 0)), on="run.end", secret=True)

# --------------------------------------------------------------------------- Kalender

ach("silvester", "New Year's Eve", "On the last day of the year. See you on the other side!",
    "The year doesn't end without you.", ("tile", "fun", "firework"), date_is(12, 31), on="app.start")
ach("gute_vorsaetze", "Good resolutions", "At work on New Year's Day. The resolution holds!",
    "A new year, a new beginning.", ("tile", "fun", "sparkle"), date_is(1, 1), on="app.start")
ach("weihnachtself", "Christmas elf", "Busy over Christmas. Santa sees everything.",
    "People click on holidays, too.", ("tile", "fun", "tree"),
    lambda e, s: e.at.month == 12 and 24 <= e.at.day <= 26, on="app.start")
ach("aprilscherz", "April fool", "On 1 April. This achievement is real. Honestly.",
    "All that glitters is not meant seriously.", ("tile", "fun", "jester"), date_is(4, 1), on="app.start")
ach("schaltjahr", "Leap year", "On 29 February. You don't get that often.",
    "Some days only come every four years.", ("shield", "secret", "frog"), date_is(2, 29),
    on="app.start", secret=True)
ach("nationalfeiertag", "Swiss National Day", "On 1 August. Light the bonfires!",
    "There is a party in the middle of summer.", ("tile", "fun", "cross"), date_is(8, 1), on="app.start")
ach("halloween", "Trick or treat", "Out and about on Halloween. Boo-hoo-hoo!",
    "It gets spooky at the end of October.", ("tile", "fun", "pumpkin"), date_is(10, 31), on="app.start")
ach("handtuchtag", "Towel Day", "On 25 May – hopefully with a towel.",
    "A towel is about the most massively useful thing.", ("shield", "secret", "towel"), date_is(5, 25),
    on="app.start", secret=True)
ach("kaffeetag", "Coffee Day", "On Coffee Day. Raise your mug.",
    "In early October we honour the bean.", ("tile", "fun", "coffee"), date_is(10, 1), on="app.start")
ach("programmierertag", "Programmers' Day", "Day 256 of the year. 0x100!",
    "A day that no longer fits into a byte.", ("shield", "secret", "chip"),
    lambda e, s: e.at.timetuple().tm_yday == 256, on="app.start", secret=True)
ach("freitag_13", "Friday the 13th", "Better not risk anything today …",
    "Some Fridays are scarier than others.", ("shield", "secret", "black_cat"),
    lambda e, s: e.at.weekday() == 4 and e.at.day == 13, on="app.start", secret=True)
ach("vollmond", "Moonstruck", "Started at full moon. Awoooo!",
    "Look up when it is bright outside at night.", ("shield", "secret", "moon_full"),
    lambda e, s: 13.8 <= moon_age(e.at) <= 15.8, on="app.start", secret=True)
ach("sonnenwende", "Longest day", "At the summer solstice. So much light!",
    "In June the sun is at its highest.", ("tile", "fun", "sun"), date_is(6, 21), on="app.start")
ach("wintersonnenwende", "Longest night", "At the winter solstice. It gets brighter from here.",
    "In December the night is at its longest.", ("tile", "fun", "snowman"), date_is(12, 21), on="app.start")

# --------------------------------------------------------------------------- Tage & Starts

ach("willkommen", "Welcome", "Nice to have you here.",
    "In the beginning there is a start.", ("medal", "plain", "wave_hand"), total("app.start", 1), on="app.start",
    kind="real")
for n, rim, title, text, tip in (
        (10, "bronze", "Ignition", "Started ten times.", "No landing without a launch."),
        (100, "silver", "Lift-off", "A hundred launches. The pad is glowing.", "Launch often enough and you take off."),
        (500, "gold", "Orbit", "Five hundred launches. You are in orbit.", "Eventually you revolve around cremetui.")):
    ach(f"starts_{n}", title, text, tip, ("medal", rim, "rocket"), total("app.start", n), on="app.start",
        kind="real")
for n, rim, title, text, tip in (
        (7, "bronze", "Regular", "Been here on seven days.", "Come by more often."),
        (30, "silver", "Part of the inventory", "Thirty days. You belong to the furniture.",
         "Those who stay become part of the decor."),
        (100, "gold", "Piece of furniture", "A hundred days of cremetui. Immovable.", "Some never leave.")):
    ach(f"tage_{n}", title, text, tip, ("medal", rim, "door"), seen("days", n), on="app.start", kind="real")
for n, rim, title, text, tip in (
        (5, "bronze", "Habit former", "Five days in a row.", "A little every day."),
        (14, "silver", "Followed through", "Two weeks without a break.", "Don't skip a day."),
        (30, "gold", "Iron will", "Thirty days straight. Unbelievable.", "A month is long. Every day.")):
    ach(f"serie_{n}", title, text, tip, ("medal", rim, "flame"), streak("days", n), on="app.start", kind="real")
ach("jahreszeiten", "Four seasons", "Here in every season.",
    "Spring, summer, autumn and …", ("medal", "plain", "leaf"),
    lambda e, s: all(season & {int(m) for m in s.seen("months")} for season in SEASONS), on="app.start",
    kind="real")
ach("alle_wochentage", "Monday to Sunday", "Here once on every weekday.",
    "Every day has a name.", ("medal", "plain", "calendar"), seen("weekdays", 7), on="app.start",
    kind="real")
ach("jubilaeum", "Anniversary", "A year with cremetui. Cake!",
    "The earth goes once around the sun.", ("medal", "gold", "cake"),
    lambda e, s: year_span(s) >= 365, on="app.start", kind="real")
ach("neustart_fan", "Restart fan", "Started ten times in one day. Is everything okay?",
    "Off and on always helps. Doesn't it?", ("tile", "fun", "power"),
    lambda e, s: today(s, "start", e) >= 10, on="app.start")
ach("kurzbesuch", "Flying visit", "Hardly here, already gone.",
    "Just popping in?", ("tile", "fun", "dash"),
    lambda e, s: since_start(e, s) < 10, on="app.quit")
ach("prokrastination", "Procrastination", "Open for five minutes, nothing executed. Masterful.",
    "You can also just look at cremetui.", ("tile", "fun", "sofa"),
    lambda e, s: since_start(e, s) >= 300 and s.now("run.end") == 0, on="app.quit")
ach("dauerbrenner", "Slow burner", "Open for eight hours straight.",
    "A whole working day in one window.", ("medal", "bronze", "battery"),
    lambda e, s: since_start(e, s) >= 8 * 3600, on=("run.end", "app.quit"), kind="real")
ach("wiederkehrer", "Boomerang", "Back after a month's break. Hello!",
    "Those who leave can come back.", ("tile", "fun", "boomerang"),
    lambda e, s: (s.info.get("gap_days") or 0) >= 30, on="app.start")
ach("wieder_da", "Back again?", "Nothing for half an hour, then a key. Welcome back.",
    "Breaks are allowed.", ("tile", "fun", "snail"),
    lambda e, s: (lambda t: len(t) >= 2 and (t[-1] - t[-2]).total_seconds() >= 1800)(s.recent.get("key", [])),
    on="key")

# --------------------------------------------------------------------------- Themes

ach("dekorateur", "Decorator", "Changed the theme fifty times.",
    "New colours, new luck.", ("tile", "bronze", "paintbrush"), total("theme.change", 50),
    on="theme.change")
ach("innenarchitekt", "Interior designer", "250 theme changes. The walls are quite colourful by now.",
    "At some point every colour fits.", ("tile", "silver", "paintbrush"), total("theme.change", 250),
    on="theme.change")
ach("tag_und_nacht", "Day and night", "Tried light and dark.",
    "Every theme has two faces.", ("medal", "plain", "yin_yang"),
    lambda e, s: {"dark", "light"} <= s.seen("variants"), on=("theme.change", "app.start"), kind="real")
ach("reiselustig", "Wanderlust", "Visited five theme worlds.",
    "Pack your bags, there is a lot to see.", ("medal", "bronze", "globe"), seen("families", 5),
    on=("theme.change", "app.start"), kind="real")
ach("vielflieger", "Frequent flyer", "Visited ten theme worlds.",
    "Collecting miles, collecting countries.", ("medal", "silver", "globe"), seen("families", 10),
    on=("theme.change", "app.start"), kind="real")
ach("zufallsprinzip", "Random principle", "Today the dice chose the theme.",
    "Let chance decide.", ("tile", "fun", "dice"), total("app.start.random", 1), on="app.start")
ach("wuerfelglueck", "Luck of the dice", "Trusted chance thirty times.",
    "Those who roll often see a lot.", ("tile", "bronze", "dice"), total("app.start.random", 30), on="app.start")
ach("lichtgestalt", "Shining light", "25 successes in the light theme.",
    "Some like it bright.", ("tile", "fun", "sunglasses"),
    lambda e, s: s.count("okvar:light") >= 25, on="run.end")
ach("dunkelmunkel", "Dark horse", "25 successes in the dark theme.",
    "Secrets are best told in the dark.", ("tile", "fun", "moon"),
    lambda e, s: s.count("okvar:dark") >= 25, on="run.end")
ach("wirbelwind", "Whirlwind", "Five theme changes in half a minute.",
    "Spin, spin, spin.", ("tile", "fun", "swirl"), burst("theme.change", 5, 30),
    on="theme.change")

for family, title, symbol_name, text, tip in (
        ("faultier", "Sloth whisperer", "sloth", "Ten successes with the sloth. Sooo relaxed.",
         "Some friends just hang around."),
        ("spaghetti", "Noodle believer", "noodle", "Touched ten times by His Noodly Appendage.", "Ramen."),
        ("teekanne", "Tea drinker", "teapot", "Ten successes – which still proves nothing.",
         "There is tea in orbit."),
        ("einhorn", "Unicorn spotter", "unicorn", "Ten successes with someone you can't see.",
         "What you can't see can still help."),
        ("island", "Puffin lover", "puffin", "Ten catches with the puffin.",
         "Colourful beaks live in the far north."),
        ("australien", "Marsupial", "kangaroo", "Ten leaps through the outback.", "Down under, everybody hops."),
        ("neuseeland", "Kiwi mate", "kiwi", "Poked around in the ferns ten times.", "Some birds don't fly."),
        ("thisisfine", "Fireproof", "dog", "Ten successes in a burning room. This is fine.",
         "Stay calm, even if there is smoke."),
        ("schottland", "Highland fan", "cow", "Ten successes with a fringe over your eyes.",
         "Someone shaggy is standing in the fog."),
        ("lappland", "Sled dog", "husky", "Ten rides under the northern lights.", "Mush!"),
        ("malediven", "Reef dweller", "fish", "Ten successes under water.", "Blub."),
        ("norwegen", "Stockfish connoisseur", "stockfish", "Ten successes, air-dried.",
         "Some like to hang in the wind."),
        ("palast", "Royal household", "cat", "Her Highness was pleased ten times.", "Majesties want to be served."),
):
    ach(f"freund_{family}", title, text, tip, ("tile", "fun", symbol_name),
        (lambda fam: lambda e, s: s.count(f"okfam:{fam}") >= 10)(family), on="run.end")

# --------------------------------------------------------------------------- Sessions

ach("zweigleisig", "Two-track", "Opened a second session.",
    "Why only one when there are several?", ("medal", "plain", "tabs"),
    lambda e, s: int(e.get("count") or 0) >= 2, on="session.new", kind="real")
ach("neun_auf_einen_streich", "Nine at one blow", "All nine sessions open.",
    "The brave little tailor would have managed it, too.", ("medal", "silver", "tabs"),
    lambda e, s: int(e.get("count") or 0) >= 9, on="session.new", kind="real")
ach("sardinenbuechse", "Tin of sardines", "A tenth session? It's full.",
    "At some point nothing more fits in.", ("tile", "fun", "sardine"), total("session.limit", 1),
    on="session.limit")
ach("ordnungsliebe", "Love of order", "Closed ten sessions.",
    "If you open it, close it.", ("tile", "bronze", "trash"), total("session.close", 10),
    on="session.close")
ach("ruecksichtslos", "Reckless", "Closed a session in the middle of a run.",
    "Scissors beat paper – and running commands.", ("tile", "fun", "scissors"),
    where(busy=True), on="session.close")
ach("pendler", "Commuter", "Switched between sessions fifty times.",
    "Back and forth is fun, too.", ("tile", "bronze", "arrows"), total("session.switch", 50),
    on="session.switch")
ach("ueberraschung", "Surprise!", "Finished in the background – and it worked.",
    "Sometimes something good waits in another tab.", ("medal", "plain", "gift"),
    where(outcome="ok"), on="session.outcome_seen", kind="real")
ach("schreck_im_hintergrund", "Background scare", "An error was waiting in the other tab.",
    "Not every surprise is a nice one.", ("tile", "fun", "alarm"), where(outcome="error"),
    on="session.outcome_seen")

# --------------------------------------------------------------------------- Dialoge & Einstellungen

ach("doch_nicht", "Never mind", "Opened a parameter dialog and closed it again.",
    "You are allowed to change your mind.", ("tile", "fun", "undo"), total("cancel:param", 1),
    on="dialog.cancel")
ach("kalte_fuesse", "Cold feet", "Chickened out of the confirmation three times.",
    "Better safe than sorry.", ("tile", "fun", "snowflake"), total("cancel:confirm", 3),
    on="dialog.cancel")
ach("mutprobe", "Test of courage", "Answered a confirmation with yes.",
    "Nothing ventured, nothing gained. Mostly.", ("medal", "plain", "sword"), total("confirm.yes", 1), on="confirm.yes",
    kind="real")
ach("ohne_mich", "Count me out", "Cancelled the first-run setup.",
    "Not everybody likes forms.", ("tile", "fun", "stop"), total("cancel:setup", 1), on="dialog.cancel")
ach("notbremse", "Emergency brake", "Esc ten times during a run.",
    "Sometimes you just have to stop.", ("tile", "bronze", "skid"), total("run.cancel", 10),
    on="run.cancel")
ach("bremsklotz", "Brake block", "Cancelled fifty times. The brakes are smoking.",
    "Braking is a driving technique, too.", ("tile", "silver", "skid"), total("run.cancel", 50),
    on="run.cancel")
ach("eingerichtet", "All set up", "Saved the first settings.",
    "Ctrl+E opens doors.", ("medal", "plain", "wrench"), total("settings.save", 1), on="settings.save",
    kind="real")
ach("feinmechaniker", "Precision mechanic", "Saved settings ten times.",
    "One more screw, one more …", ("medal", "bronze", "wrench"), total("settings.save", 10),
    on="settings.save", kind="real")
ach("einrichtungsberater", "Furnishing consultant", "Set up three plugins.",
    "Every plugin has its preferences.", ("medal", "silver", "wrench"), seen("configured", 3),
    on="settings.save", kind="real")
ach("stilfrage", "A question of style", "Adjusted the appearance.",
    "There is no accounting for taste.", ("tile", "fun", "bowtie"), total("appearance.save", 1),
    on="appearance.save")
ach("unsichtbar", "Incognito", "Switched achievements off – and still got one.",
    "What happens when you don't look?", ("shield", "secret", "eye_closed"),
    where(achievements=False), on="appearance.save", secret=True)

# --------------------------------------------------------------------------- Hilfe, Palette, Tasten

ach("rettungsschwimmer", "Lifeguard", "Opened the help ten times.",
    "F1 is always there for you.", ("tile", "bronze", "lifebuoy"), total("help.open", 10), on="help.open")
ach("stammgast_hilfe", "Help subscriber", "Fifty times in the help. You know it by heart by now.",
    "Reading is educational.", ("tile", "silver", "lifebuoy"), total("help.open", 50), on="help.open")
for n, rim, title, text, tip in (
        (10, "bronze", "Seeker", "Opened the command search ten times.", "Ctrl+P finds almost everything."),
        (100, "silver", "Palette pro", "Searched and found a hundred times.", "Seek and you shall find."),
        (1000, "gold", "Power user", "Ctrl+P a thousand times. The mouse feels neglected.",
         "The keyboard is faster than the mouse.")):
    ach(f"palette_{n}", title, text, tip, ("medal", rim, "cmdk"), total("palette.open", n),
        on="palette.open", kind="real")
for n, rim, title, text, tip in (
        (1000, "bronze", "Typist", "Pressed a thousand keys.", "Click, clack, click."),
        (10_000, "silver", "Piano virtuoso", "Ten thousand keys. Almost a concert.", "Practice makes music."),
        (100_000, "gold", "Keyboard warrior", "A hundred thousand keys. The keyboard begs for mercy.",
         "At some point the letters wear off.")):
    ach(f"tasten_{n}", title, text, tip, ("medal", rim, "keyboard"), total("key", n), on="key", kind="real")
ach("f_tasten", "Full F row", "Pressed all twelve function keys. For whatever reason.",
    "There is a whole row at the very top of the keyboard.", ("tile", "fun", "fkey"),
    lambda e, s: F_KEYS <= s.seen("keys"), on="key")
ach("pfeilschnell", "Quick as an arrow", "Pressed ↑ or ↓ five hundred times.",
    "Up and down, over and over.", ("tile", "fun", "updown"),
    lambda e, s: s.count("key:up") + s.count("key:down") >= 500, on="key")
ach("houdini", "Houdini", "Esc a hundred times. You escape everything.",
    "There is always a way out.", ("tile", "fun", "padlock"), lambda e, s: s.count("key:escape") >= 100,
    on="key")
ach("konami", "Up, up, down, down …", "… left, right, left, right. You know the drill.",
    "An ancient code with arrows.", ("shield", "secret", "gamepad"),
    lambda e, s: last(s, "keys_seq", 8) == KONAMI, on="key", secret=True)
ach("speedtyper", "Nimble fingers", "Thirty keys in three seconds.",
    "Faster than the eye can follow.", ("tile", "fun", "lightning"), burst("key", 30, 3), on="key")

# --------------------------------------------------------------------------- Zwischenablage

ach("copy_paste", "Copy & Paste", "Copied something for the first time.",
    "Some commands put something aside for you.", ("medal", "plain", "clipboard"), total("clipboard.ok", 1),
    on="clipboard.copy", kind="real")
ach("kopierer", "Photocopier", "25 times to the clipboard.",
    "Ctrl+V is waiting.", ("medal", "bronze", "clipboard"), total("clipboard.ok", 25), on="clipboard.copy",
    kind="real")
ach("wohin_damit", "Where to put it?", "Copying didn't work. The clipboard is on strike.",
    "Not every terminal has a clipboard.", ("tile", "fun", "clipboard"), total("clipboard.fail", 1),
    on="clipboard.copy")
ach("romanautor", "Novelist", "Copied more than ten thousand characters at once.",
    "Big texts need big clipboards.", ("tile", "fun", "scroll"),
    lambda e, s: int(e.get("size") or 0) >= 10_000, on="clipboard.copy")

# --------------------------------------------------------------------------- Ausgabe & Verlauf

ach("fruehjahrsputz", "Spring cleaning", "Cleared the output 25 times.",
    "Ctrl+L makes room.", ("tile", "silver", "broom"), total("output.clear", 25), on="output.clear")
ach("archaeologe", "Archaeologist", "Looked at a run that is older than a month.",
    "Old treasures lie in the history.", ("tile", "fun", "bone"),
    lambda e, s: int(e.get("age_days") or 0) >= 30, on="history.view")
ach("nostalgiker", "Nostalgic", "Browsed the history ten times.",
    "In the old days everything was … similar.", ("medal", "bronze", "rewind"), total("history.view", 10),
    on="history.view", kind="real")
ach("detektiv", "Detective", "Took another look at a failed run.",
    "Those who understand errors make fewer of them.", ("medal", "plain", "magnifier"), where(status="error"),
    on="history.view", kind="real")
ach("tab_tourist", "Tab tourist", "Switched tabs a hundred times.",
    "Output, History, Triggers, Notifications, Plugins, Achievements – and back to the start.", ("tile", "fun", "tabs"),
    total("tab.switch", 100), on="tab.switch")
ach("plugin_tourist", "Plugin tourist", "Dropped by the “Plugins” tab five times.",
    "What's actually in there?", ("tile", "fun", "puzzle"),
    lambda e, s: s.count("tab:tab-plugins") >= 5, on="tab.switch")

# --------------------------------------------------------------------------- Achievements (Meta)

for n, rim, title, text, tip in (
        (10, "bronze", "Trophy hunter", "Collected ten achievements.", "They rarely come alone."),
        (25, "silver", "Collector", "25 achievements. The shelf is filling up.", "Collecting is addictive."),
        (50, "gold", "Display case", "50 achievements. Time for a display case.", "Splendour needs space.")):
    ach(f"trophaeen_{n}", title, text, tip, ("medal", rim, "trophy"),
        (lambda k: lambda e, s: int(e.get("count") or 0) >= k)(n), on="achievement.unlocked", kind="real")
ach("legende", "Legend", "A hundred achievements. People tell stories about you.",
    "Legends aren't made overnight.", ("medal", "gold", "crown"),
    lambda e, s: int(e.get("count") or 0) >= 100, on="achievement.unlocked", kind="real")
ach("komplettist", "Completionist", "Everything. Really everything. What do you do for a living?",
    "The last star is still missing.", ("shield", "gold", "star"),
    lambda e, s: int(e.get("count") or 0) >= len(CATALOG) - 1, on="achievement.unlocked", kind="real")
ach("blitzsammler", "Lightning collector", "Three achievements within a minute.",
    "Sometimes it rains achievements.", ("shield", "secret", "lightning"), burst("achievement.unlocked", 3, 60),
    on="achievement.unlocked", secret=True)
ach("schaufensterbummel", "Window shopping", "Admired the achievements 25 times.",
    "Looking costs nothing.", ("tile", "fun", "binoculars"),
    lambda e, s: s.count("tab:tab-trophies") >= 25, on="tab.switch")
ach("spoiler", "Spoiler alert", "Checked what is still missing.",
    "Curiosity is no disgrace.", ("tile", "fun", "eye"), where(filter="open"), on="trophies.filter")

# --------------------------------------------------------------------------- Maskottchen

ach("schlafmuetze", "Sleepyhead", "The mascot fell asleep. On you.",
    "Those who do nothing bore others.", ("tile", "fun", "zzz"),
    lambda e, s: s.count("mascot:sleep") >= 1, on="mascot.state")
ach("dornroeschen", "Sleeping Beauty", "Let the mascot fall asleep 25 times.",
    "It hasn't been a hundred years yet.", ("tile", "bronze", "zzz"),
    lambda e, s: s.count("mascot:sleep") >= 25, on="mascot.state")
ach("kitzlig", "Ticklish", "Forced the special appearance ten times.",
    "It's fun every single time.", ("tile", "bronze", "finger"), total("mascot.special", 10),
    on="mascot.special")
ach("groupie", "Groupie", "Saw special appearances in five different themes.",
    "Every character has its own show.", ("tile", "silver", "finger"), seen("special_themes", 5),
    on="mascot.special")
ach("jubelperser", "Cheerleader", "The mascot has cheered a hundred times.",
    "Successes put you in a good mood.", ("tile", "fun", "confetti"),
    lambda e, s: s.count("mascot:success") >= 100, on="mascot.state")
ach("sorgenkind", "Problem child", "The mascot has suffered along fifty times.",
    "Mascots need a plaster sometimes, too.", ("tile", "fun", "bandage"),
    lambda e, s: s.count("mascot:error") >= 50, on="mascot.state")

# --------------------------------------------------------------------------- Fenster

ach("breitbild", "Widescreen", "More than 200 columns wide. Cinema!",
    "Bigger is sometimes better.", ("tile", "fun", "wide"),
    lambda e, s: int(e.get("width") or 0) >= 200, on="resize")
ach("briefschlitz", "Letterbox", "The window is tiny. Can you still see anything?",
    "Small, smaller, cremetui.", ("tile", "fun", "mailslot"),
    lambda e, s: 0 < int(e.get("width") or 0) <= 70 or 0 < int(e.get("height") or 0) <= 18, on="resize")
ach("ziehharmonika", "Accordion", "Changed the window size twenty times in ten seconds.",
    "Apart, together, apart …", ("tile", "fun", "accordion"), burst("resize", 20, 10),
    on="resize")

# --------------------------------------------------------------------------- Plugins & Updates

ach("frisch_gestrichen", "Freshly painted", "Updated cremetui. Smells like new.",
    "Sometimes there is something new at the top of the list.", ("medal", "plain", "arrow_up"),
    ok(lambda e: e.get("command") == "creme.update"), on="run.end", kind="real")
ach("notizensammler", "Note collector", "Uploaded notes ten times.",
    "Thoughts deserve a backup.", ("medal", "bronze", "notebook"),
    lambda e, s: s.count("okcmd:obsidian.push") >= 10, on="run.end", kind="real")
ach("archivar", "Archivist", "Uploaded notes a hundred times.",
    "One thought after another.", ("medal", "silver", "notebook"),
    lambda e, s: s.count("okcmd:obsidian.push") >= 100, on="run.end", kind="real")
ach("friedensstifter", "Peacemaker", "Resolved a conflict.",
    "When two quarrel, a third one helps.", ("medal", "plain", "handshake"),
    ok(lambda e: e.get("command") == "obsidian.fix"), on="run.end", kind="real")
ach("lagebericht", "Situation report", "Checked the status 25 times. Same as ever?",
    "Checking is calming.", ("tile", "fun", "radar"),
    lambda e, s: s.count("okcmd:obsidian.status") >= 25, on="run.end")
ach("hacker", "Hacker", "Ran fifty coding commands.",
    "It's cosy in the terminal.", ("medal", "bronze", "terminal"),
    lambda e, s: sum(v for k, v in s.total.items() if k.startswith("okcmd:coding.")) >= 50,
    on="run.end", kind="real")
ach("baumeister", "Master builder", "Created a worktree.",
    "A tree with many branches.", ("medal", "plain", "tree_branch"),
    ok(lambda e: e.get("command") == "coding.worktree"), on="run.end", kind="real")
ach("kapitaen", "Captain", "Looked into the logbook five times.",
    "Every ship has a logbook.", ("tile", "fun", "anchor"),
    lambda e, s: s.count("okcmd:system.logs") >= 5, on="run.end")
ach("schrauber", "Tinkerer", "Opened the configuration five times.",
    "It's exciting under the bonnet.", ("tile", "fun", "gear"),
    lambda e, s: s.count("okcmd:system.config") >= 5, on="run.end")
ach("misstrauisch", "Suspicious", "Looked for updates by hand ten times.",
    "Trust is good, checking is better.", ("tile", "fun", "telescope"),
    lambda e, s: s.count("cmd:system.updates") >= 10, on="run.end")
ach("eigenbau", "Home-made", "Ran a command from your own plugin.",
    "cremetui can do more than it comes with.", ("medal", "plain", "hammer"),
    lambda e, s: str(e.get("plugin")) not in BUILTIN_PLUGINS and e.get("status") == "ok", on="run.end",
    kind="real")


# --------------------------------------------------------------------------- Trigger, Meldungen, Neustart, KI


def _rare_cron(e: AppEvent, _s: Stats) -> bool:
    """Tag und Monat festgelegt: läuft nur an ganz wenigen Tagen im Jahr."""
    cron = str(e.get("cron") or "")
    parts = cron.split()
    return cron in ("@yearly", "@annually") or (len(parts) == 5 and "*" not in parts[2] + parts[3])


ach("autopilot", "Autopilot", "The first trigger. From now on cremetui works without you, too.",
    "You don't have to press everything yourself.", ("medal", "plain", "robot"), total("trigger.save", 1),
    on="trigger.save", kind="real")
ach("heinzelmaennchen", "House elves", "Secretly done 25 times. Just don't look!",
    "Who does all this when nobody is watching?", ("medal", "bronze", "robot"),
    total("trigger.ok", 25), on="trigger.run", kind="real")
ach("weltherrschaft", "World domination", "A thousand automatic runs. They no longer need you.",
    "First they take over the small tasks …", ("medal", "gold", "robot"), total("trigger.ok", 1000),
    on="trigger.run", kind="real")
ach("cronjuwelen", "Cron jewels", "Cut your own cron expression. Five fields, purest carat.",
    "The presets are just costume jewellery.", ("medal", "plain", "crown"), where(custom=True), on="trigger.save",
    kind="real")
ach("sind_wir_schon_da", "Are we there yet?", "A trigger, every minute. Are we there now? And now?",
    "On long car journeys somebody always asks the same thing.", ("tile", "fun", "metronome"),
    lambda e, s: e.get("cron") in ("* * * * *", "*/1 * * * *"), on="trigger.save")
ach("alle_jubeljahre", "Once in a blue moon",
    "This trigger runs so rarely that everyone will have forgotten it by then.",
    "Some appointments are very, very far away.", ("tile", "fun", "calendar"), _rare_cron, on="trigger.save")
ach("schlafwandler", "Sleepwalker", "Something ran in the middle of the night. It wasn't you.",
    "At night, when everyone is asleep, somebody is still typing.", ("tile", "fun", "bed"),
    lambda e, s: e.get("source") == "cron" and 1 <= e.at.hour < 5, on="trigger.run")
ach("stau", "Traffic jam at the Gotthard", "The next trigger arrived before the last one was through.",
    "If you tailgate, you end up standing still.", ("tile", "fun", "cone"), total("trigger.skip", 1), on="trigger.skip")
ach("letzte_worte", "Last words", "Quickly got something done, then lights out.",
    "There is always something you remember on the way out.", ("tile", "fun", "candle"),
    where(source="exit", status="ok"), on="trigger.run")
ach("ich_muss_los", "Got to go!", "cremetui still wanted to tidy up. You were in more of a hurry.",
    "Quitting once is polite, twice is clear.", ("tile", "fun", "door"), total("quit.impatient", 1),
    on="quit.impatient")
ach("perpetuum_mobile", "Perpetual motion", "Restart on start, restart on start … Nice try.",
    "What happens when the beginning is the beginning again?", ("shield", "secret", "infinity"),
    total("trigger.loop", 1), on="trigger.loop", secret=True)
ach("ding_dong", "Ding, dong!", "The first notification outside cremetui. You've got mail.",
    "cremetui can knock, too.", ("medal", "plain", "bell"), total("notify.sent", 1), on="notify.sent",
    kind="real")
ach("klebezettel", "Sticky note", "A notification that doesn't go away until you scrape it off.",
    "What sticks is not forgotten.", ("tile", "fun", "sticky_note"), where(sticky=True), on="notify.sent")
ach("dauerbeschallung", "Constant noise", "Every action reports simply everything. Have fun with the neighbours.",
    "No more ticks fit into the table.", ("tile", "fun", "megaphone"), where(everything=True),
    on="notify.save")
ach("it_support", "IT-Support", "Have you tried turning it off and on again? Yes.",
    "The first question of every helpdesk.", ("tile", "fun", "headset"), total("app.restart", 1), on="app.restart")
ach("orakel", "The oracle speaks", "The AI has answered. Whether it's right is another question.",
    "Ask somebody who has an answer to everything.", ("tile", "fun", "crystal_ball"), total("ai.answer", 1),
    on="ai.answer")
