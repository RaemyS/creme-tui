"""Kleinere UI-Bausteine: Animationen, Theme-Picker, Plugins-Tab, CLI."""

import sys

from textual.command import CommandInput
from textual.widgets import Markdown

from conftest import wait_until
from creme.ui.widgets import MascotView, TopBar


async def test_animations_run_without_errors(make_app):
    app = make_app(animations=True)
    app.trophies.unlocked["schlafmuetze"] = "2026-01-01T00:00:00"  # sonst jubelt es nach dem Schlaf
    async with app.run_test() as pilot:
        bar = app.query_one(TopBar)
        bar._start_shimmer()
        for _ in range(10):
            bar._tick_animation()
        bar.set_status("läuft", busy=True)
        bar._tick_animation()
        mascot = app.query_one(MascotView)
        for state in ("working", "success", "error", "sleep", "idle"):
            mascot.set_state(state)
            await pilot.pause(0.3)
            assert mascot.state == state


async def test_mascot_falls_asleep_and_wakes(make_app):
    app = make_app()
    app.trophies.unlocked["schlafmuetze"] = "2026-01-01T00:00:00"  # sonst jubelt es beim Aufwachen
    async with app.run_test() as pilot:
        mascot = app.query_one(MascotView)
        mascot.SLEEP_AFTER = 0
        mascot._check_sleep()
        assert mascot.state == "sleep"
        await pilot.press("down")
        assert mascot.state == "idle"
        mascot.set_state("success")
        mascot.HOLD = {"success": -1}
        mascot._check_sleep()
        assert mascot.state == "idle"


async def test_ctrl_t_opens_theme_picker(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("ctrl+t"); await pilot.pause(0.5)
        assert app.screen.query_one(CommandInput).value == "Theme: "


async def test_plugins_tab_shows_setup_state_and_errors(make_app, creme_home):
    (creme_home / "plugins" / "bad.py").write_text("x = 1", encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        app.query_one("#tabs").active = "tab-plugins"; await pilot.pause()
        md = app.query_one("#plugins-info", Markdown).source
        assert "noch nicht eingerichtet" in md and "bad.py" in md and "settings.json" in md


async def test_settings_without_settings_plugin(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        app.action_settings("system"); await pilot.pause()
        assert type(app.screen).__name__ == "Screen"


def test_cli_version_and_usage(monkeypatch, capsys):
    import creme
    from creme.__main__ import main
    monkeypatch.setattr(sys, "argv", ["creme", "--version"])
    assert main() == 0 and f"cremetui {creme.__version__}" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["creme", "quatsch"])
    assert main() == 2


def test_no_accidental_overrides_of_textual_internals():
    """Eigene private Methoden dürfen keine Textual-Interna überschreiben (z.B. _render, _animate).

    Solche Kollisionen brechen still bei Textual-Updates – dieser Test fängt sie ab.
    """
    from creme.app import CremeApp
    from creme.ui import dialogs, notify, sessions, splash, triggers, widgets

    classes = [CremeApp, widgets.TopBar, widgets.MascotView, widgets.CommandMenu, widgets.OutputView,
               dialogs.ParamDialog, dialogs.ConfirmDialog, dialogs.HelpScreen, dialogs.SettingsDialog,
               sessions.SessionView, sessions.SessionBar, sessions.SessionTab, sessions.SessionClose,
               sessions.RunButton,
               splash.BootScreen, notify.NotifyDialog, notify.NotifyTable,
               triggers.TriggerPanel, triggers.TriggerDialog]
    clashes = []
    for cls in classes:
        inherited = set()
        for base in cls.__mro__[1:]:
            inherited |= set(vars(base))
        for name, value in vars(cls).items():
            func = getattr(value, "__func__", value)
            own = callable(func) and getattr(func, "__module__", "").startswith("creme")
            if own and name.startswith("_") and not name.startswith("__") and name in inherited:
                clashes.append(f"{cls.__name__}.{name}")
    assert clashes == []


async def test_no_instance_attribute_shadows_methods(make_app):
    """Laufzeit-Variante: Textual setzt Instanzattribute (z.B. self._animate) – sie dürfen
    keine unserer Methoden verdecken."""
    app = make_app()
    async with app.run_test():
        for widget in [app, *app.query("*")]:
            mod = type(widget).__module__
            if not mod.startswith("creme"):
                continue
            for name, value in vars(widget).items():
                cls_attr = getattr(type(widget), name, None)
                assert not (callable(cls_attr) and not callable(value)), f"{type(widget).__name__}.{name}"


async def test_command_list_groups_without_aliases(make_app):
    from textual.widgets import OptionList
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        lst = app.query_one("#commands", OptionList)
        ids = [o.id for o in lst.options]
        assert "plugin:obsidian" in ids and None in ids          # Kopfzeilen + Abstände
        assert all(lst.get_option_at_index(i).disabled for i, x in enumerate(ids)
                   if x is None or x.startswith("plugin:"))
        # Navigation überspringt Kopfzeilen und Abstände
        seen = set()
        for _ in range(len(ids) + 2):
            seen.add(app._selected_id())
            await pilot.press("down")
        assert seen == set(app.registry.commands) | {"ai:enable"}  # plus „KI aktivieren …“
        # keine Aliase in der Liste
        rendered = " ".join(str(lst.get_option_at_index(i).prompt.columns[0]._cells[0])
                            for i, x in enumerate(ids) if x and not x.startswith(("plugin:", "ai:")))
        assert "ndown" not in rendered and "double-it" not in rendered


async def test_palette_hides_aliases_but_finds_them(make_app):
    from textual.command import CommandList
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        await pilot.press(*"ndown"); await pilot.pause(0.5)
        prompt = str(app.screen.query_one(CommandList).get_option_at_index(0).prompt)
        assert "Notes holen" in prompt and "ndown" not in prompt


async def test_mascot_hidden_on_small_terminal(make_app):
    app = make_app()
    async with app.run_test(size=(110, 30)) as pilot:
        await pilot.pause()
        assert not app.query_one(MascotView).display
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        assert app.query_one(MascotView).display


def test_mascot_frames_are_pixel_art_and_consistent():
    from textual.content import Content
    from creme.plugins.faultier import MASCOT
    sizes = set()
    for state in ("idle", "working", "success", "error", "sleep"):
        for f in MASCOT.frames[state]:
            lines = Content.from_markup(f).plain.split("\n")
            sizes.add((len(lines), max(len(l) for l in lines)))
    assert sizes == {(11, 24)}  # alle Frames gleich gross → kein Springen


async def test_command_list_survives_theme_switch_via_palette(make_app):
    """Regression: Nach einem Theme-Wechsel über Ctrl+T war die Befehlsliste leer."""
    from textual.widgets import OptionList
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        app.query_one("#commands").select_command("obsidian.push")
        await pilot.press("ctrl+t"); await pilot.pause(0.4)
        await pilot.press(*"faultierhell"); await pilot.pause(0.4)
        await pilot.press("enter"); await pilot.pause(0.5)
        assert app.theme == "faultier-hell"
        lst = app.query_one("#commands", OptionList)
        assert lst.option_count > 10
        assert app._selected_id() == "obsidian.push"          # Auswahl bleibt erhalten
        screen_text = "\n".join("".join(seg.text for seg in strip)
                                for strip in app.screen._compositor.render_strips())
        assert "Notes holen" in screen_text and "OBSIDIAN NOTES" in screen_text


def test_no_widget_class_name_collides_with_textual():
    """Textual-CSS-Typselektoren gelten nach Klassenname. Heisst ein eigenes Widget wie ein
    Textual-Widget (z.B. „CommandList“ der Palette), greifen fremde Styles – so verschwand die
    Befehlsliste nach einem Theme-Wechsel."""
    import importlib
    import pkgutil

    import textual
    from textual.dom import DOMNode
    from creme.app import CremeApp
    from creme.ui import dialogs, widgets

    for info in pkgutil.walk_packages(textual.__path__, "textual."):
        try:
            importlib.import_module(info.name)
        except Exception:  # noqa: BLE001 – optionale Module ohne Abhängigkeiten
            pass

    def subclasses(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from subclasses(sub)

    textual_names = {c.__name__ for c in subclasses(DOMNode) if c.__module__.startswith("textual")}
    from creme.ui import notify, sessions, splash, triggers
    ours = [CremeApp, *[v for m in (widgets, dialogs, notify, sessions, splash, triggers) for v in vars(m).values()
                        if isinstance(v, type) and issubclass(v, DOMNode) and v.__module__.startswith("creme")]]
    clashes = sorted(c.__name__ for c in ours if c.__name__ in textual_names)
    assert clashes == []


async def test_command_menu_sorts_plugins_by_name(make_app, creme_home):
    """Plugins erscheinen alphabetisch nach Anzeigename (unabhängig von der Herkunft),
    die Befehle innerhalb eines Plugins in der vom Plugin definierten Reihenfolge."""
    (creme_home / "plugins" / "aaa.py").write_text(
        "from creme.api import Plugin\nplugin = Plugin('aaa', 'Zebra', 'Steht trotz ID zuletzt.')\n"
        "@plugin.command('zwei', 'Zweiter', 'Wurde zuerst definiert.')\nasync def zwei(ctx): ...\n"
        "@plugin.command('eins', 'Erster', 'Wurde danach definiert.')\nasync def eins(ctx): ...\n",
        encoding="utf-8")
    (creme_home / "plugins" / "zzz.py").write_text(
        "from creme.api import Plugin\nplugin = Plugin('zzz', 'alpha', 'Kleinschreibung zählt nicht.')\n"
        "@plugin.command('go', 'Los', 'Ein einfacher Befehl.')\nasync def go(ctx): ...\n",
        encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause()
        menu = app.query_one("#commands")
        ids = [menu.get_option_at_index(i).id for i in range(menu.option_count)]
        # KI-Abschnitt steht bewusst zuoberst und ist kein Plugin
        headers = [i.removeprefix("plugin:") for i in ids if i and i.startswith("plugin:") and i != "plugin:creme.ai"]
        names = [app.registry.plugins[h].plugin.name.casefold() for h in headers]
        assert names == sorted(names) and headers[0] == "zzz" and headers[-1] == "aaa"
        assert ids.index("aaa.zwei") < ids.index("aaa.eins")


# --------------------------------------------------------------------------- Coding-Agents


async def test_agent_settings_dialog_saves_shared_values(make_app, creme_home):
    import json

    from creme.ui.dialogs import SettingsDialog
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        await pilot.press(*"coding-agents"); await pilot.pause(0.5)
        await pilot.press("enter"); await pilot.pause(0.4)
        dlg = app.screen
        assert isinstance(dlg, SettingsDialog) and dlg.plugin.name == "Coding-Agents"
        dlg.query_one("#s-keep_shell").value = False
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert app.agent_launcher._values()["keep_shell"] is False  # wirkt sofort für alle Plugins
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))["creme.agents"]
    assert saved["keep_shell"] is False and saved["terminal"] == "auto"


async def test_agent_settings_taken_over_from_coding(make_app, creme_home):
    import json
    (creme_home / "settings.json").write_text(json.dumps(
        {"coding": {"roots": ["/x"], "terminal": "console", "agent_args": ["claude: --model opus"]}}),
        encoding="utf-8")
    app = make_app()
    async with app.run_test() as pilot:
        values = app.agent_values()
        assert values["terminal"] == "console" and values["agent_args"] == ["claude: --model opus"]
        app.action_agent_settings(); await pilot.pause(0.4)
        from creme.ui.dialogs import SettingsDialog
        assert isinstance(app.screen, SettingsDialog)
        await pilot.press("escape"); await pilot.pause(0.2)
        assert not isinstance(app.screen, SettingsDialog)


async def _click_command(app, pilot, full_id, times=1):
    """Klick auf die Zeile eines Befehls (jeder Eintrag der Liste ist eine Zeile hoch)."""
    menu = app._q("#commands")
    y = menu.get_option_index(full_id) - menu.scroll_offset.y
    assert 0 <= y < menu.size.height, "Eintrag nicht sichtbar"
    await pilot.click(menu, offset=(6, y), times=times)
    await pilot.pause()


async def test_click_only_selects_and_enter_runs(make_app, monkeypatch):
    app = make_app()
    async with app.run_test(size=(110, 60)) as pilot:
        await pilot.pause()
        started = []
        monkeypatch.setattr(app, "request_run", started.append)
        app._q("#commands").select_command("obsidian.push")
        await _click_command(app, pilot, "demo.double")
        assert app._selected_id() == "demo.double"
        await _click_command(app, pilot, "demo.double")   # auch ein späterer zweiter Klick löst nichts aus
        await _click_command(app, pilot, "plugin:demo")   # Kopfzeile: Auswahl bleibt
        assert app._selected_id() == "demo.double" and started == []
        assert app.focused is app._q("#commands")
        await pilot.press("enter"); await pilot.pause()
        assert started == ["demo.double"]


async def test_double_click_runs_once(make_app, monkeypatch):
    app = make_app()
    async with app.run_test(size=(110, 60)) as pilot:
        await pilot.pause()
        started = []
        monkeypatch.setattr(app, "request_run", started.append)
        app._q("#commands").select_command("obsidian.push")
        await _click_command(app, pilot, "plugin:demo", times=2)   # Kopfzeile: nichts
        assert started == []
        await _click_command(app, pilot, "demo.double", times=2)
        assert app._selected_id() == "demo.double" and started == ["demo.double"]
        await _click_command(app, pilot, "demo.double", times=3)   # Dreifachklick: nur ein Start
        assert started == ["demo.double"] * 2


async def test_run_button_runs_selection_from_every_tab(make_app, monkeypatch):
    from textual.widgets import TabbedContent
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        started = []
        monkeypatch.setattr(app, "request_run", started.append)
        app._q("#commands").select_command("demo.double")
        for tab in ("tab-output", "tab-history", "tab-plugins"):
            app._q(TabbedContent).active = tab
            await pilot.pause()
            button = app._q("#run-button")  # während des Druckeffekts ignoriert Textual weitere Klicks
            await wait_until(pilot, lambda: not button.has_class("-active"), what="Druckeffekt vorbei")
            await pilot.click("#run-button"); await pilot.pause()
            assert app.focused is app._q("#commands")     # Tastatur geht danach nahtlos weiter
        assert started == ["demo.double"] * 3


async def test_run_button_is_disabled_while_busy_or_without_selection(make_app):
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause()
        button = app._q("#run-button")
        assert not button.disabled and "Ausführen" in str(button.label)
        app.session.busy = True
        await pilot.pause()
        assert button.disabled and "läuft" in str(button.label)
        app.session.busy = False
        await pilot.pause()
        assert not button.disabled and "Ausführen" in str(button.label)
        app._q("#commands").highlighted = None
        app._update_detail()
        await pilot.pause()
        assert button.disabled


async def test_tab_underline_follows_late_layout(make_app):
    """Bug: Der Strich unter „Meldungen ♪“ blieb so kurz wie „Meldungen“. Textual misst beim Umbenennen
    manchmal vor dem neuen Layout; hier fehlt seine Nachricht ganz, damit das sicher passiert."""
    from textual.widgets import Tab, TabbedContent
    from textual.widgets._tabs import Underline
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        app.animation_level = "none"
        await pilot.pause()
        tabs = app._q(TabbedContent)
        tabs.active = "tab-plugins"
        await pilot.pause()
        tab, line = tabs.get_tab("tab-plugins"), tabs.query_one(Underline)
        with tab.prevent(Tab.Relabelled):
            tab.label = "Plugins mit Zusatz"
        await wait_until(pilot, lambda: tab.size.width == len("Plugins mit Zusatz"), what="Layout")
        await wait_until(pilot, lambda: line.highlight_end - line.highlight_start == tab.size.width,
                         timeout=2, what="Unterstrich so breit wie der Tab")


async def test_style_cache_follows_the_theme(make_app, monkeypatch):
    """Stile werden pro Theme gemerkt (die Palette zu berechnen ist teuer), nie über einen Wechsel hinaus."""
    from textual.color import Color

    from creme.ui.widgets import theme_style
    app = make_app()
    async with app.run_test() as pilot:
        seen = []
        for name in ("faultier-hell", "faultier", "faultier-hell"):
            app.theme = name
            await pilot.pause()
            style = theme_style(app.screen, "accent", bold=True)
            assert style.bold and style.color == Color.parse(app.get_css_variables()["accent"]).rich_color
            seen.append(style)
        assert seen[0] == seen[2] != seen[1]
        assert theme_style(app.screen, "gibt-es-nicht").color is None
        calls = []
        monkeypatch.setattr(app, "get_css_variables", lambda: calls.append(1))
        for _ in range(20):
            theme_style(app.screen, "accent")
        assert not calls


async def test_plugins_tab_counts_singular_and_lists_no_config_toml(make_app):
    """„1 Befehle“ hiess es früher, und eine config.toml gibt es seit 2.2 nicht mehr (nur noch einmalige Übernahme)."""
    app = make_app()
    async with app.run_test() as pilot:
        app.query_one("#tabs").active = "tab-plugins"; await pilot.pause()
        md = app.query_one("#plugins-info", Markdown).source
        assert "1 Befehl," in md or "1 Befehl ·" in md  # demo hat genau einen Befehl
        assert "1 Befehle" not in md and "config.toml" not in md
        assert "Einstellungen: `" in md and "settings.json" in md


async def test_plugin_header_detail_counts_singular(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        app.query_one("#commands").select_command("plugin:demo"); await pilot.pause()
        text = str(app.query_one("#detail").render())
        assert "1 Befehl" in text and "1 Befehle" not in text


async def test_top_bar_shows_the_version_next_to_the_name(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause()
        assert "cremetui v1.0.0" in str(app.query_one("#logo").render())
