"""Obsidian-Plugin gegen echte Git-Repos (temporär: Bare-Remote + zwei Klone)."""

import shutil
from pathlib import Path

import pytest

from conftest import git
from creme.plugins.obsidian import DEFAULT_CONFLICT_FILES, plugin
from creme.testing import run_command

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt")
WS = Path(".obsidian/workspace.json")


async def run(cmd_id, repo, params=None, **settings):
    return await run_command(plugin, cmd_id, params, {"repo_path": str(repo), **settings})


def setting(key):
    return next(s for s in plugin.settings if s.key == key)


# ---- Einstellungen


def test_settings_schema():
    assert setting("repo_path").required and setting("conflict_files").required
    assert setting("conflict_files").default == DEFAULT_CONFLICT_FILES


def test_repo_path_validation(tmp_path, repos):
    with pytest.raises(ValueError, match="existiert nicht"):
        setting("repo_path").parse(str(tmp_path / "fehlt"))
    with pytest.raises(ValueError, match="kein Git-Repository"):
        setting("repo_path").parse(str(tmp_path))
    assert setting("repo_path").parse(str(repos[0])) == str(repos[0])


def test_conflict_files_validation():
    with pytest.raises(ValueError, match="relativ"):
        setting("conflict_files").parse("C:/abs/datei.json\n../raus.json")
    assert setting("conflict_files").parse(".obsidian/a.json\n") == [".obsidian/a.json"]


def test_timeout_validation():
    with pytest.raises(ValueError, match="grösser als 0"):
        setting("network_timeout").parse("0")


# ---- Befehle


async def test_missing_repo(tmp_path):
    res = await run("pull", tmp_path / "nope")
    assert res.status == "error" and "Pfad nicht gefunden" in res.message


async def test_not_a_repo(tmp_path):
    res = await run("status", tmp_path)
    assert res.status == "error" and "Kein Git-Repository" in res.message


async def test_push_then_pull(repos):
    a, b = repos
    (a / "new.md").write_text("x\n")
    res = await run("push", a, {"message": "von test"})
    assert res.ok, res.output
    assert "von test" in git(a, "log", "-1", "--format=%s").stdout
    res = await run("pull", b)
    assert res.ok and (b / "new.md").exists()


async def test_push_uses_default_message(repos):
    a, _ = repos
    (a / "x.md").write_text("x\n")
    res = await run("push", a, {"message": None}, default_commit_message="standard msg")
    assert res.ok and "standard msg" in git(a, "log", "-1", "--format=%s").stdout


async def test_push_without_changes(repos):
    res = await run("push", repos[0], {"message": None})
    assert res.ok and "nichts zu committen" in res.output


async def test_push_rejected_gives_hint(repos):
    a, b = repos
    (b / "b.md").write_text("b\n"); git(b, "add", "."); git(b, "commit", "-qm", "b"); git(b, "push", "-q")
    (a / "a.md").write_text("a\n")
    res = await run("push", a, {"message": "a"})
    assert res.status == "error" and "abgelehnt" in res.message and res.has("info", "Notes holen")


async def test_pull_blocked_by_local_change_then_fix(repos):
    a, b = repos
    (b / WS).write_text('{"b":1}\n'); git(b, "commit", "-qam", "b"); git(b, "push", "-q")
    (a / WS).write_text('{"lokal":1}\n')
    res = await run("pull", a)
    assert res.status == "error" and "blockieren" in res.message
    res = await run("fix", a)
    assert res.ok, res.output
    assert res.has("info", "Lokale Änderung verworfen") and (a / WS).read_text().strip() == '{"b":1}'


async def test_fix_resolves_merge_conflict(repos):
    a, b = repos
    (b / WS).write_text('{"b":1}\n'); git(b, "commit", "-qam", "b"); git(b, "push", "-q")
    (a / WS).write_text('{"a":1}\n'); git(a, "commit", "-qam", "a")
    res = await run("pull", a)
    assert res.status == "error" and "Konflikt" in res.message
    res = await run("pull", a)
    assert res.status == "error" and "Merge ist noch nicht abgeschlossen" in res.message
    res = await run("fix", a)
    assert res.ok, res.output
    assert (a / WS).read_text().strip() == '{"b":1}'


async def test_fix_uses_configured_file_list(repos):
    a, b = repos
    (b / "eigen.json").write_text("b\n"); git(b, "add", "."); git(b, "commit", "-qm", "b"); git(b, "push", "-q")
    (a / "eigen.json").write_text("a\n"); git(a, "add", "."); git(a, "commit", "-qm", "a")
    await run("pull", a)
    res = await run("fix", a, conflict_files=["eigen.json"])
    assert res.ok, res.output
    assert (a / "eigen.json").read_text().strip() == "b"


async def test_fix_refuses_foreign_conflicts(repos):
    a, b = repos
    (b / "note.md").write_text("b\n"); git(b, "commit", "-qam", "b"); git(b, "push", "-q")
    (a / "note.md").write_text("a\n"); git(a, "commit", "-qam", "a")
    await run("pull", a)
    res = await run("fix", a)
    assert res.status == "error" and "manuell" in res.message and res.has("warn", "note.md")


async def test_fix_without_files(repos):
    res = await run("fix", repos[0], conflict_files=[])
    assert res.status == "error" and "Keine Dateien" in res.message


async def test_status(repos):
    a, _ = repos
    (a / "neu.md").write_text("n\n")
    res = await run("status", a)
    assert res.ok and "neu.md" in res.output and "init" in res.output


async def test_open_vault(repos, monkeypatch):
    opened = []
    monkeypatch.setattr("creme.plugins.obsidian.open_path", opened.append)
    res = await run("open", repos[0], vault_name="Mein Vault")
    assert res.ok and opened == ["obsidian://open?vault=Mein%20Vault"]
