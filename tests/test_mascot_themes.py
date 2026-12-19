"""Spaghettimonster, Russells Teekanne und Unsichtbares Einhorn."""

import importlib

import pytest
from textual.content import Content

from creme.api import Mascot
from creme.registry import discover
from creme.config import Config
from creme.testing import check_plugin

THEMES = ["faultier", "spaghetti", "teekanne", "einhorn", "island", "australien", "neuseeland", "thisisfine",
          "schottland", "lappland", "malediven", "norwegen", "palast"]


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


@pytest.mark.parametrize("module,quip", [
    ("faultier", "Mojito"), ("spaghetti", "Arrr!"), ("teekanne", "HTTP 418"), ("einhorn", "Regenbogen"),
    ("island", "Strokkur"), ("australien", "Nazis"), ("neuseeland", "Frucht"),
    ("thisisfine", "okay"), ("schottland", "Sonnenbrand"), ("lappland", "kalt"),
    ("malediven", "ausgespuckt"), ("norwegen", "Knochen"), ("palast", "PEW PEW"),
])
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
    from creme.plugins import einhorn, faultier, spaghetti, teekanne
    pirate = spaghetti.MASCOT.special.frames[0]
    assert "#C9CED8" in pirate and "#A8743F" in pirate   # Hakenhand und Holzbein
    assert spaghetti.MASCOT.special.quip == "Arrr!"
    assert "Arrr!" not in str(spaghetti.MASCOT.quips)    # nur im Piratenmodus
    assert all(faultier.PALETTE["S"] in f for f in faultier.MASCOT.special.frames)  # Strohhalm
    assert any(einhorn.RAINBOW["1"] in f for f in einhorn.MASCOT.special.frames)
    assert teekanne.MASCOT.special.quip == "HTTP 418: I'm a teapot."


def test_unicorn_is_mostly_invisible():
    from creme.plugins import einhorn
    pink = einhorn.VISIBLE["P"]
    assert not any(pink in f for f in einhorn.MASCOT.frames["idle"])  # sichtbar nur im Spezialfall
    assert all(pink in f for f in einhorn.MASCOT.frames["success"])
    assert all(pink in f for f in einhorn.MASCOT.special.frames)
    assert "$panel" in einhorn.MASCOT.frames["idle"][0]   # Schemen passt sich dem Theme an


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
    from creme.plugins import spaghetti
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("spaghetti"); await pilot.pause()
        view = app.query_one(MascotView)
        assert "Arrr!" not in str(view.render())
        assert view.play_special()
        assert view.state == "special" and "Arrr!" in str(view.render())
        special = spaghetti.MASCOT.special
        for _ in range(len(special.frames) * special.repeats):
            view._next_frame()
        assert view.state == "idle" and "Arrr!" not in str(view.render())
        view.set_state("working")
        assert not view.play_special()                    # nie mitten in der Arbeit


async def test_special_triggers_rarely_after_idle_cycle(make_app, monkeypatch):
    from creme.ui import widgets
    from creme.ui.widgets import MascotView
    app = make_app()
    async with app.run_test(size=(110, 40)) as pilot:
        app.apply_theme("teekanne"); await pilot.pause()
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
        assert view.state == "special" and "418" in str(view.render())


def test_puffin_is_launched_out_of_the_picture():
    from creme.plugins import island
    frames = island.MASCOT.special.frames
    beak = island.PALETTE["B"]
    water = island.PALETTE["A"]
    assert beak in frames[0]                                  # steht zuerst auf dem Felsen
    assert any(water in f and beak in f for f in frames)      # Geysir hebt ihn an
    gone = [f for f in frames if beak not in f]
    assert gone and any(water in f for f in gone)             # weg – nur noch Wasser
    assert island.PALETTE["q"] in frames[-1]                  # zum Schluss schwebt eine Feder


def test_kangaroo_boxes_the_nazi_out_of_the_picture():
    from creme.plugins import australien
    frames = australien.MASCOT.special.frames
    glove, shirt = australien.PALETTE["G"], australien.PALETTE["u"]
    assert glove not in frames[0] and shirt in frames[0]       # Nazi marschiert ein, noch ohne Handschuhe
    assert any(glove in f and shirt in f for f in frames)      # Handschuhe an, Gegner noch da
    assert shirt not in frames[-1] and glove in frames[-1]     # weggeboxt
    assert not any(glove in f for fs in australien.MASCOT.frames.values() for f in fs)


def test_kiwi_turns_into_a_sliced_fruit_and_back():
    from creme.plugins import neuseeland
    frames = neuseeland.MASCOT.special.frames
    beak, flesh, seed = (neuseeland.PALETTE[k] for k in "YGk")
    assert beak in frames[0] and beak in frames[-1]            # Vogel am Anfang und am Ende
    sliced = [f for f in frames if flesh in f]
    assert sliced and all(beak not in f and seed in f for f in sliced)
    assert not any(flesh in f for fs in neuseeland.MASCOT.frames.values() for f in fs)


def test_dog_burns_down_to_a_pile_of_ash_with_eyes():
    from creme.plugins import thisisfine
    frames = thisisfine.MASCOT.special.frames
    fur, ash, white = (thisisfine.PALETTE[k] for k in "YAW")
    assert fur in frames[0] and ash not in frames[0]           # sitzt da, alles gut
    assert fur not in frames[-1] and ash in frames[-1]          # nur noch Asche …
    assert white in frames[-1]                                  # … mit Augen
    assert thisisfine.PALETTE["M"] in frames[-1]                # der Kaffee hat überlebt
    assert not any(ash in f for fs in thisisfine.MASCOT.frames.values() for f in fs)


def test_highland_cow_gets_sunglasses_and_a_sunburn():
    from creme.plugins import schottland
    frames = schottland.MASCOT.special.frames
    burnt, fur, shades, sun = (schottland.PALETTE[k] for k in "RFSY")
    assert fur in frames[0] and burnt not in frames[0] and shades not in frames[0]
    assert sun in frames[1]                                    # die Sonne kommt raus
    assert any(shades in f and burnt not in f for f in frames)  # erst die Brille …
    assert shades in frames[-1] and burnt in frames[-1]         # … dann krebsrot
    assert fur not in frames[-1]                                # ganz und gar
    assert not any(burnt in f or shades in f for fs in schottland.MASCOT.frames.values() for f in fs)


def test_husky_gets_buried_in_snow_and_only_its_eyes_remain():
    from creme.plugins import lappland
    frames = lappland.MASCOT.special.frames
    fur, iris, snow = (lappland.PALETTE[k] for k in "GBX")
    assert fur in frames[0] and snow not in frames[0]           # sitzt da, ahnt nichts
    buried = [f for f in frames if snow in f and fur not in f]
    assert len(buried) >= 6                                     # lange genug begraben
    assert any(iris in f for f in buried)                       # Augen schauen raus …
    assert any(iris not in f for f in buried)                   # … und blinzeln
    assert lappland.PALETTE["Q"] in frames[-1]                  # verwirrt: ?
    assert not any(snow in f for fs in lappland.MASCOT.frames.values() for f in fs)


def test_aurora_only_at_night():
    from creme.plugins import lappland
    green = lappland.PALETTE["a"]
    assert all(green in f for f in lappland.MASCOT.frames["sleep"])
    assert not any(green in f for f in lappland.MASCOT.frames["idle"])


def test_parrotfish_gets_eaten_by_a_shark_and_spat_out():
    from creme.plugins import malediven
    frames = malediven.MASCOT.special.frames
    fish, shark, teeth = (malediven.PALETTE[k] for k in "TSK")
    assert fish in frames[0]                                    # Fisch schwimmt …
    eaten = [i for i, f in enumerate(frames) if shark in f and fish not in f]
    assert eaten                                                # … ist weg, nur noch Hai
    spat = [i for i, f in enumerate(frames) if fish in f and teeth in f]
    assert spat and max(spat) > min(eaten)                      # danach: Maul auf, Fisch raus
    assert fish in frames[-1] and shark not in frames[-1]       # Hai weg, Fisch wieder da
    assert not any(shark in f for fs in malediven.MASCOT.frames.values() for f in fs)


def test_stockfish_loses_its_flesh_and_only_the_skeleton_hangs():
    from creme.plugins import norwegen
    frames = norwegen.MASCOT.special.frames
    flesh, bone, string, fly = (norwegen.PALETTE[k] for k in "FXrf")
    assert flesh in frames[0] and bone not in frames[0]
    assert bone in frames[-1] and string in frames[-1]          # Skelett hängt noch an der Schnur
    assert norwegen.PALETTE["h"] not in frames[-1]              # keine Flossen mehr, nur Gräten
    assert all(fly in f for f in frames)                        # die Fliegen bleiben
    assert not any(bone in f for fs in norwegen.MASCOT.frames.values() for f in fs)


def test_flies_buzz_around_the_stockfish():
    from creme.plugins import norwegen
    idle = norwegen.MASCOT.frames["idle"]
    assert len(set(idle)) > 8                                   # Fliegen bewegen sich
    assert all(norwegen.PALETTE["f"] in f for f in idle)


def test_countess_zaps_the_red_dot_with_laser_eyes():
    from creme.plugins import palast
    frames = palast.MASCOT.special.frames
    dot, beam, crown, ruby = (palast.PALETTE[k] for k in "dLYR")
    assert dot in frames[0] and beam not in frames[0]           # der freche Punkt taucht auf
    zapped = [i for i, f in enumerate(frames) if beam in f]
    assert zapped                                               # Laser aus den Augen …
    assert all(dot not in f for f in frames[max(zapped) + 1:])  # … danach ist der Punkt weg
    assert all(crown in f and ruby in f for f in frames)        # Diadem sitzt immer
    normal = [f for fs in palast.MASCOT.frames.values() for f in fs]
    assert not any(beam in f or dot in f for f in normal)


def test_laser_line_reaches_its_target():
    from creme.plugins import palast
    pts = palast.line(5, 10, 12, 20)
    assert pts[0] == (5, 10) and pts[-1] == (12, 20)
    assert all(abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1 for a, b in zip(pts, pts[1:]))
