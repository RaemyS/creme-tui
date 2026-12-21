"""TUI-Tests: Bedienabläufe über die echte Oberfläche (headless) per Pilot."""

import json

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
        assert app._selected_id() == "demo.double"  # erstes Plugin mit Befehlen, alphabetisch nach Name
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


VIELE_PLUGIN = '''
from creme.api import Param, Plugin
plugin = Plugin('viele', 'Viele', 'Lange Auswahl.')

@plugin.command('go', 'Repo wählen', 'Zeigt das gewählte Repo an.', hotkey='f9', params=[
    Param('repo', 'Repository', kind='choice', choices=[(f'r{i}', f'Repo {i}') for i in range(60)]),
    Param('svc', 'Services', kind='multi', choices=[(f's{i}', f'Service {i}') for i in range(60)]),
    Param('note', 'Notiz'),
])
async def go(ctx):
    ctx.success(f"repo={ctx.params['repo']}")
'''


async def test_param_dialog_long_choice_list_scrolls(make_app, creme_home):
    """Viele Optionen: Liste scrollt, Dialog bleibt im Bild und die Buttons erreichbar."""
    from textual.widgets import RadioSet

    (creme_home / "plugins" / "viele.py").write_text(VIELE_PLUGIN, encoding="utf-8")
    app = make_app()
    async with app.run_test(size=(110, 30)) as pilot:
        await pilot.press("f9")
        for _ in range(40):
            await pilot.pause(0.05)
            if isinstance(app.screen, ParamDialog):
                break
        dlg = app.screen
        assert isinstance(dlg, ParamDialog)
        radios = dlg.query_one("#p-repo", RadioSet)
        assert radios.outer_size.height < 20  # begrenzt statt 60+ Zeilen hoch
        assert radios.max_scroll_y > 0  # scrollt selbst
        screen = dlg.region
        for widget in (dlg.query_one(".dialog"), dlg.query_one("#ok"), dlg.query_one("#cancel")):
            assert screen.contains_region(widget.region), widget  # nichts rutscht aus dem Bild
        assert app.focused is dlg.query_one("#f-repo")  # Filter zuerst: gleich lostippen
        await pilot.press("down")  # ↓ = in die Liste
        assert app.focused is radios
        await pilot.press(*["down"] * 59, "enter")  # letztes Repo wählen
        await pilot.pause()
        assert radios.scroll_y > 0
        await pilot.press("ctrl+s")
        await wait_idle(app, pilot)
        assert "repo=r59" in output(app)


def test_filter_options():
    from creme.ui.dialogs import filter_options

    opts = [("prod-api", "API (Produktion)"), ("beta-web", "Web Beta"), ("rc-api", "API RC")]
    assert filter_options(opts, "") == [0, 1, 2]
    assert filter_options(opts, "  API ") == [0, 2]
    assert filter_options(opts, "api prod") == [0]  # alle Begriffe, Text oder Wert
    assert filter_options(opts, "beta-") == [1]  # Wert zählt auch
    assert filter_options(opts, "xyz") == []


async def _open_viele(app, pilot):
    await pilot.press("f9")
    for _ in range(40):
        await pilot.pause(0.05)
        if isinstance(app.screen, ParamDialog):
            return app.screen
    raise AssertionError("Dialog nicht offen")


async def test_param_dialog_filters_choice(make_app, creme_home):
    from textual.widgets import RadioButton, RadioSet

    (creme_home / "plugins" / "viele.py").write_text(VIELE_PLUGIN, encoding="utf-8")
    app = make_app()
    async with app.run_test(size=(110, 30)) as pilot:
        dlg = await _open_viele(app, pilot)
        radios = dlg.query_one("#p-repo", RadioSet)
        await pilot.press(*"repo 4"); await pilot.pause()
        shown = [b.label.plain for b in radios.query(RadioButton) if b.display]
        assert shown == [f"Repo {i}" for i in range(60) if "4" in str(i)]  # 4, 14, 24 … 54
        assert "15 von 60" in str(dlg.query_one("#n-repo").render())
        await pilot.press("down", "down", "down", "enter"); await pilot.pause()
        assert radios.pressed_button.label.plain in shown  # Ausgeblendete übersprungen

        filt = dlg.query_one("#f-repo")
        filt.focus(); filt.value = "zzz"; await pilot.pause()
        assert "Keine Treffer" in str(dlg.query_one("#n-repo").render())
        filt.value = "59"; await pilot.pause()
        await pilot.press("enter"); await pilot.pause()  # ein Treffer: Enter wählt ihn gleich
        assert app.focused is radios
        assert radios.pressed_button.label.plain == "Repo 59"
        filt.value = ""; await pilot.pause()
        assert str(dlg.query_one("#n-repo").render()) == ""
        assert all(b.display for b in radios.query(RadioButton))

        await pilot.press("ctrl+s")
        await wait_idle(app, pilot)
        assert "repo=r59" in output(app)


async def test_param_dialog_filter_keeps_hidden_multi_selection(make_app, creme_home):
    from textual.widgets import SelectionList

    plugin = VIELE_PLUGIN.replace("ctx.success(f\"repo={ctx.params['repo']}\")",
                                  "ctx.success('svc=' + ','.join(ctx.params['svc']))")
    (creme_home / "plugins" / "viele.py").write_text(plugin, encoding="utf-8")
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        dlg = await _open_viele(app, pilot)
        svc = dlg.query_one("#p-svc", SelectionList)
        filt = dlg.query_one("#f-svc")
        filt.value = "service 3"; await pilot.pause()
        assert svc.option_count == 15  # 3, 13 … 53 und 30–39
        svc.select("s33"); await pilot.pause()
        filt.value = "7"; await pilot.pause()  # s33 ausgeblendet, bleibt aber gewählt
        svc.select("s7"); await pilot.pause()
        filt.focus(); await pilot.press("enter"); await pilot.pause()  # Enter: nur zur Liste
        assert app.focused is svc
        filt.value = ""; await pilot.pause()
        assert svc.option_count == 60 and set(svc.selected) == {"s7", "s33"}
        filt.value = "service 3"; await pilot.pause()
        svc.deselect("s33"); await pilot.pause()
        svc.select("s30"); await pilot.pause()
        await pilot.press("ctrl+s")
        await wait_idle(app, pilot)
        assert "svc=s7,s30" in output(app)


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


async def test_system_action_opens_appearance_settings(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        app._q("#commands").select_command("system.appearance")
        await pilot.press("enter")
        await wait_idle(app, pilot)
        await pilot.pause(0.3)
        assert isinstance(app.screen, SettingsDialog) and app.screen.plugin.id == "creme"
        assert "Darstellung einstellen" in [r.title for r in app.history]


async def test_switching_off_plugins_offers_a_restart(make_app, creme_home):
    from creme import updater
    app = make_app()
    async with app.run_test(size=(120, 44)) as pilot:
        app.action_core_settings("creme.plugins"); await pilot.pause(0.4)
        assert isinstance(app.screen, SettingsDialog)
        app.screen.query_one("#s-disabled").select("werkstatt")
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("j"); await pilot.pause(0.3)
    assert app.return_code == updater.RESTART_CODE
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))
    assert saved["creme.plugins"] == {"disabled": ["werkstatt"]}


async def test_hotkeys_can_be_changed_and_take_effect_at_once(make_app, creme_home):
    app = make_app()
    async with app.run_test(size=(120, 44)) as pilot:
        app.action_core_settings("creme.hotkeys"); await pilot.pause(0.5)
        dlg = app.screen
        assert isinstance(dlg, SettingsDialog)
        dlg.query_one("#s-system__restart").value = "F9"
        dlg.query_one("#s-obsidian__pull").value = "-"
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert len(app.screen_stack) == 1
        assert app.registry.hotkeys["f9"] == "system.restart" and "f5" not in app.registry.hotkeys
        app.action_core_settings("creme.hotkeys"); await pilot.pause(0.5)
        app.screen.query_one("#s-demo__double").value = "F9"  # schon belegt → Hinweis
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert any(n.title == "Tastenkürzel" and "schon belegt" in n.message for n in app._notifications)
        assert not any("schon belegt" in e.message for e in app.registry.errors)
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))["creme.hotkeys"]
    assert saved["system.restart"] == "f9" and saved["obsidian.pull"] == ""


def test_hotkey_field_validation():
    from creme.config import _check_key
    assert _check_key("F12") is None and _check_key("-") is None and _check_key("") is None
    assert _check_key("f1") and _check_key("ctrl+x") and _check_key("f13")
