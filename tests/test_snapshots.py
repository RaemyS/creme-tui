"""Visuelle Regressionstests (SVG-Snapshots). Bei gewollten UI-Änderungen aktualisieren mit:

    uv run pytest tests/test_snapshots.py --snapshot-update

Die Abweichungen zeigt pytest als HTML-Report (snapshot_report.html).
"""

SIZE = (110, 36)


def test_main_screen(snap_compare, make_app):
    assert snap_compare(make_app(), terminal_size=SIZE)


def test_main_screen_light(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.apply_theme("faultier-hell")
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)


def test_first_run_settings_dialog(snap_compare, make_app):
    assert snap_compare(make_app(), terminal_size=(110, 44), press=["f5"])


def test_param_dialog(snap_compare, make_app):
    assert snap_compare(make_app(), terminal_size=SIZE, press=["enter"])


def test_result_output(snap_compare, make_app):
    async def run_before(pilot):
        await pilot.press("enter", *"1013", "enter")
        for _ in range(40):
            await pilot.pause(0.05)
            if not pilot.app._busy:
                break
        pilot.app.query_one("#commands").focus()
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)
