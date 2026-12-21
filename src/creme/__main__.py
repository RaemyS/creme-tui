"""Einstiegspunkt: `creme` bzw. `python -m creme`."""

from __future__ import annotations

import os
import subprocess
import sys

from creme.i18n import tr

RESTART_ENV = "CREME_RESTARTED"  # gesetzt in neu gestarteten Prozessen


def relaunch() -> int:
    """Startet cremetui in einem frischen Prozess neu (neuer Code nach einem Update).

    Neu gestartete Prozesse starten selbst nicht weiter, sondern melden den Wunsch über den
    Exit-Code an diesen Prozess zurück. So stapeln sich bei mehreren Updates keine Prozesse.
    """
    from creme.updater import RESTART_CODE

    env = {**os.environ, RESTART_ENV: "1"}
    while True:
        try:
            code = subprocess.call([sys.executable, "-m", "creme"], env=env)
        except KeyboardInterrupt:  # pragma: no cover – Ctrl+C landet beim Kind
            return 130
        if code != RESTART_CODE:
            return code


def check() -> int:
    """`creme check`: lädt alle Plugins (inkl. eigener) und prüft sie gegen die Kern-API."""
    from creme import paths
    from creme.config import load_config
    from creme.logs import setup_logging
    from creme.migration import find
    from creme.registry import discover
    from creme.settings import SettingsStore
    from creme.testing import check_registry

    paths.ensure_dirs()
    setup_logging()
    store = SettingsStore()
    registry = discover(load_config(store), store=store)
    for loaded in registry.plugins.values():
        p = loaded.plugin
        print(tr("  {id:<12} v{version:<7} {count} commands, {themes} themes  ({source})",
                 id=p.id, version=p.version, count=len(p.commands), themes=len(p.themes), source=loaded.source))
    if found := find(registry):  # Hinweis, kein Problem: Die Plugins laden ja
        print(tr("\nℹ Migration to {version} pending: {names} (guide: {guide})", version=found.version,
                 names=", ".join(p.name for p in found.plugins), guide=found.guides[0]))
    problems = check_registry(registry)
    if problems:
        print(tr("\n{count} problem(s):", count=len(problems)))
        for msg in problems:
            print(f"  ✖ {msg}")
        return 1
    print(tr("\n✔ {count} plugins checked – no problems.", count=len(registry.plugins)))
    return 0


def _tolerant_console() -> None:
    """Nicht darstellbare Zeichen (z.B. ✔ in einer cp1252-Konsole) ersetzen statt abstürzen."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover – kein TextIOWrapper
            pass


def main() -> int:
    if len(sys.argv) > 1:
        _tolerant_console()
        if sys.argv[1] == "check":
            return check()
        if sys.argv[1] in ("--version", "-V"):
            from creme import __version__
            print(f"cremetui {__version__}")
            return 0
        print(tr("Usage: creme [check | --version]"), file=sys.stderr)
        return 2

    from creme import paths
    from creme.logs import setup_logging

    paths.ensure_dirs()
    log = setup_logging()
    try:
        from creme.app import CremeApp

        app = CremeApp()
        app.run()
        code = app.return_code or 0
        from creme.updater import RESTART_CODE

        if code == RESTART_CODE and not os.environ.get(RESTART_ENV):
            return relaunch()
        return code
    except Exception:  # letzte Verteidigungslinie: nie ohne Log-Eintrag sterben
        log.exception("Unbehandelter Fehler – cremetui wird beendet")
        print(tr("cremetui has crashed. Details: {path}", path=paths.log_dir() / 'creme.log'), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
