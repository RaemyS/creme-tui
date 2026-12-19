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
    async def run_before(pilot):
        pilot.app.query_one("#commands").select_command("demo.double")
        await pilot.press("enter")
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)


def test_result_output(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.query_one("#commands").select_command("demo.double")
        await pilot.press("enter", *"21", "enter")
        for _ in range(40):
            await pilot.pause(0.05)
            if not pilot.app._busy:
                break
        pilot.app.query_one("#commands").focus()
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)


import pytest  # noqa: E402


@pytest.mark.parametrize("theme", ["spaghetti", "spaghetti-hell", "teekanne", "teekanne-hell",
                                   "einhorn", "einhorn-hell", "island", "island-hell",
                                   "australien", "australien-hell", "neuseeland", "neuseeland-hell",
                                   "thisisfine", "thisisfine-hell",
                                   "schottland", "schottland-hell", "lappland", "lappland-hell",
                                   "malediven", "malediven-hell", "norwegen", "norwegen-hell",
                                   "palast", "palast-hell"])
def test_theme_variants(snap_compare, make_app, theme):
    """Jedes Theme in beiden Varianten (dunkel/hell) inkl. Maskottchen."""
    async def run_before(pilot):
        pilot.app.apply_theme(theme)
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)


def test_appearance_settings_dialog(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.action_appearance()
        await pilot.pause(0.3)
    assert snap_compare(make_app(), terminal_size=(110, 44), run_before=run_before)
