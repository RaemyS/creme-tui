"""Die Beispiele aus dem README (docs/examples) müssen den Plugin-Vertrag erfüllen und laufen.

Sonst veralten sie still, und wer sie kopiert (oder sein Coding-Agent), startet mit kaputtem Code.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

from creme.testing import check_plugin, run_command

EXAMPLES = Path(__file__).parent.parent / "docs" / "examples"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"readme_example_{name}", EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["dev", "fjord"])
def test_example_fulfils_contract(name):
    assert check_plugin(load(name).plugin) == []


@pytest.fixture
def projects(tmp_path):
    root = tmp_path / "projects"
    (root / "web-shop").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=root / "web-shop", check=True)
    (root / "web-shop" / "todo.txt").write_text("x\n")
    (root / "notes").mkdir()  # kein Git-Repo, erscheint nicht in der Auswahl
    return root


def test_dev_lists_only_git_repos(projects):
    dev = load("dev")
    assert dev.repos({"root": str(projects)}) == [(str(projects / "web-shop"), "web-shop")]


async def test_dev_session_shows_status_and_starts_agent(projects):
    dev = load("dev")
    repo = projects / "web-shop"
    result = await run_command(dev.plugin, "session", {"repo": str(repo), "agent": "claude"},
                               settings={"root": str(projects)}, agents=["claude"])
    assert result.ok, result.message
    assert any("todo.txt" in line.text for line in result.lines)
    assert [(launch.agent_id, launch.cwd) for launch in result.launches] == [("claude", repo)]


async def test_dev_session_missing_repo(projects):
    dev = load("dev")
    result = await run_command(dev.plugin, "session", {"repo": str(projects / "gone"), "agent": "claude"},
                               settings={"root": str(projects)}, agents=["claude"])
    assert result.status == "error"
    assert "gone" in result.message
    assert result.launches == []


def test_dev_validates_project_folder(projects):
    dev = load("dev")
    assert dev.folder_exists(str(projects)) is None
    assert dev.folder_exists(str(projects / "missing")) == "This folder does not exist."


def test_fjord_mascot_has_every_mood():
    assert set(load("fjord").MASCOT.frames) == {"idle", "working", "success", "error", "sleep"}


def test_readme_shows_the_example_as_it_is():
    """Der Code im README ist eine Kopie von docs/examples/dev.py (ohne Docstring): beide gleich halten."""
    code = (EXAMPLES / "dev.py").read_text(encoding="utf-8").split('"""', 2)[2].strip()
    readme = (EXAMPLES.parent.parent / "README.md").read_text(encoding="utf-8")
    assert code in readme
