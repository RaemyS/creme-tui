"""Sprachen: Vollständigkeit des deutschen Sprachpakets, Umschalten, Übersetzung von Plugins, Oberfläche auf Englisch."""

import ast
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from creme import i18n
from creme.api import Mascot, Param, Plugin, Setting, Special
from creme.testing import _placeholders, check_plugin, missing_translations, run_command

SOURCE = Path(i18n.__file__).parent
CORE_FILES = [p for p in SOURCE.rglob("*.py") if p.parent.name != "plugins"]


def _core_texts() -> set[str]:
    """Alle wörtlichen Texte aus ``tr(…)``, ``trn(…)`` und dem Achievement-Katalog."""
    found = set()
    for file in CORE_FILES:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("tr", "trn"):
                for arg in node.args[:2 if node.func.id == "trn" else 1]:
                    if isinstance(arg, ast.Constant):
                        found.add(arg.value)
                    elif not isinstance(arg, (ast.Name, ast.IfExp)):
                        raise AssertionError(f"{file.name}:{node.lineno}: tr() braucht einen festen Text (kein f-String)")
    return found


def _achievement_texts() -> set[str]:
    code = ("import json; from creme.achievements.catalog import CATALOG;"
            "print(json.dumps([t for a in CATALOG for t in (a.title, a.text, a.tip)]))")
    out = subprocess.run([sys.executable, "-c", code], env={**os.environ, "CREME_LANGUAGE": "en"},
                         capture_output=True, text=True, check=True).stdout
    return set(json.loads(out))


def test_german_pack_is_complete_and_has_no_leftovers():
    german = i18n.load_catalog(i18n.FOLDER, "de")
    texts = _core_texts() | _achievement_texts()
    assert sorted(texts - set(german)) == []
    assert sorted(set(german) - texts - {i18n.NAME_KEY}) == []


@pytest.mark.parametrize("folder", [i18n.FOLDER, *sorted((SOURCE / "plugins" / "locales").iterdir())],
                         ids=lambda p: p.name)
def test_translations_keep_placeholders_and_swiss_spelling(folder):
    for text, german in i18n.load_catalog(folder, "de").items():
        assert "ß" not in german.replace("statt ß", ""), german
        if _placeholders(text):
            assert _placeholders(german) == _placeholders(text), text


def test_source_texts_are_english():
    texts = _core_texts() | _achievement_texts()
    for folder in (SOURCE / "plugins" / "locales").iterdir():
        texts |= set(i18n.load_catalog(folder, "de"))
    assert [t for t in texts if re.search(r"[äöüÄÖÜß„]", t)] == []


@pytest.mark.parametrize("name", ["faultier", "system", "werkstatt"])
def test_builtin_plugins_are_fully_translated(name):
    plugin = importlib.import_module(f"creme.plugins.{name}").plugin
    german = plugin.catalog("de")
    assert missing_translations(plugin, "de") == []
    source = (SOURCE / "plugins" / f"{name}.py").read_text(encoding="utf-8")
    used = {*plugin.fixed_texts(), *(n.value for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Constant))}
    assert sorted(set(german) - used) == []


# --------------------------------------------------------------------------- Sprache bestimmen


@pytest.fixture
def language(monkeypatch):
    """Setzt die Sprache wie beim Start: ohne CREME_LANGUAGE, neu bestimmt. Danach wieder Deutsch."""
    monkeypatch.delenv("CREME_LANGUAGE")
    i18n.use(None)
    yield i18n.use
    i18n.use("de")


def test_english_is_the_default(language, configure):
    assert i18n.language() == "en" and i18n.tr("Appearance") == "Appearance"
    configure("creme", language="de"); language(None)
    assert i18n.language() == "de" and i18n.tr("Appearance") == "Darstellung"
    for unknown in ("xx", "../de", 5):
        configure("creme", language=unknown); language(None)
        assert i18n.language() == "en"


def test_broken_settings_or_pack_fall_back_to_english(language, creme_home, tmp_path):
    (creme_home / "settings.json").write_text("{kaputt", encoding="utf-8")
    assert i18n.language() == "en"
    (tmp_path / "de.json").write_text("[1]", encoding="utf-8")
    assert i18n.load_catalog(tmp_path, "de") == {} == i18n.load_catalog(tmp_path, "fr")


def test_languages_and_plural():
    assert i18n.languages() == [("en", "English"), ("de", "Deutsch")]
    assert i18n.trn("{n} command", "{n} commands", 1) == "1 Befehl"
    assert i18n.trn("{n} command", "{n} commands", 0) == "0 Befehle"


def test_wrong_placeholder_in_translation_shows_english():
    assert i18n.fill("Hi {name}", "Hallo {nam}", {"name": "Ada"}) == "Hi Ada"
    assert i18n.fill("Hi {name}", "Hallo {name", {"name": "Ada"}) == "Hi Ada"


# --------------------------------------------------------------------------- Plugins


def _plugin(translations=None, **kwargs):
    p = Plugin("hello", "Hello", "Says hello.", translations=translations,
               settings=[Setting("tone", "Tone", kind="choice", choices=[("a", "Formal")], group="Style")], **kwargs)

    @p.command("greet", "Greet", "Prints a greeting.", confirm="Really?",
               params=[Param("name", "Name", placeholder="Who?")])
    async def greet(ctx):
        ctx.info(plugin_t(p, ctx))
    return p


def plugin_t(p, ctx):
    return p.t("Hi {name}", name=ctx.params["name"]) + " " + ctx.t("Bye")


GERMAN = {"Hello": "Hallo", "Says hello.": "Sagt hallo.", "Tone": "Ton", "Formal": "Förmlich", "Style": "Stil",
          "Greet": "Grüssen", "Prints a greeting.": "Gibt einen Gruss aus.", "Really?": "Wirklich?",
          "Who?": "Wer?", "Name": "Name", "Hi {name}": "Hoi {name}", "Bye": "Tschüss"}


@pytest.mark.parametrize("as_folder", [False, True])
async def test_plugin_texts_are_translated(as_folder, tmp_path):
    (tmp_path / "de.json").write_text(json.dumps(GERMAN), encoding="utf-8")
    p = _plugin(tmp_path if as_folder else {"de": GERMAN})
    result = await run_command(p, "greet", {"name": "Ada"})
    assert result.output == "Hoi Ada Tschüss"
    p.localize()  # zweites Mal ohne Wirkung
    cmd, setting = p.commands[0], p.settings[0]
    assert (p.name, p.description, cmd.title, cmd.confirm) == ("Hallo", "Sagt hallo.", "Grüssen", "Wirklich?")
    assert (cmd.params[0].placeholder, setting.label, setting.group) == ("Wer?", "Ton", "Stil")
    assert setting.resolve_choices() == [("a", "Förmlich")]
    assert check_plugin(p) == [] == missing_translations(p, "de")


async def test_plugin_without_pack_keeps_its_texts():
    p = _plugin()
    assert (await run_command(p, "greet", {"name": "Ada"})).output == "Hi Ada Bye"
    assert p.name == "Hello"
    assert "Hello" in missing_translations(p, "de") and "Bye" in missing_translations(p, "de")


def test_theme_and_mascot_texts_are_translated():
    from textual.theme import Theme
    p = Plugin("lake", "Lake", translations={"de": {"Lake": "See", "Splash!": "Platsch!", "Calm.": "Ruhig.",
                                                    "Deep.": "Tief.", "You are a fish.": "Du bist ein Fisch."}})
    mascot = Mascot({"idle": ["x"]}, quips={"idle": ["Calm."]}, frame_quips={"idle": {0: "Deep."}},
                    special=Special(["y"], quip="Splash!"), persona="You are a fish.")
    p.add_theme_family("lake", "Lake", dark=Theme("lake", "#fff", dark=True), light=Theme("lake-l", "#000", dark=False),
                       dark_description="Deep.", mascot=mascot)
    p.localize()
    assert [t.label for t in p.themes] == ["See (dunkel)", "See (hell)"]
    assert p.themes[0].family_label == "See" and p.themes[0].description == "Tief."
    assert mascot.quips == {"idle": ["Ruhig."]} and mascot.frame_quips == {"idle": {0: "Tief."}}
    assert mascot.special.quip == "Platsch!" and mascot.persona == "Du bist ein Fisch."


def test_checker_reports_bad_language_packs(tmp_path):
    assert any("andere Platzhalter" in m for m in check_plugin(_plugin({"de": {"Hi {name}": "Hoi {x}"}})))
    assert any("leer oder unlesbar" in m for m in check_plugin(_plugin({"de": {}})))
    assert any("keine Sprachpakete" in m for m in check_plugin(_plugin(tmp_path)))
    assert any("core muss" in m for m in check_plugin(_plugin(core="zwei")))


# --------------------------------------------------------------------------- Oberfläche


async def test_changing_the_language_offers_a_restart(make_app, creme_home):
    from creme import updater
    from creme.ui.dialogs import ConfirmDialog
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        app.action_appearance(); await pilot.pause(0.4)
        list(app.screen.query("#s-language RadioButton"))[0].value = True  # English
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("j"); await pilot.pause(0.3)
    assert app.return_code == updater.RESTART_CODE
    assert json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))["creme"]["language"] == "en"


async def test_same_language_needs_no_restart(make_app):
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        app.action_appearance(); await pilot.pause(0.4)
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
        assert len(app.screen_stack) == 1


ENGLISH_TOUR = r'''
import asyncio, re
from creme import i18n
from creme.app import CremeApp
from creme.config import Config
from creme.testing import check_registry

async def main():
    app = CremeApp(config=Config({"animations": False, "update": {"check": False}}))
    assert i18n.language() == "en" and check_registry(app.registry) == []
    shown = []
    def look():
        for screen in app.screen_stack:
            for widget in screen.query("*"):
                for strip in widget.render_lines(widget.region.reset_offset):
                    shown.append(strip.text)
                shown.append(str(getattr(widget, "border_title", None) or ""))
    async with app.run_test(size=(150, 50)) as pilot:
        await pilot.pause(0.3); look()  # Startbildschirm
        await pilot.press("escape"); await pilot.pause(0.3); look()
        for action in (app.action_help, app.action_appearance,
                       lambda: app._settings_flow("creme.ai"), lambda: app._settings_flow("creme.agents"),
                       lambda: app._settings_flow("creme.notifications")):
            action(); await pilot.pause(0.5); look()
            await pilot.press("escape"); await pilot.pause(0.2)
            if len(app.screen_stack) > 1: app.pop_screen(); await pilot.pause(0.1)
        for tab in app.screen.query("Tab"):
            await pilot.click(tab); await pilot.pause(0.2); look()
        app.screen.query_one("#commands").select_command("system.check-updates")
    text = "\n".join(shown)
    assert "Check for updates" in text and "Workshop" in text and "Achievements" in text
    left = sorted({l.strip() for l in shown if re.search(r"[äöüÄÖÜ]|\b(und|nicht|oder|Befehle?|BEFEHLE|Fehler|FEHLER|Einstellungen|KI|aus|AUS)\b", l)})
    print("\n".join(left))
asyncio.run(main())
'''


def test_ui_in_english_shows_no_german(creme_home):
    """Eigener Prozess: Viele Texte entstehen beim Import, die übrigen Tests laufen auf Deutsch."""
    env = {k: v for k, v in os.environ.items() if k != "CREME_LANGUAGE"}
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", ENGLISH_TOUR], env=env, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stderr[-3000:]
    assert result.stdout.strip() == ""
