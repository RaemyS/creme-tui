"""Logging: rotierendes App-Log plus Verlauf aller Befehlsaufrufe (JSONL)."""

from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from creme import paths

LOGGER_NAME = "creme"
HISTORY_FILE = "history.jsonl"
MAX_HISTORY_LINES = 5000  # Ausgabezeilen pro gespeichertem Lauf


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    log = logging.getLogger(LOGGER_NAME)
    if log.handlers:
        return log
    log.setLevel(level)
    handler = RotatingFileHandler(
        paths.log_dir() / "creme.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    log.addHandler(handler)
    log.propagate = False
    return log


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def append_history(record: dict[str, Any]) -> None:
    try:
        paths.log_dir().mkdir(parents=True, exist_ok=True)
        with open(paths.log_dir() / HISTORY_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        get_logger().exception("Verlauf konnte nicht geschrieben werden")


def _last_lines(file: Path, limit: int, block: int = 1 << 18) -> list[str]:
    """Die letzten ``limit`` Zeilen, vom Ende her gelesen: Die Datei wächst mit jedem Lauf weiter."""
    if limit <= 0:
        return []
    with open(file, "rb") as fh:
        position = fh.seek(0, os.SEEK_END)
        blocks: list[bytes] = []
        breaks = 0
        while position > 0 and breaks <= limit:  # eine mehr als nötig: die erste könnte angeschnitten sein
            size = min(block, position)
            position -= size
            fh.seek(position)
            blocks.append(fh.read(size))
            breaks += blocks[-1].count(b"\n")
    lines = b"".join(reversed(blocks)).split(b"\n")
    if lines and not lines[-1]:
        lines.pop()
    return [line.decode("utf-8", errors="replace") for line in lines[-limit:]]


def load_history(limit: int = 100) -> list[dict[str, Any]]:
    """Liest die letzten `limit` Läufe; kaputte Zeilen werden übersprungen."""
    file = paths.log_dir() / HISTORY_FILE
    if not file.exists():
        return []
    records: list[dict[str, Any]] = []
    try:
        lines = _last_lines(file, limit)
    except OSError:
        get_logger().exception("Verlauf konnte nicht gelesen werden")
        return []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records
