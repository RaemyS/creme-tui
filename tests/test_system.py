import pytest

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
    assert res.has("out", "2 weitere") and res.has("success", "Update verfügbar")
    one = await run_command(plugin, "updates", updates=UpdateStatus(commits=["Fix"]))
    assert one.has("info", "cremetui: 1 neue Änderung")


async def test_check_updates_lists_plugin_repos_and_problems():
    from creme.api import UpdateStatus
    status = UpdateStatus(plugins={"common": ["Neues Theme"]}, plugin_problems=["personal: kein Upstream"])
    assert status.available
    res = await run_command(plugin, "updates", updates=status)
    assert res.ok and res.has("out", "cremetui ist aktuell") and res.has("info", "Plugins „common“: 1 neue")
    assert res.has("out", "Neues Theme") and res.has("warn", "kein Upstream") and res.has("success", "Update")
    only_problem = UpdateStatus(reason="kein git-Klon.", plugin_problems=["common: nicht erreichbar"])
    res = await run_command(plugin, "updates", updates=only_problem)
    assert res.ok and res.has("warn", "cremetui: nicht geprüft") and res.has("success", "siehe Hinweise")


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


# ---- Plugin-Repo hinzufügen

from conftest import git  # noqa: E402

from creme import paths  # noqa: E402
from creme.plugins.system import check_folder_name, repo_folder_name  # noqa: E402


def test_repo_folder_name():
    assert repo_folder_name("https://x.visualstudio.com/p/_git/creme-tui-plugins-common") == "common"
    assert repo_folder_name("git@github.com:me/themes.git") == "themes"
    assert repo_folder_name("C:\\repos\\Meine Plugins\\") == "Meine-Plugins"
    assert check_folder_name("common") is None
    assert "reserviert" in check_folder_name("tests")
    assert "kein gültiger" in check_folder_name("..") and "kein gültiger" in check_folder_name("")


@pytest.fixture
def plugin_remote(tmp_path):
    remote = tmp_path / "creme-tui-plugins-extra.git"
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", "-q", str(remote), str(work))
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(work, "config", key, value)
    git(work, "checkout", "-q", "-b", "main")
    (work / "hallo.py").write_text("x = 1\n")
    git(work, "add", "hallo.py")
    git(work, "commit", "-qm", "init")
    git(work, "push", "-q", "-u", "origin", "main")
    return remote


async def test_plugin_repo_add_clones_into_collection(plugin_remote):
    res = await run_command(plugin, "plugin-repo-add", params={"url": str(plugin_remote), "folder": ""})
    target = paths.user_plugin_dir() / "extra"
    assert res.ok and (target / "hallo.py").is_file() and (target / ".git").exists()
    assert res.has("info", "hallo") and res.has("success", "„extra“ hinzugefügt")
    again = await run_command(plugin, "plugin-repo-add", params={"url": str(plugin_remote)})
    assert again.status == "error" and "gibt es schon" in again.message


async def test_plugin_repo_add_warns_about_empty_repo(tmp_path):
    empty = tmp_path / "leer.git"
    git(tmp_path, "init", "-q", "--bare", str(empty))
    res = await run_command(plugin, "plugin-repo-add", params={"url": str(empty), "folder": "leer"})
    assert res.ok and res.has("warn", "keine Plugins")


async def test_plugin_repo_add_errors(tmp_path):
    res = await run_command(plugin, "plugin-repo-add", params={"url": "  "})
    assert res.status == "error" and "Keine Repo-URL" in res.message
    res = await run_command(plugin, "plugin-repo-add", params={"url": str(tmp_path / "x"), "folder": "tests"})
    assert res.status == "error" and "reserviert" in res.message
    res = await run_command(plugin, "plugin-repo-add", params={"url": str(tmp_path / "gibts-nicht.git")})
    assert res.status == "error" and "Klonen fehlgeschlagen" in res.message
    assert not (paths.user_plugin_dir() / "gibts-nicht").exists()


# --------------------------------------------------------------------------- Troubleshooting


async def test_troubleshoot_launches_agent_in_home(monkeypatch):
    monkeypatch.setattr("creme.plugins.system.paths.source_repo", lambda: None)
    res = await run_command(plugin, "troubleshoot", {"agent": "claude", "problem": "Notes holen\nbricht ab"},
                            agents=["claude"])
    assert res.ok
    launch = res.launches[0]
    assert launch.cwd == paths.home_dir() and launch.prompt_passed
    prompt = launch.command[1]
    assert "Problem: Notes holen bricht ab" in prompt
    assert str(paths.log_dir() / "creme.log") in prompt and "Analysiere zuerst" in prompt
    assert "cremetui-Quellcode" not in prompt


async def test_troubleshoot_mentions_repo_and_uses_default_agent(monkeypatch, tmp_path):
    monkeypatch.setattr("creme.plugins.system.paths.source_repo", lambda: tmp_path)
    res = await run_command(plugin, "troubleshoot", {"problem": "x"}, agents=["claude", "codex"],
                            agent_settings={"default_agent": "codex"})
    assert res.ok and res.launches[0].agent_id == "codex"
    assert str(tmp_path / "AGENTS.md") in " ".join(res.launches[0].command)


async def test_troubleshoot_needs_problem():
    res = await run_command(plugin, "troubleshoot", {"agent": "claude", "problem": "  \n "}, agents=["claude"])
    assert res.status == "error" and "Kein Problem" in res.message and res.launches == []


async def test_troubleshoot_without_agent():
    res = await run_command(plugin, "troubleshoot", {"problem": "x"}, agents=[])
    assert res.status == "error" and res.launches == []


async def test_troubleshoot_home_not_creatable(monkeypatch, tmp_path):
    blocker = tmp_path / "datei"
    blocker.write_text("")
    monkeypatch.setattr("creme.plugins.system.paths.home_dir", lambda: blocker / "creme")
    res = await run_command(plugin, "troubleshoot", {"problem": "x"}, agents=["claude"])
    assert res.status == "error" and "nicht anlegbar" in res.message


async def test_appearance_opens_the_settings():
    res = await run_command(plugin, "appearance")
    assert res.ok and res.settings == ["appearance"] and not res.restart


async def test_open_settings_checks_area_and_app():
    from creme.api import Plugin
    from creme.runner import execute
    p = Plugin("x", "X", "Test.")

    @p.command("bad", "Bad", "Opens unknown settings.")
    async def bad(ctx):
        ctx.open_settings("quatsch")

    @p.command("own", "Own", "Opens its own settings.")
    async def own(ctx):
        ctx.open_settings()

    res = await run_command(p, "bad")
    assert not res.ok and "quatsch" in res.message and not res.settings
    assert (await run_command(p, "own")).settings == [""]
    record = await execute(p.commands[1], {}, {}, lambda _r, _l: None)
    assert record.status == "error" and "nicht öffnen" in record.message


async def test_restart_requests_restart():
    res = await run_command(plugin, "restart")
    assert res.ok and res.restart and res.has("success", "startet neu")
    assert not (await run_command(plugin, "updates")).restart


async def test_restart_needs_running_app():
    from creme.runner import execute
    cmd = next(c for c in plugin.commands if c.id == "restart")
    record = await execute(cmd, {}, {}, lambda _r, _l: None)
    assert record.status == "error" and "nicht möglich" in record.message
