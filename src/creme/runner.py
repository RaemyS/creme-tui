"""Führt Befehle aus, fängt Fehler ab, protokolliert jede Ausgabezeile und den Verlauf."""

from __future__ import annotations

import asyncio
import re
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from creme.api import (AgentLauncher, AiAccess, Clipboard, Command, CommandContext, CommandError, Level,
                       Notifier, UpdateChecker)
from creme.i18n import tr
from creme.logs import MAX_HISTORY_LINES, append_history, get_logger

log = get_logger("run")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

_LOG_LEVEL = {"error": 40, "warn": 30}


@dataclass
class OutputLine:
    level: Level
    text: str
    ansi: bool = False


@dataclass
class RunRecord:
    id: str
    command_id: str
    title: str
    params: dict[str, Any]
    started: datetime
    status: str = "running"  # running | ok | error | cancelled
    message: str = ""
    duration: float = 0.0
    lines: list[OutputLine] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "command": self.command_id,
            "title": self.title,
            "params": self.params,
            "started": self.started.isoformat(timespec="seconds"),
            "status": self.status,
            "message": self.message,
            "duration": round(self.duration, 3),
            "lines": [[l.level, l.text, l.ansi] for l in self.lines[-MAX_HISTORY_LINES:]],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RunRecord:
        return cls(
            id=str(data.get("id", "")),
            command_id=str(data.get("command", "?")),
            title=str(data.get("title", "?")),
            params=dict(data.get("params") or {}),
            started=datetime.fromisoformat(data["started"]) if data.get("started") else datetime.now(),
            status=str(data.get("status", "?")),
            message=str(data.get("message", "")),
            duration=float(data.get("duration", 0)),
            lines=[OutputLine(l[0], l[1], bool(l[2]) if len(l) > 2 else False) for l in data.get("lines", [])],
        )


LineListener = Callable[[RunRecord, OutputLine], None]


async def execute(
    command: Command,
    params: dict[str, Any],
    config: dict[str, Any],
    on_line: LineListener,
    clipboard: Clipboard | None = None,
    updates: UpdateChecker | None = None,
    agents: AgentLauncher | None = None,
    ai: AiAccess | None = None,
    restart: Callable[[], None] | None = None,
    notifier: Notifier | None = None,
    settings: Callable[[str], None] | None = None,
) -> RunRecord:
    """Führt einen Befehl aus. Wirft nie – auch ein Abbruch liefert einen RunRecord."""
    record = RunRecord(
        id=uuid.uuid4().hex[:8],
        command_id=command.full_id,
        title=command.title,
        params=params,
        started=datetime.now(),
    )

    def sink(level: Level, text: str, ansi: bool = False) -> None:
        line = OutputLine(level, text, ansi)
        record.lines.append(line)
        plain = ANSI_RE.sub("", text) if ansi else text
        log.log(_LOG_LEVEL.get(level, 20), "[%s] %-7s %s", record.id, level, plain)
        try:
            on_line(record, line)
        except Exception:  # noqa: BLE001 – UI-Fehler dürfen den Befehl nicht abbrechen
            log.exception("Ausgabe konnte nicht angezeigt werden")

    log.info("[%s] START %s params=%r", record.id, command.full_id, params)
    ctx = CommandContext(command, params, config, sink, clipboard, updates, agents, ai, restart, notifier,
                         settings)
    start = time.monotonic()
    try:
        await command.handler(ctx)
        record.status = "ok"
        record.message = tr("Successful")
    except CommandError as exc:
        record.status = "error"
        record.message = str(exc)
        sink("error", str(exc))
        if exc.hint:
            sink("info", tr("Tip: {hint}", hint=exc.hint))
    except asyncio.CancelledError:
        record.status = "cancelled"
        record.message = tr("Cancelled")
        sink("warn", tr("Cancelled."))
    except Exception as exc:  # noqa: BLE001
        record.status = "error"
        record.message = tr("Plugin error: {name}: {exc}", name=type(exc).__name__, exc=exc)
        log.error("[%s] Unerwarteter Fehler\n%s", record.id, traceback.format_exc())
        sink("error", record.message)
        sink("info", tr("You find the full traceback in the log (creme.log)."))
    finally:
        record.duration = time.monotonic() - start
        log.info("[%s] ENDE %s status=%s %.2fs", record.id, command.full_id, record.status, record.duration)
        append_history(record.to_json())
    return record
