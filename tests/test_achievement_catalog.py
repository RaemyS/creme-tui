"""Der Achievement-Katalog: robust gegen beliebige Ereignisse, erreichbar, ohne Redundanz."""

import itertools
from datetime import datetime, timedelta

import pytest

from creme.achievements import AchievementBus, AchievementEngine, AppEvent, Stats, default_catalog, track
from creme.achievements.catalog import CATALOG, KONAMI, moon_age

KINDS = sorted({k for a in CATALOG for k in a.on} | {"key", "resize", "app.start"})
T = datetime(2026, 3, 18, 10, 0)  # gewöhnlicher Mittwoch


class Clock:
    def __init__(self, start=T):
        self.t = start

    def __call__(self):
        return self.t

    def tick(self, seconds=1.0):
        self.t += timedelta(seconds=seconds)


_files = itertools.count()


def make(clock=None):
    from creme import paths

    engine = AchievementEngine(default_catalog(), path=paths.home_dir() / f"a{next(_files)}.json")
    return engine, AchievementBus(engine, clock=clock or Clock())


def ok(bus, command="obsidian.status", plugin=None, duration=1.0, **extra):
    bus.emit("run.end", command=command, plugin=plugin or command.split(".")[0], status="ok",
             duration=duration, lines=3, errors=0, warnings=0, params=0, **extra)


def fail(bus, command="obsidian.status", duration=1.0, **extra):
    bus.emit("run.end", command=command, plugin=command.split(".")[0], status="error",
             duration=duration, lines=3, errors=1, warnings=0, **extra)


# --------------------------------------------------------------------------- Umfang & Redundanz


def test_up_to_220_achievements_with_a_healthy_mix():
    assert 150 <= len(CATALOG) <= 220
    kinds = [a.kind for a in CATALOG]
    assert kinds.count("real") >= 50 and kinds.count("fun") >= 50
    assert 5 <= sum(a.secret for a in CATALOG) <= 25


def test_at_most_three_tiers_per_symbol():
    from collections import Counter

    tiers = Counter(a.icon.key.split("/")[2] for a in CATALOG
                    if a.icon.key.split("/")[1] in ("bronze", "silver", "gold"))
    assert max(tiers.values()) <= 3, tiers.most_common(3)


def test_every_achievement_listens_to_specific_events():
    """Regeln ohne ``on`` liefen bei jeder Taste – das soll kein Katalog-Eintrag tun."""
    assert [a.id for a in CATALOG if not a.on] == []


# --------------------------------------------------------------------------- Robustheit


@pytest.mark.parametrize("kind", KINDS)
def test_no_rule_breaks_on_empty_or_strange_events(kind):
    engine, bus = make()
    for data in ({}, {"status": None, "count": None, "duration": None, "width": None},
                 {"status": "ok", "count": "viele", "command": 3, "duration": "lang"}):
        try:
            bus.emit(kind, **data)
        except Exception as exc:  # pragma: no cover – emit darf nie werfen
            pytest.fail(f"emit warf: {exc}")
    # „count“ als Text lässt int() scheitern – solche Regeln dürfen sich still abmelden,
    # aber bei sauberen Daten darf keine Regel kaputt sein.
    clean_engine, clean_bus = make()
    clean_bus.emit(kind)
    assert clean_engine.broken == set(), kind


def test_rules_survive_a_long_random_session():
    import random

    rnd = random.Random(7)
    clock = Clock()
    engine, bus = make(clock)
    commands = ["obsidian.pull", "obsidian.push", "coding.agent", "system.logs", "demo.double"]
    for _ in range(3000):
        clock.tick(rnd.choice([0.2, 1, 30, 600, 4000]))
        kind = rnd.choice(KINDS)
        bus.emit(kind, command=rnd.choice(commands), plugin="obsidian",
                 status=rnd.choice(["ok", "ok", "error", "cancelled"]), duration=rnd.random() * 100,
                 lines=rnd.randint(0, 900), errors=rnd.randint(0, 12), warnings=rnd.randint(0, 6),
                 count=rnd.randint(1, 9), busy=rnd.randint(0, 5), key=rnd.choice(["up", "down", "f1", "char"]),
                 width=rnd.randint(40, 250), height=rnd.randint(10, 60), theme="faultier",
                 family=rnd.choice(["faultier", "palast"]), variant=rnd.choice(["dark", "light"]),
                 outcome=rnd.choice(["ok", "error"]), what=rnd.choice(["param", "confirm", "setup"]),
                 ok=rnd.random() < 0.8, size=rnd.randint(0, 20000), age_days=rnd.randint(0, 60))
    assert engine.broken == set()
    assert len(engine.unlocked) > 60


# --------------------------------------------------------------------------- Stichproben


def test_run_tiers_and_streaks():
    engine, bus = make()
    for _ in range(25):
        ok(bus)
    assert engine.is_unlocked("erfolge_25") and engine.is_unlocked("unaufhaltsam")
    assert not engine.is_unlocked("fleissiges_bienchen")


def test_comeback_after_three_errors():
    engine, bus = make()
    for _ in range(3):
        fail(bus)
    ok(bus)
    assert engine.is_unlocked("comeback") and not engine.is_unlocked("stehaufmaennchen")


def test_rollercoaster_parrot_and_variety():
    engine, bus = make()
    for i in range(6):
        (ok if i % 2 == 0 else fail)(bus)
    assert engine.is_unlocked("achterbahn")
    for _ in range(5):
        ok(bus, "obsidian.pull")
    assert engine.is_unlocked("papagei")
    for cmd in ("a.a", "b.b", "c.c", "d.d", "e.e"):
        ok(bus, cmd)
    assert engine.is_unlocked("abwechslung")


def test_every_command_and_own_plugins():
    engine, bus = make()
    bus.emit("app.start", command_count=2, theme_count=99)
    ok(bus, "obsidian.pull")
    assert not engine.is_unlocked("alleskoenner")
    ok(bus, "fs24.hpa-to-inhg")
    assert engine.is_unlocked("alleskoenner") and engine.is_unlocked("eigenbau")


def test_clock_and_calendar():
    clock = Clock(datetime(2026, 3, 14, 3, 14))
    engine, bus = make(clock)
    ok(bus)
    assert engine.is_unlocked("pi_moment") and engine.is_unlocked("nachteule")
    clock.t = datetime(2026, 2, 13, 13, 37)  # Freitag, der 13.
    bus.emit("app.start")
    ok(bus)
    assert engine.is_unlocked("freitag_13") and engine.is_unlocked("elite")
    clock.t = datetime(2028, 2, 29, 9, 0)
    bus.emit("app.start")
    assert engine.is_unlocked("schaltjahr")


def test_full_moon_detection():
    assert 13.8 <= moon_age(datetime(2026, 1, 3, 12, 0)) <= 15.8   # Vollmond
    assert moon_age(datetime(2026, 1, 18, 20, 0)) < 1.5 or moon_age(datetime(2026, 1, 18, 20, 0)) > 28


def test_days_in_a_row_and_comeback_after_a_month():
    clock = Clock()
    engine, bus = make(clock)
    for _ in range(5):
        bus.emit("app.start")
        clock.tick(86400)
    assert engine.is_unlocked("serie_5") and not engine.is_unlocked("serie_14")
    clock.tick(40 * 86400)
    bus.emit("app.start")
    assert engine.is_unlocked("wiederkehrer")
    assert engine.stats.streak["days"] == 1


def test_seasons_and_one_year():
    clock = Clock(datetime(2026, 1, 10, 9, 0))
    engine, bus = make(clock)
    for month in (1, 4, 7, 10):
        clock.t = datetime(2026, month, 10, 9, 0)
        bus.emit("app.start")
    assert engine.is_unlocked("jahreszeiten") and not engine.is_unlocked("jubilaeum")
    clock.t = datetime(2027, 1, 11, 9, 0)
    bus.emit("app.start")
    assert engine.is_unlocked("jubilaeum")


def test_short_visit_and_procrastination():
    clock = Clock()
    engine, bus = make(clock)
    bus.emit("app.start")
    clock.tick(5)
    bus.emit("app.quit")
    assert engine.is_unlocked("kurzbesuch")
    engine2, bus2 = make(clock)
    bus2.emit("app.start")
    clock.tick(600)
    bus2.emit("app.quit")
    assert engine2.is_unlocked("prokrastination") and not engine2.is_unlocked("kurzbesuch")


def test_theme_friends_need_ten_successes_in_that_theme():
    engine, bus = make()
    bus.emit("theme.change", theme="palast", family="palast", variant="dark")
    for _ in range(9):
        ok(bus)
    assert not engine.is_unlocked("freund_palast")
    ok(bus)
    assert engine.is_unlocked("freund_palast") and not engine.is_unlocked("freund_faultier")


def test_konami_needs_named_keys_in_order():
    clock = Clock()
    engine, bus = make(clock)
    for key in KONAMI[:-1]:
        bus.emit("key", key=key)
        clock.tick(0.3)
    bus.emit("key", key="char")  # getippte Zeichen zählen nicht zur Folge
    assert not engine.is_unlocked("konami")
    bus.emit("key", key=KONAMI[-1])
    assert engine.is_unlocked("konami")


def test_sessions_dialogs_and_clipboard():
    engine, bus = make()
    bus.emit("session.new", count=2)
    bus.emit("session.close", busy=True, count=1)
    bus.emit("session.outcome_seen", outcome="ok")
    bus.emit("dialog.cancel", what="param")
    bus.emit("confirm.yes", command="x.y")
    bus.emit("clipboard.copy", ok=False, size=3)
    for aid in ("zweigleisig", "ruecksichtslos", "ueberraschung", "doch_nicht", "mutprobe", "wohin_damit"):
        assert engine.is_unlocked(aid), aid


def test_meta_achievements_count_unlocks():
    engine, bus = make()
    for aid in [a for a in engine.catalog if a != "erster_schritt"][:9]:
        engine.unlocked[aid] = "2026-01-01T00:00:00"
    ok(bus)  # „Erster Schritt“ → zehntes Achievement
    assert engine.is_unlocked("trophaeen_10")


def test_secret_achievement_for_switching_achievements_off():
    engine, bus = make()
    bus.emit("appearance.save", random=False, achievements=False)
    assert engine.is_unlocked("unsichtbar") and engine.is_unlocked("stilfrage")


def test_track_keeps_only_bounded_sequences():
    stats = Stats()
    for i in range(100):
        track(stats, AppEvent.make("key", T, key="up"))
        track(stats, AppEvent.make("run.end", T, status="ok", command=f"c{i}"))
    assert len(stats.info["keys_seq"]) <= 12 and len(stats.info["cmd_seq"]) <= 12
    assert len(stats.recent["key"]) <= Stats.RECENT


# --------------------------------------------------------------------------- Trigger, Meldungen, Neustart, KI


@pytest.mark.parametrize("event, data, expected", [
    ("trigger.save", {"source": "cron", "cron": "*/30 * * * *", "custom": False}, {"autopilot"}),
    ("trigger.save", {"source": "cron", "cron": "* * * * *", "custom": True},
     {"autopilot", "cronjuwelen", "sind_wir_schon_da"}),
    ("trigger.save", {"source": "cron", "cron": "0 0 29 2 *", "custom": True},
     {"autopilot", "cronjuwelen", "alle_jubeljahre"}),
    ("trigger.save", {"source": "cron", "cron": "@yearly", "custom": True},
     {"autopilot", "cronjuwelen", "alle_jubeljahre"}),
    ("trigger.save", {"source": "exit", "cron": "", "custom": False}, {"autopilot"}),
    ("trigger.run", {"source": "exit", "status": "ok"}, {"letzte_worte"}),
    ("trigger.run", {"source": "exit", "status": "error"}, set()),
    ("trigger.skip", {}, {"stau"}),
    ("trigger.loop", {"source": "start"}, {"perpetuum_mobile"}),
    ("quit.impatient", {}, {"ich_muss_los"}),
    ("notify.sent", {"sticky": False}, {"ding_dong"}),
    ("notify.sent", {"sticky": True}, {"ding_dong", "klebezettel"}),
    ("notify.save", {"everything": False}, set()),
    ("notify.save", {"everything": True}, {"dauerbeschallung"}),
    ("app.restart", {}, {"it_support"}),
    ("ai.answer", {"action": "explain"}, {"orakel"}),
])
def test_automation_achievements(event, data, expected):
    engine, bus = make()
    bus.emit(event, **data)
    assert set(engine.unlocked) - {"blitzsammler"} == expected  # drei auf einmal: Blitzsammler kommt dazu


def test_scheduled_runs_do_not_count_as_own_work():
    clock = Clock(T.replace(hour=3))
    engine, bus = make(clock)
    for _ in range(24):
        bus.emit("trigger.run", source="cron", command="a.b", status="ok", duration=0.01, lines=0, background=True)
        clock.tick(60)
    for _ in range(5):  # von Hand ausgelöst oder gescheitert: zählt nicht als Automatik-Erfolg
        bus.emit("trigger.run", source="hand", command="a.b", status="ok")
        bus.emit("trigger.run", source="cron", command="a.b", status="error")
    assert set(engine.unlocked) == {"schlafwandler"}  # keine „Nachteule“, kein „Papagei“, …
    bus.emit("trigger.run", source="cron", command="a.b", status="ok")
    assert engine.is_unlocked("heinzelmaennchen") and not engine.is_unlocked("erster_schritt")
