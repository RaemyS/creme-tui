"""Trigger: Cron, triggers.json, Sperre, Tab, Dialog und Ablauf in der App."""

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from conftest import wait_until
from creme import schedule as s
from creme.schedule import EXIT, START, Cron, Trigger, TriggerStore
from creme.ui.dialogs import ConfirmDialog, ParamDialog, SettingsDialog
from creme.ui.sessions import MAX_SESSIONS
from creme.ui.triggers import TriggerDialog, TriggerPanel
from creme.updater import RESTART_CODE

PLUGIN = """
import asyncio
from creme.api import Param, Plugin
plugin = Plugin('trg', 'Trigger-Test', 'Befehle zum Auslösen.')
plugin.runs = []
plugin.release = False
@plugin.command('go', 'Läuft', 'Merkt sich jeden Lauf.')
async def go(ctx):
    plugin.runs.append('go')
@plugin.command('slow', 'Langsam', 'Wartet, bis das Signal kommt.')
async def slow(ctx):
    plugin.runs.append('slow')
    while not plugin.release:
        await asyncio.sleep(0.02)
@plugin.command('param', 'Mit Parameter', 'Braucht einen Namen.', params=[
    Param('name', 'Name', required=True), Param('tag', 'Tag', default=lambda config: 'heute'),
    Param('ziel', 'Ziel', kind='choice', choices=lambda config: plugin.targets, default='a')])
async def param(ctx):
    plugin.runs.append(dict(ctx.params))
plugin.targets = [('a', 'A'), ('b', 'B')]
@plugin.command('danger', 'Gefährlich', 'Löscht angeblich etwas.', confirm='Wirklich löschen?')
async def danger(ctx):
    plugin.runs.append('danger')
@plugin.command('again', 'Neustart', 'Startet cremetui neu.')
async def again(ctx):
    plugin.runs.append('again')
    ctx.request_restart()
"""
NOW = datetime(2026, 1, 2, 9, 30)  # Freitag


# --------------------------------------------------------------------------- Cron


@pytest.mark.parametrize("cron, expected", [
    ("*/30 * * * *", "2026-01-02 10:00"),
    ("31 * * * *", "2026-01-02 09:31"),
    ("30 9 * * *", "2026-01-03 09:30"),       # genau jetzt zählt nicht noch einmal
    ("0 8 * * 1-5", "2026-01-05 08:00"),      # übers Wochenende
    ("0 8 * * mon,WED", "2026-01-05 08:00"),
    ("0 8 * * 0", "2026-01-04 08:00"),
    ("0 8 * * 7", "2026-01-04 08:00"),        # 7 = Sonntag
    ("0 8 * * 5-7", "2026-01-03 08:00"),
    ("0 0 29 2 *", "2028-02-29 00:00"),
    ("0 0 31 * *", "2026-01-31 00:00"),
    ("0 0 13 * 1", "2026-01-05 00:00"),       # Tag ODER Wochentag
    ("10-20/5 12 * jan *", "2026-01-02 12:10"),
    ("50/5 9 * * *", "2026-01-02 09:50"),
    ("  @hourly ", "2026-01-02 10:00"),
    ("@monthly", "2026-02-01 00:00"),
])
def test_next_run(cron, expected):
    assert f"{Cron.parse(cron).next_after(NOW):%Y-%m-%d %H:%M}" == expected


@pytest.mark.parametrize("cron, message", [
    ("", "fehlt"), ("* * * *", "Fünf Felder"), ("60 * * * *", "zwischen 0 und 59"), ("* * 0 * *", "Tag"),
    ("*/0 * * * *", "Schrittweite"), ("*/x * * * *", "Schrittweite"), ("20-10 * * * *", "verkehrt"),
    ("foo * * * *", "ungültig"), ("1,,2 * * * *", "ungültig"), ("0 0 31 2 *", "nie"), ("@reboot", "unbekannt"),
])
def test_invalid_cron(cron, message):
    with pytest.raises(ValueError, match=message):
        Cron.parse(cron)


@pytest.mark.parametrize("cron, text", [
    ("*/30 * * * *", "Halbstündlich"), ("*/10 * * * *", "Alle 10 Minuten"), ("*/25 * * * *", "Cron: */25 * * * *"),
    ("15 * * * *", "Stündlich zur Minute 15"), ("5 7 * * *", "Täglich um 07:05"),
    ("5 17 * * 1-5", "Werktags um 17:05"), ("0 9 * * 1,3,7", "Mo, Mi, So um 09:00"),
    ("0 8 1 1 *", "Cron: 0 8 1 1 *"),
])
def test_describe(cron, text):
    assert s.describe_cron(cron) == text


def test_presets_are_valid():
    for _label, cron in s.PRESETS:
        assert Cron.parse(cron).text == cron


def test_due_catches_up_once_and_ignores_disabled():
    every = Trigger("a.b", cron="*/5 * * * *")
    off = Trigger("a.b", cron="*/5 * * * *", enabled=False)
    start = Trigger("a.b", kind=START)
    triggers = [every, off, start]
    assert s.due(triggers, NOW, NOW + timedelta(minutes=4, seconds=59)) == []
    assert s.due(triggers, NOW, NOW + timedelta(minutes=5)) == [every]
    assert s.due(triggers, NOW, NOW + timedelta(hours=9)) == [every]  # Standby: ein Lauf, nicht 108
    assert s.due(triggers, NOW, NOW - timedelta(hours=1)) == []       # Uhr zurückgestellt


# --------------------------------------------------------------------------- Speicherung


def test_store_is_shared_between_windows(creme_home):
    one, two = TriggerStore(), TriggerStore()
    a, b = Trigger("a.b", cron="0 8 * * *", params={"x": [1]}), Trigger("c.d", kind=EXIT)
    one.put(a)
    two.put(b)  # überschreibt den Trigger des anderen Fensters nicht
    assert one.all() == two.all() == [a, b]
    one.toggle(a.id)
    assert [t.enabled for t in two.all()] == [False, True]
    two.remove(a.id)
    assert one.all() == [b]
    assert not one.path.with_suffix(".json.tmp").exists()


def test_store_skips_invalid_entries_but_keeps_them(creme_home):
    good = {"id": "1", "command": "a.b", "kind": "cron", "cron": "0 8 * * *"}
    bad = [{"id": "2", "command": "a.b", "kind": "cron", "cron": "quatsch"}, {"id": "3"}, 7,
           {"id": "4", "command": "a.b", "kind": "neu"}]
    (creme_home / s.FILE_NAME).write_text(json.dumps({"triggers": [good, *bad]}), encoding="utf-8")
    store = TriggerStore()
    assert [t.id for t in store.all()] == ["1"] and store.error is None
    store.toggle("1")
    assert json.loads(store.path.read_text(encoding="utf-8"))["triggers"][1:] == bad


@pytest.mark.parametrize("text", ["{kaputt", "[]", '{"triggers": 3}'])
def test_broken_file_is_set_aside(creme_home, text):
    (creme_home / s.FILE_NAME).write_text(text, encoding="utf-8")
    store = TriggerStore()
    assert store.all() == [] and "gesichert" in store.error
    assert (creme_home / "triggers.json.bak").read_text(encoding="utf-8") == text


def test_only_one_window_gets_the_lock(creme_home):
    one, two = s.InstanceLock(), s.InstanceLock()
    assert one.acquire() and one.acquire() and not two.acquire()
    one.release()
    assert two.acquire()
    two.release()
    assert not s.InstanceLock(creme_home).acquire()  # Ordner statt Datei: kein Absturz


# --------------------------------------------------------------------------- Warteschlange


class Runs:
    """Läufe für ``run_queue``, die erst auf Kommando enden."""

    def __init__(self, *names):
        self.started, self.gates = [], {n: asyncio.Event() for n in names}

    async def __call__(self, trigger):
        self.started.append(trigger.command)
        await self.gates[trigger.command].wait()

    def queue(self, max_wait):
        return asyncio.create_task(s.run_queue([Trigger(n) for n in self.gates], self, max_wait))


async def test_queue_runs_one_after_the_other():
    runs = Runs("a", "b", "c")
    task = runs.queue(60)
    for i, name in enumerate("abc", 1):
        await asyncio.sleep(0.03)
        assert runs.started == list("abc")[:i]
        runs.gates[name].set()
    await asyncio.wait_for(task, 5)


async def test_queue_second_place_waits_only_for_a_while():
    """a hängt: b startet nach der Wartezeit, c erst nach einer weiteren."""
    runs = Runs("a", "b", "c")
    loop = asyncio.get_running_loop()
    begin, times = loop.time(), []

    async def run(trigger):
        times.append(loop.time() - begin)
        await runs(trigger)
    task = asyncio.create_task(s.run_queue([Trigger(n) for n in "abc"], run, 0.2))
    while len(times) < 3:
        await asyncio.sleep(0.01)
    assert times[0] < 0.15 and times[1] >= 0.18 and times[2] - times[1] >= 0.18
    assert not task.done()  # wartet auf alle
    for gate in runs.gates.values():
        gate.set()
    await asyncio.wait_for(task, 5)


async def test_queue_survives_errors_and_cancels_with_its_task():
    seen = []

    async def run(trigger):
        seen.append(trigger.command)
        if trigger.command == "kaputt":
            raise RuntimeError("Absicht")
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            seen.append("abgebrochen")
            raise
    task = asyncio.create_task(s.run_queue([Trigger("kaputt"), Trigger("b"), Trigger("c")], run, 60))
    await asyncio.sleep(0.05)
    assert seen == ["kaputt", "b"]
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(0)
    assert seen == ["kaputt", "b", "abgebrochen"]


def test_queue_wait_is_thirty_seconds():
    assert s.QUEUE_WAIT == 30


# --------------------------------------------------------------------------- App


@pytest.fixture
def trg_app(make_app, creme_home):
    (creme_home / "plugins" / "trg.py").write_text(PLUGIN, encoding="utf-8")

    def make(*triggers):
        store = TriggerStore()
        for t in triggers:
            store.put(t)
        app = make_app()
        app._schedule_checked = NOW
        return app
    return make


def plug(app):
    return app.registry.plugins["trg"].plugin


def text_of(session):
    return "\n".join(str(getattr(p, "text", p)) for _k, p in session.query_one("#output")._entries)


async def idle(app, pilot):
    await wait_until(pilot, lambda: not app._trigger_queue and not any(x.busy for x in app.sessions()), what="Ruhe")


async def test_schedule_runs_in_background_and_reuses_session(trg_app):
    app = trg_app(Trigger("trg.go", cron="*/30 * * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        first = app.session
        await app._check_schedule(NOW + timedelta(minutes=29))
        assert plug(app).runs == [] and len(app.sessions()) == 1
        await app._check_schedule(NOW + timedelta(minutes=30))
        await idle(app, pilot)
        assert plug(app).runs == ["go"]
        assert len(app.sessions()) == 2 and app.session is first  # Fokus bleibt
        own = app.sessions()[1]
        assert own.title == "◷ Läuft" and own.outcome == "ok" and "Trigger: Halbstündlich" in text_of(own)
        assert not any("erledigt" in n.message for n in app._notifications)
        await app._check_schedule(NOW + timedelta(minutes=30, seconds=5))
        await app._check_schedule(NOW + timedelta(minutes=60))
        await idle(app, pilot)
        assert plug(app).runs == ["go", "go"] and app.sessions() == [first, own]
        app.action_close_session(own.number)
        await wait_until(pilot, lambda: len(app.sessions()) == 1)
        await app._check_schedule(NOW + timedelta(minutes=90))  # geschlossen → neue Session
        await idle(app, pilot)
        assert len(app.sessions()) == 2 and app.sessions()[1] is not own


async def test_overlapping_run_is_skipped(trg_app):
    app = trg_app(Trigger("trg.slow", cron="* * * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=1))
        await wait_until(pilot, lambda: plug(app).runs == ["slow"])
        await app._check_schedule(NOW + timedelta(minutes=2))
        await pilot.pause(0.1)
        assert plug(app).runs == ["slow"] and len(app.sessions()) == 2
        assert any(n.title == "Trigger ausgelassen" for n in app._notifications)
        plug(app).release = True
        await idle(app, pilot)


async def test_session_limit_reuses_finished_trigger_session(trg_app):
    go = Trigger("trg.go", cron="* * * * *")
    app = trg_app(go)
    async with app.run_test(size=(120, 44)) as pilot:
        while len(app.sessions()) < MAX_SESSIONS:
            view = await app._open_session()
            view.trigger = Trigger("andere.aktion")
        await app._fire(go, "Test")
        await idle(app, pilot)
        assert len(app.sessions()) == MAX_SESSIONS and plug(app).runs == ["go"]
        for view in app.sessions():
            view.trigger = None  # alles von Hand geöffnet → nichts zum Übernehmen
        assert await app._fire(go, "Test") is None


async def test_triggers_of_same_command_share_one_session(trg_app):
    app = trg_app(Trigger("trg.go", kind=START), Trigger("trg.go", cron="*/30 * * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        await wait_until(pilot, lambda: plug(app).runs == ["go"])
        await idle(app, pilot)
        await app._check_schedule(NOW + timedelta(minutes=30))
        await idle(app, pilot)
        assert plug(app).runs == ["go", "go"] and len(app.sessions()) == 2
        text = text_of(app.sessions()[1])
        assert "Beim Starten" in text and "Halbstündlich" in text


async def test_same_command_with_other_params_is_not_skipped(trg_app):
    """Gleichzeitig fällig, andere Parameter: Beide laufen, danach wird wieder geteilt."""
    one, two = (Trigger("trg.param", cron="*/30 * * * *", params={"name": n}) for n in ("Ada", "Bob"))
    app = trg_app(one, two)
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=30))
        await idle(app, pilot)
        assert sorted(r["name"] for r in plug(app).runs) == ["Ada", "Bob"]
        count = len(app.sessions())
        await app._fire(two, "Test")
        await idle(app, pilot)
        assert len(app.sessions()) == count and len(plug(app).runs) == 3


@pytest.mark.parametrize("kind", [s.CRON, START])
async def test_simultaneous_triggers_run_one_after_the_other(trg_app, kind):
    cron = "*/30 * * * *" if kind == s.CRON else ""
    app = trg_app(*(Trigger(f"trg.{c}", kind=kind, cron=cron) for c in ("slow", "go", "danger")))
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=30))
        await wait_until(pilot, lambda: plug(app).runs == ["slow"])
        await pilot.pause(0.2)
        assert plug(app).runs == ["slow"] and len(app.sessions()) == 2
        head = str(app.query_one("#trigger-head").render())
        assert "In der Warteschlange" in head and "Läuft" in head and "Gefährlich" in head
        plug(app).release = True
        await idle(app, pilot)
        assert plug(app).runs == ["slow", "go", "danger"]
        assert "Warteschlange" not in str(app.query_one("#trigger-head").render())


@pytest.mark.parametrize("kind", [s.CRON, EXIT])
async def test_waiting_trigger_starts_in_parallel_after_a_while(trg_app, monkeypatch, kind):
    monkeypatch.setattr(s, "QUEUE_WAIT", 0.2)
    cron = "*/30 * * * *" if kind == s.CRON else ""
    app = trg_app(*(Trigger(f"trg.{c}", kind=kind, cron=cron) for c in ("slow", "go")))
    async with app.run_test(size=(120, 44)) as pilot:
        if kind == EXIT:
            await pilot.press("ctrl+q")
        else:
            await app._check_schedule(NOW + timedelta(minutes=30))
        await wait_until(pilot, lambda: sorted(plug(app).runs) == ["go", "slow"])
        assert app.return_code is None and any(x.busy for x in app.sessions())  # „Langsam“ läuft noch
        plug(app).release = True
        if kind == EXIT:
            await wait_until(pilot, lambda: app.return_code == 0)
        else:
            await idle(app, pilot)


async def test_waiting_trigger_is_not_queued_twice_and_can_be_switched_off(trg_app):
    go = Trigger("trg.go", cron="*/30 * * * *")
    app = trg_app(Trigger("trg.slow", cron="*/30 * * * *"), go, Trigger("trg.go", cron="0 * * * *"),
                  Trigger("trg.danger", cron="*/30 * * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=30))  # 10:00: beide „go“ sind fällig
        await wait_until(pilot, lambda: [t.command for t in app._trigger_queue] == ["trg.go", "trg.danger"])
        assert any("wartet bereits" in n.message for n in app._notifications)
        app.triggers.toggle(go.id)
        plug(app).release = True
        await idle(app, pilot)
        assert plug(app).runs == ["slow", "danger"]


async def test_waiting_triggers_expire_when_leaving(trg_app):
    app = trg_app(Trigger("trg.slow", kind=START), Trigger("trg.danger", kind=START),
                  Trigger("trg.slow", kind=EXIT), Trigger("trg.go", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await wait_until(pilot, lambda: plug(app).runs == ["slow"])
        await pilot.press("ctrl+q")
        plug(app).release = True
        await wait_until(pilot, lambda: app.return_code == 0)
        assert plug(app).runs == ["slow", "slow", "go"]


async def test_exit_trigger_waits_for_running_same_command(trg_app):
    app = trg_app(Trigger("trg.slow", cron="*/30 * * * *"), Trigger("trg.slow", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=30))
        await wait_until(pilot, lambda: plug(app).runs == ["slow"])
        await pilot.press("ctrl+q")
        await pilot.pause(0.1)
        assert plug(app).runs == ["slow"] and app.return_code is None
        plug(app).release = True
        await wait_until(pilot, lambda: app.return_code == 0)
        assert plug(app).runs == ["slow", "slow"]


async def test_other_window_runs_the_schedule(trg_app):
    app = trg_app(Trigger("trg.go", cron="* * * * *"))
    other = s.InstanceLock()
    assert other.acquire()
    async with app.run_test(size=(120, 44)) as pilot:
        await app._check_schedule(NOW + timedelta(minutes=1))
        await idle(app, pilot)
        assert plug(app).runs == []
        assert "anderes cremetui-Fenster" in str(app.query_one("#trigger-head").render())
        other.release()
        await app._check_schedule(NOW + timedelta(minutes=2))  # übernimmt
        await wait_until(pilot, lambda: plug(app).runs == ["go"])
        await idle(app, pilot)


async def test_params_defaults_are_fresh_and_checked(trg_app):
    good = Trigger("trg.param", params={"name": "Ada", "ziel": "b"})
    missing = Trigger("trg.param", params={})
    app = trg_app(good, missing)
    async with app.run_test(size=(120, 44)) as pilot:
        await app._fire(good, "Test")
        await idle(app, pilot)
        assert plug(app).runs == [{"name": "Ada", "tag": "heute", "ziel": "b"}]
        await app._fire(missing, "Test")
        await idle(app, pilot)
        assert app.history[-1].status == "error" and "„Name“ ist erforderlich" in app.history[-1].message
        plug(app).targets = [("a", "A")]  # Auswahl gibt es nicht mehr
        await app._fire(good, "Test")
        await idle(app, pilot)
        assert "ungültige Auswahl" in app.history[-1].message and len(plug(app).runs) == 1


async def test_unconfigured_and_missing_plugins(trg_app):
    app = trg_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await app._fire(Trigger("obsidian.pull"), "Test")
        await idle(app, pilot)
        assert "nicht eingerichtet" in app.history[-1].message and len(app.screen_stack) == 1
        assert await app._fire(Trigger("weg.x"), "Test") is None


async def test_start_and_exit_triggers(trg_app):
    app = trg_app(Trigger("trg.go", kind=START), Trigger("trg.danger", kind=START, enabled=False),
                  Trigger("trg.slow", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await wait_until(pilot, lambda: plug(app).runs == ["go"])
        await idle(app, pilot)
        await pilot.press("ctrl+q")
        await wait_until(pilot, lambda: plug(app).runs == ["go", "slow"])
        assert app.return_code is None  # wartet auf die Aktion
        await wait_until(pilot, lambda: app.session.title == "◷ Langsam")
        plug(app).release = True
        await wait_until(pilot, lambda: app.return_code == 0)


async def test_second_quit_does_not_wait(trg_app):
    app = trg_app(Trigger("trg.slow", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await pilot.press("ctrl+q")
        await wait_until(pilot, lambda: plug(app).runs == ["slow"])
        await pilot.press("ctrl+q")
        await wait_until(pilot, lambda: app.return_code == 0)
    assert app.trophies.is_unlocked("ich_muss_los")


async def test_cancelled_exit_trigger_still_quits(trg_app):
    app = trg_app(Trigger("trg.slow", kind=EXIT), Trigger("trg.go", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await pilot.press("ctrl+q")
        await wait_until(pilot, lambda: plug(app).runs == ["slow"] and app.session.title == "◷ Langsam")
        await pilot.press("escape")
        await wait_until(pilot, lambda: app.return_code == 0)
        assert plug(app).runs == ["slow", "go"]


async def test_restart_runs_exit_triggers_but_never_loops(trg_app):
    app = trg_app(Trigger("trg.again", kind=START), Trigger("trg.go", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await wait_until(pilot, lambda: plug(app).runs == ["again"])
        await idle(app, pilot)
        await pilot.pause(0.1)
        assert app.return_code is None and "Neustart ausgelassen" in text_of(app.sessions()[1])
        app.request_run("trg.again")  # von Hand: normaler Neustart, vorher der Beenden-Trigger
        await wait_until(pilot, lambda: app.return_code == RESTART_CODE)
        assert plug(app).runs == ["again", "again", "go"]


# --------------------------------------------------------------------------- Tab und Dialog


async def open_tab(app, pilot, command):
    app._q("#commands").select_command(command)
    app.action_triggers()
    await pilot.pause()
    return app.query_one(TriggerPanel)


async def dialog(app, pilot, kind):
    await wait_until(pilot, lambda: isinstance(app.screen, kind), what=kind.__name__)
    await pilot.pause()
    return app.screen


async def test_create_edit_toggle_delete(trg_app):
    app = trg_app(Trigger("trg.slow", cron="0 8 * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        panel = await open_tab(app, pilot, "trg.go")
        assert panel.selected_id is None  # nur Trigger der gewählten Aktion
        await pilot.press("n")
        await dialog(app, pilot, TriggerDialog)
        await pilot.press("ctrl+s")  # Vorgabe: halbstündlich
        await wait_until(pilot, lambda: len(app.triggers.all()) == 2)
        await wait_until(pilot, lambda: panel.selected_id is not None)
        created = app.triggers.all()[1]
        assert (created.command, created.cron, created.enabled) == ("trg.go", "*/30 * * * *", True)
        assert "◷ Halbstündlich" in str(app.query_one("#detail").render())
        app.query_one("#trigger-table").focus()
        await pilot.press("space")
        await wait_until(pilot, lambda: not app.triggers.all()[1].enabled)
        await pilot.press("enter")
        dlg = await dialog(app, pilot, TriggerDialog)
        dlg.query_one("#trigger-cron").value = "15 7 * * 1-5"
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.triggers.all()[1].cron == "15 7 * * 1-5")
        assert app.triggers.all()[1].id == created.id
        await pilot.pause()
        app.query_one("#trigger-table").focus()
        await pilot.press("r")  # jetzt ausführen, auch wenn ausgeschaltet
        await wait_until(pilot, lambda: plug(app).runs == ["go"])
        await idle(app, pilot)
        await pilot.press("f")
        await pilot.pause()
        assert app.query_one("#trigger-table").row_count == 2
        await pilot.click("#trigger-all")
        await pilot.pause()
        assert app.query_one("#trigger-table").row_count == 1
        await pilot.click("#trigger-delete")
        await dialog(app, pilot, ConfirmDialog)
        await pilot.press("j")
        await wait_until(pilot, lambda: [t.command for t in app.triggers.all()] == ["trg.slow"])


async def test_params_are_asked_once_and_defaults_not_frozen(trg_app):
    app = trg_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await open_tab(app, pilot, "trg.param")
        await pilot.click("#trigger-new")
        await dialog(app, pilot, TriggerDialog)
        await pilot.press("ctrl+s")
        dlg = await dialog(app, pilot, ParamDialog)
        assert "Speichern" in str(dlg.query_one("#ok").label)
        dlg.query_one("#p-name").value = "Ada"
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: app.triggers.all())
        assert app.triggers.all()[0].params == {"name": "Ada"}


@pytest.mark.parametrize("answer, saved", [("n", 0), ("j", 1)])
async def test_dangerous_command_is_confirmed_when_saving(trg_app, answer, saved):
    app = trg_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await open_tab(app, pilot, "trg.danger")
        await pilot.press("n")
        await dialog(app, pilot, TriggerDialog)
        await pilot.press("ctrl+s")
        dlg = await dialog(app, pilot, ConfirmDialog)
        assert "Wirklich löschen?" in dlg.message and "ohne noch einmal zu fragen" in dlg.message
        await pilot.press(answer)
        await pilot.pause(0.2)
        assert len(app.triggers.all()) == saved
        if saved:  # läuft danach ohne Rückfrage
            await app._fire(app.triggers.all()[0], "Test")
            await wait_until(pilot, lambda: plug(app).runs == ["danger"])
            await idle(app, pilot)


async def test_unconfigured_plugin_is_set_up_first(trg_app):
    app = trg_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await open_tab(app, pilot, "obsidian.pull")
        await pilot.press("n")
        await dialog(app, pilot, SettingsDialog)
        await pilot.press("escape")
        await pilot.pause(0.2)
        assert app.triggers.all() == [] and len(app.screen_stack) == 1


async def test_dialog_presets_custom_and_errors(trg_app):
    app = trg_app()
    async with app.run_test(size=(120, 44)) as pilot:
        results = []
        dlg = TriggerDialog("Test", Trigger("trg.go", cron="*/30 * * * *"), now=lambda: NOW)
        app.push_screen(dlg, results.append)
        await pilot.pause()
        field = dlg.query_one("#trigger-cron")

        def shown(name):
            return str(dlg.query_one(f"#trigger-{name}").render())
        assert "Fr 02.01.2026 10:00" in shown("preview")

        async def choose(value):
            index = next(i for i, (v, _l) in enumerate(dlg.options) if v == value)
            list(dlg.query("RadioButton"))[index].value = True
            await pilot.pause()
        await choose("0 8 * * 1-5")
        assert field.value == "0 8 * * 1-5" and "Mo 05.01.2026 08:00" in shown("preview")
        field.focus()
        await pilot.press("end", "backspace", "x")
        await pilot.pause()
        assert dlg.chosen == dlg.CUSTOM and "ungültig" in shown("error")
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert results == []  # Ungültiges lässt sich nicht speichern
        await choose(EXIT)
        assert field.disabled and "Ctrl+Q" in shown("preview")
        await choose(START)
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert results[0].kind == START and results[0].cron == ""


async def test_save_error_is_reported(trg_app, monkeypatch):
    app = trg_app(Trigger("trg.go", cron="0 8 * * *"))
    async with app.run_test(size=(120, 44)) as pilot:
        await open_tab(app, pilot, "trg.go")

        def fail(*_a):
            raise OSError("voll")
        monkeypatch.setattr(app.triggers, "toggle", fail)
        await pilot.press("space")
        await wait_until(pilot, lambda: any("voll" in n.message for n in app._notifications))


async def test_broken_file_is_reported_at_start(make_app, creme_home):
    (creme_home / s.FILE_NAME).write_text("kaputt", encoding="utf-8")
    app = make_app()
    async with app.run_test(size=(120, 44)) as pilot:
        await pilot.pause()
        assert any(n.title == "Trigger" and "gesichert" in n.message for n in app._notifications)


def test_start_and_exit_have_no_next_run():
    assert Trigger("a.b", kind=START).describe() == "Beim Starten von cremetui"
    assert Trigger("a.b", kind=EXIT).describe() == "Beim Beenden von cremetui"
    assert Trigger("a.b", kind=EXIT).next_run(NOW) is None


async def test_active_triggers_are_marked_in_list_and_tab(trg_app):
    app = trg_app(Trigger("trg.go", cron="0 8 * * *"), Trigger("trg.go", kind=EXIT),
                  Trigger("trg.slow", cron="0 8 * * *", enabled=False))
    async with app.run_test(size=(120, 44)) as pilot:
        await pilot.press("ctrl+n")  # gilt in jeder Session
        await pilot.pause()

        def marked(view):
            menu = view.query_one("#commands")
            return {o.id for o in menu.options if o.id in menu._command_rows
                    and "◷" in next(o.prompt.columns[0].cells).plain}

        def tab():
            return app.session.query_one("#tabs").get_tab("tab-triggers").label_text
        assert [marked(v) for v in app.sessions()] == [{"trg.go"}] * 2
        menu = app._q("#commands")
        menu.select_command("trg.go")
        await pilot.pause()
        assert tab() == "Trigger ◷ 2"
        menu.select_command("trg.slow")  # nur ein ausgeschalteter
        await pilot.pause()
        assert tab() == "Trigger"
        app.action_triggers()
        await pilot.pause()
        await pilot.press("space")
        await wait_until(pilot, lambda: tab() == "Trigger ◷ 1")
        assert [marked(v) for v in app.sessions()] == [{"trg.go", "trg.slow"}] * 2
        assert menu.selected_id == "trg.slow"  # Auswahl bleibt
        app.theme = "faultier-hell"  # Neuaufbau der Liste behält die Markierung
        await pilot.pause()
        assert marked(app.session) == {"trg.go", "trg.slow"}


async def test_columns_always_fit_the_text(trg_app):
    """DataTable misst neue Zeilen verzögert: Nach schnellem Neuzeichnen war Text abgeschnitten."""
    app = trg_app(Trigger("trg.go", cron="0 8 * * *"), Trigger("trg.param", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        panel = await open_tab(app, pilot, "trg.go")
        panel.action_show_all()  # direkt danach, ohne auf Textual zu warten
        table = app.query_one("#trigger-table")
        widths = [c.get_render_width(table) - 2 * table.cell_padding for c in table.ordered_columns]
        assert widths[1] >= len("◇ Mit Parameter") and widths[2] >= len("Beim Beenden von cremetui")


async def test_app_reports_trigger_events_to_achievements(trg_app):
    own, slow = Trigger("trg.go", cron="0 8 * * *"), Trigger("trg.slow", cron="0 8 * * *")
    app = trg_app(own, slow, Trigger("trg.again", kind=START), Trigger("trg.go", kind=EXIT))
    async with app.run_test(size=(120, 44)) as pilot:
        await wait_until(pilot, lambda: app.trophies.is_unlocked("perpetuum_mobile"))
        await idle(app, pilot)
        await app._fire(own, "Test")
        await idle(app, pilot)
        await app._fire(slow, "Test")
        await app._fire(slow, "Test")
        await wait_until(pilot, lambda: app.trophies.is_unlocked("stau"))
        plug(app).release = True
        await idle(app, pilot)
        assert not app.trophies.is_unlocked("erster_schritt")  # nichts davon selbst gestartet
        app.request_run("trg.again")
        await wait_until(pilot, lambda: app.return_code == RESTART_CODE)
    assert app.trophies.is_unlocked("it_support") and app.trophies.is_unlocked("letzte_worte")


async def test_trigger_never_opens_a_settings_dialog(trg_app):
    go = Trigger("system.appearance", cron="* * * * *")
    app = trg_app(go)
    async with app.run_test(size=(120, 44)) as pilot:
        await app._fire(go, "Test")
        await idle(app, pilot)
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 1 and app.history[-1].status == "ok"
