"""Logging: rotierendes App-Log plus Verlauf aller Befehlsaufrufe (JSONL)."""

from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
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


def load_history(limit: int = 100) -> list[dict[str, Any]]:
    """Liest die letzten `limit` Läufe; kaputte Zeilen werden übersprungen."""
    file = paths.log_dir() / HISTORY_FILE
    if not file.exists():
        return []
    records: list[dict[str, Any]] = []
    try:
        with open(file, encoding="utf-8") as fh:
            lines = fh.readlines()[-limit:]
    except OSError:
        get_logger().exception("Verlauf konnte nicht gelesen werden")
        return []
    for line in lines:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records
