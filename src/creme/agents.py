"""Coding-Agents erkennen und interaktiv in einem neuen Terminal starten (Kern).

Plugins nutzen das nur über die öffentliche API: ``creme.api.installed_agents()``,
``creme.api.agent_param()``, ``ctx.find_agent()`` und ``ctx.launch_agent()``.
Agents brauchen ein interaktives Terminal. Sie laufen deshalb nicht in cremetui, sondern in einem
neuen Tab bzw. Fenster (Windows Terminal, tmux oder ein Linux-Terminal).

Die gemeinsamen Einstellungen (Standard-Agent, Terminal, Shell offen lassen, Zusatzargumente)
liegen in ``settings.json`` unter :data:`AGENTS_ID`. Bearbeitet werden sie über Ctrl+P →
„Einstellungen: Coding-Agents“.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from creme import paths
from creme.api import AgentInfo, AgentLaunch, CommandError, Plugin, Setting
from creme.i18n import tr

# --------------------------------------------------------------------------- Katalog

PROMPT = "{prompt}"  # Platzhalter in Agent.prompt


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    exe: str  # Programmname im PATH
    resume: tuple[str, ...] | None = None  # Argumente für „letzte Session fortsetzen“
    # Argumente, um eine erste Nachricht mitzugeben und trotzdem interaktiv zu bleiben.
    # None = nicht möglich (dann landet der Prompt in der Zwischenablage).
    prompt: tuple[str, ...] | None = None


AGENTS: tuple[Agent, ...] = (
    Agent("claude", "Claude Code", "claude", ("--continue",), (PROMPT,)),
    Agent("codex", "Codex", "codex", ("resume", "--last"), (PROMPT,)),
    Agent("opencode", "OpenCode", "opencode", ("--continue",), ("--prompt", PROMPT)),
    Agent("pi", "Pi", "pi", ("--continue",), (PROMPT,)),
    Agent("gemini", "Gemini CLI", "gemini", ("--resume", "latest"), ("-i", PROMPT)),
    Agent("copilot", "GitHub Copilot CLI", "copilot", ("--continue",), ("-i", PROMPT)),
    Agent("cursor-agent", "Cursor Agent", "cursor-agent", ("resume",), (PROMPT,)),
    Agent("aider", "Aider", "aider"),
    Agent("amp", "Amp", "amp"),
    Agent("goose", "Goose", "goose"),
    Agent("qwen", "Qwen Code", "qwen", None, ("-i", PROMPT)),
    Agent("crush", "Crush", "crush"),
)


def agent_by_id(agent_id: str) -> Agent | None:
    return next((a for a in AGENTS if a.id == agent_id), None)


def find_agents(which: Callable[[str], str | None] = shutil.which) -> list[AgentInfo]:
    """Installierte Agents in Katalog-Reihenfolge."""
    return [AgentInfo(a.id, a.name, exe, a.resume is not None, a.prompt is not None)
            for a in AGENTS if (exe := which(a.exe))]


def flatten_prompt(text: str) -> str:
    """Mehrzeiliger Text → eine Zeile (Kommandozeilen und Terminals vertragen keine Umbrüche)."""
    return re.sub(r"\s*\n\s*", " ", str(text).strip())


def agent_args(agent: Agent, extra: Iterable[str] = (), *, prompt: str | None = None,
               resume: bool = False) -> list[str]:
    """Argumente für den Agent: Fortsetzen, Zusatzargumente, erste Nachricht."""
    args: list[str] = []
    if resume and agent.resume:
        args += agent.resume
    args += list(extra)
    if prompt and agent.prompt:
        args += [flatten_prompt(prompt) if a == PROMPT else a for a in agent.prompt]
    return args


# --------------------------------------------------------------------------- Terminal

WINDOWS_TERMINALS = [("wt", tr("Windows Terminal (new tab)")), ("console", tr("New console window"))]
LINUX_TERMINALS = [
    ("tmux", tr("tmux (new window in the running session)")),
    ("wezterm", "WezTerm"), ("kitty", "kitty"), ("ghostty", "Ghostty"), ("gnome-terminal", "GNOME Terminal"),
    ("konsole", "Konsole"), ("alacritty", "Alacritty"), ("xfce4-terminal", "Xfce Terminal"),
    ("x-terminal-emulator", tr("Default terminal (x-terminal-emulator)")),
]


def terminal_choices() -> list[tuple[str, str]]:
    own = WINDOWS_TERMINALS if sys.platform == "win32" else LINUX_TERMINALS
    return [("auto", tr("Automatic")), *own]


def linux_terminal_args(term: str, cwd: Path, argv: list[str], title: str) -> list[str]:
    name = Path(term).name
    c = str(cwd)
    table = {
        "tmux": ["tmux", "new-window", "-c", c, "-n", title, *argv],
        "wezterm": [term, "start", "--cwd", c, "--", *argv],
        "kitty": [term, "--directory", c, "--title", title, *argv],
        "ghostty": [term, f"--working-directory={c}", f"--title={title}", "-e", *argv],
        "gnome-terminal": [term, f"--working-directory={c}", f"--title={title}", "--", *argv],
        "konsole": [term, "--workdir", c, "-e", *argv],
        "alacritty": [term, "--working-directory", c, "--title", title, "-e", *argv],
        "xfce4-terminal": [term, f"--working-directory={c}", f"--title={title}", "-x", *argv],
    }
    return table.get(name, [term, "-e", *argv])


def pick_linux_terminal(setting: str, env: Mapping[str, str], which: Callable[[str], str | None]) -> str | None:
    if setting and setting != "auto":
        return setting if which(setting) else None
    if env.get("TERMINAL") and which(env["TERMINAL"]):
        return env["TERMINAL"]
    if env.get("TMUX") and which("tmux"):
        return "tmux"
    return next((t for t, _ in LINUX_TERMINALS[1:] if which(t)), None)


def ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def windows_shell(which: Callable[[str], str | None]) -> str:
    return which("pwsh") or which("powershell") or "powershell"


def build_launch(
    exe: str, args: list[str], cwd: Path, title: str, *,
    terminal: str = "auto", keep_shell: bool = True, platform: str = sys.platform,
    env: Mapping[str, str] | None = None, which: Callable[[str], str | None] = shutil.which,
) -> tuple[list[str], dict[str, Any]]:
    """Kommandozeile + Popen-Optionen, um ``exe args`` interaktiv in einem neuen Terminal zu starten.

    ``keep_shell``: Nach dem Beenden des Agents bleibt eine Shell im Ordner offen.
    """
    env = os.environ if env is None else env
    if platform == "win32":
        shell = windows_shell(which)
        command = "& " + " ".join(ps_quote(a) for a in [exe, *args])
        inner = [shell, "-NoLogo", *(["-NoExit"] if keep_shell else []), "-Command", command]
        use_wt = terminal in ("auto", "wt") and which("wt")
        if terminal == "wt" and not use_wt:
            raise CommandError(tr("Windows Terminal (wt.exe) not found."),
                               hint=tr("Install it or choose another terminal under “Settings: Coding agents”."))
        if use_wt:
            # wt trennt Befehle an ';' → maskieren
            safe = [a.replace(";", r"\;") for a in inner]
            return ["wt", "-w", "0", "new-tab", "-d", str(cwd), "--title", title, *safe], {"cwd": str(cwd)}
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        return inner, {"cwd": str(cwd), "creationflags": flags}

    term = pick_linux_terminal(terminal, env, which)
    if term is None:
        raise CommandError(tr("No terminal found."),
                           hint=tr("Choose a terminal under “Settings: Coding agents” or set $TERMINAL."))
    login = env.get("SHELL") or "/bin/sh"
    command = shlex.join([exe, *args])
    if keep_shell:
        command += f"; exec {shlex.quote(login)}"
    argv = [login, "-c", command]
    return linux_terminal_args(term, cwd, argv, title), {"cwd": str(cwd), "start_new_session": True}


def popen(args: list[str], options: dict[str, Any]) -> None:
    """Startet ein Programm losgelöst von cremetui (kein Warten, keine Ausgabe)."""
    try:
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **options)
    except OSError as exc:
        raise CommandError(tr("{name} could not be started: {exc}", name=Path(args[0]).name, exc=exc)) from exc


# --------------------------------------------------------------------------- Einstellungen

AGENTS_ID = "creme.agents"  # Schlüssel in settings.json (Punkt: kollidiert nie mit einer Plugin-ID)
LEGACY_ID = "coding"  # früher lagen diese Werte beim Coding-Plugin
SHARED_KEYS = ("default_agent", "terminal", "keep_shell", "agent_args")
DEFAULTS: dict[str, Any] = {"default_agent": None, "terminal": "auto", "keep_shell": True, "agent_args": []}


def parse_agent_args(lines: Iterable[str]) -> dict[str, list[str]]:
    """'claude: --model opus' → {'claude': ['--model', 'opus']}."""
    out: dict[str, list[str]] = {}
    for line in lines:
        name, _, rest = str(line).partition(":")
        out[name.strip()] = shlex.split(rest, posix=True)
    return out


def agent_args_ok(value: list[str]) -> str | None:
    known = {a.id for a in AGENTS}
    for line in value:
        name, sep, rest = line.partition(":")
        if not sep or name.strip() not in known:
            return tr("Line “{line}”: format “agent: arguments”, agent being one of {known}",
                      line=line, known=', '.join(sorted(known)))
        try:
            shlex.split(rest)
        except ValueError as exc:
            return tr("Line “{line}”: {exc}", line=line, exc=exc)
    return None


def _default_agent_choices() -> list[tuple[str, str]]:
    return [(a.id, a.name) for a in find_agents()]


def agent_settings() -> Plugin:
    """Pseudo-Plugin mit den gemeinsamen Agent-Einstellungen (nur für den Einstellungs-Dialog)."""
    return Plugin(
        AGENTS_ID.replace(".", "-"),
        tr("Coding agents"),
        tr("Shared settings for all commands that start a coding agent."),
        icon="λ",
        settings=[
            Setting("default_agent", tr("Default agent"), tr("Preselected in the dialogs. Empty = first one found."),
                    kind="choice", choices=_default_agent_choices),
            Setting("terminal", tr("Terminal"), tr("Where the agent starts. Automatic: Windows Terminal; on Linux "
                                               "$TERMINAL, tmux (if active) or the first terminal found."),
                    kind="choice", default="auto", choices=terminal_choices),
            Setting("keep_shell", tr("Keep the shell open"),
                    tr("After the agent quits, the terminal stays open with a shell in the folder."),
                    kind="bool", default=True),
            Setting("agent_args", tr("Extra arguments per agent"),
                    tr("One line per agent, e.g. “claude: --model opus”."),
                    kind="list", default=[], validate=agent_args_ok),
        ],
    )


def agent_values(entry: dict[str, Any] | None) -> dict[str, Any]:
    values = dict(DEFAULTS)
    values.update({k: v for k, v in (entry or {}).items() if k in DEFAULTS})
    return values


def load_values() -> dict[str, Any]:
    """Gemeinsame Einstellungen direkt aus settings.json (immer aktuell, wirft nie)."""
    from creme.settings import FILE_NAME

    try:
        data = json.loads((paths.home_dir() / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULTS)
    if not isinstance(data, dict):
        return dict(DEFAULTS)
    entry = data.get(AGENTS_ID)
    if not isinstance(entry, dict):
        legacy = data.get(LEGACY_ID)
        entry = {k: v for k, v in legacy.items() if k in SHARED_KEYS} if isinstance(legacy, dict) else {}
    return agent_values(entry)


def migrate(store: Any) -> bool:
    """Übernimmt die früheren Agent-Werte des Coding-Plugins einmalig. True = übernommen."""
    if store.get(AGENTS_ID) is not None:
        return False
    legacy = {k: v for k, v in (store.get(LEGACY_ID) or {}).items() if k in SHARED_KEYS}
    if not legacy:
        return False
    store.set(AGENTS_ID, agent_values(legacy))
    return True


# --------------------------------------------------------------------------- Starten


class AgentLauncher:
    """Startet Agents für ``ctx.launch_agent``. Alles Äussere ist austauschbar (Tests)."""

    def __init__(
        self,
        values: Callable[[], dict[str, Any]] = load_values,
        which: Callable[[str], str | None] = shutil.which,
        build: Callable[..., tuple[list[str], dict[str, Any]]] = build_launch,
        start: Callable[[list[str], dict[str, Any]], None] = popen,
    ) -> None:
        self._values = values
        self._which = which
        self._build = build
        self._start = start

    def installed(self) -> list[AgentInfo]:
        return find_agents(self._which)

    def resolve(self, agent_id: str | None, *, resume: bool = False) -> AgentInfo:
        installed = {a.id: a for a in self.installed()}
        if not installed:
            raise CommandError(tr("No coding agent found."),
                               hint=tr("Install e.g. Claude Code, Codex, OpenCode or Pi (must be in PATH)."))
        if not agent_id:
            preferred = self._values().get("default_agent")
            agent_id = preferred if preferred in installed else next(iter(installed))
        info = installed.get(agent_id)
        if info is None:
            raise CommandError(tr("Agent not installed: {agent_id}", agent_id=agent_id),
                               hint=tr("Found: {agents}.", agents=', '.join(a.name for a in installed.values())))
        if resume and not info.can_resume:
            raise CommandError(tr("{name} cannot resume a session.", name=info.name),
                               hint=tr("Start the agent without resuming."))
        return info

    def launch(self, info: AgentInfo, cwd: Path, *, prompt: str | None = None, resume: bool = False,
               title: str | None = None) -> AgentLaunch:
        agent = agent_by_id(info.id)
        assert agent is not None  # resolve liefert nur Agents aus dem Katalog
        values = self._values()
        extra = parse_agent_args(values.get("agent_args") or []).get(agent.id, [])
        args = agent_args(agent, extra, prompt=prompt, resume=resume)
        cmd, options = self._build(info.path, args, cwd, title or f"{agent.name} · {cwd.name}",
                                   terminal=str(values.get("terminal") or "auto"),
                                   keep_shell=bool(values.get("keep_shell", True)))
        self._start(cmd, options)
        return AgentLaunch(agent.id, agent.name, cwd, [info.path, *args],
                           prompt_passed=bool(prompt) and agent.prompt is not None)

    def terminal(self) -> str:
        """Name des Terminals, in dem Agents starten. Wirft CommandError, wenn keins da ist."""
        values = self._values()
        cmd, _ = self._build("agent", [], Path.cwd(), "test", terminal=str(values.get("terminal") or "auto"),
                             keep_shell=True)
        return Path(cmd[0]).name
