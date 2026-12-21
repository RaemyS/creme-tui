"""Migrationsanleitungen: was offen ist, der Befehl dazu und die Frage beim Start."""

import json

import pytest

from creme import migration
from creme.config import Config
from creme.registry import discover
from creme.testing import run_command
from conftest import wait_until

PLUGIN = '''from creme.api import Plugin
plugin = Plugin("{id}", "{id}", "Ein Test-Plugin."{core})
@plugin.command("go", "Los", "Macht nichts Besonderes.")
async def go(ctx): ctx.out("ok")
'''


@pytest.fixture
def add_plugin(creme_home):
    def _add(name, core=None, folder="", source=None):
        target = creme_home / "plugins" / folder
        target.mkdir(exist_ok=True)
        text = source or PLUGIN.format(id=name, core=f', core="{core}"' if core else "")
        (target / f"{name}.py").write_text(text, encoding="utf-8")
        return target / f"{name}.py"
    return _add


@pytest.fixture
def guides(tmp_path, monkeypatch):
    """Anleitungen für 2.0.0, 2.10.0 und 3.0.0, laufende Version 2.10.1."""
    folder = tmp_path / "guides"
    folder.mkdir()
    for version in ("2.10.0", "2.0.0", "3.0.0"):
        (folder / f"{version}.md").write_text("# Migration", encoding="utf-8")
    monkeypatch.setattr(migration, "GUIDES", folder)
    monkeypatch.setattr(migration, "CURRENT", "2.10.1")
    return folder


def _find():
    return migration.find(discover(Config({})))


def test_parse_version():
    assert migration.parse_version("2.10.0") > migration.parse_version("2.9.9") > migration.parse_version("")
    assert migration.parse_version("2") == (2, 0, 0) and migration.parse_version(None) == (0, 0, 0)


def test_shipped_guides_and_builtin_plugins():
    names = [p.stem for p in migration.GUIDES.glob("*.md")]
    assert "2.0.0" in names and all(n.count(".") == 2 for n in names)
    newest = max(map(migration.parse_version, names))
    for loaded in discover(Config({})).plugins.values():
        assert not loaded.external and migration.parse_version(loaded.plugin.core) >= newest


def test_nothing_pending_without_own_plugins_or_when_adapted(guides, add_plugin):
    assert _find() is None  # frische Installation
    add_plugin("neu", core="2.10.0")
    assert _find() is None


def test_only_guides_since_the_oldest_plugin_and_up_to_the_current_version(guides, add_plugin):
    add_plugin("mittel", core="2.0.0")
    found = _find()
    assert [g.stem for g in found.guides] == ["2.10.0"] and found.version == "2.10.0"
    add_plugin("alt", folder="sammlung")
    found = _find()
    assert [g.stem for g in found.guides] == ["2.0.0", "2.10.0"]
    assert sorted(p.name for p in found.plugins) == ["alt.py", "mittel.py"]


def test_plugins_that_do_not_load_count_too(guides, add_plugin):
    add_plugin("kaputt", source='from creme.api import GibtsNicht\n')
    add_plugin("angepasst", source='from creme.api import GibtsNicht\nplugin = Plugin(core="2.10.0")\n')
    assert [p.name for p in _find().plugins] == ["kaputt.py"]


async def test_command_starts_an_agent_with_guides_and_plugins(guides, add_plugin, creme_home):
    add_plugin("alt", folder="sammlung")
    cmd = migration.make_command(_find())
    assert cmd.full_id == migration.MIGRATE_ID and "alt.py" in cmd.description
    result = await run_command(cmd.plugin, "migrate", {"agent": "claude"}, agents=["claude"])
    assert result.ok
    launch = result.launches[0]
    assert str(launch.cwd) == str(creme_home / "plugins")


def test_prompt_names_guides_plugins_and_version(guides, add_plugin):
    path = add_plugin("alt", folder="sammlung")
    prompt = migration.build_prompt(_find())
    assert str(guides / "2.0.0.md") in prompt and str(guides / "2.10.0.md") in prompt
    assert f"{path.parent}: alt.py" in prompt and 'core="2.10.0"' in prompt


async def test_command_without_agent_fails_with_hint(guides, add_plugin):
    add_plugin("alt")
    result = await run_command(migration.make_command(_find()).plugin, "migrate", agents=[])
    assert not result.ok and not result.launches


def test_check_lists_pending_migration_but_stays_green(guides, add_plugin, capsys):
    from creme.__main__ import check
    add_plugin("alt")
    assert check() == 0
    out = capsys.readouterr().out
    assert "Migration auf 2.10.0 offen: alt.py" in out


# --------------------------------------------------------------------------- Oberfläche


@pytest.fixture
def migrating_app(make_app, guides, monkeypatch):
    def _make():
        monkeypatch.setattr(migration, "CURRENT", "2.10.1")  # make_app stellt auf „nichts offen“
        return make_app()
    return _make


def _state(home):
    return json.loads((home / "state.json").read_text(encoding="utf-8"))


async def test_no_is_remembered_and_the_action_stays(migrating_app, creme_home, guides, monkeypatch):
    from creme.app import CremeApp
    from creme.ui.dialogs import ConfirmDialog
    app = migrating_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Frage nach der Migration")
        assert "demo.py" in app.screen.message and "eigene Gefahr" in app.screen.message
        await pilot.press("n"); await pilot.pause(0.2)
        menu = app._q("#commands")
        ids = [o.id for o in menu.options]
        assert ids.index("plugin:migrate") < ids.index(migration.MIGRATE_ID) == 1
        assert menu.selected_id != migration.MIGRATE_ID  # nie von selbst gewählt
        menu.select_command(migration.MIGRATE_ID); await pilot.pause()
        assert "Breaking Changes migrieren" in str(app._q("#detail").render())
    assert _state(creme_home)["migration_declined"] == "2.10.0"

    app = migrating_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 1 and migration.MIGRATE_ID in app.registry.commands

    monkeypatch.setattr(migration, "CURRENT", "3.0.0")  # neue Anleitung → wieder fragen
    app = CremeApp(config=Config({"animations": False, "update": {"check": False}}))
    async with app.run_test(size=(120, 40)) as pilot:
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Frage zur neuen Version")


async def test_yes_opens_the_agent_dialog(migrating_app, creme_home):
    from creme.ui.dialogs import ConfirmDialog, ParamDialog
    app = migrating_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Frage nach der Migration")
        await pilot.press("j")
        await wait_until(pilot, lambda: isinstance(app.screen, ParamDialog), what="Dialog mit Agent-Auswahl")
    assert not (creme_home / "state.json").exists() or "migration_declined" not in _state(creme_home)


async def test_nothing_shown_when_nothing_is_pending(make_app):
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause(0.3)
        assert len(app.screen_stack) == 1 and migration.MIGRATE_ID not in app.registry.commands
