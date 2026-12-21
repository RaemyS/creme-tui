"""Selbst-Update über git – nur mit temporären Repos, nie mit dem echten cremetui-Repo."""

import sys

import pytest

import creme.__main__ as main_mod
from conftest import git, wait_idle
from creme import updater
from creme.config import Config, load_config
from creme.testing import run_command
from creme.ui.dialogs import ConfirmDialog
from creme.ui.widgets import CommandMenu, OutputView


def _identity(repo):
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("core.autocrlf", "false")):
        git(repo, "config", key, value)


def commit(repo, name, text, msg):
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-qm", msg)


@pytest.fixture
def creme_repos(tmp_path):
    """Remote (main) plus zwei Klone: 'installiert' (wie cremetui beim Nutzer) und 'dev' (anderer PC)."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    installed, dev = tmp_path / "installed", tmp_path / "dev"
    git(tmp_path, "clone", "-q", str(remote), str(installed))
    _identity(installed)
    git(installed, "checkout", "-q", "-b", "main")
    commit(installed, "pyproject.toml", "[project]\n", "init")
    git(installed, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(dev))
    _identity(dev)
    return installed, dev


def publish(dev, *changes):
    for name, text, msg in changes:
        commit(dev, name, text, msg)
    git(dev, "push", "-q", "origin", "main")


# --------------------------------------------------------------------------- Prüfung


async def test_check_reports_new_commits(creme_repos):
    installed, dev = creme_repos
    assert await updater.check(installed) is None  # aktuell
    publish(dev, ("a.txt", "a", "Erste Änderung"), ("b.txt", "b", "Zweite Änderung"))
    info = await updater.check(installed)
    assert info is not None
    assert info.commits == ["Zweite Änderung", "Erste Änderung"]
    assert info.repo == installed and info.branch == "main"


async def test_check_skips_other_branch(creme_repos):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "neu"))
    git(installed, "checkout", "-q", "-b", "feature")
    assert await updater.check(installed) is None


async def test_check_without_remote_returns_none(creme_repos, tmp_path):
    installed, _ = creme_repos
    git(installed, "remote", "set-url", "origin", str(tmp_path / "gibts-nicht.git"))
    assert await updater.check(installed) is None


async def test_check_outside_repo_returns_none(tmp_path):
    assert await updater.check(tmp_path) is None


async def test_git_missing_or_timeout_never_raises(tmp_path, monkeypatch):
    async def broken(*_a, **_k):
        raise FileNotFoundError("git")
    monkeypatch.setattr(updater.asyncio, "create_subprocess_exec", broken)
    assert await updater._git(tmp_path, "status") == (-1, "")


async def test_git_timeout(creme_repos):
    installed, _ = creme_repos
    # „git hash-object --stdin“ wartet auf stdin – DEVNULL beendet es sofort, daher ein echtes Warten:
    code, _ = await updater._git(installed, "-c", "alias.wait=!sleep 5", "wait", timeout=0.3)
    assert code == -1


def test_find_repo_points_at_checkout():
    repo = updater.find_repo()
    # Tests laufen aus dem Quell-Checkout (editable); sonst wäre None korrekt
    assert repo is None or (repo / "src" / "creme" / "updater.py").is_file()


def test_find_repo_none_without_git(tmp_path, monkeypatch):
    fake = tmp_path / "site" / "creme" / "__init__.py"
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    monkeypatch.setattr(updater.creme, "__file__", str(fake))
    assert updater.find_repo() is None


def test_config_update_check():
    assert Config({}).update_check is True
    assert Config({"update": {"check": False}}).update_check is False
    assert Config({"update": "kaputt"}).update_check is True
    assert load_config().update_check is True  # Vorlage enthält [update] check = true


# --------------------------------------------------------------------------- Befehl


def _command(installed, commits=("neu",)):
    return updater.make_command(updater.UpdateInfo(installed, "main", list(commits)))


async def test_update_command_pulls(creme_repos):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "Neue Funktion"))
    cmd = _command(installed, ["Neue Funktion"])
    assert cmd.full_id == updater.UPDATE_ID
    assert "1 neue Änderung " in cmd.description and "Neue Funktion" in cmd.description
    res = await run_command(cmd.plugin, "update")
    assert res.ok, res.output
    assert (installed / "a.txt").read_text() == "a"
    assert "Neue Funktion" in res.output
    assert "Abhängigkeiten" not in res.output


async def test_update_warns_about_dependency_changes(creme_repos):
    installed, dev = creme_repos
    publish(dev, ("pyproject.toml", "[project]\nname='x'\n", "Abhängigkeit neu"))
    res = await run_command(_command(installed).plugin, "update")
    assert res.ok
    assert "uv tool install --editable . --force" in res.output


async def test_update_already_current(creme_repos):
    installed, _ = creme_repos
    res = await run_command(_command(installed).plugin, "update")
    assert res.ok and "Bereits aktuell" in res.output


async def test_update_refuses_dirty_worktree(creme_repos):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "neu"))
    (installed / "pyproject.toml").write_text("lokal geändert\n")
    res = await run_command(_command(installed).plugin, "update")
    assert not res.ok and "Lokale Änderungen" in res.message
    assert not (installed / "a.txt").exists()


async def test_update_fails_when_diverged(creme_repos):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "remote"))
    commit(installed, "b.txt", "b", "lokal")
    res = await run_command(_command(installed).plugin, "update")
    assert not res.ok and "git pull fehlgeschlagen" in res.message


def test_description_preview_is_short(tmp_path):
    cmd = _command(tmp_path, [f"c{i}" for i in range(5)])
    assert "5 neue Änderungen" in cmd.description and "c3" not in cmd.description and "…" in cmd.description


# --------------------------------------------------------------------------- Oberfläche


async def test_app_offers_update_and_restarts(make_app, creme_repos, monkeypatch):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "Neue Funktion"))
    monkeypatch.setattr(updater, "find_repo", lambda: installed)
    app = make_app(update={"check": True})
    async with app.run_test(size=(110, 40)) as pilot:
        for _ in range(200):
            await pilot.pause(0.05)
            if app._update is not None:
                break
        assert app._selected_id() == updater.UPDATE_ID  # hervorgehoben zuoberst und ausgewählt
        assert app._q(CommandMenu).get_option_at_index(0).id == "plugin:creme"
        app.theme = "faultier-hell"  # Neuaufbau beim Theme-Wechsel behält den Eintrag
        await pilot.pause()
        assert app._selected_id() == updater.UPDATE_ID

        await pilot.press("enter")
        for _ in range(200):
            await pilot.pause(0.05)
            if isinstance(app.screen, ConfirmDialog):
                break
        assert isinstance(app.screen, ConfirmDialog)
        assert (installed / "a.txt").exists()
        assert updater.UPDATE_ID not in app.registry.commands  # Eintrag verschwindet nach dem Update
        await pilot.press("j")
        await pilot.pause()
    assert app.return_code == updater.RESTART_CODE


async def test_app_update_decline_restart(make_app, creme_repos, monkeypatch):
    installed, dev = creme_repos
    publish(dev, ("a.txt", "a", "neu"))
    monkeypatch.setattr(updater, "find_repo", lambda: installed)
    app = make_app(update={"check": True})
    async with app.run_test(size=(110, 40)) as pilot:
        for _ in range(200):
            await pilot.pause(0.05)
            if app._update is not None:
                break
        app.request_run(updater.UPDATE_ID)
        for _ in range(200):
            await pilot.pause(0.05)
            if isinstance(app.screen, ConfirmDialog):
                break
        await pilot.press("n")
        await wait_idle(app, pilot)
        assert app.return_code is None
        assert updater.UPDATE_ID not in [o.id for o in app._q(CommandMenu)._options]
        assert "aktualisiert" in "\n".join(str(p) for _k, p in app._q(OutputView)._entries)


async def test_app_without_update_shows_nothing(make_app, creme_repos, monkeypatch):
    installed, _ = creme_repos
    monkeypatch.setattr(updater, "find_repo", lambda: installed)
    app = make_app(update={"check": True})
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause(1.0)
        assert app._update is None
        assert app._selected_id() == "demo.double"  # erster Befehl, kein Update-Eintrag davor


async def test_app_update_check_errors_are_contained(make_app, monkeypatch):
    def boom():
        raise RuntimeError("kaputt")
    monkeypatch.setattr(updater, "find_repo", boom)
    app = make_app(update={"check": True})
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause(0.3)
        assert app._update is None and app.is_running


# --------------------------------------------------------------------------- Neustart


def test_relaunch_loops_until_normal_exit(monkeypatch):
    codes = iter([updater.RESTART_CODE, 0])
    calls = []

    def fake_call(args, env):
        calls.append((args, env[main_mod.RESTART_ENV]))
        return next(codes)
    monkeypatch.setattr(main_mod.subprocess, "call", fake_call)
    assert main_mod.relaunch() == 0
    assert calls == [([sys.executable, "-m", "creme"], "1")] * 2


def test_main_relaunches_after_restart_code(monkeypatch):
    import creme.app

    class FakeApp:
        return_code = updater.RESTART_CODE

        def run(self):
            pass
    monkeypatch.setattr(creme.app, "CremeApp", FakeApp)
    monkeypatch.setattr(main_mod, "relaunch", lambda: 7)
    monkeypatch.setattr(sys, "argv", ["creme"])
    monkeypatch.delenv(main_mod.RESTART_ENV, raising=False)
    assert main_mod.main() == 7
    monkeypatch.setenv(main_mod.RESTART_ENV, "1")  # Kindprozess meldet nur zurück
    assert main_mod.main() == updater.RESTART_CODE


# --------------------------------------------------------------------------- Manuelle Prüfung


async def test_check_status_explains_why_not_checked(creme_repos, tmp_path):
    installed, dev = creme_repos
    info, status = await updater.check_status(None)
    assert info is None and "git-Klon" in status.reason and status.hint
    info, status = await updater.check_status(installed)
    assert info is None and status.checked and not status.available      # aktuell
    publish(dev, ("a.txt", "a", "Neu"))
    info, status = await updater.check_status(installed)
    assert info is not None and status.commits == ["Neu"]
    git(installed, "checkout", "-q", "-b", "feature")
    _, status = await updater.check_status(installed)
    assert "Branch „feature“" in status.reason and "git switch main" in status.hint
    git(installed, "checkout", "-q", "main")
    git(installed, "remote", "set-url", "origin", str(tmp_path / "gibts-nicht.git"))
    _, status = await updater.check_status(installed)
    assert "nicht erreichbar" in status.reason
    _, status = await updater.check_status(tmp_path / "kein-repo")
    assert "git" in status.reason and not status.checked


async def test_manual_check_in_app_offers_update_entry(make_app, creme_repos, monkeypatch):
    installed, dev = creme_repos
    monkeypatch.setattr(updater, "find_repo", lambda: installed)
    app = make_app()                                         # Hintergrund-Prüfung ist aus
    async with app.run_test(size=(110, 40)) as pilot:
        app.request_run("system.updates")
        await wait_idle(app, pilot)
        assert app._update is None
        assert "aktuell" in "\n".join(str(p) for _k, p in app._q(OutputView)._entries)
        publish(dev, ("a.txt", "a", "Neue Funktion"))
        for _ in range(2):                                   # zweimal: Eintrag wird ersetzt, nicht doppelt
            app.request_run("system.updates")
            await wait_idle(app, pilot)
        assert app._update is not None
        assert [o.id for o in app._q(CommandMenu)._options].count(updater.UPDATE_ID) == 1
        assert "Neue Funktion" in "\n".join(str(p) for _k, p in app._q(OutputView)._entries)
        assert app.history[-1].status == "ok"


# --------------------------------------------------------------------------- Plugin-Repos


@pytest.fixture
def plugin_repos(tmp_path, creme_home):
    """Sammlung „common“ als Klon eines Remotes (plus 'dev'-Klon), dazu „lokal“ ohne Upstream."""
    remote = tmp_path / "common.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    folder = creme_home / "plugins"
    common, dev = folder / "common", tmp_path / "common-dev"
    git(tmp_path, "clone", "-q", str(remote), str(common))
    _identity(common)
    git(common, "checkout", "-q", "-b", "main")
    commit(common, "theme.py", "x = 1\n", "init")
    git(common, "push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), str(dev))
    _identity(dev)
    lokal = folder / "lokal"
    lokal.mkdir()
    git(lokal, "init", "-q", "-b", "main")
    (folder / "ohne-git").mkdir()
    return folder, common, dev


def test_plugin_repos_lists_git_collections_and_main_folder(plugin_repos):
    folder, common, _ = plugin_repos
    assert updater.plugin_repos(folder) == [("common", common), ("lokal", folder / "lokal")]
    git(folder, "init", "-q")
    assert updater.plugin_repos(folder)[0] == (updater.MAIN_FOLDER, folder)


async def test_check_plugins_reports_new_commits_and_problems(plugin_repos, tmp_path):
    folder, common, dev = plugin_repos
    assert await updater.check_plugins(folder) == ([], ["lokal: kein Upstream-Branch (in "
                                                        f"{folder / 'lokal'} „git branch -u origin/main“ ausführen)"])
    publish(dev, ("neu.py", "y = 2\n", "Neues Theme"))
    updates, problems = await updater.check_plugins(folder)
    assert [(u.name, u.commits) for u in updates] == [("common", ["Neues Theme"])] and len(problems) == 1
    git(common, "remote", "set-url", "origin", str(tmp_path / "weg.git"))
    updates, problems = await updater.check_plugins(folder)
    assert updates == [] and any("common: origin nicht erreichbar" in p for p in problems)


async def test_check_plugins_never_raises(monkeypatch):
    def boom(_folder=None):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(updater, "plugin_repos", boom)
    assert await updater.check_plugins() == ([], ["Plugin-Repos nicht prüfbar: kaputt"])


def test_plugin_command_titles_and_status(tmp_path):
    upd = updater.PluginRepoUpdate("common", tmp_path, ["a", "b"])
    assert updater.make_command(None, [upd]).title == "Plugins aktualisieren"
    both = updater.make_command(updater.UpdateInfo(tmp_path, "main", ["c"]), [upd])
    assert both.title == "cremetui und Plugins aktualisieren" and "common (2)" in both.description
    assert updater.make_command(updater.UpdateInfo(tmp_path, "main", ["c"])).title == "cremetui aktualisieren"
    status = updater.plugin_status(updater.UpdateStatus(), [upd], ["x"])
    assert status.plugins == {"common": ["a", "b"]} and status.plugin_problems == ["x"] and status.available


async def test_plugin_update_pulls_and_reports(plugin_repos):
    folder, common, dev = plugin_repos
    publish(dev, ("neu.py", "y = 2\n", "Neues Theme"))
    updates, _ = await updater.check_plugins(folder)
    res = await run_command(updater.make_command(None, updates).plugin, "update")
    assert res.ok and (common / "neu.py").exists()
    assert res.has("out", "Neues Theme") and res.has("success", "„common“ sind aktualisiert")


async def test_plugin_update_failure_is_reported(plugin_repos):
    folder, common, dev = plugin_repos
    publish(dev, ("theme.py", "x = 2\n", "remote"))
    updates, _ = await updater.check_plugins(folder)
    commit(common, "theme.py", "x = 3\n", "lokal")  # abweichender Stand: kein Fast-Forward
    res = await run_command(updater.make_command(None, updates).plugin, "update")
    assert res.status == "error" and "Kein Plugin-Repo aktualisiert" in res.message
    assert res.has("warn", "common: git pull fehlgeschlagen")


async def test_plugin_update_failure_names_reason_and_local_changes(plugin_repos):
    folder, common, dev = plugin_repos
    publish(dev, ("theme.py", "x = 2\n", "remote"))
    updates, _ = await updater.check_plugins(folder)
    (common / "theme.py").write_text("x = 3\n")  # lokale Änderung an einer Datei, die das Update ändert
    res = await run_command(updater.make_command(None, updates).plugin, "update")
    assert res.status == "error"
    warn = next(line.text for line in res.lines if line.level == "warn")
    assert "git pull fehlgeschlagen" in warn and not warn.rstrip(").").lower().endswith(("aborting", "abbruch"))
    assert res.has("warn", "Lokal geändert: theme.py")


async def test_plugin_failure_does_not_block_creme_update(plugin_repos, creme_repos):
    folder, common, dev = plugin_repos
    installed, creme_dev = creme_repos
    publish(dev, ("theme.py", "x = 2\n", "remote"))
    publish(creme_dev, ("a.txt", "a", "cremetui neu"))
    updates, _ = await updater.check_plugins(folder)
    commit(common, "theme.py", "x = 3\n", "lokal")
    cmd = updater.make_command(updater.UpdateInfo(installed, "main", ["cremetui neu"]), updates)
    res = await run_command(cmd.plugin, "update")
    assert res.ok and (installed / "a.txt").exists() and res.has("warn", "common: git pull fehlgeschlagen")


async def test_app_offers_plugin_update(make_app, plugin_repos, monkeypatch):
    _folder, common, dev = plugin_repos
    publish(dev, ("neu.py", "y = 2\n", "Neues Theme"))
    monkeypatch.setattr(updater, "find_repo", lambda: None)
    app = make_app(update={"check": True})
    async with app.run_test(size=(110, 40)) as pilot:
        for _ in range(200):
            await pilot.pause(0.05)
            if app._update is not None:
                break
        assert app._update is not None and app._update.title == "Plugins aktualisieren"
        status = await app._updates_for_plugin()
        assert status.plugins == {"common": ["Neues Theme"]} and not status.checked
        app.request_run(updater.UPDATE_ID)
        for _ in range(200):
            await pilot.pause(0.05)
            if isinstance(app.screen, ConfirmDialog):
                break
        assert isinstance(app.screen, ConfirmDialog) and (common / "neu.py").exists()
        await pilot.press("n")
        await wait_idle(app, pilot)


@pytest.mark.parametrize(("stderr", "expected"), [
    ("error: Your local changes to the following files would be overwritten by merge:\n\tAGENTS.md\n"
     "Please commit your changes or stash them before you merge.\nAborting\n",
     "Your local changes to the following files would be overwritten by merge"),
    ("hint: Diverging branches can't be fast-forwarded.\nhint: use --rebase\n"
     "fatal: Not possible to fast-forward, aborting.\n", "Not possible to fast-forward, aborting."),
    ("Hinweis: bla\nFehler: Ihre lokalen Änderungen in den folgenden Dateien würden durch den Merge\n"
     "überschrieben werden:\n\tx.py\nBitte committen Sie Ihre Änderungen.\nAbbruch\n",
     "Ihre lokalen Änderungen in den folgenden Dateien würden durch den Merge überschrieben werden"),
    ("irgendwas ging schief\n", "irgendwas ging schief"),
    ("", "unbekannter Fehler"),
])
def test_pull_error_picks_meaningful_line(stderr, expected):
    assert updater.pull_error(stderr) == expected
