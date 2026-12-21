"""Visuelle Regressionstests (SVG-Snapshots). Bei gewollten UI-Änderungen aktualisieren mit:

    uv run pytest tests/test_snapshots.py --snapshot-update

Die Abweichungen zeigt pytest als HTML-Report (snapshot_report.html).
"""

import pytest

from conftest import wait_until

SIZE = (110, 36)


def quiet(app):
    """Alle Achievements als erhalten markieren: Diese Snapshots zeigen Themes und Layout,
    keine Achievement-Meldungen (die zeigen test_result_output und test_trophies_*)."""
    for aid in app.trophies.catalog:
        app.trophies.unlocked.setdefault(aid, "2026-01-01T00:00:00")
    return app


def test_main_screen(snap_compare, make_app):
    assert snap_compare(make_app(), terminal_size=SIZE)


def test_main_screen_light(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.apply_theme("faultier-hell")
        await pilot.pause()
    assert snap_compare(quiet(make_app()), terminal_size=SIZE, run_before=run_before)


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
        # „Zeitreisender“ hängt an der gemessenen Laufzeit → vorab als erhalten markieren (deterministisch)
        for aid in ("zeitreisender", "eigenbau"):  # Laufzeit-abhängig bzw. Demo ist ein Eigenbau-Plugin
            pilot.app.trophies.unlocked[aid] = "2026-01-01T00:00:00"
        pilot.app.query_one("#commands").select_command("demo.double")
        await pilot.press("enter")
        await wait_until(pilot, lambda: bool(pilot.app.screen.query("#p-zahl:focus")), what="Dialog")
        await pilot.press(*"21", "enter")
        for _ in range(40):
            await pilot.pause(0.05)
            if not pilot.app._busy:
                break
        pilot.app.query_one("#commands").focus()
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=SIZE, run_before=run_before)


def test_appearance_settings_dialog(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.action_appearance()
        await pilot.pause(0.3)
    assert snap_compare(make_app(), terminal_size=(110, 44), run_before=run_before)


def test_notification_settings_dialog(snap_compare, make_app):
    async def run_before(pilot):
        app = pilot.app
        app.registry.store.set("creme.notifications", {
            "demo.double": {"on": ["ok", "warn", "error"], "sticky": True},
            "system.logs": {"on": ["error"], "sticky": False}})
        app.action_notification_settings()
        await pilot.pause(0.3)
    assert snap_compare(quiet(make_app()), terminal_size=(110, 44), run_before=run_before)


@pytest.mark.parametrize("phase", ["post", "logo"])
def test_splash(snap_compare, make_app, phase):
    """Startbildschirm: Startprotokoll und Logo mit halbvollem Ladebalken."""
    async def run_before(pilot):
        boot = pilot.app.screen
        boot.stop_timer()
        if phase == "post":
            boot.show_step(boot.post_end - 1)
        else:
            boot.show_step(boot.post_end + splash.REVEAL + splash.LOAD // 2)
        await pilot.pause()
    from creme.ui import splash
    assert snap_compare(make_app(splash=True), terminal_size=SIZE, run_before=run_before)


def test_two_sessions_with_tabs(snap_compare, make_app):
    """Ab zwei Sessions erscheinen Tabs zwischen Titelleiste und Panels."""
    async def run_before(pilot):
        await pilot.press("ctrl+n")
        await pilot.pause()
        pilot.app.sessions()[0].title = "Notes holen"
        pilot.app.sessions()[0].outcome = "ok"
        pilot.app.query_one("#session-bar").relabel()
        await pilot.pause()
    assert snap_compare(quiet(make_app()), terminal_size=SIZE, run_before=run_before)


def test_trophies_tab(snap_compare, make_app):
    """Tab „Achievements“: erhaltene mit Bild und Spruch, Filter „Alle“ zeigt Platzhalter und Tipps."""
    async def run_before(pilot):
        app = pilot.app
        for aid in ("erster_schritt", "putzteufel", "weltenbummler"):
            app.trophies.unlocked[aid] = "2026-01-02T09:00:00"
        app.trophies.filter = "all"
        app.action_trophies()
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=(110, 44), run_before=run_before)


def test_trophies_tab_light(snap_compare, make_app):
    async def run_before(pilot):
        app = pilot.app
        app.apply_theme("faultier-hell")
        app.trophies.unlocked["gluecksstraehne"] = "2026-01-02T09:00:00"
        app.trophies.filter = "all"
        app.action_trophies()
        await pilot.pause()
    assert snap_compare(make_app(), terminal_size=(110, 44), run_before=run_before)


def _with_triggers(app):
    from creme.schedule import EXIT, Trigger

    app.triggers.put(Trigger("demo.double", cron="*/30 * * * *", params={"zahl": 21}, id="1"))
    app.triggers.put(Trigger("demo.double", cron="0 8 * * 1-5", enabled=False, id="2"))
    app.triggers.put(Trigger("system.logs", kind=EXIT, id="3"))
    return quiet(app)


def test_trigger_tab(snap_compare, make_app):
    async def run_before(pilot):
        pilot.app.animation_level = "none"  # Unterstrich der Tabs springt statt zu gleiten
        pilot.app.query_one("#commands").select_command("demo.double")
        await pilot.pause()
        pilot.app.action_triggers()
        # Unter Last ging das F verloren, bevor der Tab den Fokus hatte: auf Fokus und Ergebnis warten
        from creme.ui.triggers import TriggerPanel
        panel = pilot.app.query_one(TriggerPanel)
        await wait_until(pilot, lambda: panel.has_focus_within, what="Fokus im Trigger-Tab")
        await pilot.press("f")
        await wait_until(pilot, lambda: panel.all_commands and panel.query_one("#trigger-table").row_count == 3,
                         what="alle Trigger angezeigt")
        # Der Knopf wechselt die Beschriftung und wird erst einen Layout-Durchgang später breiter
        button = panel.query_one("#trigger-all")
        await wait_until(pilot, lambda: button.content_size.width >= len(str(button.label)),
                         what="Knopf in voller Breite")
        await pilot.pause(0.3)
    assert snap_compare(_with_triggers(make_app()), terminal_size=(120, 40), run_before=run_before)


def test_notifications_tab(snap_compare, make_app):
    async def run_before(pilot):
        app = pilot.app
        app.animation_level = "none"
        app.registry.store.set("creme.notifications", {
            "demo.double": {"on": ["warn", "error"], "sticky": True}, "system.logs": {"on": ["ok", "warn", "error"]}})
        app.query_one("#commands").select_command("demo.double")
        await pilot.pause()
        app.action_notifications()
        await pilot.pause(0.3)
    assert snap_compare(_with_triggers(make_app()), terminal_size=(120, 40), run_before=run_before)


def test_trigger_dialog(snap_compare, make_app):
    from datetime import datetime

    from creme.schedule import Trigger
    from creme.ui.triggers import TriggerDialog

    async def run_before(pilot):
        pilot.app.push_screen(TriggerDialog("Zahl verdoppeln", Trigger("demo.double", cron="*/30 * * * *"),
                                            now=lambda: datetime(2026, 1, 2, 9, 30), has_params=True))
        await pilot.pause(0.2)
    assert snap_compare(quiet(make_app()), terminal_size=(110, 44), run_before=run_before)
