import json

import pytest

from creme.api import Plugin, Setting
from creme.config import Config, load_config
from creme.registry import discover
from creme.settings import SettingsStore


def test_setting_parse_kinds(tmp_path):
    assert Setting("n", "N", kind="int").parse("5") == 5
    assert Setting("f", "F", kind="float").parse("1,5") == 1.5
    assert Setting("l", "L", kind="list").parse(" a \n\n b ") == ["a", "b"]
    assert Setting("l", "L", kind="list").parse(["x", " "]) == ["x"]
    assert Setting("b", "B", kind="bool").parse(1) is True
    assert Setting("p", "P", kind="path").parse(f'"{tmp_path}"') == str(tmp_path)
    assert Setting("s", "S").parse("  ") is None
    assert Setting("l", "L", kind="list").to_text(["a", "b"]) == "a\nb"


@pytest.mark.parametrize("setting,raw,message", [
    (Setting("s", "S", required=True), "", "erforderlich"),
    (Setting("l", "L", kind="list", required=True), "\n", "mindestens einen"),
    (Setting("n", "N", kind="int"), "x", "ganze Zahl"),
    (Setting("f", "F", kind="float"), "x", "Zahl"),
    (Setting("p", "P", kind="path", must_exist=True), "Z:/gibt/es/nicht/42", "existiert nicht"),
    (Setting("v", "V", validate=lambda v: "zu kurz" if len(v) < 3 else None), "ab", "zu kurz"),
])
def test_setting_parse_errors(setting, raw, message):
    with pytest.raises(ValueError, match=message):
        setting.parse(raw)


def test_store_roundtrip_and_corruption(tmp_path):
    file = tmp_path / "settings.json"
    store = SettingsStore(file)
    assert store.get("x") is None
    store.set("x", {"a": 1, "l": ["ä"]})
    assert SettingsStore(file).get("x") == {"a": 1, "l": ["ä"]}
    file.write_text("{kaputt", encoding="utf-8")
    broken = SettingsStore(file)
    assert broken.error and broken.get("x") is None
    assert (tmp_path / "settings.json.bak").exists()


def test_needs_setup():
    p = Plugin("p", "P", "d", settings=[Setting("path", "Pfad", required=True, default="x"),
                                        Setting("opt", "Opt")])
    assert p.needs_setup(None, {"path": "x"})          # nie gespeichert → Erstkonfiguration
    assert not p.needs_setup({"path": "x"}, {"path": "x"})
    assert p.needs_setup({"path": ""}, {"path": ""})   # Pflichtwert geleert
    assert not Plugin("q", "Q", "d", settings=[Setting("opt", "Opt")]).needs_setup(None, {})


def test_effective_config_priority(creme_home, configure, sample_plugins):
    (creme_home / "config.toml").write_text(
        '[plugins.obsidian]\ndefault_commit_message = "aus toml"\nnetwork_timeout = 5\n', encoding="utf-8")
    configure("obsidian", default_commit_message="aus settings")
    reg = discover(load_config())
    cfg = reg.plugins["obsidian"].config
    assert cfg["default_commit_message"] == "aus settings"   # settings.json > config.toml
    assert cfg["network_timeout"] == 5                        # config.toml > Default
    assert cfg["conflict_files"]                               # Default


def test_update_settings_persists_known_keys_only(creme_home, sample_plugins):
    reg = discover(Config())
    assert reg.needs_setup("obsidian")
    reg.update_settings("obsidian", {"repo_path": "C:/x", "conflict_files": ["a"],
                                     "default_commit_message": "m", "fremd": 1})
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))["obsidian"]
    assert "fremd" not in saved and saved["repo_path"] == "C:/x"
    assert reg.plugins["obsidian"].config["conflict_files"] == ["a"]
    assert not reg.needs_setup("obsidian")
    assert not reg.needs_setup("system")  # keine Pflichtfelder → keine Erstkonfiguration


def test_broken_settings_file_reported(creme_home):
    (creme_home / "settings.json").write_text("[]", encoding="utf-8")
    reg = discover(Config())
    assert any(e.source == "settings.json" for e in reg.errors)


def test_user_guide_installed_and_respected(creme_home):
    from creme import paths
    guide = creme_home / "plugins" / "AGENTS.md"
    assert guide.read_text(encoding="utf-8").startswith(paths.GUIDE_MARKER)
    guide.write_text("<!-- creme-guide v0 -->\nalt", encoding="utf-8")
    paths.install_user_guide()
    assert "Rahmenbedingungen" in guide.read_text(encoding="utf-8")   # veraltet → ersetzt
    guide.write_text("meine eigenen Notizen", encoding="utf-8")
    paths.install_user_guide()
    assert guide.read_text(encoding="utf-8") == "meine eigenen Notizen"  # vom Nutzer → bleibt


def test_user_guide_updated_in_collections_but_never_created(creme_home):
    from creme import paths
    managed, own, empty = (creme_home / "plugins" / n for n in ("common", "privat", "leer"))
    for folder in (managed, own, empty):
        folder.mkdir()
    (managed / "AGENTS.md").write_text("<!-- creme-guide v0 -->\nalt", encoding="utf-8")
    (own / "AGENTS.md").write_text("eigene Notizen", encoding="utf-8")
    paths.install_user_guide()
    assert (managed / "AGENTS.md").read_text(encoding="utf-8").startswith(paths.GUIDE_MARKER)
    assert (own / "AGENTS.md").read_text(encoding="utf-8") == "eigene Notizen"
    assert not (empty / "AGENTS.md").exists()


def test_user_guide_left_alone_in_git_collections(creme_home):
    """Eine Sammlung mit eigenem Git-Repo pflegt ihre AGENTS.md selbst. Würde cremetui sie
    überschreiben, wäre das Repo „geändert“ und `git pull` im Plugin-Update bräche ab."""
    from creme import paths
    repo = creme_home / "plugins" / "common"
    (repo / ".git").mkdir(parents=True)
    old = "<!-- creme-guide v0 -->\nalt"
    (repo / "AGENTS.md").write_text(old, encoding="utf-8")
    paths.install_user_guide()
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == old
