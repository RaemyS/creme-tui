"""Mehrere Sessions: Ctrl+N, Tabs ab zwei Sessions, wechseln, schliessen, parallele Läufe."""

import asyncio

import pytest

from conftest import wait_idle, wait_until
from creme.ui.dialogs import ConfirmDialog
from creme.ui.sessions import MAX_SESSIONS, SessionBar, SessionTab, SessionView
from creme.updater import RESTART_CODE

SLOW = ("import asyncio\nfrom creme.api import Plugin\nplugin = Plugin('slow', 'Slow', 'Langsam.')\n"
        "@plugin.command('go', 'Lange warten', 'Wartet, bis das Signal kommt.', hotkey='f9')\n"
        "async def go(ctx):\n"
        "    ctx.info('warte …')\n"
        "    while not getattr(plugin, 'release', False):\n"
        "        await asyncio.sleep(0.02)\n"
        "    ctx.success('fertig')\n"
        "@plugin.command('quick', 'Schnell', 'Ist sofort fertig.', hotkey='f10')\n"
        "async def quick(ctx):\n    ctx.success('zack')\n")


@pytest.fixture
def slow_app(make_app, creme_home):
    (creme_home / "plugins" / "slow.py").write_text(SLOW, encoding="utf-8")
    return make_app


def _slow_plugin(app):
    return app.registry.plugins["slow"].plugin


def _tab(app, number):
    return app.query_one(f"#session-tab-{number}")


async def test_single_session_has_no_tabs(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        assert len(app.sessions()) == 1
        assert not app.query_one(SessionBar).display


async def test_ctrl_n_opens_second_session_with_tabs(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+n")
        await pilot.pause()
        sessions = app.sessions()
        assert [s.number for s in sessions] == [1, 2]
        assert app.session is sessions[1]
        assert app.query_one(SessionBar).display
        assert app.focused is sessions[1].query_one("#commands")
        assert not sessions[0].display and sessions[1].display
        labels = [str(t.query_one(".session-label").render()) for t in app.query(".session-tab")]
        assert labels == ["1 Neue Session", "2 Neue Session"]
        assert _tab(app, 2).has_class("-active")


async def test_click_on_tab_switches_and_x_closes(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+n")
        await pilot.pause()
        await pilot.click(_tab(app, 1).query_one(".session-label"))
        await pilot.pause()
        assert app.session.number == 1
        await pilot.click(_tab(app, 2).query_one(".session-close"))
        await pilot.pause(0.2)
        assert [s.number for s in app.sessions()] == [1]
        assert not app.query_one(SessionBar).display
        assert app.focused is app.session.query_one("#commands")


async def test_closing_the_active_session_shows_its_neighbour(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+n", "ctrl+n")
        await pilot.pause()
        await pilot.click(_tab(app, 2).query_one(".session-label"))
        await pilot.pause()
        await pilot.click(_tab(app, 2).query_one(".session-close"))
        await pilot.pause(0.2)
        assert [s.number for s in app.sessions()] == [1, 3]
        assert app.session.number == 3


async def test_commands_run_in_parallel_in_different_sessions(slow_app):
    app = slow_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("f9")
        await pilot.pause(0.3)
        first = app.session
        assert first.busy and first.title == "Lange warten"
        await pilot.press("ctrl+n")
        await pilot.pause()
        second = app.session
        assert second is not first and not app._busy
        await pilot.press("f10")
        await wait_idle(app, pilot)
        assert first.busy                                    # läuft weiter
        assert "zack" in "\n".join(str(p) for _k, p in second.query_one("#output")._entries)
        assert "zack" not in "\n".join(str(p) for _k, p in first.query_one("#output")._entries)
        label = str(_tab(app, 1).query_one(".session-label").render())
        assert label.startswith("1 ") and "Lange warten" in label
        _slow_plugin(app).release = True
        for _ in range(100):
            await pilot.pause(0.05)
            if not first.busy:
                break
        assert first.outcome == "ok"                         # im Hintergrund fertig → ✔ im Tab
        assert "1 ✔ Lange warten" == str(_tab(app, 1).query_one(".session-label").render())
        await wait_until(pilot, lambda: any("Session 1: Lange warten" in n.message for n in app._notifications),
                         what="Meldung zu Session 1")
        assert [r.title for r in app.history] == ["Schnell", "Lange warten"]
        await pilot.click(_tab(app, 1).query_one(".session-label"))
        await pilot.pause()
        assert first.outcome is None                         # gesehen → Markierung weg
        assert "Lange warten" in str(app.query_one("#status").render())


async def test_same_session_still_refuses_a_second_command(slow_app):
    app = slow_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("f9")
        await pilot.pause(0.3)
        await pilot.press("f10")
        await pilot.pause()
        assert any("Ctrl+N" in n.message for n in app._notifications)
        _slow_plugin(app).release = True
        await wait_idle(app, pilot)


@pytest.mark.parametrize("answer,closed", [("n", False), ("y", True)])
async def test_closing_a_busy_session_asks_first(slow_app, answer, closed):
    app = slow_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("f9")
        await pilot.pause(0.3)
        await pilot.press("ctrl+n")
        await pilot.pause()
        await pilot.click(_tab(app, 1).query_one(".session-close"))
        await pilot.pause()
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press(answer)
        await pilot.pause(0.5)
        assert ([s.number for s in app.sessions()] == [2]) is closed
        if closed:
            assert [r.status for r in app.history] == ["cancelled"]
            assert not any("Interner Fehler" in n.message for n in app._notifications)
        else:
            _slow_plugin(app).release = True
            await pilot.pause(0.3)


async def test_last_session_cannot_be_closed(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        app.action_close_session()
        await pilot.pause()
        assert len(app.sessions()) == 1
        assert any("letzte Session" in n.message for n in app._notifications)


async def test_session_limit(make_app):
    app = make_app()
    async with app.run_test(size=(140, 36)) as pilot:
        for _ in range(MAX_SESSIONS):
            await app.action_new_session()
        await pilot.pause()
        assert len(app.sessions()) == MAX_SESSIONS
        assert any(f"Höchstens {MAX_SESSIONS}" in n.message for n in app._notifications)


async def test_palette_offers_session_commands(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        titles = [c.title for c in app.get_system_commands(app.screen)]
        assert "Neue Session" in titles and "Session schliessen" not in titles
        await pilot.press("ctrl+n")
        await wait_until(pilot, lambda: app.session.number == 2, what="Neue Session aktiv")
        titles = [c.title for c in app.get_system_commands(app.screen)]
        assert {"Nächste Session", "Session schliessen"} <= set(titles)
        await app.action_next_session()
        assert app.session.number == 1
        app.action_close_session()
        await wait_until(pilot, lambda: len(app.sessions()) == 1, what="Session geschlossen")
        assert [s.number for s in app.sessions()] == [2]


async def test_history_and_theme_change_reach_all_sessions(slow_app):
    app = slow_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+n")
        await pilot.pause()
        await pilot.press("f10")
        await wait_idle(app, pilot)
        for s in app.sessions():
            assert s.query_one("#history").row_count == 1
        app.apply_theme("kiesel")
        await pilot.pause()
        assert all(s.mascot is app.registry.themes["kiesel"].mascot for s in app.sessions())


def test_session_label():
    s = SessionView(4, None, animations=False)
    assert s.label(2) == "2 Neue Session"
    s.title = "Ein sehr, sehr langer Befehlstitel"
    assert s.label(2).endswith("…") and len(s.label(2)) <= 2 + 20
    s.busy = True
    assert s.label(1).startswith("1 … ")
    s.busy, s.outcome = False, "error"
    assert s.label(1).startswith("1 ✖ ")
    s.animations, s.busy = True, True
    assert s.label(1, tick=3)[2] == "⠸"


async def test_ctrl_arrows_switch_sessions_with_wraparound(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+right")                      # nur eine Session: nichts passiert
        await pilot.pause()
        assert app.session.number == 1
        await pilot.press("ctrl+n", "ctrl+n")
        await pilot.pause()
        assert app.session.number == 3
        await pilot.press("ctrl+left")
        await pilot.pause()
        assert app.session.number == 2
        assert app.query_one("#session-tab-2").has_class("-active")
        await pilot.press("ctrl+left", "ctrl+left")          # 1 → wieder ans Ende
        await pilot.pause()
        assert app.session.number == 3
        await pilot.press("ctrl+right")                      # 3 → wieder an den Anfang
        await pilot.pause()
        assert app.session.number == 1
        assert app.focused is app.session.query_one("#commands")


async def test_ctrl_arrows_do_not_switch_behind_a_dialog(make_app):
    from creme.ui.dialogs import ParamDialog
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.press("ctrl+n")
        await pilot.pause()
        app.session.query_one("#commands").select_command("demo.double")
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, ParamDialog)
        await pilot.press(*"12", "ctrl+left")
        await pilot.pause()
        assert app.session.number == 2
        assert isinstance(app.screen, ParamDialog)
        await pilot.press("escape")


async def test_restart_command_exits_with_restart_code(make_app):
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        app.request_run("system.restart")
        await wait_until(pilot, lambda: app.return_code is not None, what="Neustart")
    assert app.return_code == RESTART_CODE


@pytest.mark.parametrize("answer, restarted", [("n", False), ("j", True)])
async def test_restart_asks_when_another_session_is_busy(slow_app, answer, restarted):
    app = slow_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        app.request_run("slow.go")
        await pilot.press("ctrl+n")
        await pilot.pause()
        app.request_run("system.restart")
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Rückfrage")
        assert app.return_code is None
        await pilot.press(answer)
        if restarted:
            await wait_until(pilot, lambda: app.return_code is not None, what="Neustart")
        else:
            await wait_until(pilot, lambda: not app.sessions()[1].busy, what="Ende des Befehls")
            assert app.return_code is None and app.sessions()[0].busy
            _slow_plugin(app).release = True
            await wait_until(pilot, lambda: not app.sessions()[0].busy, what="Ende von slow")
    assert app.return_code == (RESTART_CODE if restarted else None)


async def test_concurrent_updates_never_create_a_tab_twice(make_app):
    """Starten zwei Läufe gleichzeitig, passen beide die Tab-Leiste an (DuplicateIds)."""
    app = make_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await app._open_session()
        await app._open_session()
        await asyncio.gather(*(app._sync_session_bar() for _ in range(3)))
        await pilot.pause()
        assert [t.number for t in app.query(SessionTab)] == [s.number for s in app.sessions()]
