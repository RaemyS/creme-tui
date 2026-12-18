"""Obsidian-Plugin gegen echte Git-Repos (temporär: Bare-Remote + zwei Klone)."""

import shutil
from pathlib import Path

import pytest

from conftest import git
from creme.plugins.obsidian import (
    AUTH_FAILED, DEFAULT_CONFLICT_FILES, MERGE_CONFLICT, PUSH_REJECTED, UP_TO_DATE, WOULD_OVERWRITE,
    git_says, plugin,
)
from creme.testing import run_command

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt")
WS = Path(".obsidian/workspace.json")


async def run(cmd_id, repo, params=None, **settings):
    return await run_command(plugin, cmd_id, params, {"repo_path": str(repo), **settings})


def setting(key):
    return next(s for s in plugin.settings if s.key == key)


@pytest.fixture(params=["en", "de"])
def git_lang(request, monkeypatch):
    """Git-Meldungen auf Englisch bzw. Deutsch (fremde Rechner können beides eingestellt haben).

    Fehlt die deutsche Übersetzung von Git, antwortet Git englisch: Der Test bleibt gültig.
    """
    if request.param == "de":
        monkeypatch.setenv("LC_ALL", "de_CH.UTF-8")
        monkeypatch.setenv("LANGUAGE", "de")
    else:
        monkeypatch.setenv("LC_ALL", "C")
        monkeypatch.setenv("LANGUAGE", "en")
    return request.param


# Echte Git-Ausgaben (Git 2.43) in beiden Sprachen
GIT_TEXTS = [
    (UP_TO_DATE, "Already up to date."),
    (UP_TO_DATE, "Bereits aktuell."),
    (WOULD_OVERWRITE, "error: Your local changes to the following files would be overwritten by merge:"),
    (WOULD_OVERWRITE, "error: Ihre lokalen Änderungen in den folgenden Dateien würden durch den Merge\n"
                      "überschrieben werden:"),
    (MERGE_CONFLICT, "CONFLICT (content): Merge conflict in f"),
    (MERGE_CONFLICT, "KONFLIKT (Inhalt): Merge-Konflikt in f"),
    (MERGE_CONFLICT, "error: Pulling is not possible because you have unmerged files."),
    (MERGE_CONFLICT, "error: Pullen ist nicht möglich, weil Sie nicht zusammengeführte Dateien haben."),
    (AUTH_FAILED, "fatal: Authentication failed for 'https://example.com/x.git/'"),
    (AUTH_FAILED, "fatal: Authentifizierung fehlgeschlagen für 'https://example.com/x.git/'"),
    (AUTH_FAILED, "fatal: could not read Username for 'https://example.com': terminal prompts disabled"),
    (PUSH_REJECTED, " ! [rejected]        main -> main (non-fast-forward)"),
    (PUSH_REJECTED, " ! [rejected]        main -> main (fetch first)"),
]


@pytest.mark.parametrize(("markers", "text"), GIT_TEXTS)
def test_git_messages_in_both_languages(markers, text):
    assert git_says(text, markers)
    others = [m for m in (UP_TO_DATE, WOULD_OVERWRITE, MERGE_CONFLICT, AUTH_FAILED, PUSH_REJECTED)
              if m is not markers]
    assert not any(git_says(text, m) for m in others), "Meldung wird mehrdeutig erkannt"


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


async def test_push_then_pull(repos, git_lang):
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


async def test_push_rejected_gives_hint(repos, git_lang):
    a, b = repos
    (b / "b.md").write_text("b\n"); git(b, "add", "."); git(b, "commit", "-qm", "b"); git(b, "push", "-q")
    (a / "a.md").write_text("a\n")
    res = await run("push", a, {"message": "a"})
    assert res.status == "error" and "abgelehnt" in res.message and res.has("info", "Notes holen")


async def test_pull_blocked_by_local_change_then_fix(repos, git_lang):
    a, b = repos
    (b / WS).write_text('{"b":1}\n'); git(b, "commit", "-qam", "b"); git(b, "push", "-q")
    (a / WS).write_text('{"lokal":1}\n')
    res = await run("pull", a)
    assert res.status == "error" and "blockieren" in res.message
    res = await run("fix", a)
    assert res.ok, res.output
    assert res.has("info", "Lokale Änderung verworfen") and (a / WS).read_text().strip() == '{"b":1}'


async def test_fix_resolves_merge_conflict(repos, git_lang):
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
