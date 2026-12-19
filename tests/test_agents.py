"""Kern: Coding-Agents erkennen und starten (creme.agents) samt öffentlicher API.

Es wird nie ein echtes Programm gestartet: ``which``, ``build`` und ``start`` sind ersetzt.
"""

import json
import subprocess
import sys

import pytest

from creme import agents, paths
from creme.agents import AGENTS, AgentLauncher, build_launch, find_agents
from creme.api import AgentInfo, CommandContext, CommandError, Plugin, agent_param, installed_agents
from creme.settings import SettingsStore
from creme.testing import check_plugin, run_command


def fake_which(*present):
    return lambda name: f"/bin/{name}" if name in present else None


# --------------------------------------------------------------------------- Katalog


def test_catalog_ids_unique_and_lookup():
    assert len({a.id for a in AGENTS}) == len(AGENTS)
    assert agents.agent_by_id("claude").name == "Claude Code"
    assert agents.agent_by_id("nope") is None


def test_find_agents_uses_which():
    found = find_agents(fake_which("claude", "aider"))
    assert [(f.id, f.path, f.can_resume, f.can_prompt) for f in found] == [
        ("claude", "/bin/claude", True, True), ("aider", "/bin/aider", False, False)]


def test_agent_args_resume_extra_and_prompt():
    claude = agents.agent_by_id("claude")
    assert agents.agent_args(claude, ["--model", "x"], prompt="Hallo\n  Welt ", resume=True) == [
        "--continue", "--model", "x", "Hallo Welt"]
    opencode = agents.agent_by_id("opencode")
    assert agents.agent_args(opencode, prompt="p") == ["--prompt", "p"]
    aider = agents.agent_by_id("aider")
    assert agents.agent_args(aider, prompt="p", resume=True) == []  # kann beides nicht


def test_flatten_prompt():
    assert agents.flatten_prompt("  a\n\n b  \r\n c ") == "a b c"


# --------------------------------------------------------------------------- Terminal


def test_launch_windows_terminal(tmp_path):
    cmd, opts = build_launch(r"C:\a b\claude.exe", ["--model", "x;y"], tmp_path, "T",
                             platform="win32", which=fake_which("wt", "pwsh"))
    assert cmd[:8] == ["wt", "-w", "0", "new-tab", "-d", str(tmp_path), "--title", "T"]
    assert cmd[8:12] == ["/bin/pwsh", "-NoLogo", "-NoExit", "-Command"]
    assert cmd[12] == r"& 'C:\a b\claude.exe' '--model' 'x\;y'"
    assert opts == {"cwd": str(tmp_path)}


def test_launch_windows_console_and_quoting(tmp_path):
    cmd, opts = build_launch("it's", [], tmp_path, "T", terminal="console", keep_shell=False,
                             platform="win32", which=fake_which("wt"))
    assert cmd == ["powershell", "-NoLogo", "-Command", "& 'it''s'"]
    assert "creationflags" in opts
    cmd, _ = build_launch("a", [], tmp_path, "T", platform="win32", which=fake_which("powershell"))
    assert cmd[0] == "/bin/powershell"  # auto ohne wt → Konsolenfenster
    with pytest.raises(CommandError, match="wt.exe"):
        build_launch("a", [], tmp_path, "T", terminal="wt", platform="win32", which=fake_which())


def test_prompt_survives_windows_quoting(tmp_path):
    claude = agents.agent_by_id("claude")
    args = agents.agent_args(claude, prompt="Nutze 'AGENTS.md'; dann testen")
    cmd, _ = build_launch("claude", args, tmp_path, "T", platform="win32", which=fake_which("wt", "pwsh"))
    assert cmd[-1] == r"& 'claude' 'Nutze ''AGENTS.md''\; dann testen'"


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
    cmd, opts = build_launch("/usr/bin/claude", ["--continue"], tmp_path, "T", terminal=term,
                             platform="linux", env={"SHELL": "/bin/zsh"}, which=fake_which(term))
    assert cmd[:len(expected)] == expected
    assert cmd[-3:] == ["/bin/zsh", "-c", "/usr/bin/claude --continue; exec /bin/zsh"]
    assert opts["start_new_session"] and opts["cwd"] == str(tmp_path)


def test_linux_terminal_selection(tmp_path):
    pick = agents.pick_linux_terminal
    assert pick("auto", {"TERMINAL": "foot"}, fake_which("foot", "kitty")) == "foot"
    assert pick("auto", {"TMUX": "1"}, fake_which("tmux", "kitty")) == "tmux"
    assert pick("auto", {}, fake_which("kitty", "konsole")) == "kitty"
    assert pick("konsole", {}, fake_which("kitty")) is None
    cmd, _ = build_launch("a", [], tmp_path, "T", keep_shell=False, platform="linux",
                          env={"TERMINAL": "foot"}, which=fake_which("foot"))
    assert cmd == ["foot", "-e", "/bin/sh", "-c", "a"]
    with pytest.raises(CommandError, match="Kein Terminal"):
        build_launch("a", [], tmp_path, "T", platform="linux", env={}, which=fake_which())


def test_terminal_choices_match_platform():
    values = [v for v, _ in agents.terminal_choices()]
    assert values[0] == "auto"
    assert ("wt" in values) == (sys.platform == "win32")


def test_popen_errors_become_command_errors(monkeypatch):
    def boom(*a, **kw):
        raise OSError("nope")
    monkeypatch.setattr(agents.subprocess, "Popen", boom)
    with pytest.raises(CommandError, match="nope"):
        agents.popen(["/x/prog"], {})
    seen = {}
    monkeypatch.setattr(agents.subprocess, "Popen", lambda args, **kw: seen.update(args=args, **kw))
    agents.popen(["prog"], {"cwd": "/"})
    assert seen["args"] == ["prog"] and seen["stdin"] == subprocess.DEVNULL


# --------------------------------------------------------------------------- Einstellungen


def setting(key):
    return next(s for s in agents.agent_settings().settings if s.key == key)


def test_agent_settings_pass_contract():
    # Pseudo-Plugin nur für den Dialog: Einstellungen müssen den Vertrag erfüllen, Befehle hat es keine
    assert check_plugin(agents.agent_settings()) == ["[creme-agents] stellt weder Befehle noch Themes bereit"]


def test_setting_agent_args():
    st = setting("agent_args")
    assert st.parse("claude: --model opus\npi:") == ["claude: --model opus", "pi:"]
    with pytest.raises(ValueError, match="Format"):
        st.parse("unbekannt: x")
    with pytest.raises(ValueError, match="Format"):
        st.parse("claude --model")
    with pytest.raises(ValueError, match="claude"):
        st.parse('claude: "offen')
    assert agents.parse_agent_args(["claude: --model 'a b'", "pi:"]) == {"claude": ["--model", "a b"], "pi": []}


def test_setting_choices_follow_detection(monkeypatch):
    monkeypatch.setattr(agents, "find_agents", lambda which=None: [AgentInfo("claude", "Claude Code", "/c")])
    assert setting("default_agent").parse("claude") == "claude"
    with pytest.raises(ValueError):
        setting("default_agent").parse("codex")
    assert setting("terminal").parse("auto") == "auto"


def write_settings(data):
    (paths.home_dir() / "settings.json").write_text(json.dumps(data), encoding="utf-8")


def test_load_values_defaults_legacy_and_own(creme_home):
    assert agents.load_values() == agents.DEFAULTS
    write_settings({"coding": {"terminal": "console", "roots": ["/x"], "default_agent": "pi"}})
    values = agents.load_values()
    assert values["terminal"] == "console" and values["default_agent"] == "pi" and "roots" not in values
    write_settings({"coding": {"terminal": "console"}, "creme.agents": {"keep_shell": False}})
    assert agents.load_values() == {**agents.DEFAULTS, "keep_shell": False}


@pytest.mark.parametrize("content", ["kaputt", "[1, 2]", '{"creme.agents": 3, "coding": 4}'])
def test_load_values_is_robust(creme_home, content):
    (creme_home / "settings.json").write_text(content, encoding="utf-8")
    assert agents.load_values() == agents.DEFAULTS


def test_migrate_once(creme_home):
    store = SettingsStore()
    assert agents.migrate(store) is False  # nichts zu übernehmen
    store.set("coding", {"roots": ["/x"], "terminal": "console", "agent_args": ["claude: -x"]})
    assert agents.migrate(store) is True
    assert store.get("creme.agents") == {**agents.DEFAULTS, "terminal": "console", "agent_args": ["claude: -x"]}
    store.set("coding", {"terminal": "wt"})
    assert agents.migrate(store) is False  # nur einmal
    assert store.get("creme.agents")["terminal"] == "console"


# --------------------------------------------------------------------------- Starten


def make_launcher(present=("claude", "aider"), values=None, fail=False):
    calls = []

    def build(exe, args, cwd, title, **kw):
        if fail:
            raise CommandError("Kein Terminal gefunden.")
        return ["term", title, kw["terminal"], str(kw["keep_shell"]), exe, *args], {"cwd": str(cwd)}

    launcher = AgentLauncher(values=lambda: agents.agent_values(values), which=fake_which(*present),
                             build=build, start=lambda cmd, opts: calls.append(cmd))
    return launcher, calls


def test_launcher_resolve(tmp_path):
    launcher, _ = make_launcher()
    assert launcher.resolve(None).id == "claude"
    assert make_launcher(values={"default_agent": "aider"})[0].resolve(None).id == "aider"
    assert make_launcher(values={"default_agent": "codex"})[0].resolve(None).id == "claude"  # nicht da
    with pytest.raises(CommandError, match="nicht installiert"):
        launcher.resolve("codex")
    with pytest.raises(CommandError, match="kann keine Session"):
        launcher.resolve("aider", resume=True)
    with pytest.raises(CommandError, match="Kein Coding-Agent"):
        make_launcher(present=())[0].resolve(None)


def test_launcher_launch_uses_settings(tmp_path):
    launcher, calls = make_launcher(values={"terminal": "console", "keep_shell": False,
                                            "agent_args": ["claude: --model opus"]})
    result = launcher.launch(launcher.resolve("claude"), tmp_path, prompt="Tu was", title="Titel")
    assert calls == [["term", "Titel", "console", "False", "/bin/claude", "--model", "opus", "Tu was"]]
    assert result.prompt_passed and result.command == ["/bin/claude", "--model", "opus", "Tu was"]
    result = launcher.launch(launcher.resolve("aider"), tmp_path, prompt="Tu was")
    assert not result.prompt_passed and calls[-1][1] == f"Aider · {tmp_path.name}"
    assert launcher.terminal() == "term"
    with pytest.raises(CommandError, match="Kein Terminal"):
        make_launcher(fail=True)[0].terminal()


# --------------------------------------------------------------------------- API


plugin = Plugin("agenttest", "Agent-Test", "Startet Agents für Tests.")


@plugin.command("go", "Los", "Startet einen Agent mit Prompt im Ordner.")
async def go(ctx):
    info = ctx.find_agent(ctx.params.get("agent"))
    ctx.info(f"gefunden: {info.name}")
    await ctx.launch_agent(info.id, ctx.params["cwd"], prompt=ctx.params.get("prompt"),
                           resume=bool(ctx.params.get("resume")))
    ctx.info(f"Terminal: {ctx.agent_terminal()}")


async def test_launch_agent_passes_prompt(tmp_path):
    result = await run_command(plugin, "go", {"cwd": str(tmp_path), "prompt": "Mach\nwas"}, agents=["claude"])
    assert result.ok, result.output
    assert [l.command for l in result.launches] == [["/fake/bin/claude", "Mach was"]]
    assert result.has("step", "Claude Code starten") and result.has("success", "neuen Terminal")
    assert result.has("info", "Terminal: fake-terminal") and result.clipboard == []


async def test_launch_agent_resume(tmp_path):
    result = await run_command(plugin, "go", {"cwd": str(tmp_path), "resume": True}, agents=["claude"])
    assert result.has("step", "(letzte Session)") and result.launches[0].command[-1] == "--continue"


async def test_launch_agent_prompt_fallback_to_clipboard(tmp_path):
    params = {"cwd": str(tmp_path), "prompt": "Mach\nwas", "agent": "aider"}
    result = await run_command(plugin, "go", params, agents=["aider"])
    assert result.ok and result.clipboard == ["Mach\nwas"] and result.has("warn", "Zwischenablage")
    result = await run_command(plugin, "go", params, agents=["aider"], clipboard=False)
    assert result.ok and result.has("warn", "von Hand") and result.has("out", "Mach\nwas")


async def test_launch_agent_errors(tmp_path):
    result = await run_command(plugin, "go", {"cwd": str(tmp_path / "fehlt")})
    assert not result.ok and "Ordner nicht gefunden" in result.message and result.launches == []
    result = await run_command(plugin, "go", {"cwd": str(tmp_path)}, terminal=None)
    assert not result.ok and "Kein Terminal" in result.message


async def test_without_launcher_everything_says_unavailable(tmp_path):
    ctx = CommandContext(plugin.commands[0], {}, {}, lambda *a, **kw: None)
    with pytest.raises(CommandError, match="nicht starten"):
        ctx.find_agent()
    with pytest.raises(CommandError, match="nicht starten"):
        await ctx.launch_agent(None, tmp_path)
    with pytest.raises(CommandError, match="nicht starten"):
        ctx.agent_terminal()


def test_agent_param_choices_and_default(monkeypatch, creme_home):
    monkeypatch.setattr(agents, "find_agents", lambda which=None: [
        AgentInfo("aider", "Aider", "/a"), AgentInfo("claude", "Claude Code", "/c", True, True)])
    assert [a.id for a in installed_agents()] == ["aider", "claude"]
    assert agent_param().resolve_choices({}) == [("aider", "Aider"), ("claude", "Claude Code")]
    assert agent_param(resume=True).resolve_choices({}) == [("claude", "Claude Code")]
    assert agent_param(prompt=True).resolve_choices({}) == [
        ("claude", "Claude Code"), ("aider", "Aider (Prompt über Zwischenablage)")]
    assert agent_param().default_value({}) is None
    write_settings({"creme.agents": {"default_agent": "claude"}})
    assert agent_param("x", "X").default_value({}) == "claude"
