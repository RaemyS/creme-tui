"""Einstiegspunkt: `creme` bzw. `python -m creme`."""

from __future__ import annotations

import sys


def check() -> int:
    """`creme check`: lädt alle Plugins (inkl. eigener) und prüft sie gegen die Kern-API."""
    from creme import paths
    from creme.config import load_config
    from creme.logs import setup_logging
    from creme.registry import discover
    from creme.testing import check_registry

    paths.ensure_dirs()
    setup_logging()
    registry = discover(load_config())
    for loaded in registry.plugins.values():
        p = loaded.plugin
        print(f"  {p.id:<12} v{p.version:<7} {len(p.commands)} Befehle, {len(p.themes)} Themes  ({loaded.source})")
    problems = check_registry(registry)
    if problems:
        print(f"\n{len(problems)} Problem(e):")
        for msg in problems:
            print(f"  ✖ {msg}")
        return 1
    print(f"\n✔ {len(registry.plugins)} Plugins geprüft – keine Probleme.")
    return 0


def main() -> int:
    if len(sys.argv) > 1:
        if sys.argv[1] == "check":
            return check()
        if sys.argv[1] in ("--version", "-V"):
            from creme import __version__
            print(f"creme {__version__}")
            return 0
        print("Verwendung: creme [check | --version]", file=sys.stderr)
        return 2

    from creme import paths
    from creme.logs import setup_logging

    paths.ensure_dirs()
    log = setup_logging()
    try:
        from creme.app import CremeApp

        app = CremeApp()
        app.run()
        return app.return_code or 0
    except Exception:  # letzte Verteidigungslinie: nie ohne Log-Eintrag sterben
        log.exception("Unbehandelter Fehler – creme wird beendet")
        print(f"creme ist abgestürzt. Details: {paths.log_dir() / 'creme.log'}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
