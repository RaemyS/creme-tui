"""Kleinere UI-Bausteine: Animationen, Theme-Picker, Plugins-Tab, CLI."""

import sys

from textual.command import CommandInput
from textual.widgets import Markdown

from creme.ui.widgets import MascotView, TopBar


async def test_animations_run_without_errors(make_app):
    app = make_app(animations=True)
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
    from creme.__main__ import main
    monkeypatch.setattr(sys, "argv", ["creme", "--version"])
    assert main() == 0 and "creme" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["creme", "quatsch"])
    assert main() == 2


def test_no_accidental_overrides_of_textual_internals():
    """Eigene private Methoden dürfen keine Textual-Interna überschreiben (z.B. _render, _animate).

    Solche Kollisionen brechen still bei Textual-Updates – dieser Test fängt sie ab.
    """
    from creme.app import CremeApp
    from creme.ui import dialogs, widgets

    classes = [CremeApp, widgets.TopBar, widgets.MascotView, widgets.CommandList, widgets.OutputView,
               dialogs.ParamDialog, dialogs.ConfirmDialog, dialogs.HelpScreen, dialogs.SettingsDialog]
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
        assert seen == set(app.registry.commands)
        # keine Aliase in der Liste
        rendered = " ".join(str(lst.get_option_at_index(i).prompt.columns[0]._cells[0])
                            for i, x in enumerate(ids) if x and not x.startswith("plugin:"))
        assert "ndown" not in rendered and "fs24-convert" not in rendered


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
