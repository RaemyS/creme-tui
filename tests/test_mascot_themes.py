"""Maskottchen im Kern: Faultier (eingebaut), Spezialauftritte, frame_quips, Prüfregeln.

Die übrigen Themes und ihre Tests liegen im Repo creme-tui-plugins-common.
"""

import importlib

import pytest
from textual.content import Content

from creme.api import Mascot
from creme.testing import check_plugin

THEMES = ["faultier"]


@pytest.mark.parametrize("module", THEMES)
def test_mascot_frames_have_uniform_size(module):
    mascot = importlib.import_module(f"creme.plugins.{module}").MASCOT
    sizes = set()
    for state, frames in mascot.frames.items():
        assert frames, state
        for f in frames:
            lines = Content.from_markup(f).plain.split("\n")
            sizes.add((len(lines), max(len(l) for l in lines)))
    assert sizes == {(11, 24)}


@pytest.mark.parametrize("module", THEMES)
def test_theme_plugin_contract_and_family(module):
    plugin = importlib.import_module(f"creme.plugins.{module}").plugin
    assert check_plugin(plugin) == []
    assert sorted(s.variant for s in plugin.themes) == ["dark", "light"]
    assert len({s.family for s in plugin.themes}) == 1


@pytest.mark.parametrize("module,quip", [("faultier", "Mojito")])
def test_every_mascot_has_a_rare_special(module, quip):
    mascot = importlib.import_module(f"creme.plugins.{module}").MASCOT
    special = mascot.special
    assert special and special.frames and quip in special.quip
    assert 0 < special.chance <= 0.1                     # selten → Überraschung
    # Der Spezialauftritt steckt NICHT in den normalen Animationen
    normal = {f for frames in mascot.frames.values() for f in frames}
    assert not normal & set(special.frames)
    assert mascot.quip_for("special", 0) == special.quip


def test_special_details():
    from creme.plugins import faultier
    assert all(faultier.PALETTE["S"] in f for f in faultier.MASCOT.special.frames)  # Strohhalm


def test_frame_quips_api():
    m = Mascot(frames={"idle": ["a", "b"]}, quips={"idle": ["x"]}, frame_quips={"idle": {1: "B!"}})
    assert m.quip_for("idle", 0) is None and m.quip_for("idle", 1) == "B!" and m.quip_for("idle", 3) == "B!"
    assert m.quip_for("working", 1) == "B!"  # fällt auf idle zurück


def test_checker_flags_bad_frame_quips():
    from textual.theme import Theme
    from creme.api import Plugin
    p = Plugin("q", "Q", "Theme mit kaputten frame_quips.")
    bad = Mascot(frames={"idle": ["x"]}, frame_quips={"idle": {5: "?"}, "nope": {0: "?"}})
    p.add_theme_family("q", "Q", dark=Theme(name="q-d", primary="#888888", dark=True),
                       light=Theme(name="q-l", primary="#888888", dark=False), mascot=bad)
    problems = check_plugin(p)
    assert any("fehlende Frames [5]" in m for m in problems)
    assert any("'nope'" in m for m in problems)


def test_checker_requires_special():
    from textual.theme import Theme
    from creme.api import Plugin, Special
    p = Plugin("ohne", "Ohne", "Theme ohne Spezialauftritt.")
    p.add_theme_family("ohne", "Ohne", dark=Theme(name="o-d", primary="#888888", dark=True),
                       light=Theme(name="o-l", primary="#888888", dark=False),
                       mascot=Mascot(frames={"idle": ["x"]}))
    assert any("Spezialauftritt" in m for m in check_plugin(p))
    p.themes[0].mascot.special = Special(["a\nb"], chance=0.9)
    problems = check_plugin(p)
    assert any("selten" in m for m in problems) and any("anders hoch" in m for m in problems)


async def test_mascot_view_plays_special_and_returns(make_app):
    from creme.plugins import faultier
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("faultier"); await pilot.pause()
        view = app.query_one(MascotView)
        assert "Mojito" not in str(view.render())
        assert view.play_special()
        assert view.state == "special" and "Mojito" in str(view.render())
        special = faultier.MASCOT.special
        for _ in range(len(special.frames) * special.repeats):
            view._next_frame()
        assert view.state == "idle" and "Mojito" not in str(view.render())
        view.set_state("working")
        assert not view.play_special()                    # nie mitten in der Arbeit


async def test_special_triggers_rarely_after_idle_cycle(make_app, monkeypatch):
    from creme.ui import widgets
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("faultier"); await pilot.pause()
        view = app.query_one(MascotView)
        idle_len = len(view.mascot.frames_for("idle"))
        monkeypatch.setattr(widgets.random, "random", lambda: 0.99)  # Pech: kein Spezialauftritt
        for _ in range(idle_len):
            view._next_frame()
        assert view.state == "idle"
        monkeypatch.setattr(widgets.random, "random", lambda: 0.0)   # Glück
        for _ in range(idle_len - 1):
            view._next_frame()
            assert view.state == "idle"                    # nur am Ende eines Durchlaufs
        view._next_frame()
        assert view.state == "special" and "Mojito" in str(view.render())
