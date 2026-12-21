"""Titel des Terminal-Tabs samt Anzeige für laufende Aktionen."""

import pytest

from conftest import wait_until
from creme import terminal_title as tt
from creme.terminal_title import TerminalTitle

WT = {"WT_SESSION": "abc"}


@pytest.mark.parametrize("env, ring", [
    (WT, True), ({}, False), ({"TERM_PROGRAM": "ghostty"}, False),
    ({**WT, "TERM_PROGRAM": "vscode"}, False), ({**WT, "TMUX": "/tmp/x"}, False)])
def test_ring_only_in_windows_terminal(env, ring):
    assert tt.has_ring(env) is ring


def test_windows_terminal_uses_ring_and_restores_title(monkeypatch):
    monkeypatch.setattr(tt, "console_title", lambda: "PowerShell\x07 7")
    sent = []
    title = TerminalTitle(sent.append, WT)
    title.show(True)  # noch nicht aktiv
    title.start()
    for running in (False, True, True, False, True):
        title.show(running)
    title.stop()
    title.stop()
    title.show(True)
    assert sent == ["\x1b]0;cremetui\x07", tt.RING_ON, tt.RING_OFF, tt.RING_ON,
                    tt.RING_OFF + "\x1b]0;PowerShell 7\x07"]


def test_other_terminals_get_a_mark_and_title_stack(monkeypatch):
    monkeypatch.setattr(tt, "console_title", lambda: None)
    sent = []
    title = TerminalTitle(sent.append, {})
    title.start()
    title.show(True)
    title.show(False)
    title.stop()
    assert sent == [tt.PUSH_TITLE + "\x1b]0;cremetui\x07", "\x1b]0;● cremetui\x07", "\x1b]0;cremetui\x07",
                    tt.POP_TITLE]


def test_console_title_outside_windows(monkeypatch):
    monkeypatch.setattr(tt.sys, "platform", "linux")
    assert tt.console_title() is None


SLOW = """
import asyncio
from creme.api import Plugin
plugin = Plugin('slow', 'Slow', 'Langsam.')
@plugin.command('go', 'Lange warten', 'Wartet, bis das Signal kommt.')
async def go(ctx):
    while not getattr(plugin, 'release', False):
        await asyncio.sleep(0.02)
"""


@pytest.mark.parametrize("end", ["fertig", "schliessen", "beenden"])
async def test_app_shows_running_commands(make_app, creme_home, monkeypatch, end):
    (creme_home / "plugins" / "slow.py").write_text(SLOW, encoding="utf-8")
    monkeypatch.setattr(tt, "console_title", lambda: "vorher")
    monkeypatch.setattr(tt, "has_ring", lambda env: False)
    sent = []
    app = make_app()
    monkeypatch.setattr(app, "_write_terminal", sent.append)
    async with app.run_test(size=(110, 36)) as pilot:
        assert sent == ["\x1b]0;cremetui\x07"]
        await app.action_new_session()
        busy = app.session
        app.request_run("slow.go")
        await wait_until(pilot, lambda: sent[-1] == "\x1b]0;● cremetui\x07")
        await app.action_previous_session()  # läuft im Hintergrund: Anzeige bleibt
        await pilot.pause()
        assert len(sent) == 2
        if end == "fertig":
            app.registry.plugins["slow"].plugin.release = True
        elif end == "schliessen":
            app.action_close_session(busy.number)
            await wait_until(pilot, lambda: len(app.screen_stack) == 2)
            await pilot.click("#yes")
        if end != "beenden":
            await wait_until(pilot, lambda: sent[-1] == "\x1b]0;cremetui\x07")
    assert sent[-1] == "\x1b]0;vorher\x07"


async def test_broken_terminal_never_stops_the_app(make_app, monkeypatch):
    app = make_app()

    def broken(_data):
        raise OSError("weg")
    monkeypatch.setattr(app, "_write_terminal", broken)
    async with app.run_test() as pilot:
        await pilot.pause()
    assert app.return_code == 0 or app.return_code is None
