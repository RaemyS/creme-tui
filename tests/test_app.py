"""TUI-Tests: Bedienabläufe über die echte Oberfläche (headless) per Pilot."""

from textual.command import CommandList

from conftest import wait_idle
from creme.ui.dialogs import ConfirmDialog, HelpScreen, ParamDialog, SettingsDialog
from creme.ui.widgets import MascotView, OutputView


def output(app):
    return "\n".join(p.text for k, p in app.query_one(OutputView)._entries if k == "line")


async def test_start_navigation_help(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        assert app.theme == "faultier"
        assert app._selected_id() == "coding.session"  # erstes Plugin mit Befehlen, alphabetisch nach Name
        await pilot.press("f1"); await pilot.pause()
        assert isinstance(app.screen, HelpScreen)
        await pilot.press("escape"); await pilot.pause()
        assert not isinstance(app.screen, HelpScreen)


async def test_first_use_requires_settings_then_runs(make_app, repos, creme_home):
    a, _ = repos
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        await pilot.press("f7")  # Status → Obsidian ist noch nicht eingerichtet
        await pilot.pause()
        assert isinstance(app.screen, SettingsDialog) and app.screen.first_run

        # ungültiger Pfad → Fehlermeldung, Dialog bleibt offen
        app.screen.query_one("#s-repo_path").value = str(creme_home / "gibts-nicht")
        await pilot.press("ctrl+s"); await pilot.pause()
        assert isinstance(app.screen, SettingsDialog)
        assert "existiert nicht" in str(app.screen.query_one("#se-repo_path").render())

        app.screen.query_one("#s-repo_path").value = str(a)
        await pilot.press("ctrl+s")
        await wait_idle(app, pilot)
        assert app.history[-1].command_id == "obsidian.status" and app.history[-1].status == "ok"
        assert not app.registry.needs_setup("obsidian")
        assert (creme_home / "settings.json").exists()

        # zweiter Aufruf: kein Dialog mehr
        await pilot.press("f7"); await wait_idle(app, pilot)
        assert len(app.history) == 2


async def test_first_use_cancel_does_not_run(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("f5"); await pilot.pause()
        assert isinstance(app.screen, SettingsDialog)
        await pilot.press("escape"); await pilot.pause()
        assert not app._busy and app.history == []


async def test_ctrl_e_edits_settings_anytime(make_app, configure, repos):
    configure("obsidian", repo_path=str(repos[0]), conflict_files=["x.json"], default_commit_message="m")
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        app.query_one("#commands").select_command("obsidian.pull")
        await pilot.pause()
        await pilot.press("ctrl+e"); await pilot.pause()
        dlg = app.screen
        assert isinstance(dlg, SettingsDialog) and not dlg.first_run
        assert dlg.query_one("#s-conflict_files").text == "x.json"
        dlg.query_one("#s-conflict_files").text = "a.json\nb.json"
        await pilot.press("ctrl+s"); await pilot.pause()
        assert app.registry.plugins["obsidian"].config["conflict_files"] == ["a.json", "b.json"]


async def test_settings_defaults_button(make_app, configure, repos):
    configure("obsidian", repo_path=str(repos[0]), conflict_files=["x.json"], default_commit_message="m")
    app = make_app()
    async with app.run_test(size=(110, 50)) as pilot:
        app.action_settings("obsidian"); await pilot.pause()
        await pilot.click("#defaults"); await pilot.pause()
        assert ".obsidian/workspace.json" in app.screen.query_one("#s-conflict_files").text


async def test_param_dialog_and_run(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause()
        app.query_one("#commands").select_command("demo.double")
        await pilot.press("enter"); await pilot.pause()
        assert isinstance(app.screen, ParamDialog)
        await pilot.press("enter"); await pilot.pause()   # leer, Pflichtfeld → Fehler
        assert isinstance(app.screen, ParamDialog)
        await pilot.press(*"21"); await pilot.press("enter")
        await wait_idle(app, pilot)
        assert "21 × 2 = 42" in output(app)
        assert app.query_one(MascotView).state == "success"


async def test_confirm_dialog_blocks_until_answered(make_app, configure, repos):
    configure("obsidian", repo_path=str(repos[0]), conflict_files=["x.json"], default_commit_message="m")
    app = make_app()
    async with app.run_test() as pilot:
        app.request_run("obsidian.fix"); await pilot.pause()
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("n"); await pilot.pause()
        assert app.history == [] and not app._busy


async def test_failing_command_shows_error_and_survives(make_app, configure, creme_home):
    configure("obsidian", repo_path=str(creme_home / "weg"), conflict_files=["x"], default_commit_message="m")
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("f5"); await wait_idle(app, pilot)
        assert app.history[-1].status == "error"
        assert app.query_one(MascotView).state == "error"
        assert "Pfad nicht gefunden" in output(app)


async def test_plugin_crash_is_contained(make_app, creme_home):
    (creme_home / "plugins" / "boom.py").write_text(
        "from creme.api import Plugin\nplugin = Plugin('boom', 'Boom', 'Stürzt ab.')\n"
        "@plugin.command('go', 'Go', 'Wirft eine Exception.', hotkey='f9')\n"
        "async def go(ctx):\n    raise RuntimeError('kaputt')\n", encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("f9"); await wait_idle(app, pilot)
        assert "Plugin-Fehler: RuntimeError: kaputt" in app.history[-1].message
        assert app.is_running


async def test_broken_plugin_listed_but_app_starts(make_app, creme_home):
    (creme_home / "plugins" / "bad.py").write_text("import gibtsnicht", encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause()
        assert any("bad.py" in e.source for e in app.registry.errors)
        assert app.registry.commands


async def test_cancel_running_command(make_app, creme_home):
    (creme_home / "plugins" / "slow.py").write_text(
        "import sys\nfrom creme.api import Plugin\nplugin = Plugin('slow', 'Slow', 'Langsam.')\n"
        "@plugin.command('go', 'Go', 'Schläft sehr lange.', hotkey='f9')\n"
        "async def go(ctx):\n    await ctx.run([sys.executable, '-c', 'import time; time.sleep(30)'])\n",
        encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("f9"); await pilot.pause(1.0)
        assert app._busy
        await pilot.press("f9"); await pilot.pause()   # Doppelstart wird verhindert
        await pilot.press("escape"); await wait_idle(app, pilot)
        assert [r.status for r in app.history] == ["cancelled"]


async def test_palette_finds_aliases_and_settings(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        for query, expected in (("nup", "Notes hochladen"), ("double-it", "Zahl verdoppeln"),
                                ("einstellungen obs", "Einstellungen: ✎ Obsidian Notes")):
            await pilot.press("ctrl+p"); await pilot.pause(0.2)
            await pilot.press(*query); await pilot.pause(0.5)
            first = app.screen.query_one(CommandList).get_option_at_index(0)
            assert expected in str(first.prompt), query
            await pilot.press("escape"); await pilot.pause(0.2)


async def test_theme_switch_persists(make_app, creme_home):
    app = make_app()
    async with app.run_test() as pilot:
        app.apply_theme("faultier-hell"); await pilot.pause()
        assert app.theme == "faultier-hell"
    app2 = make_app()
    async with app2.run_test() as pilot:
        assert app2.theme == "faultier-hell"


async def test_history_replay(make_app):
    app = make_app()
    async with app.run_test(size=(110, 36)) as pilot:
        await pilot.pause()
        app.query_one("#commands").select_command("demo.double")
        await pilot.press("enter"); await pilot.pause()
        await pilot.press(*"1000"); await pilot.press("enter"); await wait_idle(app, pilot)
        await pilot.press("ctrl+l"); await pilot.pause()
        assert output(app) == ""
        app.query_one("#tabs").active = "tab-history"; await pilot.pause()
        app.query_one("#history").focus(); await pilot.press("enter"); await pilot.pause()
        assert "1000 × 2 = 2000" in output(app)


WAHL_PLUGIN = '''
from creme.api import Param, Plugin
plugin = Plugin('wahl', 'Wahl', 'Auswahl-Parameter.')

def services(cfg):
    return [('api', 'API'), ('web', 'Web'), ('db', 'Datenbank')]

def kaputt(cfg):
    raise RuntimeError('docker fehlt')

@plugin.command('go', 'Auswählen', 'Zeigt die gewählten Werte an.', hotkey='f9', params=[
    Param('env', 'Environment', kind='choice', choices=[('beta', 'Beta'), ('rc', 'RC')], required=True),
    Param('svc', 'Services', kind='multi', choices=services, default=['web']),
    Param('extra', 'Extra', kind='multi', choices=kaputt),
])
async def go(ctx):
    ctx.success(f"{ctx.params['env']}|{','.join(ctx.params['svc'])}|{ctx.params['extra']}")

@plugin.command('leer', 'Ohne Optionen', 'Nur ein Auswahl-Parameter ohne Optionen.', hotkey='f10', params=[
    Param('env', 'Environment', kind='choice', choices=[], default='beta'),
])
async def leer(ctx):
    ctx.success(f"env={ctx.params['env']}")
'''


async def test_param_dialog_with_choices(make_app, creme_home):
    from textual.widgets import RadioSet, SelectionList

    (creme_home / "plugins" / "wahl.py").write_text(WAHL_PLUGIN, encoding="utf-8")
    app = make_app()
    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press("f9")
        for _ in range(40):  # Optionen werden im Thread geladen
            await pilot.pause(0.05)
            if isinstance(app.screen, ParamDialog):
                break
        dlg = app.screen
        assert isinstance(dlg, ParamDialog)
        assert isinstance(app.focused, RadioSet)  # erstes Feld ist die Auswahl
        assert list(dlg.query_one("#p-svc", SelectionList).selected) == ["web"]  # Default vorgewählt
        assert dlg.query_one("#p-extra", SelectionList).disabled
        assert "docker fehlt" in "\n".join(str(s.render()) for s in dlg.query(".field-error"))

        await pilot.press("ctrl+s"); await pilot.pause()  # Pflichtauswahl fehlt
        assert isinstance(app.screen, ParamDialog)
        assert "erforderlich" in str(dlg.query_one("#e-env").render())

        await pilot.press("down", "enter")  # RC wählen
        dlg.query_one("#p-svc", SelectionList).select("db")
        await pilot.press("ctrl+s")
        await wait_idle(app, pilot)
        assert "rc|web,db|[]" in output(app)

        await pilot.press("f10")
        for _ in range(40):
            await pilot.pause(0.05)
            if isinstance(app.screen, ParamDialog):
                break
        assert "Keine Auswahl verfügbar" in "\n".join(str(s.render()) for s in app.screen.query(".field-hint"))
        assert app.focused is app.screen.query_one("#ok")
        await pilot.press("enter")
        await wait_idle(app, pilot)
        assert "env=beta" in output(app)
