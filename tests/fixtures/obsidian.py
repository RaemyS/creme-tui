"""Testkopie des Obsidian-Plugins für die UI-Tests des Kerns (wird ins temporäre Plugin-Verzeichnis kopiert).

Das echte Plugin liegt seit der Auslagerung im Repo creme-tui-plugins-common. Diese Kopie ist ein
eingefrorenes, realistisches Beispiel: Pflicht-Einstellungen (Erstkonfiguration), F-Tasten, Aliase,
Git-Prozesse und eine Sicherheitsabfrage. Sie muss nicht mit dem Original Schritt halten.

Original-Beschreibung: Obsidian Notes – Git-Synchronisation des Vaults.

Übernommen aus dem PowerShell-Profil (ndown / nup / nfix), ergänzt um Prüfungen
(Pfad, Git, Merge-/Rebase-Zustand) und verständliche Fehlermeldungen.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from creme.api import CommandContext, CommandError, Param, Plugin, Setting, open_path

DEFAULT_CONFLICT_FILES = [
    ".obsidian/plugins/recent-files-obsidian/data.json",
    ".obsidian/workspace.json",
    ".obsidian/workspace-mobile.json",
    ".obsidian/plugins/obsidian-quiet-outline/markdown-states.json",
]



def _is_git_repo(value: str) -> str | None:
    return None if (Path(value) / ".git").exists() else "kein Git-Repository (.git fehlt)"


def _relative_paths(value: list[str]) -> str | None:
    bad = [v for v in value if Path(v).is_absolute() or v.startswith("..")]
    return f"Pfade müssen relativ zum Repo sein: {', '.join(bad)}" if bad else None


def _positive(value: int) -> str | None:
    return None if value > 0 else "muss grösser als 0 sein"


plugin = Plugin(
    id="obsidian",
    name="Obsidian Notes",
    description="Synchronisiert den Obsidian-Vault per Git.",
    icon="✎",
    version="1.1.0",
    settings=[
        Setting("repo_path", "Repository-Pfad", "Lokaler Ordner des Vaults (Git-Repository).",
                kind="path", default=r"C:\Projects\git\Obsidian\Notes", required=True,
                must_exist=True, validate=_is_git_repo),
        Setting("conflict_files", "Dateien für „Konflikte lösen“",
                "Werden auf die Server-Version zurückgesetzt. Eine Datei pro Zeile, relativ zum Repo.",
                kind="list", default=DEFAULT_CONFLICT_FILES, required=True, validate=_relative_paths),
        Setting("default_commit_message", "Standard-Commit-Nachricht",
                "Wird verwendet, wenn beim Hochladen keine Nachricht angegeben wird.",
                default="update from pc", required=True),
        Setting("vault_name", "Vault-Name in Obsidian",
                "Für „In Obsidian öffnen“. Leer = Ordnername des Repositorys."),
        Setting("network_timeout", "Netzwerk-Timeout (Sekunden)",
                "Maximale Dauer für pull/push/fetch.", kind="int", default=120, validate=_positive),
    ],
)

# Git soll nie interaktiv nach Zugangsdaten im (unsichtbaren) Terminal fragen.
GIT_ENV = {"GIT_TERMINAL_PROMPT": "0"}


# --------------------------------------------------------------------------- Helfer


async def _repo(ctx: CommandContext) -> Path:
    raw = str(ctx.config.get("repo_path", "")).strip()
    if not raw:
        raise CommandError("Kein Repository konfiguriert.", hint="Ctrl+E → Einstellungen.")
    repo = Path(raw).expanduser()
    if not repo.is_dir():
        raise CommandError(
            f"Pfad nicht gefunden: {repo}", hint="Repository-Pfad in den Einstellungen prüfen (Ctrl+E)."
        )
    result = await _git(ctx, repo, "rev-parse", "--is-inside-work-tree", quiet=True, check=False)
    if not result.ok:
        raise CommandError(f"Kein Git-Repository: {repo}")
    return repo


async def _git(ctx: CommandContext, repo: Path, *args: str, network: bool = False, **kwargs):
    timeout = float(ctx.config.get("network_timeout", 120)) if network else 60.0
    return await ctx.run(["git", *args], cwd=repo, env=GIT_ENV, timeout=timeout, **kwargs)


async def _git_state(ctx: CommandContext, repo: Path) -> str | None:
    """'merge', 'rebase' oder None."""
    for marker, state in (("MERGE_HEAD", "merge"), ("rebase-merge", "rebase"), ("rebase-apply", "rebase")):
        res = await _git(ctx, repo, "rev-parse", "--git-path", marker, quiet=True, check=False)
        if res.ok and (repo / res.stdout.strip()).exists():
            return state
    return None


async def _lines(ctx: CommandContext, repo: Path, *args: str) -> list[str]:
    res = await _git(ctx, repo, *args, quiet=True)
    return [l.strip() for l in res.stdout.splitlines() if l.strip()]


# Git-Meldungen je nach Spracheinstellung des Rechners: Englisch und Deutsch erkennen.
UP_TO_DATE = ("Already up to date", "Bereits aktuell")
WOULD_OVERWRITE = ("would be overwritten", "überschrieben werden")
MERGE_CONFLICT = ("CONFLICT", "KONFLIKT", "unmerged", "nicht zusammengeführte")
AUTH_FAILED = ("Authentication", "Authentifizierung", "terminal prompts disabled")
PUSH_REJECTED = ("rejected", "fetch first", "non-fast-forward")


def git_says(text: str, markers: tuple[str, ...]) -> bool:
    """True, wenn die Git-Ausgabe eine der Meldungen enthält (Gross-/Kleinschreibung egal)."""
    folded = " ".join(text.split()).casefold()  # Zeilenumbrüche mitten in der Meldung ignorieren
    return any(m.casefold() in folded for m in markers)


async def _pull(ctx: CommandContext, repo: Path) -> None:
    ctx.step("Änderungen holen (git pull)")
    res = await _git(ctx, repo, "pull", network=True, check=False)
    text = res.stdout + res.stderr
    if res.ok:
        if git_says(text, UP_TO_DATE):
            ctx.success("Notes sind bereits aktuell.")
        else:
            ctx.success("Notes aktualisiert.")
        return
    if git_says(text, WOULD_OVERWRITE):
        raise CommandError("Lokale, nicht committete Änderungen blockieren den Pull.",
                           hint="Workspace-Dateien? → „Konflikte lösen“ (nfix). Notizen? → erst „Notes hochladen“ (nup).")
    if git_says(text, MERGE_CONFLICT):
        raise CommandError("Merge-Konflikt beim Pull.", hint="Befehl „Konflikte lösen“ (nfix) ausführen.")
    if git_says(text, AUTH_FAILED):
        raise CommandError("Anmeldung am Git-Server fehlgeschlagen.", hint="Zugangsdaten im Git Credential Manager prüfen.")
    raise CommandError(f"git pull fehlgeschlagen (Exit-Code {res.returncode}).")


async def _ensure_clean_state(ctx: CommandContext, repo: Path) -> None:
    state = await _git_state(ctx, repo)
    if state == "merge":
        raise CommandError("Ein Merge ist noch nicht abgeschlossen.", hint="Befehl „Konflikte lösen“ (nfix) ausführen.")
    if state == "rebase":
        raise CommandError("Ein Rebase läuft noch.", hint="Im Repo „git rebase --continue“ oder „--abort“ ausführen.")


# --------------------------------------------------------------------------- Befehle


@plugin.command(
    "pull",
    "Notes holen",
    "Holt die neuesten Änderungen vom Server (git pull).",
    aliases=["ndown", "down"],
    hotkey="f5",
)
async def pull(ctx: CommandContext) -> None:
    repo = await _repo(ctx)
    await _ensure_clean_state(ctx, repo)
    await _pull(ctx, repo)


@plugin.command(
    "push",
    "Notes hochladen",
    "Committet alle lokalen Änderungen und pusht sie (git add . → commit → push).",
    aliases=["nup", "up"],
    hotkey="f6",
    params=[
        Param(
            "message",
            "Commit-Nachricht",
            "Beschreibung der Änderungen. Leer lassen für die Standardnachricht.",
            default=lambda cfg: cfg.get("default_commit_message", "update from pc"),
        )
    ],
)
async def push(ctx: CommandContext) -> None:
    repo = await _repo(ctx)
    await _ensure_clean_state(ctx, repo)
    message = ctx.params.get("message") or ctx.config.get("default_commit_message", "update from pc")

    ctx.step("Änderungen vormerken (git add .)")
    await _git(ctx, repo, "add", ".")
    await _git(ctx, repo, "-c", "color.status=always", "status", "--short", "--branch", ansi=True)

    staged = await _git(ctx, repo, "diff", "--cached", "--quiet", quiet=True, check=False)
    if staged.returncode == 0:
        ctx.info("Keine lokalen Änderungen – nichts zu committen.")
    else:
        ctx.step(f"Commit: {message}")
        await _git(ctx, repo, "commit", "-m", message)

    ctx.step("Hochladen (git push)")
    res = await _git(ctx, repo, "push", network=True, check=False)
    if not res.ok:
        text = res.stdout + res.stderr
        if git_says(text, PUSH_REJECTED):
            raise CommandError("Push abgelehnt – auf dem Server gibt es neuere Änderungen.",
                               hint="Erst „Notes holen“ (ndown), dann erneut hochladen.")
        raise CommandError(f"git push fehlgeschlagen (Exit-Code {res.returncode}).")
    ctx.success("Notes hochgeladen.")


@plugin.command(
    "fix",
    "Konflikte lösen",
    "Löst die üblichen Konflikte in Obsidian-Workspace-Dateien zugunsten des Servers "
    "und holt danach die Änderungen (wie nfix).",
    aliases=["nfix"],
    confirm="Lokale Änderungen an den Obsidian-Workspace-Dateien (workspace.json u.a.) "
    "werden durch die Server-Version ersetzt. Fortfahren?",
)
async def fix(ctx: CommandContext) -> None:
    repo = await _repo(ctx)
    state = await _git_state(ctx, repo)
    if state == "rebase":
        raise CommandError("Ein Rebase läuft – automatische Lösung nicht möglich.",
                           hint="Im Repo „git rebase --abort“ ausführen und erneut versuchen.")

    files = [str(f).replace("\\", "/") for f in ctx.config.get("conflict_files") or []]
    if not files:
        raise CommandError("Keine Dateien für „Konflikte lösen“ konfiguriert.", hint="Ctrl+E → Einstellungen.")
    unmerged = set(await _lines(ctx, repo, "diff", "--name-only", "--diff-filter=U"))
    modified = set(await _lines(ctx, repo, "diff", "--name-only"))

    ctx.step("Workspace-Dateien bereinigen")
    for f in files:
        if f in unmerged:
            await _git(ctx, repo, "checkout", "--theirs", "--", f)
            await _git(ctx, repo, "add", "--", f)
            ctx.info(f"Konflikt gelöst (Server-Version): {f}")
        elif f in modified:
            await _git(ctx, repo, "checkout", "--", f)
            ctx.info(f"Lokale Änderung verworfen: {f}")
        else:
            ctx.out(f"unverändert: {f}")

    if state == "merge":
        remaining = await _lines(ctx, repo, "diff", "--name-only", "--diff-filter=U")
        if remaining:
            for f in remaining:
                ctx.warn(f"Weiterhin Konflikt: {f}")
            raise CommandError(f"{len(remaining)} Konflikt(e) müssen manuell gelöst werden.",
                               hint="Dateien in Obsidian/Editor bereinigen, dann „Notes hochladen“.")
        ctx.step("Merge abschliessen")
        await _git(ctx, repo, "commit", "--no-edit")

    await _pull(ctx, repo)


@plugin.command(
    "status",
    "Status anzeigen",
    "Zeigt lokale Änderungen und ob der Vault dem Server voraus/hinterher ist.",
    aliases=["nstatus", "nst"],
    hotkey="f7",
)
async def status(ctx: CommandContext) -> None:
    repo = await _repo(ctx)
    ctx.step("Server-Stand abfragen (git fetch)")
    res = await _git(ctx, repo, "fetch", "--quiet", network=True, check=False, quiet=True)
    if not res.ok:
        ctx.warn("Fetch fehlgeschlagen – Vergleich mit dem Server evtl. veraltet.")
    await _git(ctx, repo, "-c", "color.status=always", "status", "--short", "--branch", ansi=True)
    ctx.step("Letzte Commits")
    await _git(ctx, repo, "-c", "color.ui=always", "log", "--oneline", "--decorate", "-5", ansi=True)
    state = await _git_state(ctx, repo)
    if state:
        ctx.warn(f"Achtung: {state} ist nicht abgeschlossen.")


@plugin.command(
    "open",
    "In Obsidian öffnen",
    "Öffnet den Vault in der Obsidian-App.",
    aliases=["nopen"],
)
async def open_vault(ctx: CommandContext) -> None:
    repo = await _repo(ctx)
    vault = str(ctx.config.get("vault_name") or repo.name)
    open_path(f"obsidian://open?vault={quote(vault)}")
    ctx.success(f"Obsidian geöffnet (Vault „{vault}“).")
