import asyncio
import json
import sys

import pytest

from creme.api import CommandContext, CommandError, Param, Plugin
from creme.config import load_config
from creme.logs import load_history
from creme.registry import discover
from creme.runner import execute


def test_param_parse():
    assert Param("n", "N", kind="int").parse(" 42 ") == 42
    assert Param("f", "F", kind="float").parse("1013,25") == 1013.25
    assert Param("s", "S").parse("") is None
    with pytest.raises(ValueError, match="ganze Zahl"):
        Param("n", "N", kind="int").parse("abc")


def test_plugin_validation():
    with pytest.raises(ValueError):
        Plugin("Bad Id", "x")
    p = Plugin("ok", "OK")
    with pytest.raises(TypeError):
        p.command("sync", "S", "d")(lambda ctx: None)


def test_no_config_file_is_created(creme_home):
    cfg = load_config()
    assert cfg.error is None and cfg.animations and cfg.update_check and not cfg.disabled_plugins
    assert not (creme_home / "config.toml").exists()


def test_old_config_toml_is_taken_over_and_deleted(creme_home, configure):
    configure("creme", animations=True)  # schon Gespeichertes hat Vorrang
    (creme_home / "config.toml").write_text(
        'theme = "kiesel"\nanimations = false\nsplash = false\n[update]\ncheck = false\n'
        '[plugins]\ndisabled = ["system", "werkstatt"]\n[plugins.obsidian]\nnetwork_timeout = 5\n'
        '[hotkeys]\n"system.restart" = "F9"\n', encoding="utf-8")
    cfg = load_config()
    assert cfg.error is None and not (creme_home / "config.toml").exists()
    assert cfg.animations and not cfg.splash and not cfg.update_check
    assert cfg.disabled_plugins == {"system", "werkstatt"} and cfg.hotkeys == {"system.restart": "f9"}
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))
    assert saved["obsidian"] == {"network_timeout": 5}
    assert load_config().disabled_plugins == {"system", "werkstatt"}  # bleibt ohne Datei erhalten


def test_broken_old_config_toml_is_kept_as_backup(creme_home):
    (creme_home / "config.toml").write_text("theme = [kaputt", encoding="utf-8")
    cfg = load_config()
    assert cfg.error and "config.toml.bak" in cfg.error
    assert (creme_home / "config.toml.bak").exists() and not (creme_home / "config.toml").exists()
    assert load_config().error is None


def test_discover_builtin_and_broken_user_plugin(creme_home, sample_plugins):
    (creme_home / "plugins" / "broken.py").write_text("raise RuntimeError('boom')", encoding="utf-8")
    (creme_home / "plugins" / "empty.py").write_text("x = 1", encoding="utf-8")
    (creme_home / "plugins" / "zz_hello.py").write_text(  # lädt nach obsidian.py
        "from creme.api import Plugin\n"
        "plugin = Plugin('hello', 'Hallo')\n"
        "@plugin.command('hi', 'Hi', 'sagt hi', hotkey='f5')\n"
        "async def hi(ctx): ctx.success('hi')\n",
        encoding="utf-8",
    )
    reg = discover(load_config())
    assert "obsidian.push" in reg.commands and "hello.hi" in reg.commands
    assert {"faultier", "faultier-hell"} <= set(reg.themes)
    messages = " | ".join(e.message for e in reg.errors)
    assert "boom" in messages and "keine Variable 'plugin'" in messages
    assert "schon belegt" in messages  # f5 gehört bereits obsidian.pull
    assert reg.hotkeys["f5"] == "obsidian.pull"


def test_disabled_plugin(creme_home, configure):
    configure("creme.plugins", disabled=["system"])
    reg = discover(load_config())
    assert "system" in reg.skipped and not any(k.startswith("system.") for k in reg.commands)


def _cmd(handler):
    p = Plugin("t", "T")
    p.command("c", "Test", "d")(handler)
    return p.commands[0]


async def _run(handler):
    lines = []
    rec = await execute(_cmd(handler), {}, {}, lambda r, l: lines.append(l))
    return rec, lines


async def test_runner_ok_and_history():
    async def h(ctx: CommandContext):
        ctx.info("hallo")
        res = await ctx.run([sys.executable, "-c", "print('aus prozess')"])
        assert res.stdout == "aus prozess"
    rec, lines = await _run(h)
    assert rec.status == "ok"
    assert any(l.text == "aus prozess" and l.level == "out" for l in lines)
    assert load_history()[-1]["status"] == "ok"


async def test_runner_command_error_with_hint():
    async def h(ctx):
        raise CommandError("geht nicht", hint="so geht's")
    rec, lines = await _run(h)
    assert rec.status == "error" and rec.message == "geht nicht"
    assert any("so geht's" in l.text for l in lines)


async def test_runner_unexpected_exception():
    async def h(ctx):
        1 / 0
    rec, _ = await _run(h)
    assert rec.status == "error" and "ZeroDivisionError" in rec.message


async def test_runner_missing_program_and_exit_code():
    async def missing(ctx):
        await ctx.run(["gibt-es-nicht-xyz"])
    rec, _ = await _run(missing)
    assert rec.status == "error" and "nicht gefunden" in rec.message

    async def failing(ctx):
        await ctx.run([sys.executable, "-c", "import sys; sys.exit(3)"])
    rec, _ = await _run(failing)
    assert rec.status == "error" and "Exit-Code 3" in rec.message


async def test_runner_cancel_kills_process():
    async def slow(ctx):
        await ctx.run([sys.executable, "-c", "import time; time.sleep(30)"])
    task = asyncio.create_task(_run(slow))
    await asyncio.sleep(1.0)
    task.cancel()
    rec, _ = await asyncio.wait_for(task, 10)
    assert rec.status == "cancelled"


async def test_run_timeout():
    async def slow(ctx):
        await ctx.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
    rec, _ = await _run(slow)
    assert rec.status == "error" and "Zeitüberschreitung" in rec.message


def test_pixel_art_half_blocks():
    from creme.api import pixel_art
    markup = pixel_art(["AB.", "A.B"], {"A": "#111111", "B": "#222222"})
    # A über A = Vollblock, B über nichts = oberer Halbblock, nichts über B = unterer Halbblock
    assert markup == "[#111111]█[/][#222222]▀▄[/]"
    assert pixel_art(["AB"], {"A": "#111111", "B": "#222222"}).count("▀") == 2  # ungerade → aufgefüllt
    assert pixel_art(["AA"], {"A": "#111111"}) == "[#111111]▀▀[/]"          # gleiche Stile zusammengefasst
    assert "on" in pixel_art(["A", "B"], {"A": "#111111", "B": "#222222"})
    with pytest.raises(ValueError, match="Palette"):
        pixel_art(["X"], {})


def test_param_choice_and_multi():
    opts = [("beta", "Beta"), ("rc", "RC")]
    choice = Param("env", "Environment", kind="choice", choices=opts)
    assert choice.parse("rc", opts) == "rc"
    assert choice.parse(None, opts) is None and choice.parse("", opts) is None
    assert choice.parse("egal") == "egal"  # ohne Optionen keine Prüfung
    with pytest.raises(ValueError, match="ungültige Auswahl"):
        choice.parse("prod", opts)

    multi = Param("svc", "Services", kind="multi", choices=opts)
    assert multi.parse(["beta", "rc"], opts) == ["beta", "rc"]
    assert multi.parse(None, opts) == [] and multi.parse("rc", opts) == ["rc"]
    with pytest.raises(ValueError, match="unbekannte Auswahl x"):
        multi.parse(["x"], opts)
    with pytest.raises(ValueError, match="mindestens eine Auswahl"):
        Param("svc", "Services", kind="multi", required=True).parse([], opts)


def test_param_choices_from_function_get_config():
    p = Param("reg", "Registry", kind="choice", choices=lambda cfg: [(k, cfg[k]) for k in ("a", "b")])
    assert p.resolve_choices({"a": "https://a", "b": 2}) == [("a", "https://a"), ("b", "2")]
    assert Param("x", "X").resolve_choices({}) == []


def test_discover_loads_plugin_collections(creme_home):
    """Unterordner ohne __init__.py (z.B. je ein Git-Repo) ergeben zusammen die eigenen Plugins."""
    plugins = creme_home / "plugins"
    for folder, pid in (("personal", "hallo"), ("common", "gemein")):
        (plugins / folder / ".git").mkdir(parents=True)
        (plugins / folder / f"{pid}.py").write_text(
            f"from creme.api import Plugin\nplugin = Plugin('{pid}', '{pid}', 'Aus {folder}.')\n"
            f"@plugin.command('go', 'Go', 'Tut nichts Besonderes.')\nasync def go(ctx): ...\n", encoding="utf-8")
        (plugins / folder / "tests").mkdir()
        (plugins / folder / "tests" / "test_x.py").write_text("raise RuntimeError('kein Plugin')")
    (plugins / "common" / "same.py").write_text("x = 1", encoding="utf-8")   # Fehler, aber kein Absturz
    (plugins / "personal" / "same.py").write_text(                          # gleicher Dateiname, eigenes Modul
        "from creme.api import Plugin\nplugin = Plugin('same', 'Same', 'Gleicher Name.')\n"
        "@plugin.command('go', 'Go', 'Tut nichts Besonderes.')\nasync def go(ctx): ...\n", encoding="utf-8")
    (plugins / "_aus").mkdir()
    (plugins / "_aus" / "x.py").write_text("raise RuntimeError('nie geladen')")
    reg = discover(load_config())
    assert reg.plugins["hallo"].source == "benutzer:personal/hallo.py"
    assert reg.plugins["gemein"].source == "benutzer:common/gemein.py"
    assert "same.go" in reg.commands
    sources = [e.source for e in reg.errors]
    assert sources == ["benutzer:common/same.py"]


def test_plugin_collection_helpers(tmp_path):
    from creme import paths
    tmp_path = tmp_path / "plugins"
    tmp_path.mkdir()
    (tmp_path / "a.py").write_text("")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / "b.py").write_text("")
    (tmp_path / "Tests").mkdir()
    (tmp_path / ".git").mkdir()
    assert paths.plugin_collections(tmp_path) == [tmp_path / "repo"]
    assert paths.user_plugin_entries(tmp_path) == [(None, tmp_path / "a.py"), (None, tmp_path / "pkg"),
                                                   (tmp_path / "repo", tmp_path / "repo" / "b.py")]
    assert paths.plugin_collections(tmp_path / "fehlt") == [] and paths.plugin_entries(tmp_path / "fehlt") == []


@pytest.mark.parametrize("block", [1, 7, 1 << 18])
def test_last_lines_reads_only_the_end(tmp_path, block):
    from creme.logs import _last_lines
    file = tmp_path / "history.jsonl"
    file.write_bytes("eins\nzwei ü\r\ndrei\n".encode())
    assert [line.strip() for line in _last_lines(file, 2, block)] == ["zwei ü", "drei"]
    assert len(_last_lines(file, 99, block)) == 3 and _last_lines(file, 0, block) == []
    file.write_bytes(b"ohne\nUmbruch")
    assert _last_lines(file, 1, block) == ["Umbruch"]
    file.write_bytes(b"")
    assert _last_lines(file, 5, block) == []
