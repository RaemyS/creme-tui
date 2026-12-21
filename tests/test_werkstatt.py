"""Werkstatt-Plugin: Prompt, Zielordner, Plugin/Theme-Erkennung und Start des Agents.

Agents werden nie gestartet (``run_command`` → ``result.launches``). Das cremetui-Repo ist ein
temporärer Ordner (``paths.source_repo`` ersetzt), eigene Plugins liegen im temporären CREME_HOME.
"""

from pathlib import Path

import pytest

from creme import paths
from creme.plugins import werkstatt
from creme.plugins.werkstatt import build_prompt, plugin
from creme.testing import run_command

THEME_SRC = 'plugin.add_theme_family("x", "X", dark=d, light=l)\n'
PLUGIN_SRC = '@plugin.command("go", "Los", "…")\n'


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Falsches cremetui-Repo mit zwei eingebauten Plugins."""
    root = tmp_path / "creme-repo"
    (root / ".git").mkdir(parents=True)
    builtin = werkstatt.builtin_dir(root)
    builtin.mkdir(parents=True)
    (builtin / "__init__.py").write_text("")
    (builtin / "system.py").write_text(PLUGIN_SRC)
    (builtin / "faultier.py").write_text(THEME_SRC)
    monkeypatch.setattr(werkstatt.paths, "source_repo", lambda: root)
    return root


@pytest.fixture
def no_repo(monkeypatch):
    monkeypatch.setattr(werkstatt.paths, "source_repo", lambda: None)


@pytest.fixture
def client(creme_home):
    """Hauptordner mit einem Plugin und einem Theme-Paket, dazu die Sammlung „common“ (Git-Repo)."""
    folder = paths.user_plugin_dir()
    (folder / "fs24.py").write_text(PLUGIN_SRC)
    (folder / "_privat.py").write_text(PLUGIN_SRC)  # wird nicht geladen
    pkg = folder / "wald"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("from .theme import *\n")
    (pkg / "theme.py").write_text(THEME_SRC)
    common = folder / "common"
    (common / ".git").mkdir(parents=True)
    (common / "notes.py").write_text(PLUGIN_SRC)
    (common / "tests").mkdir()
    (common / "tests" / "test_notes.py").write_text(PLUGIN_SRC)  # keine Plugins
    return folder


async def run(cmd, params, **kw):
    return await run_command(plugin, cmd, params, agents=kw.pop("agents", ["claude", "aider"]), **kw)


# --------------------------------------------------------------------------- Erkennung


def test_existing_splits_plugins_and_themes(repo, client):
    assert werkstatt.existing("plugin", repo) == [
        ("Client", client / "fs24.py"), ("Client · common", client / "common" / "notes.py"),
        ("Global", werkstatt.builtin_dir(repo) / "system.py")]
    assert werkstatt.existing("theme", repo) == [("Client", client / "wald"),
                                                 ("Global", werkstatt.builtin_dir(repo) / "faultier.py")]
    assert werkstatt.existing("theme", None) == [("Client", client / "wald")]


def test_choices(repo, client):
    labels = [label for _v, label in werkstatt.item_choices("plugin")({})]
    assert labels == ["Client · fs24", "Client · common · notes", "Global · system"]
    assert werkstatt.scope_choices({}) == [("client:common", "Client · common (Git-Repo)"),
                                           ("client", "Client · Hauptordner (ohne Sammlung)"),
                                           ("global", "Global (cremetui-Repo, für alle Clients)")]
    assert werkstatt.default_scope({}) == "client:common"


def test_scope_choices_without_repo(no_repo, creme_home):
    assert [v for v, _ in werkstatt.scope_choices({})] == ["client"]
    assert werkstatt.client_target("client") == paths.user_plugin_dir()
    assert werkstatt.client_target("client:x") == paths.user_plugin_dir() / "x"


def test_robust_against_unreadable(tmp_path, monkeypatch):
    broken = tmp_path / "kaputt.py"
    broken.write_text("x")
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: (_ for _ in ()).throw(OSError("nein")))
    assert werkstatt.is_theme(broken) is False


# --------------------------------------------------------------------------- Prompt


def test_prompt_new_plugin_global(tmp_path):
    repo = tmp_path / "r"
    text = build_prompt("plugin", " Docker neu starten ", scope="global", folder=werkstatt.builtin_dir(repo),
                        repo=repo)
    assert text.startswith("Erstelle ein neues cremetui-Plugin. Wunsch: Docker neu starten")
    assert "AGENTS.md im Repo" in text and "3, 4 und 6" in text
    assert "uv run pytest --cov" in text and "BUILTIN" in text
    assert "pushen" not in text and "Snapshot" not in text


def test_prompt_new_theme_client_with_git(tmp_path):
    repo, folder = tmp_path / "r", tmp_path / "plugins"
    text = build_prompt("theme", "Bergsee", scope="client", folder=folder, repo=repo, git=True)
    assert "cremetui-Theme" in text and str(paths.user_plugin_dir() / "AGENTS.md") in text and "3, 5 und 6" in text
    assert str(werkstatt.builtin_dir(repo) / "faultier.py") not in text  # Ordner + Dateinamen
    assert str(werkstatt.builtin_dir(repo)) in text and "faultier.py" in text
    assert "4,5:1" in text and "Achievement-Sprüche" in text
    assert f"uv run --project {repo} creme check" in text
    assert "Frag mich am Ende, ob du die Änderungen committen und pushen sollst" in text


def test_prompt_edit(tmp_path):
    file = tmp_path / "faultier.py"
    text = build_prompt("theme", "wärmer", scope="global", folder=tmp_path, repo=tmp_path, file=file)
    assert text.startswith(f"Ändere das bestehende cremetui-Theme in {file}. Änderungswunsch: wärmer")
    assert "nicht umbenennen" in text and "Snapshot" in text and "BUILTIN" not in text
    text = build_prompt("plugin", "x", scope="client", folder=tmp_path, repo=None, file=file)
    assert "ändere nichts im cremetui-Repo" in text and "creme check keine Probleme" in text
    assert "AGENTS.md im cremetui-Repo (" in text and "src/creme/plugins" in text.replace("\\", "/")


# --------------------------------------------------------------------------- Befehle


async def test_plugin_new_client(repo, client):
    (client / "common" / ".git").rmdir()
    result = await run("plugin-new", {"scope": "client", "agent": "claude", "wish": "Docker\nneu starten"})
    assert result.ok, result.output
    launch = result.launches[0]
    assert launch.cwd == client and launch.prompt_passed
    assert launch.command[0] == "/fake/bin/claude" and "Wunsch: Docker neu starten" in launch.command[1]
    assert "pushen" not in launch.command[1] and not result.has("info", "Git-Repo")


async def test_new_in_collection_with_git_asks_for_push(repo, client):
    result = await run("theme-new", {"wish": "Bergsee"})  # Standard: erste Sammlung, erster Agent
    assert result.ok and result.has("info", "Git-Repo")
    launch = result.launches[0]
    assert launch.cwd == client / "common"
    assert "pushen" in launch.command[1] and "cremetui-Theme" in launch.command[1]
    assert str(client / "AGENTS.md") in launch.command[1]  # Leitfaden im Hauptordner


async def test_collection_must_exist(repo, client):
    result = await run("plugin-new", {"scope": "client:weg", "wish": "x"})
    assert not result.ok and "Sammlung nicht gefunden" in result.message and result.launches == []


async def test_new_global_runs_in_repo(repo, client):
    result = await run("plugin-new", {"scope": "global", "wish": "x"})
    assert result.ok and result.launches[0].cwd == repo
    assert result.has("info", f"cremetui-Repo {repo}")


async def test_new_creates_missing_client_folder(repo, creme_home):
    folder = paths.user_plugin_dir()
    for f in folder.iterdir():
        f.unlink()
    folder.rmdir()
    result = await run("plugin-new", {"wish": "x"})  # ohne Sammlungen: Hauptordner
    assert result.ok and folder.is_dir() and result.launches[0].cwd == folder


async def test_prompt_via_clipboard_for_agents_without_prompt(repo, client):
    result = await run("plugin-new", {"agent": "aider", "wish": "x"})
    assert result.ok and result.clipboard and "Wunsch: x" in result.clipboard[0]


async def test_edit_client_and_global(repo, client):
    result = await run("plugin-edit", {"item": str(client / "common" / "notes.py"), "wish": "mehr"})
    assert result.ok and result.launches[0].cwd == client / "common" and "pushen" in result.launches[0].command[1]
    result = await run("plugin-edit", {"item": str(client / "fs24.py"), "wish": "mehr"})
    assert result.ok and result.launches[0].cwd == client
    assert str(client / "fs24.py") in result.launches[0].command[1]
    builtin = werkstatt.builtin_dir(repo) / "faultier.py"
    result = await run("theme-edit", {"item": str(builtin), "wish": "wärmer"})
    assert result.ok and result.launches[0].cwd == repo
    assert "Änderungswunsch: wärmer" in result.launches[0].command[1]


async def test_errors(repo, client, monkeypatch):
    result = await run("plugin-new", {"wish": "  "})
    assert not result.ok and "Kein Wunsch" in result.message
    for scope in ("mond", "client:", "client:../x", "client:a\\b"):
        result = await run("plugin-new", {"scope": scope, "wish": "x"})
        assert "Unbekanntes Ziel" in result.message, scope
    result = await run("plugin-edit", {"wish": "x"})
    assert "Kein Plugin gewählt" in result.message
    result = await run("theme-edit", {"item": str(client / "weg.py"), "wish": "x"})
    assert "Nicht gefunden" in result.message
    result = await run("theme-edit", {"item": str(client / "wald"), "wish": ""})
    assert "Kein Wunsch" in result.message
    result = await run("plugin-new", {"wish": "x"}, agents=[])
    assert "Kein Coding-Agent" in result.message
    monkeypatch.setattr(werkstatt.paths, "source_repo", lambda: None)
    result = await run("plugin-new", {"scope": "global", "wish": "x"})
    assert "cremetui-Repo nicht gefunden" in result.message


async def test_client_folder_not_creatable(repo, creme_home, monkeypatch):
    blocker = creme_home / "datei"
    blocker.write_text("x")
    monkeypatch.setattr(werkstatt, "client_dir", lambda: blocker / "plugins")
    result = await run("plugin-new", {"scope": "client", "wish": "x"})
    assert not result.ok and "nicht anlegbar" in result.message


def test_source_repo_points_at_checkout():
    root = Path(__file__).resolve().parents[1]
    assert paths.source_repo() == root and (root / "AGENTS.md").is_file()


def test_theme_prompt_points_to_examples_in_collection(client, tmp_path):
    text = build_prompt("theme", "x", scope="client", folder=client / "common", repo=tmp_path)
    assert "Weitere Beispiele" not in text
    (client / "common" / "spaghetti.py").write_text(THEME_SRC)
    text = build_prompt("theme", "x", scope="client", folder=client / "common", repo=tmp_path)
    assert f"Weitere Beispiele in {client / 'common'}: spaghetti.py" in text


def test_is_theme_needs_a_real_call_not_just_the_word(tmp_path):
    """Bug: werkstatt.py nennt add_theme_family( nur in Texten und galt deshalb als Theme."""
    from pathlib import Path

    import creme.plugins.faultier as faultier
    import creme.plugins.werkstatt as werkstatt

    assert werkstatt.is_theme(Path(werkstatt.__file__)) is False
    assert werkstatt.is_theme(Path(faultier.__file__)) is True
    only_text = tmp_path / "doku.py"
    only_text.write_text('HILFE = "Themes mit plugin.add_theme_family(...) anlegen"\n', encoding="utf-8")
    assert werkstatt.is_theme(only_text) is False
    single = tmp_path / "einzeln.py"
    single.write_text("from creme.api import Plugin\nplugin = Plugin('x', 'X')\nplugin.add_theme(spec)\n",
                      encoding="utf-8")
    assert werkstatt.is_theme(single) is True
    broken = tmp_path / "kaputt.py"
    broken.write_text("plugin.add_theme_family(\n", encoding="utf-8")  # Syntaxfehler → Textsuche
    assert werkstatt.is_theme(broken) is True
    package = tmp_path / "paket"
    package.mkdir()
    (package / "__init__.py").write_text("from .themes import *\n", encoding="utf-8")
    (package / "themes.py").write_text("plugin.add_theme_family('p', 'P', dark=d, light=l)\n", encoding="utf-8")
    assert werkstatt.is_theme(package) is True
