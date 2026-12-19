"""Coding-Plugin: Erkennung, Terminal-Kommandozeilen und Befehle gegen temporäre Git-Repos.

Externe Programme (Agents, IDEs, Terminals) werden nie wirklich gestartet: ``_popen`` und
``build_launch`` sind ersetzt, die Erkennung bekommt feste Ergebnisse.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import git
from creme.api import CommandError
from creme.plugins import coding
from creme.plugins.coding import Found, plugin
from creme.testing import run_command

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt")

AGENTS = [Found("claude", "Claude Code", "/bin/claude"), Found("aider", "Aider", "/bin/aider")]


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
    """Ersetzt das Starten von Programmen; liefert die Liste der Aufrufe."""
    calls = []
    monkeypatch.setattr(coding, "_popen", lambda args, options: calls.append(list(args)))
    monkeypatch.setattr(coding, "build_launch",
                        lambda exe, args, cwd, title, **kw: (["term", str(cwd), exe, *args], {}))
    monkeypatch.setattr(coding, "find_agents", lambda which=None: list(AGENTS))
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [
        Found("rider", "Rider", "/ide/rider"), Found("pycharm", "PyCharm", "/ide/pycharm")])
    return calls


async def run(cmd, root, params=None, **settings):
    return await run_command(plugin, cmd, params, {"roots": [str(root)], **settings})


# --------------------------------------------------------------------------- Erkennung


def test_find_agents_uses_which():
    found = coding.find_agents(lambda name: f"/usr/bin/{name}" if name in ("claude", "pi") else None)
    assert [f.id for f in found] == ["claude", "pi"]


def test_every_agent_and_ide_has_unique_id():
    assert len({a.id for a in coding.AGENTS}) == len(coding.AGENTS)
    assert len({i.id for i in coding.IDES}) == len(coding.IDES)
    assert coding.agent_by_id("nope") is None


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


# --------------------------------------------------------------------------- Terminal


def fake_which(*present):
    return lambda name: f"/bin/{name}" if name in present else None


def test_launch_windows_terminal(tmp_path):
    cmd, opts = coding.build_launch(r"C:\a b\claude.exe", ["--model", "x;y"], tmp_path, "T",
                                    platform="win32", which=fake_which("wt", "pwsh"))
    assert cmd[:8] == ["wt", "-w", "0", "new-tab", "-d", str(tmp_path), "--title", "T"]
    assert cmd[8:12] == ["/bin/pwsh", "-NoLogo", "-NoExit", "-Command"]
    assert cmd[12] == r"& 'C:\a b\claude.exe' '--model' 'x\;y'"
    assert opts == {"cwd": str(tmp_path)}


def test_launch_windows_console_and_quoting(tmp_path):
    cmd, opts = coding.build_launch("it's", [], tmp_path, "T", terminal="console", keep_shell=False,
                                    platform="win32", which=fake_which("wt"))
    assert cmd == ["powershell", "-NoLogo", "-Command", "& 'it''s'"]
    assert "creationflags" in opts
    cmd, _ = coding.build_launch("a", [], tmp_path, "T", platform="win32", which=fake_which("powershell"))
    assert cmd[0] == "/bin/powershell"  # auto ohne wt → Konsolenfenster
    with pytest.raises(CommandError, match="wt.exe"):
        coding.build_launch("a", [], tmp_path, "T", terminal="wt", platform="win32", which=fake_which())


@pytest.mark.parametrize("term, expected", [
    ("tmux", ["tmux", "new-window", "-c"]),
    ("wezterm", ["wezterm", "start", "--cwd"]),
    ("kitty", ["kitty", "--directory"]),
    ("ghostty", ["ghostty"]),
    ("gnome-terminal", ["gnome-terminal"]),
    ("konsole", ["konsole", "--workdir"]),
    ("alacritty", ["alacritty", "--working-directory"]),
    ("xfce4-terminal", ["xfce4-terminal"]),
    ("x-terminal-emulator", ["x-terminal-emulator", "-e"]),
])
def test_launch_linux_terminals(tmp_path, term, expected):
    cmd, opts = coding.build_launch("/usr/bin/claude", ["--continue"], tmp_path, "T", terminal=term,
                                    platform="linux", env={"SHELL": "/bin/zsh"}, which=fake_which(term))
    assert cmd[:len(expected)] == expected
    assert cmd[-3:] == ["/bin/zsh", "-c", "/usr/bin/claude --continue; exec /bin/zsh"]
    assert opts["start_new_session"] and opts["cwd"] == str(tmp_path)


def test_linux_terminal_selection(tmp_path):
    pick = coding.pick_linux_terminal
    assert pick("auto", {"TERMINAL": "foot"}, fake_which("foot", "kitty")) == "foot"
    assert pick("auto", {"TMUX": "1"}, fake_which("tmux", "kitty")) == "tmux"
    assert pick("auto", {}, fake_which("kitty", "konsole")) == "kitty"
    assert pick("konsole", {}, fake_which("kitty")) is None
    cmd, _ = coding.build_launch("a", [], tmp_path, "T", keep_shell=False, platform="linux",
                                 env={"TERMINAL": "foot"}, which=fake_which("foot"))
    assert cmd == ["foot", "-e", "/bin/sh", "-c", "a"]
    with pytest.raises(CommandError, match="Kein Terminal"):
        coding.build_launch("a", [], tmp_path, "T", platform="linux", env={}, which=fake_which())


def test_terminal_choices_match_platform():
    values = [v for v, _ in coding.terminal_choices()]
    assert values[0] == "auto"
    assert ("wt" in values) == (sys.platform == "win32")


def test_popen_errors_become_command_errors(monkeypatch):
    def boom(*a, **kw):
        raise OSError("nope")
    monkeypatch.setattr(coding.subprocess, "Popen", boom)
    with pytest.raises(CommandError, match="nope"):
        coding._popen(["/x/prog"], {})
    seen = {}
    monkeypatch.setattr(coding.subprocess, "Popen", lambda args, **kw: seen.update(args=args, **kw))
    coding._popen(["prog"], {"cwd": "/"})
    assert seen["args"] == ["prog"] and seen["stdin"] == subprocess.DEVNULL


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


def test_setting_agent_args():
    st = setting("agent_args")
    assert st.parse("claude: --model opus\npi:") == ["claude: --model opus", "pi:"]
    with pytest.raises(ValueError, match="Format"):
        st.parse("unbekannt: x")
    with pytest.raises(ValueError, match="Format"):
        st.parse("claude --model")
    with pytest.raises(ValueError, match="claude"):
        st.parse('claude: "offen')
    assert coding.parse_agent_args(["claude: --model 'a b'", "pi:"]) == {"claude": ["--model", "a b"], "pi": []}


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
    monkeypatch.setattr(coding, "find_agents", lambda which=None: list(AGENTS))
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [Found("rider", "Rider", "/r", "1.0")])
    assert setting("default_agent").parse("claude") == "claude"
    with pytest.raises(ValueError):
        setting("default_agent").parse("codex")
    assert setting("default_ide").parse("rider") == "rider"
    assert setting("terminal").parse("auto") == "auto"
    assert coding.resume_choices({}) == [("claude", "Claude Code")]  # aider kann nicht fortsetzen
    assert coding.ide_choices({})[2] == ("rider", "Rider 1.0")


# --------------------------------------------------------------------------- Befehle


async def test_session_opens_ide_and_agent(root, launched):
    repo = make_repo(root / "api", files=("App.sln",))
    result = await run("session", root, {"repo": str(repo), "agent": "claude", "ide": "auto"},
                       agent_args=["claude: --model opus"])
    assert result.ok, result.output
    assert launched == [["/ide/rider", str(repo)], ["term", str(repo), "/bin/claude", "--model", "opus"]]
    assert result.has("info", "main · sauber")
    assert coding.load_recent()[0] == str(repo)


async def test_session_without_ide_found_warns(root, launched, monkeypatch):
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [])
    repo = make_repo(root / "x")
    result = await run("session", root, {"repo": str(repo)})
    assert result.ok and result.has("warn", "Keine IDE gefunden")
    assert launched == [["term", str(repo), "/bin/claude"]]  # erster gefundener Agent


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
    monkeypatch.setattr(coding, "find_agents", lambda which=None: [])
    result = await run("session", root, {"repo": str(repo)})
    assert "Kein Coding-Agent" in result.message
    assert launched == []


async def test_agent_only_and_resume(root, launched):
    repo = make_repo(root / "r")
    assert (await run("agent", root, {"repo": str(repo), "agent": "aider"})).ok
    assert (await run("resume", root, {"repo": str(repo), "agent": "claude"})).ok
    assert launched == [["term", str(repo), "/bin/aider"], ["term", str(repo), "/bin/claude", "--continue"]]
    result = await run("resume", root, {"repo": str(repo), "agent": "aider"})
    assert not result.ok and "kann keine Session" in result.message


async def test_launch_agent_uses_real_build_launch(root, monkeypatch):
    calls = []
    monkeypatch.setattr(coding, "_popen", lambda args, options: calls.append(args))
    monkeypatch.setattr(coding, "find_agents", lambda which=None: list(AGENTS))
    repo = make_repo(root / "r")
    terminal = "console" if sys.platform == "win32" else "x-terminal-emulator"
    monkeypatch.setattr(coding, "pick_linux_terminal", lambda *a: "x-terminal-emulator")
    result = await run("agent", root, {"repo": str(repo), "agent": "claude"}, terminal=terminal)
    assert result.ok, result.output
    assert "/bin/claude" in " ".join(calls[0])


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
    monkeypatch.setattr(coding, "find_agents", lambda which=None: [
        Found("claude", "Claude Code", sys.executable), Found("aider", "Aider", str(tmp_path / "fehlt"))])
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [Found("rider", "Rider", "/r", "2026.3")])
    monkeypatch.setattr(coding, "build_launch", lambda *a, **kw: (["wt"], {}))

    async def fake_run(self, args, **kw):
        from creme.api import ProcessResult
        if args[0] == sys.executable:
            return ProcessResult(list(args), 0, "1.2.3 (Claude Code)\n", "", 0.1)
        raise CommandError("Programm nicht gefunden")

    result = await run("tools", root)
    assert result.ok and "Version unbekannt" in result.output  # aider-Pfad existiert nicht
    monkeypatch.setattr(coding.CommandContext, "run", fake_run, raising=True)
    monkeypatch.setattr(coding, "find_agents", lambda which=None: [Found("claude", "Claude Code", sys.executable)])
    result = await run("tools", root)
    assert result.ok and "1.2.3 (Claude Code)" in result.output and "Rider" in result.output


async def test_tools_without_anything(root, monkeypatch):
    monkeypatch.setattr(coding, "find_agents", lambda which=None: [])
    monkeypatch.setattr(coding, "find_ides", lambda extra=None, **kw: [])

    def no_terminal(*a, **kw):
        raise CommandError("Kein Terminal gefunden.")
    monkeypatch.setattr(coding, "build_launch", no_terminal)
    result = await run("tools", root)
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
    assert launched == [["term", str(target), "/bin/claude"]]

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
    assert launched == [["term", str(root / "proj"), "/bin/claude"]]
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
