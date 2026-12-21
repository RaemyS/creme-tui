"""System-Benachrichtigungen: Regeln, Meldungstext, Windows/Linux-Aufruf, Dialog und App-Ablauf."""

import subprocess
from datetime import datetime
from xml.etree import ElementTree

import pytest

from conftest import wait_until
from creme import notifications as n
from creme.notifications import OFF, Rule
from creme.runner import OutputLine, RunRecord
from creme.api import Plugin
from creme.testing import check_plugin, run_command
from creme.ui.notify import COL_PLUGIN, COL_STICKY, NotifyDialog, NotifyPanel, NotifyTable, describe_rule

ALL = frozenset(n.EVENTS)
PLUGIN = """
import asyncio
from creme.api import CommandError, Plugin
plugin = Plugin('sig', 'Signal', 'Endet auf Wunsch verschieden.')
@plugin.command('ok', 'Klappt', 'Läuft ohne Probleme durch.')
async def ok(ctx):
    ctx.success('gut')
@plugin.command('warn', 'Warnt', 'Läuft mit einer Warnung durch.')
async def warn(ctx):
    ctx.warn('Platte <fast> voll')
@plugin.command('error', 'Scheitert', 'Bricht mit einem Fehler ab.')
async def error(ctx):
    raise CommandError('kaputt & hin')
@plugin.command('wait', 'Wartet', 'Wartet, bis man abbricht.')
async def wait(ctx):
    await asyncio.sleep(60)
@plugin.command('prs', 'PRs prüfen', 'Sucht neue Pull Requests.', notifies='Neue PRs mit dir als Reviewer')
async def prs(ctx):
    shown = await ctx.notify('#42 Login <reparieren>', 'Neuer PR', kind='warn')
    ctx.out(f'angezeigt: {shown}')
"""


def record(status="ok", levels=(), message=""):
    return RunRecord("1", "sig.x", "Titel", {}, datetime(2026, 1, 1), status, message, 1.5,
                     [OutputLine(level, f"{level}-Text") for level in levels])


# --------------------------------------------------------------------------- Regeln


def test_rules_roundtrip_and_only_changes_are_stored():
    rules = {"a.b": Rule(ALL, True), "a.c": OFF, "a.d": Rule(frozenset({"error"}))}
    stored = n.dump_rules(rules)
    assert stored == {"a.b": {"on": ["ok", "warn", "error"], "sticky": True},
                      "a.d": {"on": ["error"], "sticky": False}}
    assert n.load_rules(stored) == {"a.b": rules["a.b"], "a.d": rules["a.d"]}


def test_broken_rules_count_as_off():
    assert n.load_rules(None) == {}
    assert n.load_rules({"a": 1, "b": {"on": "ok"}, "c": {"on": ["quatsch", 3]}, "d": {"sticky": "ja"}}) == {}


@pytest.mark.parametrize("rec, expected", [
    (record(), "ok"),
    (record(levels=["err", "out"]), "ok"),  # stderr allein ist kein Fehler
    (record(levels=["warn"]), "warn"),
    (record(levels=["warn", "error"]), "error"),
    (record("error"), "error"),
    (record("cancelled", ["warn"]), None),
])
def test_outcome(rec, expected):
    assert n.outcome(rec) == expected


def test_message():
    assert n.message_for(record(), "ok", "Signal") == ("✔ Titel", "Signal · Erledigt (1.5s)")
    assert n.message_for(record(levels=["warn"]), "warn", "Signal")[1].endswith("\nwarn-Text")
    assert n.message_for(record("error", message="weg"), "error", "Signal")[1].endswith("\nweg")
    assert n.message_for(record(levels=["error"]), "error", "Signal")[1].endswith("\nerror-Text")


# --------------------------------------------------------------------------- Betriebssysteme


def test_windows_toast(monkeypatch, system_notifications):
    monkeypatch.setattr(n.sys, "platform", "win32")
    n.send("<b> & 'x'; exit", "a\x00b\x1b", "ok", sticky=False)
    n.send("t", "b", "error", sticky=True)
    (args, env), (_, sticky_env) = system_notifications
    assert args[0].endswith("powershell.exe") and args[-1] == n.TOAST_SCRIPT  # Text wird nie zu Code
    toast = ElementTree.fromstring(env["CREME_TOAST_XML"])
    assert [t.text for t in toast.iter("text")] == ["<b> & 'x'; exit", "ab"]
    assert toast.get("scenario") is None and toast.find("actions") is None and env["CREME_TOAST_STICKY"] == "0"
    toast = ElementTree.fromstring(sticky_env["CREME_TOAST_XML"])
    assert toast.get("scenario") == "reminder" and toast.find("actions/action") is not None


def test_linux_notify_send(monkeypatch, system_notifications):
    monkeypatch.setattr(n.sys, "platform", "linux")
    monkeypatch.setattr(n.shutil, "which", lambda exe: f"/usr/bin/{exe}")
    n.send("-t", "a <b>", "warn", sticky=False)
    n.send("t", "b", "error", sticky=True)
    short, sticky = (args for args, _env in system_notifications)
    assert short[-3:] == ["--", "-t", "a &lt;b&gt;"]
    assert "--urgency=normal" in short and "--icon=dialog-warning" in short
    assert "--urgency=critical" in sticky and "--expire-time=0" in sticky


def test_unsupported_or_missing_program(monkeypatch):
    monkeypatch.setattr(n.sys, "platform", "linux")
    monkeypatch.setattr(n.shutil, "which", lambda exe: None)
    assert "libnotify" in n.try_send("t", "b")
    monkeypatch.setattr(n.sys, "platform", "darwin")
    assert "nur unter Windows und Linux" in n.try_send("t", "b")


@pytest.mark.parametrize("result, expected", [
    ((0, ""), None),
    ((n.EXIT_DISABLED, ""), "In Windows ausgeschaltet"),
    ((1, "Zeile 1\nZeile 2"), "Zeile 1"),
    ((1, ""), "Exit-Code 1"),
    (OSError("weg"), "nicht gestartet"),
    (subprocess.TimeoutExpired("x", 1), "nicht rechtzeitig"),
    (RuntimeError("bum"), "RuntimeError: bum"),
])
def test_send_results(monkeypatch, result, expected):
    def run(args, env):
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(n.sys, "platform", "win32")
    monkeypatch.setattr(n, "_run", run)
    error = n.try_send("t", "b")
    assert error is None if expected is None else expected in error


def test_long_text_is_shortened():
    assert len(n._clean("x" * 1000)) == n.MAX_TEXT


# --------------------------------------------------------------------------- App


@pytest.fixture
def sig_app(make_app, creme_home):
    (creme_home / "plugins" / "sig.py").write_text(PLUGIN, encoding="utf-8")
    return make_app


async def run(app, pilot, command):
    app.request_run(command)
    await wait_until(pilot, lambda: not app._busy, what=command)


async def test_default_is_silent(sig_app, system_notifications):
    app = sig_app()
    async with app.run_test() as pilot:
        for command in ("sig.ok", "sig.warn", "sig.error"):
            await run(app, pilot, command)
        await pilot.pause(0.1)
    assert system_notifications == []


async def test_only_selected_outcomes_notify(sig_app, monkeypatch):
    sent = []
    monkeypatch.setattr(n, "try_send", lambda *a: sent.append(a))
    app = sig_app()
    async with app.run_test() as pilot:
        app.registry.store.set(n.NOTIFY_ID, {
            "sig.ok": {"on": ["error"]}, "sig.warn": {"on": ["warn"], "sticky": True},
            "sig.error": {"on": ["ok", "error"]}, "sig.wait": {"on": ["ok", "warn", "error"]}})
        for command in ("sig.ok", "sig.warn", "sig.error"):
            await run(app, pilot, command)
        app.request_run("sig.wait")
        await pilot.pause(0.1)
        app.action_cancel_run()
        await wait_until(pilot, lambda: not app._busy)
        await pilot.pause(0.1)
    assert len(sent) == 2
    title, body, kind, sticky = next(s for s in sent if s[2] == "warn")
    assert (title, sticky) == ("▲ Warnt", True) and "Platte <fast> voll" in body
    title, body, kind, sticky = next(s for s in sent if s[2] == "error")
    assert (title, sticky) == ("✖ Scheitert", False) and "kaputt & hin" in body


async def test_notification_is_sent_before_restart(make_app, monkeypatch):
    sent = []
    monkeypatch.setattr(n, "try_send", lambda *a: sent.append(a[0]))
    app = make_app()
    async with app.run_test() as pilot:
        app.registry.store.set(n.NOTIFY_ID, {"system.restart": {"on": ["ok"]}})
        app.request_run("system.restart")
        await wait_until(pilot, lambda: app.return_code is not None)
        await wait_until(pilot, lambda: sent)
    assert sent == ["✔ cremetui neu starten"]


async def test_failure_is_reported_once(sig_app, monkeypatch):
    monkeypatch.setattr(n, "try_send", lambda *a: "geht nicht")
    app = sig_app()
    async with app.run_test() as pilot:
        app.registry.store.set(n.NOTIFY_ID, {"sig.ok": {"on": ["ok"]}})
        await run(app, pilot, "sig.ok")
        await wait_until(pilot, lambda: app._notify_failed)
        await run(app, pilot, "sig.ok")
        await pilot.pause(0.1)
        assert sum(t.message == "geht nicht" for t in app._notifications) == 1


# --------------------------------------------------------------------------- Dialog


async def open_dialog(app, pilot):
    app.action_notification_settings()
    await wait_until(pilot, lambda: isinstance(app.screen, NotifyDialog) and bool(app.screen.query(NotifyTable)))
    await pilot.pause()
    return app.screen


def hint(dlg):
    return str(dlg.query_one("#notify-hint").render())


async def test_dialog_keyboard_saves_and_keeps_unknown_rules(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        gone = {"on": ["ok"], "sticky": False}
        app.registry.store.set(n.NOTIFY_ID, {"weg.x": gone})
        app._q("#commands").select_command("sig.ok")
        dlg = await open_dialog(app, pilot)
        assert set(dlg.rules.values()) == {OFF}
        # Erfolg an, Fehler an, bleibend
        await pilot.press("space", "right", "right", "enter", *["right"] * 3, "space")
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.screen is not dlg)
        await pilot.pause()
        assert app.registry.store.get(n.NOTIFY_ID) == {
            "weg.x": gone, "sig.ok": {"on": ["ok", "error"], "sticky": True}}


async def test_dialog_plugin_row_all_off_and_cancel(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        dlg = await open_dialog(app, pilot)
        head = next(i for i, r in enumerate(dlg.rows) if r[0].endswith("Signal"))
        ids = dlg.rows[head][1]
        dlg.toggle(head + 1, 1)
        dlg.toggle(head + 1, COL_STICKY)
        cells = [c.plain for c in dlg._cells(dlg.rows[head])]
        assert cells[1] == "–" and cells[COL_STICKY] == "gemischt"
        dlg.toggle(head, 4)  # teilweise an → alles an
        assert all(dlg.rules[i].on == ALL for i in ids)
        dlg.toggle(head, 0)  # alles an → alles aus
        assert not any(dlg.rules[i].on for i in ids)
        dlg.toggle(head, COL_STICKY)
        assert all(dlg.rules[i].sticky for i in ids)
        await pilot.click("#all-off")
        assert set(dlg.rules.values()) == {OFF}
        dlg.toggle(head, 4)
        await pilot.press("escape")
        await pilot.pause()
        assert app.registry.store.get(n.NOTIFY_ID) is None


async def test_dialog_mouse_click_toggles(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        dlg = await open_dialog(app, pilot)
        await pilot.click(NotifyTable, offset=(35, 3))  # Spalte „Erfolg“, zweiter Befehl (nicht markiert)
        await pilot.pause()
        assert [i for i, r in dlg.rules.items() if r != OFF] == dlg.rows[2][1]
        assert dlg.rules[dlg.rows[2][1][0]].on == {"ok"}


async def test_dialog_test_button(sig_app, monkeypatch):
    sent = []

    def fake(*args):
        sent.append(args)
        return "[kaputt" if len(sent) > 1 else None
    monkeypatch.setattr(n, "try_send", fake)
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        dlg = await open_dialog(app, pilot)
        await pilot.press("t")
        await wait_until(pilot, lambda: "gesendet (kurz)" in hint(dlg))
        dlg.toggle(dlg.query_one(NotifyTable).cursor_row, COL_STICKY)
        await pilot.click("#test")
        await wait_until(pilot, lambda: "[kaputt" in hint(dlg))
    assert [s[3] for s in sent] == [False, True]


async def test_save_error_is_reported(sig_app, monkeypatch):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        await open_dialog(app, pilot)

        def fail(*_a):
            raise OSError("voll")
        monkeypatch.setattr(app.registry.store, "set", fail)
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: any("voll" in t.message for t in app._notifications))


async def test_palette_opens_dialog(make_app):
    app = make_app()
    async with app.run_test(size=(110, 44)) as pilot:
        await pilot.press("ctrl+p")
        await pilot.press(*"Benachrichtigungen")
        await pilot.pause(0.5)
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(app.screen, NotifyDialog))


# --------------------------------------------------------------------------- Eigene Meldungen (ctx.notify)


def _pr_plugin(notifies="Neue PRs", kind="info"):
    plugin = Plugin("pr", "PRs", "Test.")

    @plugin.command("check", "PRs prüfen", "Sucht neue Pull Requests.", notifies=notifies)
    async def check(ctx):
        shown = await ctx.notify("#42", kind=kind)
        ctx.success(f"angezeigt: {shown}")
    return plugin


async def test_ctx_notify_in_run_command():
    res = await run_command(_pr_plugin(), "check")
    assert res.ok and res.has("success", "angezeigt: True")
    assert [(m.text, m.title, m.kind) for m in res.notifications] == [("#42", "PRs prüfen", "info")]
    res = await run_command(_pr_plugin(), "check", notifications=False)
    assert res.ok and res.has("success", "angezeigt: False") and res.notifications == []


async def test_ctx_notify_needs_declaration_and_known_kind():
    res = await run_command(_pr_plugin(notifies=""), "check")
    assert res.status == "error" and "nicht für Benachrichtigungen angemeldet" in res.message
    res = await run_command(_pr_plugin(kind="quatsch"), "check")
    assert res.status == "error" and "Unbekannte Art" in res.message


async def test_ctx_notify_without_app_or_with_broken_notifier():
    from creme.runner import execute
    cmd = _pr_plugin().commands[0]

    async def broken(*_a):
        raise RuntimeError("bum")
    for notifier in (None, broken):
        rec = await execute(cmd, {}, {}, lambda _r, _l: None, notifier=notifier)
        assert rec.status == "ok" and rec.lines[-1].text == "angezeigt: False"


def test_check_plugin_notifies():
    assert check_plugin(_pr_plugin()) == []
    for bad in ("  ", True):
        assert any("notifies" in p for p in check_plugin(_pr_plugin(notifies=bad)))


async def test_plugin_notification_only_when_switched_on(sig_app, monkeypatch):
    sent, result = [], [None]

    def fake(*args):
        sent.append(args)
        return result[0]
    monkeypatch.setattr(n, "try_send", fake)
    app = sig_app()
    async with app.run_test() as pilot:
        # „Alles“ meint das Ergebnis des Laufs, nicht die eigenen Meldungen
        app.registry.store.set(n.NOTIFY_ID, {"sig.prs": {"on": ["error"]}})
        await run(app, pilot, "sig.prs")
        assert sent == [] and app.history[-1].lines[-1].text == "angezeigt: False"
        app.registry.store.set(n.NOTIFY_ID, {"sig.prs": {"on": [], "sticky": True, "plugin": True}})
        await run(app, pilot, "sig.prs")
        assert sent == [("▲ Neuer PR", "Signal\n#42 Login <reparieren>", "warn", True)]
        assert app.history[-1].lines[-1].text == "angezeigt: True"
        result[0] = "geht nicht"
        await run(app, pilot, "sig.prs")
        assert app.history[-1].lines[-1].text == "angezeigt: False" and app._notify_failed


async def test_dialog_plugin_column(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        app._q("#commands").select_command("sig.prs")
        dlg = await open_dialog(app, pilot)
        head = next(i for i, r in enumerate(dlg.rows) if r[0].endswith("Signal"))
        prs = next(i for i, r in enumerate(dlg.rows) if r[1] == ["sig.prs"])
        assert "Neue PRs mit dir als Reviewer" in hint(dlg)
        assert dlg._cells(dlg.rows[head + 1])[COL_PLUGIN].plain == ""  # hat keine eigenen Meldungen
        dlg.toggle(head + 1, COL_PLUGIN)
        assert set(dlg.rules.values()) == {OFF}
        dlg.toggle(prs, 4)  # „Alles“ lässt die Spalte „Plugin“ in Ruhe
        dlg.toggle(prs, 4)
        assert dlg.rules["sig.prs"] == OFF
        dlg.toggle(head, COL_PLUGIN)  # Plugin-Zeile: nur Befehle mit eigenen Meldungen
        assert {i for i, r in dlg.rules.items() if r.plugin} == {"sig.prs"}
        assert dlg._cells(dlg.rows[head])[COL_PLUGIN].plain == "✔"
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.screen is not dlg)
        await pilot.pause()
        stored = app.registry.store.get(n.NOTIFY_ID)
        assert stored == {"sig.prs": {"on": [], "sticky": False, "plugin": True}}
        assert n.load_rules(stored) == {"sig.prs": Rule(plugin=True)}


async def test_notifications_reach_achievements(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        dlg = await open_dialog(app, pilot)
        dlg.rules["sig.ok"] = Rule(frozenset(n.EVENTS), sticky=True)  # erst eine Aktion meldet alles
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: len(app.screen_stack) == 1)
        app.request_run("sig.ok")
        await wait_until(pilot, lambda: app.trophies.is_unlocked("klebezettel"))
        assert app.trophies.is_unlocked("ding_dong") and not app.trophies.is_unlocked("dauerbeschallung")
        dlg = await open_dialog(app, pilot)
        dlg.rules = dict.fromkeys(dlg.rules, Rule(frozenset(n.EVENTS)))
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.trophies.is_unlocked("dauerbeschallung"))


# --------------------------------------------------------------------------- Tab „Meldungen“, ♪ und Filter


def test_describe_rule():
    assert describe_rule(OFF) == "aus" and describe_rule(Rule(sticky=True)) == "aus"
    assert describe_rule(Rule(frozenset({"error", "ok"}))) == "Erfolg, Fehler"
    assert describe_rule(Rule(ALL, plugin=True)) == "Alles, eigene Meldungen"


async def test_tab_shows_rules_and_opens_filtered_dialog(sig_app):
    app = sig_app()
    app.registry.store.set(n.NOTIFY_ID, {"sig.warn": {"on": ["warn"], "sticky": True}, "sig.prs": {"plugin": True},
                                         "sig.error": {"sticky": True}, "weg.x": {"on": ["ok"]}})
    async with app.run_test(size=(120, 44)) as pilot:
        await pilot.press("ctrl+n")  # gilt in jeder Session
        await pilot.pause()

        def marked(view):
            menu = view.query_one("#commands")
            return {o.id for o in menu.options if o.id in menu._command_rows
                    and "♪" in next(o.prompt.columns[0].cells).plain}

        def shown():
            table = app._q("#notifications-table")
            return [[c.plain for c in table.get_row_at(y)] for y in range(table.row_count)]

        def tab():
            return app.session.query_one("#tabs").get_tab("tab-notifications").label_text
        assert [marked(v) for v in app.sessions()] == [{"sig.warn", "sig.prs"}] * 2
        app._q("#commands").select_command("sig.ok")
        app.action_notifications()
        panel = app._q(NotifyPanel)
        await wait_until(pilot, lambda: panel.selected_id == "sig.ok", what="Tab folgt der Auswahl")
        assert [r[1:] for r in shown()] == [["aus", "–"], ["Warnungen", "bleibend"], ["eigene Meldungen", "kurz"]]
        assert tab() == "Meldungen"

        await pilot.press("space")  # nur lesend
        await pilot.press("down", "enter")
        await wait_until(pilot, lambda: isinstance(app.screen, NotifyDialog) and bool(app.screen.query(NotifyTable)))
        await pilot.pause()
        dlg = app.screen
        assert [r[1] for r in dlg.rows] == [["sig.warn"]] * 2 and dlg.query_one("#notify-filter").value == "sig.warn"
        await pilot.press("space", "ctrl+s")  # Cursor steht auf „Erfolg“ der Aktion
        await wait_until(pilot, lambda: len(app.screen_stack) == 1)
        await wait_until(pilot, lambda: shown()[1][1] == "Erfolg, Warnungen")
        assert panel.selected_id == "sig.warn"  # Cursor bleibt
        assert app.registry.store.get(n.NOTIFY_ID)["weg.x"] == {"on": ["ok"], "sticky": False}
        assert app.registry.store.get(n.NOTIFY_ID)["sig.prs"]["plugin"] is True  # Ausgeblendetes bleibt

        app._q("#commands").select_command("sig.prs")
        await wait_until(pilot, lambda: panel.selected_id == "sig.prs" and tab() == "Meldungen ♪")
        await pilot.click(app._q("#notifications-all"))  # der Knopf der sichtbaren Session
        await wait_until(pilot, lambda: isinstance(app.screen, NotifyDialog) and bool(app.screen.query(NotifyTable)))
        assert app.screen.filter_text == "" and len(app.screen.rows) > 6
        await pilot.press("escape")
        await pilot.pause()
        app.theme = "faultier-hell"  # Neuaufbau der Liste behält die Markierung
        await pilot.pause()
        assert marked(app.session) == {"sig.warn", "sig.prs"}


async def test_dialog_filter(sig_app):
    app = sig_app()
    async with app.run_test(size=(110, 44)) as pilot:
        app._q("#commands").select_command("sig.warn")
        dlg = await open_dialog(app, pilot)
        dlg.rules = dict.fromkeys(dlg.rules, Rule(ALL))
        table, everything = dlg.query_one(NotifyTable), len(dlg.rows)
        await pilot.press("f", *"signal t")  # „t“ tippt hier, statt zu testen
        assert "Testmeldung" not in hint(dlg)
        await pilot.press("backspace", "backspace", *" warnt")
        await wait_until(pilot, lambda: table.row_count == 2)
        assert [r[1] for r in dlg.rows] == [["sig.warn"]] * 2
        await pilot.press("down")
        assert app.focused is table or dlg.focused is table
        await pilot.click("#all-off")
        assert [i for i, r in dlg.rules.items() if r == OFF] == ["sig.warn"]  # nur Sichtbares
        dlg.toggle(0, 1)
        assert dlg.rules["sig.warn"].on == {"ok"} and dlg.rules["sig.ok"].on == ALL

        await pilot.press("f")
        dlg.query_one("#notify-filter").value = "gibtsnicht"
        await wait_until(pilot, lambda: "Keine Aktion" in hint(dlg))
        await pilot.press("enter", "space", "t")  # leere Tabelle: nichts passiert
        dlg.query_one("#notify-filter").value = ""
        await wait_until(pilot, lambda: table.row_count == everything)
        assert dlg.rows[table.cursor_row][1] == ["sig.warn"]
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.screen is not dlg)
