"""Text in die Zwischenablage des Systems kopieren (für ``CommandContext.copy_to_clipboard``).

Reihenfolge: zuerst ein Programm des Systems (``clip``, ``pbcopy``, ``wl-copy``, ``xclip``,
``xsel``), weil das verlässlich ist. Erst wenn keines verfügbar ist oder es scheitert, übergibt
die App den Text per OSC 52 ans Terminal (funktioniert z.B. in Windows Terminal, nicht aber in
VTE-basierten Terminals wie GNOME Terminal).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
import sys
from typing import Any

from creme.logs import get_logger

log = get_logger("clipboard")
TIMEOUT = 5.0


def tools() -> list[tuple[list[str], str]]:
    """Mögliche Programme in sinnvoller Reihenfolge als (Befehl, Kodierung der Eingabe)."""
    if sys.platform == "win32":
        # clip.exe liest UTF-16LE nur mit BOM korrekt, sonst gehen Umlaute kaputt
        return [(["clip"], "utf-16")]
    if sys.platform == "darwin":
        return [(["pbcopy"], "utf-8")]
    found: list[tuple[list[str], str]] = []
    if os.environ.get("WAYLAND_DISPLAY"):
        found.append((["wl-copy"], "utf-8"))
    if os.environ.get("DISPLAY"):
        found.append((["xclip", "-selection", "clipboard"], "utf-8"))
        found.append((["xsel", "--clipboard", "--input"], "utf-8"))
    return found


async def copy_native(text: str) -> bool:
    """Kopiert über ein Programm des Systems. True, wenn eines erfolgreich war."""
    for args, encoding in tools():
        exe = shutil.which(args[0])
        if exe is None:
            continue
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            # stdout/stderr ins Leere: wl-copy und xclip bleiben im Hintergrund, um den Inhalt
            # bereitzuhalten. Offene Pipes würden das Warten sonst blockieren.
            proc = await asyncio.create_subprocess_exec(
                exe, *args[1:],
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                **kwargs,
            )
        except OSError as exc:
            log.warning("Zwischenablage über %s nicht startbar: %s", args[0], exc)
            continue
        try:
            await asyncio.wait_for(proc.communicate(text.encode(encoding)), TIMEOUT)
        except TimeoutError:
            log.warning("Zwischenablage über %s: Zeitüberschreitung", args[0])
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            continue
        if proc.returncode == 0:
            return True
        log.warning("Zwischenablage über %s: Exit-Code %s", args[0], proc.returncode)
    return False


def osc52_supported() -> bool:
    """Grobe Einschätzung, ob das Terminal OSC 52 (Zwischenablage per Escape-Sequenz) kennt.

    Bekannt ohne Unterstützung: VTE (GNOME Terminal, Ptyxis, Tilix …) und macOS Terminal.
    Bei allen anderen wird es versucht. Prüfen lässt es sich nicht, es gibt keine Rückmeldung.
    """
    if os.environ.get("VTE_VERSION"):
        return False
    return os.environ.get("TERM_PROGRAM") != "Apple_Terminal"
