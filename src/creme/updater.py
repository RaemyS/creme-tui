"""Selbst-Update über git: prüft im Hintergrund, ob origin/main neuer ist, und holt die Änderungen.

Funktioniert nur, wenn cremetui aus einem git-Klon läuft (``uv tool install --editable``).
Zusätzlich werden die Git-Repos im Benutzer-Plugin-Ordner geprüft (Sammlungen wie ``common``,
siehe :func:`creme.paths.plugin_collections`): Hat ihr Upstream-Branch neue Commits, holt
derselbe Update-Befehl sie mit ``git pull --ff-only``.
Die Prüfung wirft nie: Ohne Netz, ohne git oder auf einem anderen Branch gibt es einfach
kein Update-Angebot. Das Update selbst ist ein normaler :class:`Command` und läuft deshalb
über den Runner (Ausgabe, Log, Verlauf, Abbruch mit Esc).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import creme
from creme import paths
from creme.api import Command, CommandContext, CommandError, Plugin, UpdateStatus
from creme.i18n import tr, trn
from creme.logs import get_logger

log = get_logger("update")

BRANCH = "main"
UPDATE_ID = "creme.update"
RESTART_CODE = 75  # Exit-Code der App: „bitte neu starten“ (siehe __main__)
FETCH_TIMEOUT = 30.0
PULL_TIMEOUT = 120.0
# nie interaktiv nachfragen (stdin ist zu, ein Passwort-Prompt würde hängen)
GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
DEPENDENCY_FILES = ("pyproject.toml", "uv.lock")


@dataclass
class UpdateInfo:
    repo: Path
    branch: str
    commits: list[str] = field(default_factory=list)  # Betreffzeilen, neueste zuerst


@dataclass
class PluginRepoUpdate:
    """Neue Commits im Upstream eines Plugin-Repos (eine Sammlung oder der Plugin-Ordner selbst)."""
    name: str
    repo: Path
    commits: list[str] = field(default_factory=list)  # Betreffzeilen, neueste zuerst


MAIN_FOLDER = tr("Plugin folder")  # Name, wenn der Hauptordner selbst ein Git-Repo ist


def find_repo() -> Path | None:
    """Repo-Wurzel, falls cremetui aus einem git-Klon läuft (src/creme/__init__.py → ../..)."""
    root = Path(creme.__file__).resolve().parents[2]
    if (root / ".git").exists() and (root / "pyproject.toml").is_file():
        return root
    return None


async def _git(repo: Path, *args: str, timeout: float = 15.0) -> tuple[int, str]:
    """git still ausführen. Liefert (Exit-Code, stdout); -1 bei Start-Fehler oder Zeitüberschreitung."""
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", *args, cwd=str(repo), env={**os.environ, **GIT_ENV},
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, **kwargs,
        )
    except OSError as exc:
        log.warning("git nicht startbar: %s", exc)
        return -1, ""
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        log.warning("git %s: Zeitüberschreitung nach %.0fs", args[0], timeout)
        return -1, ""
    if proc.returncode:
        log.info("git %s → %s: %s", " ".join(args), proc.returncode,
                 err.decode("utf-8", errors="replace").strip())
    return proc.returncode or 0, out.decode("utf-8", errors="replace").strip()


async def check(repo: Path, branch: str = BRANCH, timeout: float = FETCH_TIMEOUT) -> UpdateInfo | None:
    """Holt origin/<branch> und meldet neue Commits. Nur auf <branch>, sonst (und bei Fehlern) None."""
    info, _status = await check_status(repo, branch, timeout)
    return info


async def check_status(repo: Path | None, branch: str = BRANCH,
                       timeout: float = FETCH_TIMEOUT) -> tuple[UpdateInfo | None, UpdateStatus]:
    """Wie :func:`check`, sagt aber auch, *warum* nicht geprüft werden konnte (manuelle Prüfung)."""
    if repo is None:
        return None, UpdateStatus(reason=tr("cremetui is not running from a git clone."),
                                  hint=tr("Self-update is only available when installed from the repo (uv tool "
                                          "install --editable)."))
    code, current = await _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if code:
        return None, UpdateStatus(reason=tr("git is not available or the repo is damaged."),
                                  hint=tr("Run “git status” in {repo}; details in creme.log.", repo=repo))
    if current != branch:
        log.info("Update-Prüfung übersprungen: Branch %s statt %s", current, branch)
        return None, UpdateStatus(reason=tr("The cremetui repo is on branch “{current}” instead of “{branch}”.",
                                            current=current, branch=branch),
                                  hint=tr("Run “git switch {branch}” in {repo}.", repo=repo, branch=branch))
    code, _ = await _git(repo, "fetch", "--quiet", "origin", branch, timeout=timeout)
    if code:
        return None, UpdateStatus(reason=tr("origin/{branch} is not reachable.", branch=branch),
                                  hint=tr("Check the network or VPN, then try again. Details in creme.log."))
    code, out = await _git(repo, "log", "--format=%s", f"HEAD..origin/{branch}")
    commits = [line for line in out.splitlines() if line.strip()] if not code else []
    if not commits:
        log.info("cremetui ist aktuell (%s)", branch)
        return None, UpdateStatus()
    log.info("Update verfügbar: %d neue Commits auf origin/%s", len(commits), branch)
    return UpdateInfo(repo, branch, commits), UpdateStatus(commits=commits)


def plugin_repos(folder: Path | None = None) -> list[tuple[str, Path]]:
    """Git-Repos unter den eigenen Plugins als (Name, Ordner): der Hauptordner, falls er selbst eins
    ist, und jede Sammlung mit ``.git``."""
    folder = folder or paths.user_plugin_dir()
    found = [(MAIN_FOLDER, folder)] if (folder / ".git").exists() else []
    found += [(c.name, c) for c in paths.plugin_collections(folder) if (c / ".git").exists()]
    return found


async def check_plugin_repo(name: str, repo: Path,
                            timeout: float = FETCH_TIMEOUT) -> tuple[PluginRepoUpdate | None, str | None]:
    """Fetch vom Upstream des aktuellen Branchs. Liefert (Update oder None, Problem oder None). Wirft nie."""
    code, upstream = await _git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code or "/" not in upstream:
        return None, tr("{name}: no upstream branch (run “git branch -u origin/main” in {repo})", name=name, repo=repo)
    remote = upstream.split("/", 1)[0]
    code, _ = await _git(repo, "fetch", "--quiet", remote, timeout=timeout)
    if code:
        return None, tr("{name}: {remote} not reachable (check network/VPN, details in creme.log)",
                        name=name, remote=remote)
    code, out = await _git(repo, "log", "--format=%s", "HEAD..@{u}")
    commits = [line for line in out.splitlines() if line.strip()] if not code else []
    if not commits:
        log.info("Plugins %s sind aktuell (%s)", name, upstream)
        return None, None
    log.info("Plugin-Update %s: %d neue Commits auf %s", name, len(commits), upstream)
    return PluginRepoUpdate(name, repo, commits), None


async def check_plugins(folder: Path | None = None,
                        timeout: float = FETCH_TIMEOUT) -> tuple[list[PluginRepoUpdate], list[str]]:
    """Alle Plugin-Repos parallel prüfen: (gefundene Updates, Probleme). Wirft nie."""
    try:
        repos = plugin_repos(folder)
        results = await asyncio.gather(*(check_plugin_repo(n, r, timeout) for n, r in repos))
    except Exception as exc:  # noqa: BLE001 – Update-Prüfung ist nie ein Grund für Fehler
        log.exception("Prüfung der Plugin-Repos fehlgeschlagen")
        return [], [tr("Plugin repos cannot be checked: {exc}", exc=exc)]
    return [u for u, _ in results if u], [p for _, p in results if p]


def plugin_status(status: UpdateStatus, updates: list[PluginRepoUpdate], problems: list[str]) -> UpdateStatus:
    """Ergänzt das Ergebnis der cremetui-Prüfung um die Plugin-Repos."""
    status.plugins = {u.name: list(u.commits) for u in updates}
    status.plugin_problems = list(problems)
    return status


def update_title(info: UpdateInfo | None, plugins: list[PluginRepoUpdate]) -> str:
    if info is not None and plugins:
        return tr("Update cremetui and plugins")
    return tr("Update cremetui") if info is not None else tr("Update plugins")


def make_command(info: UpdateInfo | None, plugins: list[PluginRepoUpdate] | None = None) -> Command:
    """Update-Befehl für gefundene Updates von cremetui und/oder Plugin-Repos (wird nur dann angezeigt)."""
    plugins = list(plugins or [])
    parts = []
    if info is not None:
        n = len(info.commits)
        preview = "; ".join(info.commits[:3]) + (" …" if n > 3 else "")
        parts.append(trn("Pulls {n} new change from origin/{branch} (git pull --ff-only). New: {preview}.",
                         "Pulls {n} new changes from origin/{branch} (git pull --ff-only). New: {preview}.",
                         n, branch=info.branch, preview=preview))
    if plugins:
        listing = ", ".join(f"{u.name} ({len(u.commits)})" for u in plugins)
        parts.append(tr("Updates the plugin repos {listing} with git pull --ff-only.", listing=listing))
    parts.append(tr("Then offers a restart."))
    plugin = Plugin(id="creme", name=tr("Update available"), description=tr("New version of cremetui or plugins."),
                    icon="⬆", version=creme.__version__)

    @plugin.command("update", update_title(info, plugins), " ".join(parts), aliases=["update", "pull"])
    async def update(ctx: CommandContext) -> None:
        done = 0
        for upd in plugins:
            done += await pull_plugins(ctx, upd)
        if plugins and not done and info is None:
            raise CommandError(tr("No plugin repo updated – nothing changed."),
                               hint=tr("See the messages above (local changes or diverged state)."))
        if info is not None:
            await pull(ctx, info.repo, info.branch)

    return plugin.commands[0]


def pull_error(stderr: str) -> str:
    """Die aussagekräftige Zeile aus der Fehlerausgabe von git.

    git schliesst oft mit einem nichtssagenden „Aborting“/„Abbruch“ und gibt dazwischen Hinweise
    aus. Gesucht ist deshalb die erste Zeile mit Präfix (``error:``, ``fatal:``, lokalisiert z.B.
    ``Fehler:``), die kein Hinweis ist.
    """
    raw = [line.rstrip() for line in stderr.splitlines() if line.strip()]
    hints = ("hint:", "hinweis:")
    for i, line in enumerate(raw):
        head, sep, rest = line.partition(":")
        if not sep or not rest.strip() or " " in head.strip() or line.lower().startswith(hints):
            continue
        text = rest.strip()
        for more in raw[i + 1:]:  # umbrochene Meldung (z.B. deutsch) fortsetzen, Dateiliste nicht
            if text.endswith((":", ".")) or more[:1].isspace():
                break
            text += " " + more.strip()
        return text.rstrip(":")
    return raw[-1].strip() if raw else tr("unknown error")


async def pull_plugins(ctx: CommandContext, upd: PluginRepoUpdate) -> bool:
    """git pull --ff-only in einem Plugin-Repo. Fehler werden gemeldet, brechen aber nicht ab."""
    repo = upd.repo
    ctx.step(tr("Updating plugins “{name}” …", name=upd.name))
    head = await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30, check=False, env=GIT_ENV)
    result = await ctx.run(["git", "pull", "--ff-only"], cwd=repo, timeout=PULL_TIMEOUT, env=GIT_ENV,
                           check=False, quiet=True)
    if not result.ok:
        ctx.warn(tr("{name}: git pull failed – nothing changed ({reason}).",
                    name=upd.name, reason=pull_error(result.stderr)))
        dirty = await ctx.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=repo,
                              quiet=True, timeout=30, check=False, env=GIT_ENV)
        changed = [line[3:] for line in dirty.stdout.splitlines() if line.strip()]
        if changed:
            ctx.warn(tr("Changed locally: {files}", files=', '.join(changed)))
        ctx.info(tr("Tip: commit or discard the local changes in {repo}, or clean up its state.", repo=repo))
        return False
    new = await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30, check=False, env=GIT_ENV)
    if head.ok and new.ok and head.stdout.strip() != new.stdout.strip():
        news = await ctx.run(["git", "log", "--format=%h %s", f"{head.stdout.strip()}..{new.stdout.strip()}"],
                             cwd=repo, quiet=True, timeout=30, check=False, env=GIT_ENV)
        for line in news.stdout.splitlines():
            ctx.out(f"  {line}")
    ctx.success(tr("Plugins “{name}” are updated.", name=upd.name))
    return True


async def pull(ctx: CommandContext, repo: Path, branch: str = BRANCH) -> None:
    """git pull --ff-only; meldet die neuen Commits und ob sich Abhängigkeiten geändert haben."""
    dirty = await ctx.run(["git", "status", "--porcelain", "--untracked-files=no"],
                          cwd=repo, quiet=True, timeout=30, env=GIT_ENV)
    if dirty.stdout.strip():
        raise CommandError(tr("Local changes in the cremetui repo – cremetui update cancelled."),
                           hint=tr("Commit or stash them in {repo}, then try again.", repo=repo))
    old = (await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30)).stdout.strip()
    ctx.step(tr("Fetching changes from origin/{branch} …", branch=branch))
    result = await ctx.run(["git", "pull", "--ff-only", "origin", branch], cwd=repo,
                           timeout=PULL_TIMEOUT, env=GIT_ENV, check=False)
    if not result.ok:
        raise CommandError(tr("git pull failed – nothing changed."),
                           hint=tr("The local state probably differs from origin/{branch}. Clean it up by hand in "
                                   "{repo}.", branch=branch, repo=repo))
    new = (await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30)).stdout.strip()
    if new == old:
        ctx.success(tr("Already up to date – nothing to do."))
        return
    news = await ctx.run(["git", "log", "--format=%h %s", f"{old}..{new}"], cwd=repo, quiet=True, timeout=30)
    for line in news.stdout.splitlines():
        ctx.out(f"  {line}")
    changed = await ctx.run(["git", "diff", "--name-only", old, new], cwd=repo, quiet=True, timeout=30)
    if any(name in DEPENDENCY_FILES for name in changed.stdout.splitlines()):
        ctx.warn(tr("Dependencies have changed. If cremetui does not run after the restart: quit cremetui and run "
                    "“uv tool install --editable . --force” in {repo}.", repo=repo))
    ctx.success(tr("cremetui is updated. A restart applies the changes."))
