"""Selbst-Update über git: prüft im Hintergrund, ob origin/main neuer ist, und holt die Änderungen.

Funktioniert nur, wenn creme aus einem git-Klon läuft (``uv tool install --editable``).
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
from creme.api import Command, CommandContext, CommandError, Plugin, UpdateStatus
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


def find_repo() -> Path | None:
    """Repo-Wurzel, falls creme aus einem git-Klon läuft (src/creme/__init__.py → ../..)."""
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
        return None, UpdateStatus(reason="creme läuft nicht aus einem git-Klon.",
                                  hint="Selbst-Update gibt es nur bei Installation aus dem Repo "
                                       "(uv tool install --editable).")
    code, current = await _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if code:
        return None, UpdateStatus(reason="git ist nicht verfügbar oder das Repo ist beschädigt.",
                                  hint=f"In {repo} „git status“ ausführen; Details in creme.log.")
    if current != branch:
        log.info("Update-Prüfung übersprungen: Branch %s statt %s", current, branch)
        return None, UpdateStatus(reason=f"Das creme-Repo steht auf Branch „{current}“ statt „{branch}“.",
                                  hint=f"In {repo} „git switch {branch}“ ausführen.")
    code, _ = await _git(repo, "fetch", "--quiet", "origin", branch, timeout=timeout)
    if code:
        return None, UpdateStatus(reason=f"origin/{branch} ist nicht erreichbar.",
                                  hint="Netzwerk bzw. VPN prüfen, dann erneut versuchen. Details in creme.log.")
    code, out = await _git(repo, "log", "--format=%s", f"HEAD..origin/{branch}")
    commits = [line for line in out.splitlines() if line.strip()] if not code else []
    if not commits:
        log.info("creme ist aktuell (%s)", branch)
        return None, UpdateStatus()
    log.info("Update verfügbar: %d neue Commits auf origin/%s", len(commits), branch)
    return UpdateInfo(repo, branch, commits), UpdateStatus(commits=commits)


def make_command(info: UpdateInfo) -> Command:
    """Befehl „creme aktualisieren“ für ein gefundenes Update (wird nur dann angezeigt)."""
    n = len(info.commits)
    plugin = Plugin(id="creme", name="Update verfügbar", description="Neue creme-Version im git-Repo.",
                    icon="⬆", version=creme.__version__)
    preview = "; ".join(info.commits[:3]) + (" …" if n > 3 else "")
    description = (f"Holt {n} neue Änderung{'en' if n != 1 else ''} von origin/{info.branch} "
                   f"(git pull --ff-only) und bietet danach einen Neustart an. Neu: {preview}")

    @plugin.command("update", "creme aktualisieren", description, aliases=["update", "pull"])
    async def update(ctx: CommandContext) -> None:
        await pull(ctx, info.repo, info.branch)

    return plugin.commands[0]


async def pull(ctx: CommandContext, repo: Path, branch: str = BRANCH) -> None:
    """git pull --ff-only; meldet die neuen Commits und ob sich Abhängigkeiten geändert haben."""
    dirty = await ctx.run(["git", "status", "--porcelain", "--untracked-files=no"],
                          cwd=repo, quiet=True, timeout=30, env=GIT_ENV)
    if dirty.stdout.strip():
        raise CommandError("Lokale Änderungen im creme-Repo – Update abgebrochen.",
                           hint=f"In {repo} committen oder stashen, dann erneut versuchen.")
    old = (await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30)).stdout.strip()
    ctx.step(f"Hole Änderungen von origin/{branch} …")
    result = await ctx.run(["git", "pull", "--ff-only", "origin", branch], cwd=repo,
                           timeout=PULL_TIMEOUT, env=GIT_ENV, check=False)
    if not result.ok:
        raise CommandError("git pull fehlgeschlagen – nichts geändert.",
                           hint=f"Lokaler Stand weicht vermutlich von origin/{branch} ab. "
                                f"In {repo} von Hand bereinigen.")
    new = (await ctx.run(["git", "rev-parse", "HEAD"], cwd=repo, quiet=True, timeout=30)).stdout.strip()
    if new == old:
        ctx.success("Bereits aktuell – nichts zu tun.")
        return
    news = await ctx.run(["git", "log", "--format=%h %s", f"{old}..{new}"], cwd=repo, quiet=True, timeout=30)
    for line in news.stdout.splitlines():
        ctx.out(f"  {line}")
    changed = await ctx.run(["git", "diff", "--name-only", old, new], cwd=repo, quiet=True, timeout=30)
    if any(name in DEPENDENCY_FILES for name in changed.stdout.splitlines()):
        ctx.warn("Abhängigkeiten haben sich geändert. Falls creme nach dem Neustart nicht läuft: "
                 f"creme beenden und in {repo} „uv tool install --editable . --force“ ausführen.")
    ctx.success("creme ist aktualisiert. Neustart übernimmt die Änderungen.")
