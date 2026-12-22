"""Gemeinsame Fixtures. Jeder Test läuft in einem eigenen CREME_HOME (echte Daten bleiben unberührt)."""

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

# Die Tests prüfen die Oberfläche auf Deutsch und damit zugleich das Sprachpaket. Texte entstehen schon beim
# Import, deshalb vor dem ersten `import creme`. Englisch: tests/test_i18n.py.
os.environ["CREME_LANGUAGE"] = "de"


@pytest.fixture(autouse=True)
def creme_home(tmp_path, monkeypatch):
    home = tmp_path / "creme-home"
    monkeypatch.setenv("CREME_HOME", str(home))
    monkeypatch.delenv("EDITOR", raising=False)
    from creme import paths
    paths.ensure_dirs()
    return home


@pytest.fixture(autouse=True)
def system_notifications(monkeypatch):
    """Tests zeigen nie echte Benachrichtigungen und schreiben nie in die Registry."""
    from creme import notifications
    calls = []

    def fake_run(args, env):
        calls.append((args, env))
        return 0, ""
    monkeypatch.setattr(notifications, "_run", fake_run)
    monkeypatch.setattr(notifications, "_windows_app_id", lambda: notifications.WINDOWS_APP_ID)
    return calls


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)


def _identity(repo):
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "pull.rebase", "false")
    git(repo, "config", "core.autocrlf", "false")


@pytest.fixture
def repos(tmp_path):
    """Bare-Remote plus zwei Klone (a = 'dieser PC', b = 'anderes Gerät')."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    a, b = tmp_path / "a", tmp_path / "b"
    git(tmp_path, "clone", "-q", str(remote), str(a))
    _identity(a)
    (a / ".obsidian").mkdir()
    (a / ".obsidian" / "workspace.json").write_text("{}\n")
    (a / "note.md").write_text("# hi\n")
    git(a, "add", ".")
    git(a, "commit", "-qm", "init")
    git(a, "push", "-q", "-u", "origin", "HEAD")
    git(tmp_path, "clone", "-q", str(remote), str(b))
    _identity(b)
    return a, b


@pytest.fixture
def sample_plugins(creme_home):
    """Test-Plugins in den Benutzer-Plugin-Ordner: die Testkopie des Obsidian-Plugins und das
    Test-Theme „Kiesel“ (zweite Theme-Familie mit eigenem Maskottchen, seit nur Faultier eingebaut ist)."""
    for name in ("obsidian.py", "kiesel.py"):
        shutil.copy(Path(__file__).parent / "fixtures" / name, creme_home / "plugins" / name)
    return creme_home / "plugins"


@pytest.fixture
def configure(creme_home):
    """Schreibt Plugin-Einstellungen in settings.json, als hätte der Nutzer sie gespeichert."""
    def _configure(plugin_id, **values):
        file = creme_home / "settings.json"
        data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        data[plugin_id] = values
        file.write_text(json.dumps(data), encoding="utf-8")
    return _configure


class _FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 2, 9, 30, 0)


@pytest.fixture
def make_app(monkeypatch, creme_home, sample_plugins):
    """Deterministische App (keine Animationen, feste Uhr, feste Sprüche) – für Snapshots & UI-Tests.

    Enthält zusätzlich die Test-Plugins `tests/fixtures/demo.py` (Befehl mit Parameter) und
    `tests/fixtures/obsidian.py` (Einstellungen, F-Tasten, Prozesse, Sicherheitsabfrage) sowie das
    Test-Theme `tests/fixtures/kiesel.py`.
    """
    shutil.copy(Path(__file__).parent / "fixtures" / "demo.py", creme_home / "plugins" / "demo.py")
    import creme.app
    import creme.migration
    import creme.ui.splash as splash
    import creme.ui.widgets as widgets
    from creme.app import CremeApp
    from creme.config import Config

    # Zeitplan nur auf Zuruf prüfen (app._check_schedule(now)), nie im Hintergrund dazwischen
    monkeypatch.setattr(creme.app, "SCHEDULE_INTERVAL", 3600.0)
    monkeypatch.setattr(widgets, "datetime", _FrozenDateTime)
    monkeypatch.setattr(creme.app, "datetime", _FrozenDateTime)
    monkeypatch.setattr(widgets.random, "choice", lambda seq: seq[0])
    # Startprotokoll zeigt Python-Version und OS: fest wie auf der Hauptplattform, sonst hinge der
    # Splash-Snapshot von der Maschine ab, auf der er erzeugt wurde.
    monkeypatch.setattr(splash, "platform", SimpleNamespace(python_version=lambda: "3.12.12",
                                                            system=lambda: "Windows"))

    # Feste Versionsnummer: Sonst wären nach jeder neuen Version alle Snapshots mit der Nummer rot.
    monkeypatch.setattr(creme.app, "__version__", "1.0.0")
    monkeypatch.setattr(splash, "__version__", "1.0.0")
    monkeypatch.setattr(widgets, "__version__", "1.0.0")
    # Ctrl+C in Tests nie in die echte Zwischenablage: Der Text steht danach in app.clipboard
    async def no_native(_text):
        return False

    monkeypatch.setattr(creme.app.clipboard, "copy_native", no_native)
    # Vor der ersten Migration: Sonst fragte die App wegen der Test-Plugins nach (gezielt: test_migration.py)
    monkeypatch.setattr(creme.migration, "CURRENT", "1.0.0")

    def _make(**config):
        # Update-Prüfung aus: Tests fetchen nie das echte cremetui-Repo (gezielt: test_updater.py)
        app = CremeApp(config=Config({"animations": False, "update": {"check": False}, **config}))
        # Achievements deterministisch: feste Zeit (ein gewöhnlicher Mittwoch, kein Vollmond) und
        # „Willkommen“ schon erhalten – sonst stünde sein Toast in jedem Snapshot.
        app.achievements.clock = lambda: ACHIEVEMENT_TIME
        app.trophies.unlocked.setdefault("willkommen", "2026-01-01T00:00:00")
        return app
    return _make


ACHIEVEMENT_TIME = datetime(2026, 1, 7, 9, 30, 0)


async def wait_idle(app, pilot, timeout=20.0):
    """Wartet, bis kein Befehl mehr läuft."""
    for _ in range(int(timeout / 0.05)):
        await pilot.pause(0.05)
        if not app._busy:
            return
    raise AssertionError("Befehl wurde nicht rechtzeitig fertig")


async def wait_until(pilot, condition, timeout=10.0, what="Bedingung"):
    """Wartet, bis ``condition()`` wahr ist – statt fester Pausen, die unter Last zu kurz sind."""
    for _ in range(int(timeout / 0.05)):
        if condition():
            return
        await pilot.pause(0.05)
    raise AssertionError(f"{what} nicht rechtzeitig erfüllt")
