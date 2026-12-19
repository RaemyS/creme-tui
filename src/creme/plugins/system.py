"""System – Hilfsbefehle rund um creme selbst."""

from __future__ import annotations

import os
import subprocess
import sys

from creme import paths
from creme.api import CommandContext, CommandError, Plugin, open_path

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


@plugin.command(
    "updates",
    "Nach Updates prüfen",
    "Fragt origin/main nach einer neueren creme-Version (git fetch, ändert noch nichts). Ist eine da, "
    "erscheint oben in der Befehlsliste „creme aktualisieren“.",
    aliases=["check-update", "updates"],
)
async def check_updates(ctx: CommandContext) -> None:
    ctx.step("Frage origin/main nach Neuerungen …")
    status = await ctx.check_for_updates()
    if not status.checked:
        raise CommandError(f"Update-Prüfung nicht möglich: {status.reason}", hint=status.hint or None)
    if not status.available:
        ctx.success("creme ist aktuell.")
        return
    n = len(status.commits)
    ctx.info(f"{n} neue Änderung{'en' if n != 1 else ''}:")
    for subject in status.commits[:10]:
        ctx.out(f"  • {subject}")
    if n > 10:
        ctx.out(f"  … und {n - 10} weitere")
    ctx.success("Update verfügbar – oben in der Befehlsliste: „creme aktualisieren“.")
