"""Theme-Regeln (hell + dunkel pro Familie) und Zufalls-Theme."""

import json
import random

import pytest
from textual.theme import Theme

from creme.api import Plugin, Setting, ThemeSpec
from creme.config import Config, load_config
from creme.registry import discover
from creme.testing import check_plugin
from creme.themes import families, pick_random, validate_families


def _theme(name, dark):
    return Theme(name=name, primary="#888888", dark=dark)


def _family(fid, label=None):
    p = Plugin(f"p{fid}", "P", "Theme-Plugin")
    p.add_theme_family(fid, label or fid.title(), dark=_theme(f"{fid}-d", True), light=_theme(f"{fid}-l", False))
    return p.themes


# ---- Familienregel

def test_complete_family_is_valid():
    valid, problems = validate_families(_family("wald"))
    assert problems == [] and {s.variant for s in valid} == {"dark", "light"}


@pytest.mark.parametrize("specs,message", [
    ([ThemeSpec(_theme("solo", True), "Solo")], "keiner Familie"),
    ([ThemeSpec(_theme("d", True), "D", family="nacht")], "es fehlt: hell"),
    ([ThemeSpec(_theme("l", False), "L", family="tag")], "es fehlt: dunkel"),
    ([ThemeSpec(_theme("a", True), "A", family="x"), ThemeSpec(_theme("b", True), "B", family="x"),
      ThemeSpec(_theme("c", False), "C", family="x")], "mehrere Varianten für: dunkel"),
])
def test_incomplete_families_rejected(specs, message):
    valid, problems = validate_families(specs)
    assert valid == [] and any(message in p for p in problems)


def test_add_theme_family_labels_and_validation():
    specs = _family("meer", "Meer")
    assert [s.label for s in specs] == ["Meer (dunkel)", "Meer (hell)"]
    assert all(s.family == "meer" and s.family_label == "Meer" for s in specs)
    with pytest.raises(ValueError):
        Plugin("x", "X", "d").add_theme_family("Ungültig!", "X", dark=_theme("a", True), light=_theme("b", False))


def test_checker_reports_missing_variant():
    p = Plugin("halb", "Halb", "Nur ein dunkles Theme.")
    p.add_theme(ThemeSpec(_theme("halb", True), "Halb", family="halb"))
    assert any("helle und eine dunkle Variante" in m for m in check_plugin(p))


def test_registry_skips_incomplete_theme_but_keeps_commands(creme_home):
    (creme_home / "plugins" / "halb.py").write_text(
        "from textual.theme import Theme\n"
        "from creme.api import Plugin, ThemeSpec\n"
        "plugin = Plugin('halb', 'Halb', 'Theme ohne helle Variante plus Befehl.')\n"
        "plugin.add_theme(ThemeSpec(Theme(name='halb', primary='#123456', dark=True), 'Halb', family='halb'))\n"
        "@plugin.command('c', 'C', 'Ein Befehl, der trotzdem laden muss.')\n"
        "async def c(ctx): ...\n", encoding="utf-8")
    reg = discover(load_config())
    assert "halb.c" in reg.commands and "halb" not in reg.themes
    assert any("es fehlt: hell" in e.message for e in reg.errors)


def test_registry_rejects_family_clash(creme_home):
    (creme_home / "plugins" / "kopie.py").write_text(
        "from textual.theme import Theme\nfrom creme.api import Plugin\n"
        "plugin = Plugin('kopie', 'Kopie', 'Benutzt eine fremde Familien-ID.')\n"
        "plugin.add_theme_family('faultier', 'Fake', dark=Theme(name='fk-d', primary='#111111', dark=True),"
        " light=Theme(name='fk-l', primary='#eeeeee', dark=False))\n", encoding="utf-8")
    reg = discover(load_config())
    assert "fk-d" not in reg.themes and any("bereits" in e.message for e in reg.errors)


def test_all_builtin_themes_come_in_pairs():
    reg = discover(Config())
    by_family = {}
    for spec in reg.themes.values():
        by_family.setdefault(spec.family, set()).add(spec.variant)
    assert by_family and all(v == {"dark", "light"} for v in by_family.values())


# ---- Zufall

def test_pick_random_filters():
    specs = _family("a") + _family("b")
    rng = random.Random(1)
    picks = {pick_random(specs, "dark", rng=rng).name for _ in range(50)}
    assert picks == {"a-d", "b-d"}
    picks = {pick_random(specs, "light", ["a"], rng=rng).name for _ in range(20)}
    assert picks == {"b-l"}
    assert len({pick_random(specs, "both", rng=rng).name for _ in range(200)}) == 4
    assert pick_random(specs, "both", ["a", "b"]) is None


def test_families_listing():
    assert families(_family("zeta", "Zeta") + _family("alpha", "Alpha")) == [("alpha", "Alpha"), ("zeta", "Zeta")]


# ---- Neue Setting-Typen

def test_choice_and_multi_settings():
    choice = Setting("v", "V", kind="choice", choices=[("a", "A"), ("b", "B")])
    assert choice.parse("b") == "b" and choice.parse(None) is None
    with pytest.raises(ValueError, match="ungültige Auswahl"):
        choice.parse("c")
    multi = Setting("m", "M", kind="multi", choices=lambda: [("x", "X"), ("y", "Y")])
    assert multi.parse(["y"]) == ["y"] and multi.parse([]) == []
    with pytest.raises(ValueError, match="unbekannte Auswahl"):
        multi.parse(["z"])
    with pytest.raises(ValueError, match="mindestens eine"):
        Setting("m", "M", kind="multi", required=True, choices=[("x", "X")]).parse([])


def test_checker_requires_choices():
    p = Plugin("c", "C", "Plugin mit kaputter Auswahl.", settings=[Setting("s", "S", kind="choice")])
    p.command("x", "X", "Ein Testbefehl mit Beschreibung.")(_noop)
    assert any("braucht choices" in m for m in check_plugin(p))


async def _noop(ctx):
    ...


# ---- App: Zufall beim Start

def _appearance(creme_home, **values):
    (creme_home / "settings.json").write_text(json.dumps({"creme": values}), encoding="utf-8")


async def test_random_theme_respects_variant(make_app, creme_home):
    _appearance(creme_home, random_theme=True, random_variants="light", random_exclude=[])
    for _ in range(5):
        app = make_app()
        async with app.run_test():
            assert app.current_theme.dark is False


async def test_random_theme_respects_exclusions(make_app, creme_home):
    reg = discover(Config())
    keep = sorted({s.family for s in reg.themes.values()})[0]
    others = [f for f in {s.family for s in reg.themes.values()} if f != keep]
    _appearance(creme_home, random_theme=True, random_variants="both", random_exclude=others)
    for _ in range(5):
        app = make_app()
        async with app.run_test():
            assert app.registry.themes[app.theme].family == keep


async def test_random_theme_all_excluded_falls_back(make_app, creme_home):
    reg = discover(Config())
    _appearance(creme_home, random_theme=True, random_variants="both",
                random_exclude=sorted({s.family for s in reg.themes.values()}))
    app = make_app()
    async with app.run_test():
        assert app.theme == "faultier"  # gespeicherte/Standard-Wahl
        assert app._theme_note and app._theme_note[1] == "warning"


async def test_appearance_dialog_saves(make_app, creme_home):
    from textual.widgets import RadioSet, SelectionList
    from creme.ui.dialogs import SettingsDialog
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        await pilot.press(*"darstellung"); await pilot.pause(0.5)
        await pilot.press("enter"); await pilot.pause(0.4)
        dlg = app.screen
        assert isinstance(dlg, SettingsDialog) and dlg.plugin.id == "creme"
        dlg.query_one("#s-random_theme").value = True
        radios = list(dlg.query_one("#s-random_variants", RadioSet).query("RadioButton"))
        radios[1].value = True                         # „Nur dunkle Varianten“
        dlg.query_one("#s-random_exclude", SelectionList).select("faultier")
        await pilot.press("ctrl+s"); await pilot.pause(0.3)
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))["creme"]
    assert saved == {"random_theme": True, "random_variants": "dark", "random_exclude": ["faultier"],
                     "achievements": True, "language": "de", "animations": True, "splash": True,
                     "update_check": True}


async def test_appearance_defaults_button(make_app, creme_home):
    from textual.widgets import SelectionList
    _appearance(creme_home, random_theme=True, random_variants="dark", random_exclude=["faultier"])
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        app.action_appearance(); await pilot.pause(0.4)
        await pilot.click("#defaults"); await pilot.pause(0.2)
        dlg = app.screen
        assert dlg.query_one("#s-random_theme").value is False
        assert list(dlg.query_one("#s-random_exclude", SelectionList).selected) == []
        assert dlg.collect()["random_variants"] == "both"


def test_checker_reports_low_contrast():
    p = Plugin("grau", "Grau", "Theme mit schlechtem Kontrast.")
    p.add_theme_family("grau", "Grau",
                       dark=Theme(name="g-d", primary="#888888", foreground="#555555", background="#444444", dark=True),
                       light=Theme(name="g-l", primary="#888888", foreground="#111111", background="#ffffff", dark=False))
    problems = check_plugin(p)
    assert any("g-d" in m and "Kontrast" in m for m in problems)
    assert not any("g-l" in m and "Kontrast" in m for m in problems)
