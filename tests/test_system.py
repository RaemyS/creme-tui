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
