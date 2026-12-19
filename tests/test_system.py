from creme import paths
from creme.plugins.system import plugin
from creme.testing import run_command


async def test_open_logs_and_plugins(monkeypatch):
    opened = []
    monkeypatch.setattr("creme.plugins.system.open_path", opened.append)
    assert (await run_command(plugin, "logs")).ok
    assert (await run_command(plugin, "plugins")).ok
    assert opened == [paths.log_dir(), paths.user_plugin_dir()]


async def test_open_config_uses_editor(monkeypatch):
    from creme.config import load_config
    load_config()
    started = []
    monkeypatch.setenv("EDITOR", "myeditor")
    monkeypatch.setattr("creme.plugins.system.subprocess.Popen", lambda args: started.append(args))
    res = await run_command(plugin, "config")
    assert res.ok and started == [["myeditor", str(paths.config_file())]]


async def test_open_config_missing_file():
    res = await run_command(plugin, "config")
    assert res.status == "error" and "fehlt" in res.message


async def test_check_updates_current():
    from creme.api import UpdateStatus
    res = await run_command(plugin, "updates", updates=UpdateStatus())
    assert res.ok and res.has("success", "aktuell")


async def test_check_updates_lists_new_commits():
    from creme.api import UpdateStatus
    commits = [f"Änderung {i}" for i in range(12)]
    res = await run_command(plugin, "updates", updates=UpdateStatus(commits=commits))
    assert res.ok and res.has("info", "12 neue Änderungen")
    assert res.has("out", "Änderung 0") and res.has("out", "Änderung 9") and not res.has("out", "Änderung 10")
    assert res.has("out", "2 weitere") and res.has("success", "creme aktualisieren")
    one = await run_command(plugin, "updates", updates=UpdateStatus(commits=["Fix"]))
    assert one.has("info", "1 neue Änderung:")


async def test_check_updates_not_possible():
    from creme.api import UpdateStatus
    res = await run_command(plugin, "updates", updates=UpdateStatus(reason="kein Netz.", hint="VPN prüfen."))
    assert res.status == "error" and "nicht möglich: kein Netz." in res.message
    assert "VPN prüfen." in res.output


async def test_check_updates_without_app_is_not_available():
    res = await run_command(plugin, "updates")
    assert res.status == "error" and "nicht verfügbar" in res.message


async def test_check_for_updates_never_raises():
    from creme.api import CommandContext
    async def broken():
        raise RuntimeError("kaputt")
    ctx = CommandContext(plugin.commands[0], {}, {}, lambda *_a: None, None, broken)
    status = await ctx.check_for_updates()
    assert not status.checked and "kaputt" in status.reason
