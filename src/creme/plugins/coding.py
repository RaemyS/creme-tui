"""Coding – Repo wählen, IDE öffnen und Coding-Agent im Terminal starten.

Erkennt installierte Coding-Agents (Claude Code, Codex, OpenCode, Pi …) und IDEs (WebStorm, Rider,
PyCharm, VS Code) und startet sie im gewählten Git-Repository. Agents brauchen ein interaktives
Terminal: Sie laufen deshalb nicht in creme, sondern in einem neuen Tab bzw. Fenster
(Windows Terminal, tmux oder ein Linux-Terminal).
"""

from __future__ import annotations

import asyncio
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
from creme.api import CommandContext, CommandError, Param, Plugin, Setting

# --------------------------------------------------------------------------- Kataloge


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    exe: str  # Programmname im PATH
    resume: tuple[str, ...] | None = None  # Argumente für „letzte Session fortsetzen“


AGENTS: tuple[Agent, ...] = (
    Agent("claude", "Claude Code", "claude", ("--continue",)),
    Agent("codex", "Codex", "codex", ("resume", "--last")),
    Agent("opencode", "OpenCode", "opencode", ("--continue",)),
    Agent("pi", "Pi", "pi", ("--continue",)),
    Agent("gemini", "Gemini CLI", "gemini", ("--resume", "latest")),
    Agent("copilot", "GitHub Copilot CLI", "copilot", ("--continue",)),
    Agent("cursor-agent", "Cursor Agent", "cursor-agent", ("resume",)),
    Agent("aider", "Aider", "aider"),
    Agent("amp", "Amp", "amp"),
    Agent("goose", "Goose", "goose"),
    Agent("qwen", "Qwen Code", "qwen"),
    Agent("crush", "Crush", "crush"),
)


@dataclass(frozen=True)
class Ide:
    id: str
    name: str
    commands: tuple[str, ...]  # Programmnamen im PATH bzw. Toolbox-Skripte
    product_codes: tuple[str, ...] = ()  # JetBrains: productCode aus product-info.json


IDES: tuple[Ide, ...] = (
    Ide("webstorm", "WebStorm", ("webstorm",), ("WS",)),
    Ide("rider", "Rider", ("rider",), ("RD",)),
    Ide("pycharm", "PyCharm", ("pycharm", "pycharm-professional", "pycharm-community", "charm"),
        ("PY", "PC")),
    Ide("vscode", "VS Code", ("code",)),
)


@dataclass(frozen=True)
class Found:
    """Gefundenes Programm: Katalog-Eintrag, Pfad, Version (falls bekannt)."""
    id: str
    name: str
    path: str
    version: str = ""


def find_agents(which: Callable[[str], str | None] = shutil.which) -> list[Found]:
    return [Found(a.id, a.name, exe) for a in AGENTS if (exe := which(a.exe))]


def agent_by_id(agent_id: str) -> Agent | None:
    return next((a for a in AGENTS if a.id == agent_id), None)


def version_key(version: str) -> tuple[int, ...]:
    """'2026.3.0.2' → (2026, 3, 0, 2). Ohne Ziffern: ()."""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def jetbrains_bases(platform: str = sys.platform, env: Mapping[str, str] | None = None) -> list[Path]:
    """Ordner, unter denen JetBrains-IDEs installiert sein können."""
    env = os.environ if env is None else env
    home = Path(env.get("HOME") or env.get("USERPROFILE") or Path.home())
    if platform == "win32":
        bases = []
        for var in ("ProgramFiles", "ProgramFiles(x86)"):
            if env.get(var):
                bases.append(Path(env[var]) / "JetBrains")
        if env.get("LOCALAPPDATA"):
            local = Path(env["LOCALAPPDATA"])
            bases += [local / "Programs", local / "JetBrains" / "Toolbox" / "apps"]
        return bases
    return [Path("/opt"), home / ".local" / "share" / "JetBrains" / "Toolbox" / "apps", home / "Applications"]


def toolbox_script_dir(platform: str = sys.platform, env: Mapping[str, str] | None = None) -> Path | None:
    env = os.environ if env is None else env
    if platform == "win32":
        return Path(env["LOCALAPPDATA"]) / "JetBrains" / "Toolbox" / "scripts" if env.get("LOCALAPPDATA") else None
    home = Path(env.get("HOME") or Path.home())
    return home / ".local" / "share" / "JetBrains" / "Toolbox" / "scripts"


def _product_infos(base: Path, depth: int = 3) -> Iterable[Path]:
    """product-info.json bis ``depth`` Ebenen unter ``base`` (Toolbox: apps/<IDE>/ch-0/<build>/)."""
    try:
        entries = list(base.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.is_dir():
            continue
        info = entry / "product-info.json"
        if info.is_file():
            yield info
        elif depth > 1:
            yield from _product_infos(entry, depth - 1)


def find_jetbrains(bases: Iterable[Path]) -> dict[str, Found]:
    """Neueste Installation je IDE (über productCode und Version aus product-info.json)."""
    best: dict[str, Found] = {}
    for base in bases:
        for info in _product_infos(base):
            try:
                data = json.loads(info.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ide = next((i for i in IDES if data.get("productCode") in i.product_codes), None)
            if ide is None:
                continue
            launchers = [l.get("launcherPath") for l in data.get("launch", []) if l.get("launcherPath")]
            exe = next((info.parent / l for l in launchers if (info.parent / l).is_file()), None)
            if exe is None:
                continue
            version = str(data.get("version", ""))
            current = best.get(ide.id)
            if current is None or version_key(version) > version_key(current.version):
                best[ide.id] = Found(ide.id, ide.name, str(exe), version)
    return best


def vscode_candidates(platform: str = sys.platform, env: Mapping[str, str] | None = None) -> list[Path]:
    env = os.environ if env is None else env
    if platform != "win32":
        return []
    out = []
    if env.get("LOCALAPPDATA"):
        out.append(Path(env["LOCALAPPDATA"]) / "Programs" / "Microsoft VS Code" / "Code.exe")
    if env.get("ProgramFiles"):
        out.append(Path(env["ProgramFiles"]) / "Microsoft VS Code" / "Code.exe")
    return out


def find_ides(
    extra: dict[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    platform: str = sys.platform,
    env: Mapping[str, str] | None = None,
) -> list[Found]:
    """Installierte IDEs in Katalog-Reihenfolge. ``extra`` (id → Pfad) hat Vorrang."""
    jetbrains = find_jetbrains(jetbrains_bases(platform, env))
    scripts = toolbox_script_dir(platform, env)
    found: list[Found] = []
    for ide in IDES:
        manual = (extra or {}).get(ide.id)
        if manual and Path(manual).is_file():
            found.append(Found(ide.id, ide.name, manual))
            continue
        path = next((p for c in ide.commands if (p := which(c))), None)
        if path is None and scripts is not None and ide.product_codes:
            for c in ide.commands:
                for suffix in ((".cmd", ".bat") if platform == "win32" else ("", ".sh")):
                    if (scripts / f"{c}{suffix}").is_file():
                        path = str(scripts / f"{c}{suffix}")
                        break
                if path:
                    break
        if path:
            found.append(Found(ide.id, ide.name, path, jetbrains.get(ide.id, Found("", "", "")).version))
        elif ide.id in jetbrains:
            found.append(jetbrains[ide.id])
        elif ide.id == "vscode":
            exe = next((p for p in vscode_candidates(platform, env) if p.is_file()), None)
            if exe:
                found.append(Found(ide.id, ide.name, str(exe)))
    return found


def guess_ide(repo: Path, available: Iterable[str]) -> str | None:
    """IDE passend zum Projekt: .NET → Rider, Python → PyCharm, JS/TS → WebStorm, sonst VS Code."""
    available = set(available)

    def has(*patterns: str) -> bool:
        for pattern in patterns:
            if any(repo.glob(pattern)) or any(repo.glob(f"*/{pattern}")):
                return True
        return False

    order = []
    if has("*.sln", "*.slnx", "*.csproj", "*.fsproj"):
        order.append("rider")
    if has("pyproject.toml", "setup.py", "requirements.txt"):
        order.append("pycharm")
    if has("package.json", "tsconfig.json"):
        order.append("webstorm")
    order += ["vscode", "webstorm", "pycharm", "rider"]
    return next((i for i in order if i in available), None)


# --------------------------------------------------------------------------- Repos


def is_repo(path: Path) -> bool:
    return (path / ".git").exists()


def is_worktree(path: Path) -> bool:
    """Verknüpfter Worktree: .git ist eine Datei mit Verweis auf .../worktrees/<name>."""
    git = path / ".git"
    try:
        return git.is_file() and "/worktrees/" in git.read_text(encoding="utf-8").replace("\\", "/")
    except OSError:
        return False


def scan_repos(roots: Iterable[str], depth: int = 2) -> list[Path]:
    """Git-Repos unter den Roots (ein Root darf selbst ein Repo sein). Nicht in Repos absteigen."""
    found: list[Path] = []

    def walk(folder: Path, level: int) -> None:
        if is_repo(folder):
            found.append(folder)
            return
        if level >= depth:
            return
        try:
            children = sorted((c for c in folder.iterdir() if c.is_dir()), key=lambda c: c.name.lower())
        except OSError:
            return
        for child in children:
            if not child.name.startswith(".") and child.name != "node_modules":
                walk(child, level + 1)

    for root in roots:
        path = Path(root).expanduser()
        if path.is_dir():
            walk(path, 0)
    seen: set[str] = set()
    unique = []
    for repo in found:
        key = os.path.normcase(str(repo.resolve()))
        if key not in seen:
            seen.add(key)
            unique.append(repo)
    return unique


def recent_file() -> Path:
    return paths.home_dir() / "coding-recent.json"


def load_recent() -> list[str]:
    try:
        data = json.loads(recent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(p) for p in data] if isinstance(data, list) else []


def remember(repo: Path, limit: int = 20) -> None:
    """Repo zuoberst in „zuletzt benutzt“ (eigene Datei, keine Einstellung). Fehler sind egal."""
    key = os.path.normcase(str(repo))
    items = [str(repo)] + [p for p in load_recent() if os.path.normcase(p) != key]
    file = recent_file()
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps(items[:limit], indent=1), encoding="utf-8")
        os.replace(tmp, file)
    except OSError:
        pass


def repo_label(repo: Path, roots: Iterable[str]) -> str:
    for root in roots:
        try:
            rel = repo.relative_to(Path(root).expanduser())
        except ValueError:
            continue
        if str(rel) != ".":
            return str(rel)
    return repo.name or str(repo)


def repo_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    """Repos unter den Roots, zuletzt benutzte zuoberst."""
    roots = list(config.get("roots") or [])
    repos = scan_repos(roots, int(config.get("scan_depth") or 2))
    rank = {os.path.normcase(p): i for i, p in enumerate(load_recent())}
    repos.sort(key=lambda r: (rank.get(os.path.normcase(str(r)), len(rank)), repo_label(r, roots).lower()))
    return [(str(r), ("◷ " if os.path.normcase(str(r)) in rank else "  ") + repo_label(r, roots)) for r in repos]


def recent_default(config: dict[str, Any]) -> str | None:
    roots = list(config.get("roots") or [])
    for path in load_recent():
        if Path(path).is_dir() and any(_inside(Path(path), Path(r).expanduser()) for r in roots):
            return path
    return None


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def worktree_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    roots = list(config.get("roots") or [])
    repos = scan_repos(roots, int(config.get("scan_depth") or 2))
    return [(str(r), repo_label(r, roots)) for r in repos if is_worktree(r)]


def worktree_path(repo: Path, branch: str) -> Path:
    """Geschwister-Ordner: <repo>--<branch> (Schrägstriche → '-')."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", branch).strip("-.") or "worktree"
    return repo.parent / f"{repo.name}--{slug}"


def parse_status(text: str) -> dict[str, Any]:
    """Auswertung von ``git status --porcelain=v2 --branch``."""
    info: dict[str, Any] = {"branch": "?", "ahead": 0, "behind": 0, "upstream": False, "changes": 0}
    for line in text.splitlines():
        if line.startswith("# branch.head "):
            info["branch"] = line.split(" ", 2)[2]
        elif line.startswith("# branch.upstream "):
            info["upstream"] = True
        elif line.startswith("# branch.ab "):
            m = re.match(r"# branch\.ab \+(\d+) -(\d+)", line)
            if m:
                info["ahead"], info["behind"] = int(m.group(1)), int(m.group(2))
        elif line and not line.startswith("#"):
            info["changes"] += 1
    return info


def describe_status(info: dict[str, Any]) -> str:
    parts = [info["branch"]]
    parts.append(f"{info['changes']} Änderung(en)" if info["changes"] else "sauber")
    if info["upstream"]:
        if info["ahead"]:
            parts.append(f"↑{info['ahead']}")
        if info["behind"]:
            parts.append(f"↓{info['behind']}")
    else:
        parts.append("ohne Upstream")
    return " · ".join(parts)


# --------------------------------------------------------------------------- Terminal

WINDOWS_TERMINALS = [("wt", "Windows Terminal (neuer Tab)"), ("console", "Neues Konsolenfenster")]
LINUX_TERMINALS = [
    ("tmux", "tmux (neues Fenster in der laufenden Session)"),
    ("wezterm", "WezTerm"), ("kitty", "kitty"), ("ghostty", "Ghostty"), ("gnome-terminal", "GNOME Terminal"),
    ("konsole", "Konsole"), ("alacritty", "Alacritty"), ("xfce4-terminal", "Xfce Terminal"),
    ("x-terminal-emulator", "Standard-Terminal (x-terminal-emulator)"),
]


def terminal_choices() -> list[tuple[str, str]]:
    own = WINDOWS_TERMINALS if sys.platform == "win32" else LINUX_TERMINALS
    return [("auto", "Automatisch"), *own]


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

    ``keep_shell``: Nach dem Beenden des Agents bleibt eine Shell im Repo offen.
    """
    env = os.environ if env is None else env
    if platform == "win32":
        shell = windows_shell(which)
        command = "& " + " ".join(ps_quote(a) for a in [exe, *args])
        inner = [shell, "-NoLogo", *(["-NoExit"] if keep_shell else []), "-Command", command]
        use_wt = terminal in ("auto", "wt") and which("wt")
        if terminal == "wt" and not use_wt:
            raise CommandError("Windows Terminal (wt.exe) nicht gefunden.",
                               hint="Installieren oder unter Ctrl+E ein anderes Terminal wählen.")
        if use_wt:
            # wt trennt Befehle an ';' → maskieren
            safe = [a.replace(";", r"\;") for a in inner]
            return ["wt", "-w", "0", "new-tab", "-d", str(cwd), "--title", title, *safe], {"cwd": str(cwd)}
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        return inner, {"cwd": str(cwd), "creationflags": flags}

    term = pick_linux_terminal(terminal, env, which)
    if term is None:
        raise CommandError("Kein Terminal gefunden.",
                           hint="Unter Ctrl+E ein Terminal wählen oder $TERMINAL setzen.")
    login = env.get("SHELL") or "/bin/sh"
    command = shlex.join([exe, *args])
    if keep_shell:
        command += f"; exec {shlex.quote(login)}"
    argv = [login, "-c", command]
    return linux_terminal_args(term, cwd, argv, title), {"cwd": str(cwd), "start_new_session": True}


def parse_agent_args(lines: Iterable[str]) -> dict[str, list[str]]:
    """'claude: --model opus' → {'claude': ['--model', 'opus']}."""
    out: dict[str, list[str]] = {}
    for line in lines:
        name, _, rest = str(line).partition(":")
        out[name.strip()] = shlex.split(rest, posix=True)
    return out


# --------------------------------------------------------------------------- Validierung


def _roots_exist(value: list[str]) -> str | None:
    missing = [v for v in value if not Path(v).expanduser().is_dir()]
    return f"Ordner nicht gefunden: {', '.join(missing)}" if missing else None


def _depth_ok(value: int) -> str | None:
    return None if 1 <= value <= 5 else "muss zwischen 1 und 5 liegen"


def _agent_args_ok(value: list[str]) -> str | None:
    known = {a.id for a in AGENTS}
    for line in value:
        name, sep, rest = line.partition(":")
        if not sep or name.strip() not in known:
            return f"Zeile „{line}“: Format „agent: argumente“, agent einer von {', '.join(sorted(known))}"
        try:
            shlex.split(rest)
        except ValueError as exc:
            return f"Zeile „{line}“: {exc}"
    return None


def _ide_paths_ok(value: list[str]) -> str | None:
    known = {i.id for i in IDES}
    for line in value:
        name, sep, path = line.partition("=")
        if not sep or name.strip() not in known:
            return f"Zeile „{line}“: Format „ide=pfad“, ide einer von {', '.join(sorted(known))}"
        if not Path(path.strip().strip('"')).expanduser().is_file():
            return f"Programm nicht gefunden: {path.strip()}"
    return None


def parse_ide_paths(lines: Iterable[str]) -> dict[str, str]:
    out = {}
    for line in lines:
        name, _, path = str(line).partition("=")
        out[name.strip()] = str(Path(path.strip().strip('"')).expanduser())
    return out


def _agent_setting_choices() -> list[tuple[str, str]]:
    return [(a.id, a.name) for a in find_agents()]


def _ide_setting_choices() -> list[tuple[str, str]]:
    return [("auto", "Automatisch (passend zum Repo)"), ("none", "Keine IDE"),
            *((i.id, i.name) for i in find_ides())]


plugin = Plugin(
    id="coding",
    name="Coding",
    description="Repo wählen, IDE öffnen und Coding-Agent (Claude Code, Codex, OpenCode, Pi …) starten.",
    icon="λ",
    version="1.0.0",
    settings=[
        Setting("roots", "Projektordner",
                "Ordner, in denen deine Git-Repos liegen. Einer pro Zeile, z.B. C:\\Projects\\git.",
                kind="list", required=True, validate=_roots_exist),
        Setting("scan_depth", "Suchtiefe", "Wie viele Ordnerebenen unter den Projektordnern nach Repos "
                "gesucht wird (1 = nur direkte Unterordner).", kind="int", default=2, validate=_depth_ok),
        Setting("default_agent", "Standard-Agent", "Vorauswahl im Dialog. Leer = erster gefundener.",
                kind="choice", choices=_agent_setting_choices),
        Setting("default_ide", "Standard-IDE",
                "Automatisch: Rider bei .NET, PyCharm bei Python, WebStorm bei JS/TS.",
                kind="choice", default="auto", choices=_ide_setting_choices),
        Setting("terminal", "Terminal", "Wo der Agent startet. Automatisch: Windows Terminal; unter "
                "Linux $TERMINAL, tmux (falls aktiv) oder das erste gefundene Terminal.",
                kind="choice", default="auto", choices=terminal_choices),
        Setting("keep_shell", "Shell offen lassen",
                "Nach dem Beenden des Agents bleibt das Terminal mit einer Shell im Repo offen.",
                kind="bool", default=True),
        Setting("agent_args", "Zusatzargumente je Agent",
                "Eine Zeile pro Agent, z.B. „claude: --model opus“.",
                kind="list", default=[], validate=_agent_args_ok),
        Setting("ide_paths", "IDE-Pfade (manuell)",
                "Nur nötig, wenn eine IDE nicht gefunden wird. Eine Zeile pro IDE, z.B. "
                "„rider=D:\\Tools\\Rider\\bin\\rider64.exe“.",
                kind="list", default=[], validate=_ide_paths_ok),
    ],
)

GIT_ENV = {"GIT_TERMINAL_PROMPT": "0"}


# --------------------------------------------------------------------------- Parameter


def agent_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    return [(a.id, a.name) for a in find_agents()]


def resume_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    return [(f.id, f.name) for f in find_agents() if (a := agent_by_id(f.id)) and a.resume]


def ide_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    ides = find_ides(parse_ide_paths(config.get("ide_paths") or []))
    return [("auto", "Automatisch (passend zum Repo)"), ("none", "Keine IDE"),
            *((i.id, f"{i.name} {i.version}".strip()) for i in ides)]


def root_choices(config: dict[str, Any]) -> list[tuple[str, str]]:
    return [(r, r) for r in config.get("roots") or []]


def _default_agent(config: dict[str, Any]) -> str | None:
    return config.get("default_agent") or None


REPO = Param("repo", "Repository", "Zuletzt benutzte (◷) stehen oben.", kind="choice",
             choices=repo_choices, default=recent_default, required=True)
AGENT = Param("agent", "Coding-Agent", "Nur installierte Agents werden angezeigt.", kind="choice",
              choices=agent_choices, default=_default_agent)
IDE = Param("ide", "IDE", kind="choice", choices=ide_choices,
            default=lambda config: config.get("default_ide") or "auto")


# --------------------------------------------------------------------------- Helfer


def _repo(ctx: CommandContext, key: str = "repo") -> Path:
    raw = ctx.params.get(key)
    if not raw:
        raise CommandError("Kein Repository gewählt.",
                           hint="Projektordner unter Ctrl+E prüfen: Dort liegen keine Git-Repos?")
    repo = Path(raw)
    if not repo.is_dir():
        raise CommandError(f"Ordner nicht gefunden: {repo}")
    if not is_repo(repo):
        raise CommandError(f"Kein Git-Repository: {repo}")
    return repo


def _agent(ctx: CommandContext, choice: str | None, *, resume: bool = False) -> tuple[Agent, str]:
    installed = {f.id: f for f in find_agents()}
    if not installed:
        raise CommandError("Kein Coding-Agent gefunden.",
                           hint="z.B. Claude Code, Codex, OpenCode oder Pi installieren (muss im PATH sein).")
    agent_id = choice or next(iter(installed))
    agent = agent_by_id(agent_id)
    if agent is None or agent_id not in installed:
        raise CommandError(f"Agent nicht installiert: {agent_id}",
                           hint=f"Gefunden: {', '.join(f.name for f in installed.values())}.")
    if resume and not agent.resume:
        raise CommandError(f"{agent.name} kann keine Session fortsetzen.",
                           hint="„Agent im Repo öffnen“ verwenden.")
    return agent, installed[agent_id].path


def _popen(args: list[str], options: dict[str, Any]) -> None:
    try:
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **options)
    except OSError as exc:
        raise CommandError(f"{Path(args[0]).name} konnte nicht gestartet werden: {exc}") from exc


def launch_agent(ctx: CommandContext, repo: Path, agent: Agent, exe: str, *, resume: bool = False) -> None:
    args = list(parse_agent_args(ctx.config.get("agent_args") or []).get(agent.id, []))
    if resume and agent.resume:
        args = [*agent.resume, *args]
    title = f"{agent.name} · {repo.name}"
    cmd, options = build_launch(exe, args, repo, title, terminal=str(ctx.config.get("terminal") or "auto"),
                                keep_shell=bool(ctx.config.get("keep_shell", True)))
    ctx.step(f"{agent.name} starten{' (letzte Session)' if resume else ''}")
    _popen(cmd, options)
    ctx.success(f"{agent.name} läuft in einem neuen Terminal: {repo}")


def launch_ide(ctx: CommandContext, repo: Path, choice: str | None, *, required: bool = False) -> bool:
    """Öffnet die IDE. ``auto`` ohne gefundene IDE warnt nur (oder Fehler, wenn ``required``)."""
    choice = choice or "auto"
    if choice == "none":
        return False
    ides = {i.id: i for i in find_ides(parse_ide_paths(ctx.config.get("ide_paths") or []))}
    ide_id = guess_ide(repo, ides) if choice == "auto" else choice
    if ide_id is None:
        if required:
            raise CommandError("Keine IDE gefunden.", hint="Unter Ctrl+E „IDE-Pfade (manuell)“ ergänzen.")
        ctx.warn("Keine IDE gefunden, es wird nur der Agent gestartet.")
        return False
    if ide_id not in ides:
        raise CommandError(f"IDE nicht gefunden: {ide_id}",
                           hint="Unter Ctrl+E „IDE-Pfade (manuell)“ ergänzen.")
    found = ides[ide_id]
    ctx.step(f"{found.name} öffnen")
    options: dict[str, Any] = {"cwd": str(repo)}
    if sys.platform == "win32":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        options["start_new_session"] = True
    _popen([found.path, str(repo)], options)
    return True


async def _status(ctx: CommandContext, repo: Path) -> dict[str, Any] | None:
    res = await ctx.run(["git", "status", "--porcelain=v2", "--branch"], cwd=repo, env=GIT_ENV,
                        quiet=True, check=False, timeout=30)
    return parse_status(res.stdout) if res.ok else None


async def _show_status(ctx: CommandContext, repo: Path) -> None:
    info = await _status(ctx, repo)
    if info:
        ctx.info(f"{repo.name}: {describe_status(info)}")


async def _session(ctx: CommandContext, repo: Path, *, ide: str | None, resume: bool = False) -> None:
    agent, exe = _agent(ctx, ctx.params.get("agent"), resume=resume)
    remember(repo)
    await _show_status(ctx, repo)
    launch_ide(ctx, repo, ide)
    launch_agent(ctx, repo, agent, exe, resume=resume)


# --------------------------------------------------------------------------- Befehle


@plugin.command(
    "session", "Coding-Session starten",
    "Öffnet zum gewählten Repo die IDE und startet den Coding-Agent in einem neuen Terminal-Tab. "
    "Das Repo wandert in der Liste nach oben.",
    aliases=["code", "dev", "agent"], hotkey="f8", params=[REPO, AGENT, IDE],
)
async def session(ctx: CommandContext) -> None:
    await _session(ctx, _repo(ctx), ide=ctx.params.get("ide"))


@plugin.command(
    "agent", "Agent im Repo öffnen",
    "Startet nur den Coding-Agent in einem neuen Terminal-Tab, ohne IDE – z.B. für einen zweiten Agent.",
    aliases=["claude", "codex", "opencode", "pi"], params=[REPO, AGENT],
)
async def agent_only(ctx: CommandContext) -> None:
    await _session(ctx, _repo(ctx), ide="none")


@plugin.command(
    "resume", "Letzte Session fortsetzen",
    "Startet den Agent im Repo und setzt dessen letzte Session fort (z.B. claude --continue). "
    "Angeboten werden nur Agents, die das können.",
    aliases=["continue"],
    params=[REPO, Param("agent", "Coding-Agent", kind="choice", choices=resume_choices, default=_default_agent)],
)
async def resume(ctx: CommandContext) -> None:
    await _session(ctx, _repo(ctx), ide="none", resume=True)


@plugin.command(
    "ide", "IDE im Repo öffnen", "Öffnet das gewählte Repo in der IDE (ohne Agent).",
    aliases=["webstorm", "rider", "pycharm", "vscode"],
    params=[REPO, Param("ide", "IDE", kind="choice", choices=ide_choices,
                        default=lambda config: config.get("default_ide") or "auto")],
)
async def ide(ctx: CommandContext) -> None:
    repo = _repo(ctx)
    if ctx.params.get("ide") == "none":
        raise CommandError("Keine IDE gewählt.")
    launch_ide(ctx, repo, ctx.params.get("ide"), required=True)
    remember(repo)
    ctx.success(f"Geöffnet: {repo}")


@plugin.command(
    "tools", "Installierte Agents & IDEs",
    "Zeigt gefundene Coding-Agents (mit Version), IDEs und das verwendete Terminal. Ändert nichts.",
    aliases=["agents"],
)
async def tools(ctx: CommandContext) -> None:
    agents = find_agents()
    ctx.step("Coding-Agents")
    if not agents:
        ctx.warn("Keine gefunden. Unterstützt: " + ", ".join(a.name for a in AGENTS))
    for found in agents:
        try:
            res = await ctx.run([found.path, "--version"], quiet=True, check=False, timeout=20)
            lines = (res.stdout or res.stderr).strip().splitlines()
            version = lines[0].strip() if res.ok and lines else "Version unbekannt"
        except CommandError:
            version = "Version unbekannt"
        resume_ok = "" if agent_by_id(found.id).resume else "  (ohne Fortsetzen)"
        ctx.out(f"  {found.name:<20} {version}{resume_ok}")
        ctx.out(f"  {'':<20} {found.path}")
    ctx.step("IDEs")
    ides = find_ides(parse_ide_paths(ctx.config.get("ide_paths") or []))
    if not ides:
        ctx.warn("Keine gefunden.")
    for found in ides:
        ctx.out(f"  {found.name:<20} {found.version or ''}".rstrip())
        ctx.out(f"  {'':<20} {found.path}")
    ctx.step("Terminal")
    try:
        cmd, _ = build_launch("agent", [], Path.cwd(), "test", terminal=str(ctx.config.get("terminal") or "auto"))
        ctx.out(f"  {Path(cmd[0]).name}")
    except CommandError as exc:
        ctx.warn(str(exc))
    ctx.success(f"{len(agents)} Agent(s), {len(ides)} IDE(s) gefunden.")


@plugin.command(
    "overview", "Repo-Übersicht",
    "Listet alle Repos in den Projektordnern mit Branch, offenen Änderungen und ↑/↓ zum Upstream. "
    "Holt nichts vom Server (kein fetch).",
    aliases=["repos", "status"],
)
async def overview(ctx: CommandContext) -> None:
    roots = list(ctx.config.get("roots") or [])
    if not roots:
        raise CommandError("Keine Projektordner konfiguriert.", hint="Ctrl+E → Projektordner.")
    repos = await asyncio.to_thread(scan_repos, roots, int(ctx.config.get("scan_depth") or 2))
    if not repos:
        raise CommandError("Keine Git-Repos gefunden.", hint="Projektordner und Suchtiefe unter Ctrl+E prüfen.")
    width = max(len(repo_label(r, roots)) for r in repos)
    dirty = 0
    for repo in repos:
        info = await _status(ctx, repo)
        label = repo_label(repo, roots).ljust(width)
        if info is None:
            ctx.warn(f"{label}  Status nicht lesbar")
            continue
        text = f"{label}  {describe_status(info)}"
        if info["changes"] or info["ahead"] or info["behind"]:
            dirty += 1
            ctx.warn(text)
        else:
            ctx.out(text)
    ctx.success(f"{len(repos)} Repo(s), {dirty} mit offenen Änderungen oder Unterschied zum Upstream.")


BRANCH_RE = re.compile(r"^(?!-)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]+(?<![./])$")


@plugin.command(
    "worktree", "Worktree für Agent anlegen",
    "Legt neben dem Repo einen Git-Worktree auf einem neuen Branch an (Ordner <repo>--<branch>) und "
    "startet dort den Agent. So arbeiten mehrere Agents parallel, ohne sich in die Quere zu kommen.",
    aliases=["wt", "parallel"],
    params=[REPO,
            Param("branch", "Neuer Branch", "z.B. feature/login", required=True, placeholder="feature/…"),
            Param("base", "Ausgangspunkt", "Branch oder Commit. Leer = aktueller Stand (HEAD).",
                  placeholder="HEAD"),
            AGENT,
            Param("ide", "IDE", kind="choice", choices=ide_choices, default="none")],
)
async def worktree(ctx: CommandContext) -> None:
    repo = _repo(ctx)
    branch = str(ctx.params.get("branch") or "").strip()
    if not BRANCH_RE.match(branch):
        raise CommandError(f"Ungültiger Branch-Name: {branch!r}", hint="Erlaubt: Buchstaben, Ziffern, . _ - /")
    agent, exe = _agent(ctx, ctx.params.get("agent"))
    target = worktree_path(repo, branch)
    if target.exists():
        raise CommandError(f"Ordner existiert bereits: {target}",
                           hint="Anderen Branch-Namen wählen oder den Worktree zuerst entfernen.")
    exists = await ctx.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
                           cwd=repo, env=GIT_ENV, quiet=True, check=False, timeout=30)
    if exists.ok:
        raise CommandError(f"Branch existiert bereits: {branch}", hint="Anderen Namen wählen.")
    base = str(ctx.params.get("base") or "").strip()
    ctx.step(f"Worktree anlegen: {target.name}")
    res = await ctx.run(["git", "worktree", "add", "-b", branch, str(target), *([base] if base else [])],
                        cwd=repo, env=GIT_ENV, check=False, timeout=120)
    if not res.ok:
        raise CommandError("Worktree konnte nicht angelegt werden.",
                           hint=(res.stderr.strip().splitlines() or ["Details in der Ausgabe."])[-1])
    remember(target)
    launch_ide(ctx, target, ctx.params.get("ide") or "none")
    launch_agent(ctx, target, agent, exe)


@plugin.command(
    "worktree-remove", "Worktree entfernen",
    "Entfernt einen verknüpften Worktree samt Ordner. Ohne „Erzwingen“ verweigert Git das bei offenen "
    "Änderungen. Optional wird auch der Branch gelöscht (nur wenn er gemergt ist).",
    params=[Param("worktree", "Worktree", "Nur verknüpfte Worktrees in den Projektordnern.", kind="choice",
                  choices=worktree_choices, required=True),
            Param("force", "Erzwingen (offene Änderungen verwerfen)", kind="bool", default=False),
            Param("delete_branch", "Branch ebenfalls löschen", kind="bool", default=False)],
    confirm="Worktree-Ordner wird gelöscht. Mit „Erzwingen“ gehen offene Änderungen verloren.",
)
async def worktree_remove(ctx: CommandContext) -> None:
    raw = ctx.params.get("worktree")
    if not raw:
        raise CommandError("Kein Worktree gewählt.", hint="In den Projektordnern gibt es keine Worktrees.")
    target = Path(raw)
    if not is_worktree(target):
        raise CommandError(f"Kein verknüpfter Worktree: {target}")
    common = await ctx.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=target,
                           env=GIT_ENV, quiet=True, check=False, timeout=30)
    head = await ctx.run(["git", "branch", "--show-current"], cwd=target, env=GIT_ENV,
                         quiet=True, check=False, timeout=30)
    if not common.ok:
        raise CommandError("Haupt-Repository nicht gefunden.", hint=common.stderr.strip() or None)
    main = Path(common.stdout.strip()).parent
    branch = head.stdout.strip()
    ctx.step(f"Worktree entfernen: {target.name}")
    res = await ctx.run(["git", "worktree", "remove", *(["--force"] if ctx.params.get("force") else []),
                         str(target)], cwd=main, env=GIT_ENV, check=False, timeout=120)
    if not res.ok:
        raise CommandError("Worktree konnte nicht entfernt werden.",
                           hint="Offene Änderungen? Dann committen oder „Erzwingen“ wählen.")
    ctx.success(f"Entfernt: {target}")
    if ctx.params.get("delete_branch") and branch:
        res = await ctx.run(["git", "branch", "-d", branch], cwd=main, env=GIT_ENV, check=False, timeout=30)
        if res.ok:
            ctx.success(f"Branch gelöscht: {branch}")
        else:
            ctx.warn(f"Branch {branch} nicht gelöscht (noch nicht gemergt?). Bei Bedarf: git branch -D {branch}")


def repo_name_from_url(url: str) -> str:
    name = url.rstrip("/").replace("\\", "/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return name[:-4] if name.endswith(".git") else name


@plugin.command(
    "clone", "Repo klonen & starten",
    "Klont ein Repository in einen Projektordner und startet danach IDE und Agent wie bei "
    "„Coding-Session starten“.",
    aliases=["git-clone"],
    params=[Param("url", "Repository-URL", "HTTPS- oder SSH-Adresse.", required=True,
                  placeholder="https://…/repo.git"),
            Param("root", "Zielordner", kind="choice", choices=root_choices,
                  default=lambda config: (config.get("roots") or [None])[0]),
            Param("name", "Ordnername", "Leer = Name aus der URL."),
            AGENT, IDE],
)
async def clone(ctx: CommandContext) -> None:
    url = str(ctx.params.get("url") or "").strip()
    root = ctx.params.get("root")
    if not root or not Path(root).is_dir():
        raise CommandError("Zielordner nicht gefunden.", hint="Projektordner unter Ctrl+E prüfen.")
    name = str(ctx.params.get("name") or "").strip() or repo_name_from_url(url)
    if not name or name in (".", "..") or any(c in name for c in '\\/:*?"<>|'):
        raise CommandError(f"Ungültiger Ordnername: {name!r}", hint="Ordnername angeben.")
    target = Path(root) / name
    if target.exists():
        raise CommandError(f"Ordner existiert bereits: {target}", hint="Anderen Ordnernamen angeben.")
    agent, exe = _agent(ctx, ctx.params.get("agent"))
    ctx.step(f"Klonen nach {target}")
    res = await ctx.run(["git", "clone", url, str(target)], env=GIT_ENV, check=False, timeout=600)
    if not res.ok:
        raise CommandError("Klonen fehlgeschlagen.",
                           hint="URL und Zugriffsrechte prüfen (Anmeldung vorher im Terminal, z.B. mit git).")
    remember(target)
    launch_ide(ctx, target, ctx.params.get("ide"))
    launch_agent(ctx, target, agent, exe)
