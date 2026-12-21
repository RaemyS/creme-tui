"""Benachrichtigungen des Betriebssystems, wenn ein Befehl fertig ist.

Pro Befehl einstellbar (Ctrl+P → „Einstellungen: Benachrichtigungen“), standardmässig überall aus.
Die Regeln liegen in ``settings.json`` unter :data:`NOTIFY_ID`, gespeichert wird nur, was vom
Standard abweicht: ``{"obsidian.pull": {"on": ["error"], "sticky": true}}``.

* **Windows:** Toast über Windows PowerShell (nur 5.1 kennt die WinRT-Klassen). Damit als Absender
  „cremetui“ statt „Windows PowerShell“ steht, wird unter ``HKCU\\Software\\Classes\\AppUserModelId``
  ein Name eingetragen. Bleibende Meldungen nutzen das Szenario „reminder“.
* **Linux:** ``notify-send`` (libnotify). Bleibend heisst dort Dringlichkeit „critical“, weil
  GNOME die Anzeigedauer ignoriert, kritische Meldungen aber bis zum Wegklicken stehen lässt.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from creme.i18n import tr
from creme.logs import get_logger
from creme.runner import RunRecord

log = get_logger("notify")

NOTIFY_ID = "creme.notifications"  # Schlüssel in settings.json (Punkt: kollidiert nie mit einer Plugin-ID)
EVENTS = ("ok", "warn", "error")
TIMEOUT = 10.0
SHORT_MS = 6000
MAX_TEXT = 240

APP_NAME = "cremetui"
WINDOWS_APP_ID = "creme.tui"
# Immer registriert, falls der eigene Eintrag nicht geschrieben werden kann
POWERSHELL_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
EXIT_DISABLED = 3  # Exit-Code des Toast-Skripts: Meldungen sind in Windows ausgeschaltet


class NotifyError(Exception):
    """Die Benachrichtigung liess sich nicht anzeigen (Meldung ist für den Nutzer gedacht)."""


# --------------------------------------------------------------------------- Regeln


@dataclass(frozen=True)
class Rule:
    on: frozenset[str] = frozenset()  # Teilmenge von EVENTS
    sticky: bool = False  # True = bleibt stehen, bis man sie wegklickt
    plugin: bool = False  # eigene Meldungen des Befehls (ctx.notify) anzeigen

    @property
    def active(self) -> bool:
        """Meldet überhaupt etwas (``sticky`` allein tut das nicht)."""
        return bool(self.on or self.plugin)


OFF = Rule()


def load_rules(entry: Mapping[str, Any] | None) -> dict[str, Rule]:
    """Regeln aus settings.json. Unbekanntes oder Kaputtes gilt als „aus“."""
    rules: dict[str, Rule] = {}
    for command_id, raw in (entry or {}).items():
        if not isinstance(raw, dict):
            continue
        on = raw.get("on")
        rule = Rule(frozenset(e for e in EVENTS if isinstance(on, list) and e in on),
                    raw.get("sticky") is True, raw.get("plugin") is True)
        if rule != OFF:
            rules[command_id] = rule
    return rules


def dump_rules(rules: Mapping[str, Rule]) -> dict[str, Any]:
    return {cid: {"on": [e for e in EVENTS if e in rule.on], "sticky": rule.sticky,
                  **({"plugin": True} if rule.plugin else {})}
            for cid, rule in rules.items() if rule != OFF}


def outcome(record: RunRecord) -> str | None:
    """Ergebnis eines Laufs: ``ok``, ``warn``, ``error`` oder ``None`` (abgebrochen → nie melden).

    Ein erfolgreicher Lauf mit Warnungen ist ``warn``; hat der Befehl selbst Fehler ausgegeben
    (``ctx.error``), ohne abzubrechen, zählt er als ``error``.
    """
    levels = {line.level for line in record.lines}
    if record.status == "error" or (record.status == "ok" and "error" in levels):
        return "error"
    if record.status == "ok":
        return "warn" if "warn" in levels else "ok"
    return None


def message_for(record: RunRecord, kind: str, plugin_name: str) -> tuple[str, str]:
    """(Titel, Text) der Benachrichtigung."""
    mark, word = {"ok": ("✔", tr("Done")), "warn": ("▲", tr("Finished with warnings")),
                  "error": ("✖", tr("Error"))}[kind]
    detail = ""
    if record.status == "error":
        detail = record.message
    elif kind != "ok":
        detail = next(line.text for line in record.lines if line.level == kind)
    text = f"{plugin_name} · {word} ({record.duration:.1f}s)"
    return f"{mark} {record.title}", f"{text}\n{detail}" if detail else text


def plugin_message(text: str, title: str, kind: str, plugin_name: str) -> tuple[str, str]:
    """(Titel, Text) einer Meldung aus ``ctx.notify``. Das Plugin steht immer dabei."""
    mark = {"warn": "▲ ", "error": "✖ "}.get(kind, "")
    return f"{mark}{title}", f"{plugin_name}\n{text}"


# --------------------------------------------------------------------------- Anzeigen


def _clean(text: str) -> str:
    """Steuerzeichen (in XML verboten) entfernen und kürzen."""
    text = "".join(c for c in text if c == "\n" or c.isprintable()).strip()
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def toast_xml(title: str, body: str, sticky: bool) -> str:
    lines = "".join(f"<text>{escape(part)}</text>" for part in (title, body))
    # „reminder“ bleibt nur stehen, wenn die Meldung einen Knopf hat
    actions = (f'<actions><action activationType="system" arguments="dismiss" content="{escape(tr("Close"))}"/>'
               "</actions>" if sticky else "")
    attrs = 'scenario="reminder"' if sticky else 'duration="short"'
    return f'<toast {attrs}><visual><binding template="ToastGeneric">{lines}</binding></visual>{actions}</toast>'


# Fester Text: Titel und Meldung kommen nur über Umgebungsvariablen hinein, nie als Code. Keine
# Cmdlets, weil ein aus PowerShell 7 geerbter PSModulePath deren Nachladen stören kann.
TOAST_SCRIPT = "; ".join([
    "$ErrorActionPreference = 'Stop'",
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]",
    "[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime]",
    "$xml = [Windows.Data.Xml.Dom.XmlDocument]::new()",
    "$xml.LoadXml($env:CREME_TOAST_XML)",
    "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)",
    # kurze Meldungen verschwinden danach auch aus dem Info-Center
    "if ($env:CREME_TOAST_STICKY -ne '1') { $toast.ExpirationTime = [DateTimeOffset]::Now.AddMinutes(1) }",
    "$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:CREME_TOAST_APP)",
    "$off = $false",
    "try { $off = [string]$notifier.Setting -like 'Disabled*' } catch { }",
    f"if ($off) {{ exit {EXIT_DISABLED} }}",
    "$notifier.Show($toast)",
])


def _windows_app_id() -> str:
    """Trägt den Absender „cremetui“ ein (nur für diesen Benutzer) und liefert seine ID."""
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              rf"Software\Classes\AppUserModelId\{WINDOWS_APP_ID}") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        return WINDOWS_APP_ID
    except (ImportError, OSError) as exc:
        log.warning("Absender „cremetui“ nicht registriert: %s", exc)
        return POWERSHELL_APP_ID


def build_windows(title: str, body: str, sticky: bool) -> tuple[list[str], dict[str, str]]:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    exe = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    env = {"CREME_TOAST_XML": toast_xml(title, body, sticky), "CREME_TOAST_STICKY": "1" if sticky else "0",
           "CREME_TOAST_APP": _windows_app_id()}
    return [str(exe), "-NoProfile", "-NonInteractive", "-Command", TOAST_SCRIPT], env


def build_linux(title: str, body: str, kind: str, sticky: bool) -> list[str]:
    exe = shutil.which("notify-send")
    if exe is None:
        raise NotifyError(tr("notify-send is missing. On Debian/Ubuntu install the package libnotify-bin, "
                             "otherwise libnotify."))
    icon = {"ok": "dialog-information", "warn": "dialog-warning", "error": "dialog-error"}[kind]
    mode = (["--urgency=critical", "--expire-time=0"] if sticky
            else ["--urgency=normal", f"--expire-time={SHORT_MS}", "--hint=int:transient:1"])
    # Der Text darf Markup enthalten, darum maskieren; „--“: Titel nie als Option lesen
    return [exe, f"--app-name={APP_NAME}", f"--icon={icon}", *mode, "--", title, escape(body)]


def _run(args: list[str], env: dict[str, str]) -> tuple[int, str]:
    """Startet das Programm (in Tests ersetzt). Liefert (Exit-Code, Fehlerausgabe)."""
    options: dict[str, Any] = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    done = subprocess.run(args, env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=TIMEOUT, **options)
    return done.returncode, done.stderr.decode("utf-8", errors="replace").strip()


def send(title: str, body: str, kind: str = "ok", sticky: bool = False) -> None:
    """Zeigt eine Benachrichtigung an. Blockiert kurz → im Thread aufrufen. Wirft :class:`NotifyError`."""
    title, body = _clean(title), _clean(body)
    env: dict[str, str] = {}
    if sys.platform == "win32":
        args, env = build_windows(title, body, sticky)
    elif sys.platform.startswith("linux"):
        args = build_linux(title, body, kind, sticky)
    else:
        raise NotifyError(tr("Notifications are only available on Windows and Linux."))
    try:
        code, stderr = _run(args, env)
    except subprocess.TimeoutExpired as exc:
        raise NotifyError(tr("The system did not respond in time.")) from exc
    except OSError as exc:
        raise NotifyError(tr("{name} could not be started: {exc}", name=Path(args[0]).name, exc=exc)) from exc
    if code == EXIT_DISABLED and sys.platform == "win32":
        raise NotifyError(tr("Switched off in Windows (Settings → System → Notifications)."))
    if code != 0:
        raise NotifyError((stderr.splitlines() or [tr("Exit code {code}", code=code)])[0])


def try_send(title: str, body: str, kind: str = "ok", sticky: bool = False) -> str | None:
    """Wie :func:`send`, wirft aber nie: liefert die Fehlermeldung oder ``None``."""
    try:
        send(title, body, kind, sticky)
    except NotifyError as exc:
        log.warning("Benachrichtigung nicht angezeigt: %s", exc)
        return str(exc)
    except Exception as exc:  # noqa: BLE001 – eine Benachrichtigung ist nie ein Grund für einen Absturz
        log.exception("Benachrichtigung fehlgeschlagen")
        return f"{type(exc).__name__}: {exc}"
    return None
