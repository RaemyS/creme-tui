"""Easter Egg: Ctrl ≥ 5 s halten erzwingt den Spezialauftritt des Maskottchens."""

from creme.ui.hold import HoldDetector


def test_hold_detector_fires_once_per_hold():
    d = HoldDetector(threshold=5.0, gap=0.7)
    t = 0.0
    fired = []
    while t <= 8.0:                      # 8 s halten, Wiederholung alle 33 ms
        fired.append(d.feed(t))
        t += 0.033
    assert sum(fired) == 1
    first = fired.index(True) * 0.033
    assert 5.0 <= first < 5.1


def test_hold_detector_resets_on_release_and_other_keys():
    d = HoldDetector(threshold=5.0, gap=0.7)
    for i in range(140):                 # 4,6 s …
        assert not d.feed(i * 0.033)
    assert not d.feed(4.6 + 1.0)         # … dann losgelassen (Lücke > gap) → neu zählen
    assert not d.feed(4.6 + 1.0 + 4.9)
    d.reset()                            # andere Taste (z.B. Ctrl+P)
    assert not d.feed(20.0)
    # nach dem Loslassen kann es erneut auslösen
    d2 = HoldDetector(threshold=1.0, gap=0.5)
    assert [d2.feed(x / 10) for x in range(0, 12, 2)][-1] is True
    assert d2.feed(5.0) is False and d2.feed(5.4) is False
    assert any(d2.feed(5.4 + x / 10) for x in range(1, 12))


async def _hold_ctrl(app, pilot, clock, seconds, step=0.25):
    t = 0.0
    while t <= seconds:
        clock[0] = 1000.0 + t
        await pilot.press("ctrl+@")
        t += step


async def test_holding_ctrl_forces_special_for_normal_duration(make_app, monkeypatch):
    from creme.ui.widgets import MascotView
    clock = [1000.0]
    app = make_app()
    app._clock = lambda: clock[0]
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("teekanne"); await pilot.pause()
        view = app.query_one(MascotView)
        await _hold_ctrl(app, pilot, clock, 4.8)
        assert view.state == "idle"                       # noch nicht lange genug
        await _hold_ctrl(app, pilot, clock, 5.2)
        assert view.state == "special" and "418" in str(view.render())
        # Dauer wie beim zufälligen Auftritt (ohne Animationen per Timer)
        special = view.mascot.special
        assert view.special_duration() == len(special.frames) * special.repeats * special.interval
        await pilot.pause(view.special_duration() + 0.3)
        assert view.state == "idle"


async def test_ctrl_combo_resets_hold_and_busy_blocks(make_app, monkeypatch):
    from creme.ui.widgets import MascotView
    clock = [1000.0]
    app = make_app()
    app._clock = lambda: clock[0]
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        view = app.query_one(MascotView)
        await _hold_ctrl(app, pilot, clock, 3.0)
        await pilot.press("ctrl+l")                       # echte Kombination → Zählung neu
        clock[0] += 0.01
        for i in range(10):                               # weitere 2,5 s – zusammen < 5 s am Stück
            clock[0] += 0.25
            await pilot.press("ctrl+@")
        assert view.state == "idle"
        app._busy = True                                  # während ein Befehl läuft: nie
        app._force_special()
        assert view.state == "idle"
        app._busy = False
        app._force_special()
        assert view.state == "special"


async def test_play_special_force_rules(make_app):
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        view = app.query_one(MascotView)
        view.set_state("sleep")
        assert not view.play_special()                    # zufällig: nur aus idle
        assert view.play_special(force=True)              # Easter Egg: auch aus dem Schlaf
        view.set_state("working")
        assert not view.play_special(force=True)          # nie mitten in der Arbeit
