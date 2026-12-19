"""System – Hilfsbefehle rund um creme selbst."""

from __future__ import annotations

import os
import re
import subprocess
import sys

from creme import paths
from creme.api import CommandContext, CommandError, Param, Plugin, open_path

plugin = Plugin(
    id="system",
    name="System",
    description="Konfiguration, Logs und Plugin-Ordner von creme.",
    icon="⚙",
    version="1.0.0",
)


@plugin.command("config", "Konfiguration öffnen", "Öffnet config.toml im Editor.", aliases=["settings"])
async def open_config(ctx: CommandContext) -> None:
    file = paths.config_file()
    if not file.exists():
        raise CommandError(f"Datei fehlt: {file}", hint="creme neu starten, dann wird sie angelegt.")
    editor = os.environ.get("EDITOR")
    try:
        if editor:
            subprocess.Popen([editor, str(file)])
        elif sys.platform == "win32":
            subprocess.Popen(["notepad.exe", str(file)])
        else:
            open_path(file)
    except OSError as exc:
        raise CommandError(f"Editor konnte nicht gestartet werden: {exc}") from exc
    ctx.success(f"Geöffnet: {file}")
    ctx.info("Änderungen werden beim nächsten Start übernommen.")


@plugin.command("logs", "Log-Ordner öffnen", "Öffnet den Ordner mit creme.log und history.jsonl.")
async def open_logs(ctx: CommandContext) -> None:
    open_path(paths.log_dir())
    ctx.success(f"Geöffnet: {paths.log_dir()}")


@plugin.command(
    "plugins",
    "Plugin-Ordner öffnen",
    "Öffnet den Ordner für eigene Plugins (*.py). Neue Plugins werden beim Start geladen.",
)
async def open_plugins(ctx: CommandContext) -> None:
    paths.user_plugin_dir().mkdir(parents=True, exist_ok=True)
    open_path(paths.user_plugin_dir())
    ctx.success(f"Geöffnet: {paths.user_plugin_dir()}")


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
        return f"„{name}“ ist kein gültiger Ordnername (Buchstaben, Ziffern, - _ .)."
    if name.lower() in paths.NOT_PLUGINS:
        return f"„{name}“ ist reserviert und würde nicht geladen."
    return None


@plugin.command(
    "plugin-repo-add",
    "Plugin-Repo hinzufügen",
    "Klont ein Git-Repository mit Plugins oder Themes als neue Sammlung in einen Unterordner des "
    "Plugin-Ordners (neben den vorhandenen). Die Plugins werden beim nächsten Start geladen und "
    "danach bei der Update-Suche mitgeprüft.",
    aliases=["clone", "repo-add", "sammlung"],
    params=[
        Param("url", "Repo-URL", "HTTPS- oder SSH-Adresse des Git-Repositorys.", required=True,
              placeholder="https://…/_git/creme-tui-plugins-…"),
        Param("folder", "Ordnername", "Leer = aus der URL (ohne .git und „creme-tui-plugins-“).",
              placeholder="z.B. common"),
    ],
)
async def plugin_repo_add(ctx: CommandContext) -> None:
    url = (ctx.params.get("url") or "").strip()
    if not url:
        raise CommandError("Keine Repo-URL angegeben.", hint="Die Adresse des Git-Repositorys eintragen.")
    name = (ctx.params.get("folder") or "").strip() or repo_folder_name(url)
    problem = check_folder_name(name)
    if problem:
        raise CommandError(problem, hint="Im Feld „Ordnername“ einen anderen Namen angeben.")
    base = paths.user_plugin_dir()
    target = base / name
    if target.exists():
        raise CommandError(f"Den Ordner {target} gibt es schon.",
                           hint="Anderen Ordnernamen angeben oder den vorhandenen Ordner zuerst entfernen.")
    base.mkdir(parents=True, exist_ok=True)
    ctx.step(f"Klone {url} nach {target} …")
    result = await ctx.run(["git", "clone", "--quiet", url, str(target)], cwd=base,
                           timeout=CLONE_TIMEOUT, env=CLONE_ENV, check=False)
    if not result.ok:
        reason = (result.stderr.strip().splitlines() or ["unbekannter Fehler"])[-1]
        raise CommandError(f"Klonen fehlgeschlagen: {reason}",
                           hint="URL, Zugriffsrechte und Netzwerk/VPN prüfen. Bei privaten Repos zuerst "
                                "einmal im Terminal „git clone“ ausführen, damit die Anmeldung gespeichert ist.")
    found = [p.stem for p in paths.plugin_entries(target)]
    if found:
        ctx.info(f"Gefundene Plugins: {', '.join(found)}")
    else:
        ctx.warn("Im Repo liegen (noch) keine Plugins (*.py bzw. Pakete) auf oberster Ebene.")
    ctx.success(f"Sammlung „{name}“ hinzugefügt. Neustart lädt die Plugins.")

@plugin.command(
    "updates",
    "Nach Updates prüfen",
    "Fragt origin/main nach einer neueren creme-Version und die Git-Repos im Plugin-Ordner nach neuen "
    "Commits (git fetch, ändert noch nichts). Gibt es etwas, erscheint oben in der Befehlsliste "
    "„creme aktualisieren“ bzw. „Plugins aktualisieren“.",
    aliases=["check-update", "updates"],
)
async def check_updates(ctx: CommandContext) -> None:
    ctx.step("Frage creme und die Plugin-Repos nach Neuerungen …")
    status = await ctx.check_for_updates()
    plugins = getattr(status, "plugins", {}) or {}
    problems = getattr(status, "plugin_problems", []) or []
    if not status.checked and not plugins and not problems:
        raise CommandError(f"Update-Prüfung nicht möglich: {status.reason}", hint=status.hint or None)
    if not status.checked:
        ctx.warn(f"creme: nicht geprüft – {status.reason}")
    elif status.commits:
        _list(ctx, "creme", status.commits)
    else:
        ctx.out("  creme ist aktuell.")
    for name, commits in plugins.items():
        _list(ctx, f"Plugins „{name}“", commits)
    for problem in problems:
        ctx.warn(problem)
    if status.available:
        ctx.success("Update verfügbar – oben in der Befehlsliste.")
    else:
        ctx.success("Alles aktuell." if not problems else "Nichts Neues gefunden (siehe Hinweise).")


def _list(ctx: CommandContext, what: str, commits: list[str]) -> None:
    n = len(commits)
    ctx.info(f"{what}: {n} neue Änderung{'en' if n != 1 else ''}")
    for subject in commits[:10]:
        ctx.out(f"  • {subject}")
    if n > 10:
        ctx.out(f"  … und {n - 10} weitere")
