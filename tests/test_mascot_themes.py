"""Spaghettimonster, Russells Teekanne und Unsichtbares Einhorn."""

import importlib

import pytest
from textual.content import Content

from creme.api import Mascot
from creme.registry import discover
from creme.config import Config
from creme.testing import check_plugin

THEMES = ["faultier", "spaghetti", "teekanne", "einhorn"]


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


def test_all_four_families_registered():
    reg = discover(Config())
    assert {s.family for s in reg.themes.values()} >= set(THEMES)


def test_pirate_frames_always_say_arrr():
    from creme.plugins import spaghetti
    m = spaghetti.MASCOT
    idle = m.frames["idle"]
    for i in range(len(idle)):
        expected = "Arrr!" if i >= spaghetti.PIRATE_FROM else None
        assert m.quip_for("idle", i) == expected
    assert all(m.quip_for("success", i) == "Arrr!" for i in range(len(m.frames["success"])))
    assert m.quips["success"] == ["Arrr!"]
    # Piratenframes unterscheiden sich sichtbar (Hut, Haken, Holzbein)
    assert idle[spaghetti.PIRATE_FROM] != idle[0]
    assert "#C9CED8" in idle[spaghetti.PIRATE_FROM] and "#A8743F" in idle[spaghetti.PIRATE_FROM]


def test_unicorn_is_mostly_invisible():
    from creme.plugins import einhorn
    pink = einhorn.VISIBLE["P"]
    idle = einhorn.MASCOT.frames["idle"]
    visible = [f for f in idle if pink in f]
    assert 1 <= len(visible) <= 2          # nur eine seltene Sichtbarkeits-Panne
    assert all(pink in f for f in einhorn.MASCOT.frames["success"])
    assert "$panel" in idle[0]             # Schemen passt sich dem Theme an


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


async def test_mascot_view_shows_arrr_in_pirate_frames(make_app):
    from creme.plugins import spaghetti
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("spaghetti"); await pilot.pause()
        view = app.query_one(MascotView)
        view.set_state("idle")
        view._frame = 0; view._draw()
        assert "Arrr!" not in str(view.render())
        view._frame = spaghetti.PIRATE_FROM; view._draw()
        assert "Arrr!" in str(view.render())


def test_teapot_sometimes_answers_418():
    from creme.plugins import teekanne
    m = teekanne.MASCOT
    idle = m.frames["idle"]
    codes = [i for i in range(len(idle)) if m.quip_for("idle", i)]
    assert codes and all(m.quip_for("idle", i) == "HTTP 418: I'm a teapot." for i in codes)
    assert len(codes) < len(idle) / 2       # nur ab und an
    assert codes[0] == teekanne.IDLE_418_FROM
