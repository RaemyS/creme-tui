"""Achievements: Regeln, Ereignis-Bus (wirft nie), Speicherung, Katalog, Kacheln, UI."""

import json
from datetime import datetime, timedelta

import pytest
from textual.widgets import TabbedContent

from creme.achievements import (
    Achievement,
    AchievementBus,
    AchievementEngine,
    AppEvent,
    Stats,
    default_catalog,
    check_catalog,
    placeholder_icon,
    track,
)
from creme.achievements.icons import SHAPES, SYMBOLS, badge, symbol
from creme.api import Mascot
from creme.testing import _check_achievement_quips
from creme.ui.trophies import ROW_GAP, TILE_WIDTH, TrophyCase, grid, header, tile
from conftest import wait_idle

T0 = datetime(2026, 3, 14, 10, 0, 0)


class Clock:
    def __init__(self, start=T0):
        self.t = start

    def __call__(self):
        return self.t

    def tick(self, seconds=1.0):
        self.t += timedelta(seconds=seconds)


FIRST = {"fehlerkultur", "reue", "chamaeleon", "nachteule", "putzteufel", "hallo_hallo", "zeitreisender",
         "hilfe", "erster_schritt", "fleissiges_bienchen", "gluecksstraehne", "weltenbummler"}


def first_twelve():
    """Die ersten zwölf Achievements – Grundlage der Engine-Tests (der ganze Katalog: eigene Tests)."""
    return [a for a in default_catalog() if a.id in FIRST]


def make(path=None, clock=None, items=None):
    engine = AchievementEngine(first_twelve() if items is None else items, path=path)
    return engine, AchievementBus(engine, clock=clock or Clock())


def run_end(bus, status="ok", duration=1.0, **extra):
    bus.emit("run.end", command="demo.hello", plugin="demo", status=status, duration=duration, **extra)


# --------------------------------------------------------------------------- Katalog


def test_catalog_has_no_problems_or_duplicates():
    items = default_catalog()
    assert len(items) >= 12
    assert check_catalog(items) == []


def test_catalog_mixes_nonsense_and_real_successes():
    kinds = {a.kind for a in default_catalog()}
    assert kinds == {"fun", "real"}


def test_every_icon_is_square_and_renders():
    for a in default_catalog() + [Achievement("x", "x", "x", "x", placeholder_icon(), lambda e, s: False)]:
        rows = a.icon.rows
        assert all(len(r) == len(rows) for r in rows), a.id
        lines = a.icon.markup().split("\n")
        assert len(lines) == len(rows) // 2


def test_check_catalog_reports_duplicates_and_bad_icons():
    good = default_catalog()[0]
    twin = Achievement("anders", good.title, good.text, good.tip, good.icon, good.check)
    from creme.achievements.engine import Icon

    crooked = Achievement("Schief!", "", "t", "tip2", Icon(("ab", "c"), {}), good.check, kind="?")
    problems = check_catalog([good, twin, crooked])
    text = "\n".join(problems)
    for expected in ("title doppelt", "tip doppelt", "text doppelt", "icon doppelt", "ungültige ID",
                     "title fehlt", "nicht quadratisch", "kind muss"):
        assert expected in text


def test_symbol_validation():
    with pytest.raises(ValueError, match="doppelt"):
        symbol("question", *["........"] * 8)
    with pytest.raises(ValueError, match="8×8"):
        symbol("neu_zu_klein", "...")
    with pytest.raises(ValueError, match="unbekannte"):
        symbol("neu_farbe", *["ZZZZZZZZ"] * 8)
    assert set(SHAPES) == {"medal", "tile", "shield"}
    assert badge("tile", "fun", "question").key == "tile/fun/question"
    assert "question" in SYMBOLS


# --------------------------------------------------------------------------- Ereignisse & Statistik


def test_event_is_frozen_and_only_holds_simple_values():
    event = AppEvent.make("x", T0, n=1, obj=object(), items=[1, "a"], none=None)
    assert event.get("n") == 1 and event.get("none") is None
    assert isinstance(event.get("obj"), str)
    assert event.get("items") == (1, "a")
    with pytest.raises(TypeError):
        event.data["n"] = 2  # type: ignore[index]


def test_track_counts_streaks_and_sets():
    stats = Stats()
    for status in ("ok", "ok", "error", "ok"):
        track(stats, AppEvent.make("run.end", T0, status=status, command="a.b", plugin="a", duration=2))
    assert stats.count("run.ok") == 3 and stats.count("run.error") == 1
    assert stats.streak["ok"] == 1 and stats.best["streak.ok"] == 2
    assert stats.seen("commands") == {"a.b"} and stats.count("run.seconds") == 8
    track(stats, AppEvent.make("app.start", T0, theme="faultier", family="faultier", variant="dark"))
    track(stats, AppEvent.make("app.start", T0 + timedelta(days=1)))
    assert stats.streak["days"] == 2 and "faultier" in stats.seen("themes")


def test_stats_survive_json_roundtrip_and_ignore_garbage():
    stats = Stats()
    track(stats, AppEvent.make("run.end", T0, status="ok", command="a.b", duration=1))
    again = Stats.from_json(json.loads(json.dumps(stats.to_json())))
    assert again.count("run.ok") == 1 and again.seen("commands") == {"a.b"}
    broken = Stats.from_json({"total": {"x": "viel"}, "sets": {"y": "kein"}, "streak": {"z": 1.5},
                              "best": {"w": None}})
    assert broken.count("x") == 0 and not broken.seen("y")
    assert Stats.from_json("Unsinn").count("x") == 0


# --------------------------------------------------------------------------- Regeln (Beispiele)


def test_first_success_and_streak():
    engine, bus = make()
    run_end(bus)
    assert engine.is_unlocked("erster_schritt")
    for _ in range(9):
        run_end(bus)
    assert engine.is_unlocked("gluecksstraehne")


def test_errors_in_a_row():
    engine, bus = make()
    run_end(bus, "error")
    run_end(bus, "error")
    assert not engine.is_unlocked("fehlerkultur")
    run_end(bus, "error")
    assert engine.is_unlocked("fehlerkultur")


def test_quick_cancel_and_time_traveller():
    engine, bus = make()
    run_end(bus, "cancelled", duration=5)
    assert not engine.is_unlocked("reue")
    run_end(bus, "cancelled", duration=0.5)
    run_end(bus, "ok", duration=0.01)
    assert engine.is_unlocked("reue") and engine.is_unlocked("zeitreisender")


def test_night_owl_uses_event_time():
    clock = Clock(datetime(2026, 3, 14, 3, 0))
    engine, bus = make(clock=clock)
    run_end(bus)
    assert engine.is_unlocked("nachteule")


def test_help_burst_needs_three_within_ten_seconds():
    clock = Clock()
    engine, bus = make(clock=clock)
    for _ in range(3):
        bus.emit("help.open")
        clock.tick(6)
    assert not engine.is_unlocked("hilfe")
    for _ in range(3):
        bus.emit("help.open")
        clock.tick(2)
    assert engine.is_unlocked("hilfe")


def test_globetrotter_needs_every_theme():
    engine, bus = make()
    bus.emit("app.start", theme="a", theme_count=2)
    bus.emit("theme.change", theme="b", family="b", variant="light")
    assert engine.is_unlocked("weltenbummler")


def test_chameleon_counts_per_app_run():
    engine, bus = make()
    for i in range(10):
        bus.emit("theme.change", theme=f"t{i}")
    assert engine.is_unlocked("chamaeleon")


# --------------------------------------------------------------------------- Bus: stabil, ohne Seiteneffekte


def test_emit_never_raises_even_with_broken_values_and_rules(caplog):
    def boom(e, s):
        raise RuntimeError("kaputte Regel")

    bad = Achievement("kaputt", "K", "k", "k", placeholder_icon(), boom)
    engine, bus = make(items=[bad, *first_twelve()])
    bus.emit("run.end", status="ok", duration=lambda: 1 / 0)  # Wert-Funktion wirft
    bus.emit("run.end", status="ok", command="a", duration=1)
    assert "kaputt" in engine.broken
    assert engine.is_unlocked("erster_schritt")  # andere Regeln laufen weiter
    bus.emit("run.end", status="ok", command="a", duration=1)  # kaputte Regel wird nicht erneut versucht


def test_on_unlock_errors_are_swallowed():
    engine, bus = make()
    bus.on_unlock = lambda new: (_ for _ in ()).throw(RuntimeError("UI kaputt"))
    run_end(bus)
    assert engine.is_unlocked("erster_schritt")


def test_track_errors_are_swallowed(monkeypatch):
    import creme.achievements.engine as engine_mod

    monkeypatch.setattr(engine_mod, "track", lambda s, e: 1 / 0)
    engine, bus = make()
    run_end(bus)
    assert engine.unlocked == {}


def test_schedule_defers_evaluation_and_meta_events_follow():
    scheduled = []
    engine = AchievementEngine(first_twelve())
    unlocked = []
    bus = AchievementBus(engine, schedule=scheduled.append, on_unlock=unlocked.extend, clock=Clock())
    run_end(bus)
    run_end(bus)
    assert engine.unlocked == {} and len(scheduled) == 1  # nur einmal geplant
    scheduled[0]()
    assert [a.id for a in unlocked] == ["erster_schritt"]
    assert engine.stats.count("achievement.unlocked") == 1


def test_failing_schedule_keeps_event_for_later():
    engine = AchievementEngine(first_twelve())
    calls = []

    def schedule(fn):
        calls.append(fn)
        if len(calls) == 1:
            raise RuntimeError("Loop noch nicht bereit")
        fn()

    bus = AchievementBus(engine, schedule=schedule, clock=Clock())
    run_end(bus)
    assert engine.unlocked == {}
    run_end(bus)
    assert engine.is_unlocked("erster_schritt") and engine.stats.count("run.ok") == 2


def test_queue_is_bounded():
    engine = AchievementEngine(first_twelve())
    bus = AchievementBus(engine, schedule=lambda fn: None, clock=Clock())
    for _ in range(AchievementBus.MAX_QUEUE + 50):
        bus.emit("key", key="char")
    assert len(bus.queue) == AchievementBus.MAX_QUEUE


def test_reentrant_drain_is_ignored():
    engine, bus = make()
    bus.on_unlock = lambda new: bus.drain()
    run_end(bus)
    assert engine.is_unlocked("erster_schritt")


# --------------------------------------------------------------------------- Speicherung


def test_save_is_debounced_and_flush_writes(tmp_path):
    path = tmp_path / "a.json"
    engine = AchievementEngine(first_twelve(), path=path)
    timers = []
    bus = AchievementBus(engine, timer=lambda d, fn: timers.append((d, fn)), clock=Clock())
    run_end(bus)
    run_end(bus)
    assert len(timers) == 1 and not path.exists()
    timers[0][1]()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "erster_schritt" in data["unlocked"] and data["stats"]["total"]["run.ok"] == 2
    run_end(bus)
    bus.flush()
    assert json.loads(path.read_text(encoding="utf-8"))["stats"]["total"]["run.ok"] == 3


def test_failing_timer_saves_immediately(tmp_path):
    path = tmp_path / "a.json"
    engine = AchievementEngine(first_twelve(), path=path)

    def timer(d, fn):
        raise RuntimeError("kein Timer")

    bus = AchievementBus(engine, timer=timer, clock=Clock())
    run_end(bus)
    assert path.exists()


def test_reload_keeps_unlocks_filter_and_stats(tmp_path):
    path = tmp_path / "a.json"
    engine, bus = make(path=path)
    run_end(bus)
    engine.cycle_filter()
    bus.flush()
    again = AchievementEngine(first_twelve(), path=path)
    assert again.is_unlocked("erster_schritt") and again.filter == "all"
    assert again.stats.count("run.ok") == 1


def test_corrupt_file_starts_fresh_with_backup(tmp_path):
    path = tmp_path / "a.json"
    path.write_text("{kaputt", encoding="utf-8")
    engine = AchievementEngine(first_twelve(), path=path)
    assert engine.unlocked == {}
    assert (tmp_path / "a.json.bak").exists()
    path.write_text("[1, 2]", encoding="utf-8")
    assert AchievementEngine(first_twelve(), path=path).unlocked == {}


def test_save_errors_are_logged_not_raised(tmp_path):
    blocker = tmp_path / "datei"
    blocker.write_text("x")
    engine = AchievementEngine(first_twelve(), path=blocker / "a.json")  # Elternordner ist eine Datei
    engine.dirty = True
    engine.save()
    assert engine.dirty


# --------------------------------------------------------------------------- Filter & Kacheln


def test_filters():
    engine, bus = make()
    run_end(bus)
    assert [a.id for a in engine.visible("earned")] == ["erster_schritt"]
    assert "erster_schritt" not in [a.id for a in engine.visible("open")]
    everything = engine.visible("all")
    assert everything[0].id == "erster_schritt" and len(everything) == len(engine.catalog)
    assert [engine.cycle_filter() for _ in range(3)] == ["all", "open", "earned"]


def test_tile_shows_icon_and_text_when_earned_otherwise_placeholder_and_tip():
    a = next(x for x in default_catalog() if x.id == "erster_schritt")
    earned = tile(a, "2026-03-14T10:00:00")
    assert all(line.cell_length == TILE_WIDTH for line in earned)
    plain = "\n".join(l.plain for l in earned)
    assert "★ Erster Schritt" in plain and "erhalten 14.03.2026" in plain and a.text in plain
    locked = "\n".join(l.plain for l in tile(a, None))
    assert "☆ Erster Schritt" in locked and "Tipp:" in locked and a.text not in locked
    assert len(tile(a, None)) == len(earned)  # gleich hoch → saubere Raster
    secret = Achievement("geheim", "Geheim", "g", "Ein sehr langer Tipp, " * 6, a.icon, a.check, secret=True)
    text = "\n".join(l.plain for l in tile(secret, None))
    assert "???" in text and "Geheim" not in text and "…" in text
    assert "erhalten ?" in "\n".join(l.plain for l in tile(a, "kein Datum"))


def test_tile_text_has_gap_below_icon_and_is_centered():
    a = next(x for x in default_catalog() if x.id == "erster_schritt")
    for unlocked in ("2026-03-14T10:00:00", None):
        lines = [l.plain for l in tile(a, unlocked)]
        title_row = next(i for i, l in enumerate(lines) if "Erster Schritt" in l)
        assert lines[title_row - 1].strip() == ""  # Abstand zwischen Bild und Titel
        for line in lines[title_row:]:
            if line.strip():
                left, right = len(line) - len(line.lstrip()), len(line) - len(line.rstrip())
                assert abs(left - right) <= 1, line  # zentriert unter dem Bild


def test_grid_rows_are_separated_by_blank_lines():
    engine, _bus = make()
    engine.filter = "all"
    a = engine.visible()[0]
    height = len(tile(a, None))
    lines = grid(engine, TILE_WIDTH).plain.split("\n")
    assert [l.strip() for l in lines[height:height + ROW_GAP]] == [""] * ROW_GAP
    assert lines[height + ROW_GAP].strip()  # nächste Kachel beginnt mit dem Bild


def test_grid_columns_follow_width():
    engine, bus = make()
    engine.filter = "all"
    one = grid(engine, TILE_WIDTH).plain.split("\n")[0]
    three = grid(engine, 3 * TILE_WIDTH + 4).plain.split("\n")[0]
    assert len(one) <= TILE_WIDTH < len(three)
    assert f"0 von {len(engine.catalog)} erhalten" in header(engine).plain


# --------------------------------------------------------------------------- Maskottchen-Sprüche


def test_achievement_quips_are_mandatory_for_mascots():
    assert "mindestens 3" in _check_achievement_quips("Theme 'x'", None)[0]
    assert "mindestens 3" in _check_achievement_quips("Theme 'x'", ["a", "b", " "])[0]
    assert _check_achievement_quips("T", ["„{title}“!", "b", "c"]) == []
    problems = _check_achievement_quips("T", ["{name}", "[b]kaputt[/i]", "c"])
    assert any("Platzhalter" in p for p in problems) and any("Markup" in p for p in problems)


def test_all_builtin_mascots_have_achievement_quips():
    from creme.config import Config
    from creme.registry import discover

    for spec in discover(Config()).themes.values():
        if spec.mascot:
            assert len(spec.mascot.quips.get("achievement", [])) >= 3, spec.name


# --------------------------------------------------------------------------- UI


async def run_double(app, pilot):
    app.query_one("#commands").select_command("demo.double")
    await pilot.press("enter", *"21", "enter")
    await wait_idle(app, pilot)


async def test_unlock_shows_toast_trophy_and_mascot_quip(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await run_double(app, pilot)
        await pilot.pause()
        assert app.trophies.is_unlocked("erster_schritt")
        assert any("Erster Schritt" in str(n.message) for n in app._notifications)
        mascot = app.session.query_one("#mascot")
        assert "Erster Schritt" in mascot._quip or mascot.mascot.quips["achievement"]
        app.action_trophies()
        await pilot.pause()
        case = app.session.query_one(TrophyCase)
        assert "★ Erster Schritt" in str(case.query_one("#trophy-grid").render())


async def test_filter_cycles_and_shows_placeholder_for_open(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        app.trophies.unlocked.clear()  # „Willkommen“ aus der Fixture weg → leerer Zustand
        app.action_trophies()
        await pilot.pause()
        grid_widget = app.session.query_one("#trophy-grid")
        assert "Noch keine Achievements" in str(grid_widget.render())
        await pilot.press("f")
        await pilot.pause()
        assert app.trophies.filter == "all"
        await pilot.click("#trophy-head")
        await pilot.pause()
        assert app.trophies.filter == "open"
        assert "Tipp:" in str(grid_widget.render())
        assert app.trophies.stats.count("trophies.filter") == 2


async def test_events_reach_achievements_without_affecting_the_app(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()
        assert app.trophies.is_unlocked("putzteufel") is False  # Willkommenstext war da
        await pilot.press("ctrl+l")
        await pilot.pause()
        assert app.trophies.is_unlocked("putzteufel")
        for _ in range(3):
            app.action_help()
            await pilot.pause()
            app.pop_screen()
        await pilot.pause()
        assert app.trophies.is_unlocked("hilfe")
        assert app.trophies.stats.count("app.start") == 1
        assert app.trophies.stats.count("key") >= 2


async def test_broken_achievements_never_break_running_commands(make_app, monkeypatch):
    app = make_app()

    def broken(*a, **k):
        raise RuntimeError("Achievements kaputt")

    monkeypatch.setattr(app.trophies, "process", broken)
    async with app.run_test(size=(120, 40)) as pilot:
        await run_double(app, pilot)
        assert app.history[-1].status == "ok"


async def test_achievements_can_be_hidden(make_app, configure):
    configure("creme", achievements=False)
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        tabs = app.session.query_one(TabbedContent)
        assert tabs.get_tab("tab-trophies").display is False
        await run_double(app, pilot)
        await pilot.pause()
        assert app.trophies.is_unlocked("erster_schritt")  # still weitergezählt
        assert not any("Achievement" in str(n.title) for n in app._notifications)
        app.action_trophies()
        assert tabs.active != "tab-trophies"


async def test_progress_is_saved_on_exit(make_app, creme_home):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await run_double(app, pilot)
    data = json.loads((creme_home / "achievements.json").read_text(encoding="utf-8"))
    assert "erster_schritt" in data["unlocked"]
    assert data["stats"]["total"]["app.quit"] == 1


def test_mascot_dataclass_accepts_achievement_quips():
    m = Mascot(frames={"idle": ["x"]}, quips={"achievement": ["a", "b", "c"]})
    assert m.quips["achievement"][0] == "a"


async def test_celebrate_never_interrupts_work_or_special(make_app):
    from creme.ui.widgets import MascotView

    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        view = app.session.query_one(MascotView)
        view.set_state("working")
        view.celebrate("Juhu")
        assert view.state == "working"
        view.set_state("special")
        view.celebrate("Juhu")
        assert view.state == "special"
        view.set_state("sleep")
        view.celebrate("Nicht wecken")
        assert view.state == "sleep"                     # Schlaf bleibt ungestört
        view.set_state("error")
        view.celebrate("Später")
        assert view.state == "error"                     # Fehleranzeige bleibt stehen
        view.set_state("idle")                           # sobald Ruhe ist, kommt der Jubel
        assert view.state == "success" and view._quip == "Später"
        view.set_state("idle")
        view.celebrate("Juhu")
        assert view.state == "success" and view._quip == "Juhu"
        await pilot.pause()
        assert app.trophies.stats.count("mascot.state") >= 3


def test_reset_clears_unlocks_and_counters_but_keeps_runtime_info(tmp_path):
    path = tmp_path / "a.json"
    engine, bus = make(path=path)
    bus.emit("app.start", theme_count=4)
    run_end(bus)
    engine.filter = "all"
    engine.reset()
    assert engine.unlocked == {} and engine.stats.count("run.ok") == 0
    assert engine.stats.info["theme_count"] == 4 and engine.filter == "all"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["unlocked"] == {} and saved["stats"]["total"] == {}
    run_end(bus)
    assert engine.is_unlocked("erster_schritt")  # zählt danach normal weiter


async def test_reset_command_asks_first(make_app, creme_home):
    from creme.ui.dialogs import ConfirmDialog

    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await run_double(app, pilot)
        assert app.trophies.is_unlocked("erster_schritt")
        app.action_reset_achievements()
        await pilot.pause()
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("n")
        await pilot.pause()
        assert app.trophies.is_unlocked("erster_schritt")      # abgelehnt → nichts passiert
        app.action_trophies()
        app.action_reset_achievements()
        await pilot.pause()
        await pilot.press("j")
        await pilot.pause(0.2)
        assert app.trophies.unlocked == {} and app.trophies.stats.count("run.ok") == 0
        assert any("zurückgesetzt" in str(n.message) for n in app._notifications)
        assert "Noch keine Achievements" in str(app.session.query_one("#trophy-grid").render())
        saved = json.loads((creme_home / "achievements.json").read_text(encoding="utf-8"))
        assert saved["unlocked"] == {}


async def test_reset_command_is_in_the_palette(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)):
        titles = [c.title for c in app.get_system_commands(app.screen)]
        assert "Achievements zurücksetzen" in titles


async def test_achievement_toast_lasts_longer_and_has_own_style(make_app):
    from creme.app import ACHIEVEMENT_TOAST_SECONDS

    app = make_app()
    async with app.run_test(size=(120, 40), notifications=True) as pilot:
        await run_double(app, pilot)
        await pilot.pause()
        notes = list(app._notifications)
        trophy = next(n for n in notes if "Erster Schritt" in n.message)
        normal = next(n for n in notes if "erledigt" in n.message)
        assert trophy.severity == "achievement" and trophy.timeout == ACHIEVEMENT_TOAST_SECONDS
        assert trophy.timeout > normal.timeout
        toast = app.achievement_toasts()[0]
        assert toast.styles.border_top[0] == "round"   # eigener Rahmen rundherum
        assert app._toast_timer is None                 # ohne Animationen: ruhig


async def test_light_runs_around_the_toast_border_and_stops_afterwards(make_app):
    from textual.color import Color

    app = make_app(animations=True, splash=False)
    app.trophies.unlocked["schlafmuetze"] = "2026-01-01T00:00:00"
    async with app.run_test(size=(120, 40), notifications=True) as pilot:
        app._achievement_toast("Test – juhu", "★ Achievement erhalten")
        await pilot.pause()
        assert app._toast_timer is not None
        toast = app.achievement_toasts()[0]
        gold = Color.parse(app.get_css_variables()["warning"])
        leads = []
        for _ in range(4):
            app._animate_achievement_toasts()
            edges = [toast.styles.border_top, toast.styles.border_right,
                     toast.styles.border_bottom, toast.styles.border_left]
            leads.append(next(i for i, (_kind, color) in enumerate(edges) if color == gold))
        assert sorted(leads) == [0, 1, 2, 3]            # das Licht war einmal auf jeder Seite
        assert leads == sorted(leads, key=lambda i: leads.index(i))
        assert [(b - a) % 4 for a, b in zip(leads, leads[1:])] == [1, 1, 1]  # im Uhrzeigersinn
        app.clear_notifications()
        await pilot.pause()
        app._animate_achievement_toasts()
        assert app._toast_timer is None                 # kein Toast mehr → Timer aus
