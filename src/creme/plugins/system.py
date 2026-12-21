"""System – Hilfsbefehle rund um cremetui selbst."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from creme import paths
from creme.api import CommandContext, CommandError, Param, Plugin, agent_param, open_path

plugin = Plugin(
    id="system",
    name="System",
    description="Configuration, logs, plugin folder and troubleshooting for cremetui.",
    icon="⚙",
    version="1.0.0",
    core="2.0.0",
    translations=Path(__file__).parent / "locales" / "system",
)


@plugin.command("config", "Open configuration", "Opens config.toml in the editor.", aliases=["settings"])
async def open_config(ctx: CommandContext) -> None:
    file = paths.config_file()
    if not file.exists():
        raise CommandError(plugin.t("File is missing: {file}", file=file),
                           hint=plugin.t("Restart cremetui, then it will be created."))
    editor = os.environ.get("EDITOR")
    try:
        if editor:
            subprocess.Popen([editor, str(file)])
        elif sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(file)])
        else:
            open_path(file)
    except OSError as exc:
        raise CommandError(plugin.t("The editor could not be started: {exc}", exc=exc)) from exc
    ctx.success(plugin.t("Opened: {file}", file=file))
    ctx.info(plugin.t("Changes take effect on the next start."))


@plugin.command(
    "appearance",
    "Appearance settings",
    "Opens the settings for language, random theme on start and achievements (the same as Ctrl+P → “Settings: "
    "Appearance”). Changing the theme directly: Ctrl+T.",
    aliases=["darstellung", "sprache", "language", "theme-settings"],
)
async def appearance(ctx: CommandContext) -> None:
    ctx.open_settings("appearance")
    ctx.success(plugin.t("Opening the appearance settings …"))


@plugin.command("logs", "Open log folder", "Opens the folder with creme.log and history.jsonl.")
async def open_logs(ctx: CommandContext) -> None:
    open_path(paths.log_dir())
    ctx.success(plugin.t("Opened: {folder}", folder=paths.log_dir()))


@plugin.command(
    "plugins",
    "Open plugin folder",
    "Opens the folder for your own plugins (*.py). New plugins are loaded on start.",
)
async def open_plugins(ctx: CommandContext) -> None:
    paths.user_plugin_dir().mkdir(parents=True, exist_ok=True)
    open_path(paths.user_plugin_dir())
    ctx.success(plugin.t("Opened: {folder}", folder=paths.user_plugin_dir()))


CLONE_TIMEOUT = 300
# kein Passwort-Prompt im Terminal (stdin ist zu); ein Anmeldefenster des Credential Managers ist erlaubt
CLONE_ENV = {"GIT_TERMINAL_PROMPT": "0"}


def repo_folder_name(url: str) -> str:
    """Ordnername aus einer Repo-URL: letzter Pfadteil ohne .git, ein Präfix „creme-tui-plugins-“ fällt weg.

    ``https://…/_git/creme-tui-plugins-common`` → ``common``, ``git@host:me/themes.git`` → ``themes``.
    """
    last = re.split(r"[/:\\]", url.strip().rstrip("/\\"))[-1]
    last = re.sub(r"\.git$", "", last, flags=re.I)
    last = re.sub(r"^creme-tui-plugins-", "", last, flags=re.I)
    return re.sub(r"[^\w.-]", "-", last).strip(".-")


def check_folder_name(name: str) -> str | None:
    """Fehlermeldung, falls ``name`` als Sammlungsordner nicht taugt."""
    if not name or name in (".", "..") or not re.fullmatch(r"[\w][\w.-]*", name):
        return plugin.t("“{name}” is not a valid folder name (letters, digits, - _ .).", name=name)
    if name.lower() in paths.NOT_PLUGINS:
        return plugin.t("“{name}” is reserved and would not be loaded.", name=name)
    return None


@plugin.command(
    "plugin-repo-add",
    "Add plugin repo",
    "Clones a Git repository with plugins or themes as a new collection into a subfolder of the plugin folder "
    "(next to the existing ones). The plugins are loaded on the next start and are included in the update check "
    "from then on.",
    aliases=["clone", "repo-add", "sammlung"],
    params=[
        Param("url", "Repo URL", "HTTPS or SSH address of the Git repository.", required=True,
              placeholder="https://…/_git/creme-tui-plugins-…"),
        Param("folder", "Folder name", "Empty = from the URL (without .git and “creme-tui-plugins-”).",
              placeholder="e.g. common"),
    ],
)
async def plugin_repo_add(ctx: CommandContext) -> None:
    url = (ctx.params.get("url") or "").strip()
    if not url:
        raise CommandError(plugin.t("No repo URL given."), hint=plugin.t("Enter the address of the Git repository."))
    name = (ctx.params.get("folder") or "").strip() or repo_folder_name(url)
    problem = check_folder_name(name)
    if problem:
        raise CommandError(problem, hint=plugin.t("Enter another name in the “Folder name” field."))
    base = paths.user_plugin_dir()
    target = base / name
    if target.exists():
        raise CommandError(plugin.t("The folder {target} already exists.", target=target),
                           hint=plugin.t("Enter another folder name or remove the existing folder first."))
    base.mkdir(parents=True, exist_ok=True)
    ctx.step(plugin.t("Cloning {url} to {target} …", url=url, target=target))
    result = await ctx.run(["git", "clone", "--quiet", url, str(target)], cwd=base,
                           timeout=CLONE_TIMEOUT, env=CLONE_ENV, check=False)
    if not result.ok:
        reason = (result.stderr.strip().splitlines() or [plugin.t("unknown error")])[-1]
        raise CommandError(plugin.t("Cloning failed: {reason}", reason=reason),
                           hint=plugin.t("Check the URL, access rights and network/VPN. For private repos, run "
                                         "“git clone” once in the terminal first so that the login is saved."))
    found = [p.stem for p in paths.plugin_entries(target)]
    if found:
        ctx.info(plugin.t("Plugins found: {names}", names=', '.join(found)))
    else:
        ctx.warn(plugin.t("The repo has no plugins (*.py or packages) at the top level (yet)."))
    ctx.success(plugin.t("Collection “{name}” added. A restart loads the plugins.", name=name))


@plugin.command(
    "restart",
    "Restart cremetui",
    "Quits cremetui and starts it again in the same terminal, e.g. after changes to plugins or config.toml. Open "
    "sessions and their output are closed (the history remains). If a command is still running in another session, "
    "cremetui asks first.",
    aliases=["restart", "neustart", "reload"],
)
async def restart(ctx: CommandContext) -> None:
    ctx.request_restart()
    ctx.success(plugin.t("cremetui is restarting …"))


@plugin.command(
    "updates",
    "Check for updates",
    "Asks origin/main for a newer cremetui version and the Git repos in the plugin folder for new commits (git "
    "fetch, changes nothing yet). If there is something, “Update cremetui” or “Update plugins” appears at the top "
    "of the command list.",
    aliases=["check-update", "updates"],
)
async def check_updates(ctx: CommandContext) -> None:
    ctx.step(plugin.t("Asking cremetui and the plugin repos for news …"))
    status = await ctx.check_for_updates()
    plugins = getattr(status, "plugins", {}) or {}
    problems = getattr(status, "plugin_problems", []) or []
    if not status.checked and not plugins and not problems:
        raise CommandError(plugin.t("Update check not possible: {reason}", reason=status.reason),
                           hint=status.hint or None)
    if not status.checked:
        ctx.warn(plugin.t("cremetui: not checked – {reason}", reason=status.reason))
    elif status.commits:
        _list(ctx, "cremetui", status.commits)
    else:
        ctx.out(plugin.t("  cremetui is up to date."))
    for name, commits in plugins.items():
        _list(ctx, plugin.t("Plugins “{name}”", name=name), commits)
    for problem in problems:
        ctx.warn(problem)
    if status.available:
        ctx.success(plugin.t("Update available – at the top of the command list."))
    else:
        ctx.success(plugin.t("Everything is up to date.") if not problems
                    else plugin.t("Nothing new found (see notes)."))


def _list(ctx: CommandContext, what: str, commits: list[str]) -> None:
    n = len(commits)
    ctx.info(plugin.t("{what}: {n} new change", what=what, n=n) if n == 1
             else plugin.t("{what}: {n} new changes", what=what, n=n))
    for subject in commits[:10]:
        ctx.out(f"  • {subject}")
    if n > 10:
        ctx.out(plugin.t("  … and {count} more", count=n - 10))


def troubleshoot_prompt(problem: str, home: Path, repo: Path | None) -> str:
    """Erste Nachricht an den Agent: Problem, wo cremetui seine Daten hat, und wie vorgehen."""
    logs = home / "logs"
    places = [
        plugin.t("Log: {file} (every output line, errors with traceback)", file=logs / 'creme.log'),
        plugin.t("History: {file} (executed commands with status)", file=logs / 'history.jsonl'),
        plugin.t("App settings: {file}", file=home / 'config.toml'),
        plugin.t("Plugin settings: {file}", file=home / 'settings.json'),
        plugin.t("Your own plugins: {folder} (collections in subfolders, often one Git repo each)",
                 folder=home / 'plugins'),
    ]
    if repo is not None:
        places.append(plugin.t("cremetui source code: {repo} (guide {file})", repo=repo, file=repo / 'AGENTS.md'))
    return "\n".join([
        plugin.t("Help me with a problem with cremetui, my terminal UI (Python, Textual)."),
        plugin.t("Problem: {problem}", problem=problem),
        plugin.t("Important places: ") + "; ".join(places) + ".",
        plugin.t("Analyse first: read the latest entries in the log and the history, check the settings and the "
                 "affected code. Then tell me the probable cause with evidence and suggest a solution."),
        plugin.t("Do not change any files and do not run any modifying commands before I have agreed. Do not "
                 "repeat passwords or tokens from the settings."),
        plugin.t("If you fix something in the code later, follow the guide AGENTS.md in the respective folder."),
        plugin.t("If anything is unclear, ask me first."),
    ])


@plugin.command(
    "troubleshoot",
    "Analyse a problem",
    "Opens a coding agent in a new terminal in the cremetui data folder. First message: your problem with pointers "
    "to log, history, settings and code, and the task to only analyse at first. cremetui itself changes nothing; "
    "the agent asks before making changes.",
    aliases=["troubleshooting", "debug", "fehler", "hilfe"],
    params=[
        agent_param(prompt=True),
        Param("problem", "Problem", "What doesn't work? Passed to the agent as the first message.",
              required=True, placeholder="e.g. “Pull notes” stops with an error"),
    ],
)
async def troubleshoot(ctx: CommandContext) -> None:
    problem = " ".join(str(ctx.params.get("problem") or "").split())
    if not problem:
        raise CommandError(plugin.t("No problem described."), hint=plugin.t("Briefly describe what doesn't work."))
    agent = ctx.find_agent(ctx.params.get("agent"))
    home = paths.home_dir()
    try:
        home.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CommandError(plugin.t("Data folder cannot be created: {home}", home=home), hint=str(exc)) from exc
    prompt = troubleshoot_prompt(problem, home, paths.source_repo())
    await ctx.launch_agent(agent.id, home, prompt=prompt, title=f"Troubleshooting · {agent.name}")
