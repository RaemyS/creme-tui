"""Coding-Plugin: Erkennung, Terminal-Kommandozeilen und Befehle gegen temporäre Git-Repos.

Externe Programme werden nie wirklich gestartet: IDEs über ein ersetztes ``_popen``, Agents über
``run_command`` (``result.launches``). Die IDE-Erkennung bekommt feste Ergebnisse.
Terminal-Kommandozeilen und der Agent-Katalog stehen in ``test_agents.py``.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import git
from creme.api import AgentInfo, CommandError
from creme.plugins import coding
from creme.plugins.coding import Found, plugin
from creme.testing import run_command

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt")

AGENTS = ["claude", "aider"]  # „installierte“ Agents für run_command


def setting(key):
    return next(s for s in plugin.settings if s.key == key)


def make_repo(path: Path, files=("README.md",)) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "t")
    git(path, "config", "user.email", "t@example.invalid")
    for name in files:
        (path / name).write_text("x\n")
    git(path, "add", ".")
    git(path, "commit", "-qm", "init")
    return path


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "projects"
    r.mkdir()
    return r


@pytest.fixture
def launched(monkeypatch):
    """Ersetzt das Starten von IDEs; liefert die Liste der Aufrufe."""
    calls = []
    monkeypatch.setattr(coding, "_popen", lambda args, options: calls.append(list(args)))
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [
        Found("rider", "Rider", "/ide/rider"), Found("pycharm", "PyCharm", "/ide/pycharm")])
    return calls


async def run(cmd, root, params=None, agents=AGENTS, agent_settings=None, **settings):
    return await run_command(plugin, cmd, params, {"roots": [str(root)], **settings},
                             agents=agents, agent_settings=agent_settings)


def started(result):
    """Gestartete Agents als [Ordner, Programm, Argumente …]."""
    return [[str(l.cwd), *l.command] for l in result.launches]


# --------------------------------------------------------------------------- Erkennung


def test_every_ide_has_unique_id():
    assert len({i.id for i in coding.IDES}) == len(coding.IDES)


def write_product(folder: Path, code: str, version: str, launcher="bin/ide64.exe", create=True):
    folder.mkdir(parents=True)
    (folder / "product-info.json").write_text(json.dumps(
        {"productCode": code, "version": version, "launch": [{"launcherPath": launcher}]}))
    if create:
        (folder / launcher).parent.mkdir(parents=True, exist_ok=True)
        (folder / launcher).write_text("")


def test_find_jetbrains_picks_newest_by_product_info(tmp_path):
    base = tmp_path / "JetBrains"
    write_product(base / "JetBrains Rider 2025.1.4", "RD", "2026.3.0.2")  # im Ort aktualisiert
    write_product(base / "Rider 2026.1", "RD", "2026.1.0")
    write_product(base / "PyCharm Community", "PC", "2025.2")
    write_product(base / "WebStorm kaputt", "WS", "2026.3", create=False)  # Programm fehlt
    write_product(base / "Fremd", "XX", "1.0")
    (base / "Defekt").mkdir()
    (base / "Defekt" / "product-info.json").write_text("{kein json")
    (base / "datei.txt").write_text("")
    # Toolbox: apps/<IDE>/ch-0/<build>/
    write_product(tmp_path / "apps" / "PyCharm-P" / "ch-0" / "253.1", "PY", "2026.3.2")
    found = coding.find_jetbrains([base, tmp_path / "apps", tmp_path / "fehlt"])
    assert found["rider"].version == "2026.3.0.2"
    assert "JetBrains Rider 2025.1.4" in found["rider"].path
    assert found["pycharm"].version == "2026.3.2"
    assert "webstorm" not in found


def test_version_key():
    assert coding.version_key("2026.3.0.2") > coding.version_key("2026.3")
    assert coding.version_key("") == ()


def test_bases_and_scripts_per_platform(tmp_path):
    env = {"ProgramFiles": "C:/PF", "LOCALAPPDATA": "C:/L", "HOME": str(tmp_path)}
    win = coding.jetbrains_bases("win32", env)
    assert Path("C:/PF/JetBrains") in win and Path("C:/L/Programs") in win
    assert coding.toolbox_script_dir("win32", env) == Path("C:/L/JetBrains/Toolbox/scripts")
    assert coding.toolbox_script_dir("win32", {}) is None
    assert Path("/opt") in coding.jetbrains_bases("linux", env)
    assert coding.toolbox_script_dir("linux", env) == tmp_path / ".local/share/JetBrains/Toolbox/scripts"
    assert coding.vscode_candidates("linux", env) == []
    assert Path("C:/L/Programs/Microsoft VS Code/Code.exe") in coding.vscode_candidates("win32", env)


def test_find_ides_sources(tmp_path):
    local = tmp_path / "local"
    pf = tmp_path / "pf"
    write_product(pf / "JetBrains" / "WebStorm 2026", "WS", "2026.3")
    scripts = local / "JetBrains" / "Toolbox" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "rider.cmd").write_text("")
    code = local / "Programs" / "Microsoft VS Code" / "Code.exe"
    code.parent.mkdir(parents=True)
    code.write_text("")
    manual = tmp_path / "pycharm64.exe"
    manual.write_text("")
    env = {"LOCALAPPDATA": str(local), "ProgramFiles": str(pf)}
    found = coding.find_ides({"pycharm": str(manual)}, which=lambda n: None, platform="win32", env=env)
    by_id = {f.id: f for f in found}
    assert list(by_id) == ["webstorm", "rider", "pycharm", "vscode"]
    assert by_id["webstorm"].version == "2026.3"
    assert by_id["rider"].path.endswith("rider.cmd")
    assert by_id["pycharm"].path == str(manual)
    assert by_id["vscode"].path == str(code)


def test_find_ides_path_wins_and_missing_vscode_is_hidden(tmp_path):
    env = {"HOME": str(tmp_path)}
    found = coding.find_ides(which=lambda n: "/usr/bin/webstorm" if n == "webstorm" else None,
                             platform="linux", env=env)
    assert [(f.id, f.path) for f in found] == [("webstorm", "/usr/bin/webstorm")]


def test_guess_ide(tmp_path):
    every = ["webstorm", "rider", "pycharm", "vscode"]
    (tmp_path / "net").mkdir()
    (tmp_path / "net" / "src").mkdir()
    (tmp_path / "net" / "src" / "App.csproj").write_text("")
    (tmp_path / "py").mkdir()
    (tmp_path / "py" / "pyproject.toml").write_text("")
    (tmp_path / "js").mkdir()
    (tmp_path / "js" / "package.json").write_text("")
    (tmp_path / "leer").mkdir()
    assert coding.guess_ide(tmp_path / "net", every) == "rider"
    assert coding.guess_ide(tmp_path / "py", every) == "pycharm"
    assert coding.guess_ide(tmp_path / "js", every) == "webstorm"
    assert coding.guess_ide(tmp_path / "leer", every) == "vscode"
    assert coding.guess_ide(tmp_path / "net", ["webstorm"]) == "webstorm"
    assert coding.guess_ide(tmp_path / "leer", []) is None


# --------------------------------------------------------------------------- Repos


def test_scan_repos_depth_and_recent(root):
    a = make_repo(root / "a")
    nested = make_repo(root / "group" / "b")
    make_repo(root / "group" / "deep" / "c")  # Tiefe 3 → nicht gefunden
    (root / "a" / "sub").mkdir()
    (root / ".hidden").mkdir()
    assert coding.scan_repos([str(root), str(root), str(root / "fehlt")]) == [a, nested]
    assert coding.scan_repos([str(a)]) == [a]  # Root selbst ist ein Repo
    coding.remember(nested)
    choices = coding.repo_choices({"roots": [str(root)]})
    assert choices[0] == (str(nested), "◷ " + str(Path("group/b")))
    assert choices[1] == (str(a), "  a")
    assert coding.recent_default({"roots": [str(root)]}) == str(nested)
    assert coding.recent_default({"roots": [str(root / "group" / "deep")]}) is None


def test_recent_is_robust(creme_home):
    assert coding.load_recent() == []
    coding.recent_file().write_text("kaputt")
    assert coding.load_recent() == []
    coding.recent_file().write_text('{"x": 1}')
    assert coding.load_recent() == []
    for i in range(25):
        coding.remember(Path(f"/r{i}"))
    coding.remember(Path("/r3"))
    items = coding.load_recent()
    assert len(items) == 20 and items[0] == str(Path("/r3")) and items.count(str(Path("/r3"))) == 1


def test_remember_ignores_write_errors(monkeypatch, tmp_path):
    blocker = tmp_path / "datei"
    blocker.write_text("")
    monkeypatch.setattr(coding, "recent_file", lambda: blocker / "x" / "recent.json")
    coding.remember(Path("/r"))  # wirft nicht


def test_repo_label(tmp_path):
    assert coding.repo_label(tmp_path / "x" / "y", [str(tmp_path)]) == str(Path("x/y"))
    assert coding.repo_label(tmp_path, [str(tmp_path)]) == tmp_path.name
    assert coding.repo_label(tmp_path / "z", ["/ganz/anders"]) == "z"


def test_worktree_helpers(root):
    repo = make_repo(root / "app")
    assert coding.worktree_path(repo, "feature/Login x") == root / "app--feature-Login-x"
    assert coding.worktree_path(repo, "///") == root / "app--worktree"
    git(repo, "worktree", "add", "-q", "-b", "f", str(root / "app--f"))
    assert coding.is_worktree(root / "app--f") and not coding.is_worktree(repo)
    assert coding.worktree_choices({"roots": [str(root)]}) == [(str(root / "app--f"), "app--f")]


def test_parse_and_describe_status():
    info = coding.parse_status("# branch.oid abc\n# branch.head main\n# branch.upstream origin/main\n"
                               "# branch.ab +2 -1\n1 .M N... 100644 100644 100644 a b f.txt\n? neu.txt\n")
    assert info == {"branch": "main", "ahead": 2, "behind": 1, "upstream": True, "changes": 2}
    assert coding.describe_status(info) == "main · 2 Änderung(en) · ↑2 · ↓1"
    clean = coding.parse_status("# branch.head dev\n# branch.ab garbage\n")
    assert coding.describe_status(clean) == "dev · sauber · ohne Upstream"


def test_repo_name_from_url():
    assert coding.repo_name_from_url("https://x.com/a/b.git") == "b"
    assert coding.repo_name_from_url("git@x.com:team/proj.git/") == "proj"
    assert coding.repo_name_from_url("git@host:solo") == "solo"


# --------------------------------------------------------------------------- Einstellungen


def test_setting_roots(tmp_path):
    assert setting("roots").parse(str(tmp_path)) == [str(tmp_path)]
    with pytest.raises(ValueError, match="nicht gefunden"):
        setting("roots").parse(str(tmp_path / "fehlt"))
    with pytest.raises(ValueError, match="mindestens"):
        setting("roots").parse("")


def test_setting_scan_depth():
    assert setting("scan_depth").parse("3") == 3
    with pytest.raises(ValueError, match="zwischen"):
        setting("scan_depth").parse("9")


def test_setting_ide_paths(tmp_path):
    exe = tmp_path / "rider64.exe"
    exe.write_text("")
    st = setting("ide_paths")
    assert st.parse(f'rider="{exe}"') == [f'rider="{exe}"']
    assert coding.parse_ide_paths([f'rider="{exe}"']) == {"rider": str(exe)}
    with pytest.raises(ValueError, match="Format"):
        st.parse("eclipse=/x")
    with pytest.raises(ValueError, match="nicht gefunden"):
        st.parse(f"rider={tmp_path / 'fehlt.exe'}")


def test_choice_settings_follow_detection(monkeypatch):
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [Found("rider", "Rider", "/r", "1.0")])
    assert setting("default_ide").parse("rider") == "rider"
    assert coding.ide_choices({})[2] == ("rider", "Rider 1.0")


def test_agent_settings_moved_to_core():
    """Standard-Agent, Terminal & Co. gelten jetzt für alle Plugins (Einstellungen: Coding-Agents)."""
    keys = {s.key for s in plugin.settings}
    assert not keys & {"default_agent", "terminal", "keep_shell", "agent_args"}


# --------------------------------------------------------------------------- Befehle


async def test_session_opens_ide_and_agent(root, launched):
    repo = make_repo(root / "api", files=("App.sln",))
    result = await run("session", root, {"repo": str(repo), "agent": "claude", "ide": "auto"},
                       agent_settings={"agent_args": ["claude: --model opus"]})
    assert result.ok, result.output
    assert launched == [["/ide/rider", str(repo)]]
    assert started(result) == [[str(repo), "/fake/bin/claude", "--model", "opus"]]
    assert result.has("info", "main · sauber")
    assert coding.load_recent()[0] == str(repo)


async def test_session_without_ide_found_warns(root, launched, monkeypatch):
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [])
    repo = make_repo(root / "x")
    result = await run("session", root, {"repo": str(repo)})
    assert result.ok and result.has("warn", "Keine IDE gefunden")
    assert started(result) == [[str(repo), "/fake/bin/claude"]]  # erster gefundener Agent
    result = await run("session", root, {"repo": str(repo)}, agent_settings={"default_agent": "aider"})
    assert started(result) == [[str(repo), "/fake/bin/aider"]]  # Standard-Agent aus den Einstellungen


async def test_session_errors(root, launched, monkeypatch):
    result = await run("session", root, {})
    assert not result.ok and "Kein Repository" in result.message
    result = await run("session", root, {"repo": str(root / "fehlt")})
    assert "nicht gefunden" in result.message
    (root / "plain").mkdir()
    result = await run("session", root, {"repo": str(root / "plain")})
    assert "Kein Git-Repository" in result.message
    repo = make_repo(root / "r")
    result = await run("session", root, {"repo": str(repo), "agent": "codex"})
    assert "nicht installiert" in result.message
    result = await run("session", root, {"repo": str(repo), "ide": "webstorm"})
    assert "IDE nicht gefunden" in result.message
    result = await run("session", root, {"repo": str(repo)}, agents=[])
    assert "Kein Coding-Agent" in result.message
    assert launched == []


async def test_agent_only_and_resume(root, launched):
    repo = make_repo(root / "r")
    first = await run("agent", root, {"repo": str(repo), "agent": "aider"})
    second = await run("resume", root, {"repo": str(repo), "agent": "claude"})
    assert started(first) == [[str(repo), "/fake/bin/aider"]]
    assert started(second) == [[str(repo), "/fake/bin/claude", "--continue"]]
    result = await run("resume", root, {"repo": str(repo), "agent": "aider"})
    assert not result.ok and "kann keine Session" in result.message


async def test_ide_command(root, launched, monkeypatch):
    repo = make_repo(root / "py", files=("pyproject.toml",))
    result = await run("ide", root, {"repo": str(repo)})
    assert result.ok and launched == [["/ide/pycharm", str(repo)]]
    result = await run("ide", root, {"repo": str(repo), "ide": "none"})
    assert "Keine IDE gewählt" in result.message
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [])
    result = await run("ide", root, {"repo": str(repo)})
    assert not result.ok and "Keine IDE gefunden" in result.message


async def test_tools_lists_versions(root, monkeypatch, tmp_path):
    monkeypatch.setattr(coding, "installed_agents", lambda: [
        AgentInfo("claude", "Claude Code", sys.executable, True, True),
        AgentInfo("aider", "Aider", str(tmp_path / "fehlt"))])
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [Found("rider", "Rider", "/r", "2026.3")])

    async def fake_run(self, args, **kw):
        from creme.api import ProcessResult
        if args[0] == sys.executable:
            return ProcessResult(list(args), 0, "1.2.3 (Claude Code)\n", "", 0.1)
        raise CommandError("Programm nicht gefunden")

    result = await run("tools", root)
    assert result.ok and "Version unbekannt" in result.output  # aider-Pfad existiert nicht
    assert result.has("out", "(ohne Fortsetzen)") and result.has("out", "fake-terminal")
    monkeypatch.setattr(coding.CommandContext, "run", fake_run, raising=True)
    monkeypatch.setattr(coding, "installed_agents", lambda: [AgentInfo("claude", "Claude Code", sys.executable)])
    result = await run("tools", root)
    assert result.ok and "1.2.3 (Claude Code)" in result.output and "Rider" in result.output


async def test_tools_without_anything(root, monkeypatch):
    monkeypatch.setattr(coding, "installed_agents", lambda: [])
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [])
    result = await run_command(plugin, "tools", {}, {"roots": [str(root)]}, terminal=None)
    assert result.ok and result.has("warn", "Keine gefunden") and result.has("warn", "Kein Terminal")


async def test_overview(root):
    make_repo(root / "clean")
    dirty = make_repo(root / "dirty")
    (dirty / "neu.txt").write_text("x")
    result = await run("overview", root)
    assert result.ok, result.output
    assert result.has("out", "clean  main · sauber")
    assert result.has("warn", "dirty  main · 1 Änderung(en)")
    assert "2 Repo(s), 1 mit" in result.message or result.has("success", "2 Repo(s), 1 mit")


async def test_overview_errors(root, tmp_path, monkeypatch):
    result = await run_command(plugin, "overview", {}, {"roots": []})
    assert "Keine Projektordner" in result.message
    result = await run("overview", root)
    assert "Keine Git-Repos" in result.message
    make_repo(root / "r")

    async def broken(ctx, repo):
        return None
    monkeypatch.setattr(coding, "_status", broken)
    result = await run("overview", root)
    assert result.has("warn", "Status nicht lesbar")


async def test_worktree_create_and_remove(root, launched):
    repo = make_repo(root / "app")
    result = await run("worktree", root, {"repo": str(repo), "branch": "feature/x", "agent": "claude"})
    assert result.ok, result.output
    target = root / "app--feature-x"
    assert coding.is_worktree(target)
    assert started(result) == [[str(target), "/fake/bin/claude"]] and launched == []

    again = await run("worktree", root, {"repo": str(repo), "branch": "feature/x"})
    assert "existiert bereits" in again.message
    shutil.rmtree(target)  # Ordner weg, Branch bleibt
    git(repo, "worktree", "prune")
    again = await run("worktree", root, {"repo": str(repo), "branch": "feature/x"})
    assert "Branch existiert bereits" in again.message

    result = await run("worktree", root, {"repo": str(repo), "branch": "f2", "base": "main", "ide": "pycharm"})
    assert result.ok and ["/ide/pycharm", str(root / "app--f2")] in launched
    wt = root / "app--f2"
    (wt / "README.md").write_text("geändert\n")
    result = await run("worktree-remove", root, {"worktree": str(wt)})
    assert not result.ok and "nicht entfernt" in result.message
    result = await run("worktree-remove", root, {"worktree": str(wt), "force": True, "delete_branch": True})
    assert result.ok, result.output
    assert not wt.exists() and result.has("success", "Branch gelöscht: f2")


async def test_worktree_remove_keeps_unmerged_branch(root, launched):
    repo = make_repo(root / "app")
    wt = root / "app--f"
    git(repo, "worktree", "add", "-q", "-b", "f", str(wt))
    (wt / "neu.txt").write_text("x")
    git(wt, "add", ".")
    git(wt, "commit", "-qm", "neu")
    result = await run("worktree-remove", root, {"worktree": str(wt), "delete_branch": True})
    assert result.ok and result.has("warn", "nicht gelöscht")


async def test_worktree_errors(root, launched, monkeypatch):
    repo = make_repo(root / "app")
    result = await run("worktree", root, {"repo": str(repo), "branch": "-bad"})
    assert "Ungültiger Branch" in result.message
    result = await run("worktree", root, {"repo": str(repo), "branch": "x", "base": "gibtsnicht"})
    assert "nicht angelegt" in result.message
    result = await run("worktree-remove", root, {})
    assert "Kein Worktree" in result.message
    result = await run("worktree-remove", root, {"worktree": str(repo)})
    assert "Kein verknüpfter" in result.message
    fake = root / "fake"
    fake.mkdir()
    (fake / ".git").write_text("gitdir: /nirgends/.git/worktrees/fake\n")
    result = await run("worktree-remove", root, {"worktree": str(fake)})
    assert "Haupt-Repository" in result.message


async def test_clone(root, launched, tmp_path):
    source = make_repo(tmp_path / "quelle" / "proj")
    result = await run("clone", root, {"url": str(source), "root": str(root), "agent": "claude", "ide": "none"})
    assert result.ok, result.output
    assert (root / "proj" / "README.md").exists()
    assert started(result) == [[str(root / "proj"), "/fake/bin/claude"]]
    again = await run("clone", root, {"url": str(source), "root": str(root)})
    assert "existiert bereits" in again.message


async def test_clone_errors(root, launched, tmp_path):
    result = await run("clone", root, {"url": "x", "root": str(tmp_path / "fehlt")})
    assert "Zielordner" in result.message
    result = await run("clone", root, {"url": "x", "root": str(root), "name": "a/b"})
    assert "Ungültiger Ordnername" in result.message
    result = await run("clone", root, {"url": str(tmp_path / "gibtsnicht"), "root": str(root)})
    assert "Klonen fehlgeschlagen" in result.message


def test_root_choices_and_defaults():
    assert coding.root_choices({"roots": ["/a", "/b"]}) == [("/a", "/a"), ("/b", "/b")]
    clone = next(c for c in plugin.commands if c.id == "clone")
    root_param = next(p for p in clone.params if p.name == "root")
    assert root_param.default_value({"roots": ["/a"]}) == "/a"
    assert root_param.default_value({"roots": []}) is None


async def test_worktree_checks_agent_before_creating(root, launched):
    repo = make_repo(root / "app")
    result = await run("worktree", root, {"repo": str(repo), "branch": "f"}, agents=[])
    assert not result.ok and "Kein Coding-Agent" in result.message
    assert not (root / "app--f").exists()
