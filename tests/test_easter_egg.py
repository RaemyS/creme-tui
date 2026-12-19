"""Easter Egg: 5 schnelle Klicks aufs Maskottchen erzwingen den Spezialauftritt."""

from creme.ui.clicks import ClickCounter


def test_click_counter():
    c = ClickCounter(count=5, gap=0.8)
    assert [c.feed(t * 0.3) for t in range(5)] == [False, False, False, False, True]
    assert not c.feed(1.6)                  # zählt danach von vorn
    c.reset()
    clicks = [0.0, 0.5, 1.0, 2.5, 3.0, 3.5, 4.0]  # Pause > gap nach dem 3. Klick
    assert not any(c.feed(t) for t in clicks)
    assert c.feed(4.5)                      # 5. Klick der neuen Serie


async def _click(pilot, view, clock, times, step=0.3):
    for _ in range(times):
        clock[0] += step
        await pilot.click("#mascot")
    await pilot.pause()


async def test_five_clicks_force_special_for_normal_duration(make_app):
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("faultier"); await pilot.pause()
        app.trophies.unlocked["hallo_hallo"] = "2026-01-01T00:00:00"  # sonst jubelt es danach
        view = app.query_one(MascotView)
        clock = [100.0]
        view._clock = lambda: clock[0]
        await _click(pilot, view, clock, 4)
        assert view.state == "idle"                       # 4 Klicks reichen nicht
        await _click(pilot, view, clock, 1)
        assert view.state == "special" and "Mojito" in str(view.render())
        special = view.mascot.special
        assert view.special_duration() == len(special.frames) * special.repeats * special.interval
        await pilot.pause(view.special_duration() + 0.3)  # ohne Animationen per Timer
        assert view.state == "idle"


async def test_slow_clicks_and_busy_do_not_trigger(make_app):
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        view = app.query_one(MascotView)
        clock = [100.0]
        view._clock = lambda: clock[0]
        await _click(pilot, view, clock, 6, step=1.0)     # zu langsam
        assert view.state == "idle"
        app._busy = True                                  # während ein Befehl läuft: nie
        await _click(pilot, view, clock, 5)
        assert view.state == "idle"
        app._busy = False
        await _click(pilot, view, clock, 5)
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
