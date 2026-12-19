"""Vertragstests: Jedes eingebaute Plugin muss zur Kern-API passen.

Schlägt hier etwas fehl, hat eine Änderung am Kern oder an einem Plugin die Kompatibilität
gebrochen. Eigene Plugins prüft `creme check`.
"""

import pytest
from textual.theme import Theme

from creme.api import Mascot, Param, Plugin, Setting, ThemeSpec
from creme.config import Config
from creme.registry import discover
from creme.testing import check_plugin, check_registry

REGISTRY = None


def _registry(tmp_path_factory=None):
    global REGISTRY
    if REGISTRY is None:
        REGISTRY = discover(Config())
    return REGISTRY


BUILTIN = ["australien", "einhorn", "faultier", "island", "lappland", "malediven", "neuseeland", "norwegen", "palast", "schottland",
           "spaghetti", "system", "teekanne", "thisisfine", "werkstatt"]


def test_all_builtin_plugins_load():
    builtin = [pid for pid, loaded in _registry().plugins.items() if loaded.source.startswith("eingebaut:")]
    assert sorted(builtin) == BUILTIN
    assert _registry().errors == []


@pytest.mark.parametrize("plugin_id", BUILTIN)
def test_plugin_contract(plugin_id):
    assert check_plugin(_registry().plugins[plugin_id].plugin) == []


def test_registry_has_no_cross_plugin_conflicts():
    assert check_registry(_registry()) == []


def test_default_theme_present():
    assert "faultier" in _registry().themes


# ---- Der Prüfer selbst muss Probleme zuverlässig erkennen


def test_checker_detects_problems():
    p = Plugin("kaputt", "Kaputt", "")
    p.settings = (Setting("anzahl", "Anzahl", kind="int", default="viele"),
                  Setting("modus", "Modus", kind="weird"))  # type: ignore[arg-type]

    @p.command("x", "", "kurz", params=[Param("n", "N", kind="int", default="abc")], aliases=["a", "a"])
    async def x(ctx): ...

    @p.command("y", "Y", "Ein Befehl mit falscher Signatur.")
    async def y(ctx, extra): ...

    problems = "\n".join(check_plugin(p))
    for expected in ("Beschreibung fehlt", "Standardwert ungültig", "unbekannter Typ", "Titel fehlt",
                     "zu knapp", "Alias 'a' doppelt", "Default von Parameter", "genau einen Parameter"):
        assert expected in problems, expected


def test_checker_detects_broken_theme():
    p = Plugin("th", "Th", "Kaputtes Theme")
    p.add_theme(ThemeSpec(Theme("th", primary="#123456"), "Th", mascot=Mascot(
        frames={"idle": ["a\nb", "c"], "dance": ["x"], "working": ["[$accent]" + "w" * 40 + "[/]"]},
        interval={"idle": 0.01})))
    problems = "\n".join(check_plugin(p))
    for expected in ("unterschiedlich hoch", "unbekannter Maskottchen-Zustand", "Zellen breit", "zu klein"):
        assert expected in problems, expected


def test_checker_detects_cross_plugin_alias(tmp_path, creme_home):
    (creme_home / "plugins" / "dup.py").write_text(
        "from creme.api import Plugin\n"
        "plugin = Plugin('dup', 'Dup', 'Kollidiert mit werkstatt')\n"
        "@plugin.command('c', 'C', 'Benutzt einen fremden Alias.', aliases=['neues-plugin'])\n"
        "async def c(ctx): ...\n", encoding="utf-8")
    from creme.config import load_config
    problems = check_registry(discover(load_config()))
    assert any("Alias 'neues-plugin' doppelt" in p for p in problems)


def test_cli_check(capsys, creme_home):
    from creme.__main__ import check
    assert check() == 0
    assert "keine Probleme" in capsys.readouterr().out
    (creme_home / "plugins" / "bad.py").write_text("raise ImportError('nope')", encoding="utf-8")
    assert check() == 1


def test_checker_validates_choice_params():
    p = Plugin("wahl", "Wahl", "Auswahl-Parameter prüfen")

    @p.command("x", "X", "Befehl mit fehlerhaften Auswahl-Parametern.", params=[
        Param("ohne", "Ohne", kind="choice"),
        Param("falsch", "Falsch", kind="choice", choices=[("a", "A")], default="b"),
        Param("viele", "Viele", kind="multi", choices=[("a", "A")], default=["a", "z"]),
        Param("text", "Text", choices=[("a", "A")]),
        Param("ok", "Ok", kind="multi", choices=lambda cfg: [], default=["egal"]),
    ])
    async def x(ctx): ...

    problems = "\n".join(check_plugin(p))
    assert "'ohne' vom Typ 'choice' braucht choices" in problems
    assert "Parameter 'falsch' fehlerhaft" in problems
    assert "Parameter 'viele' fehlerhaft" in problems
    assert "'text': choices nur bei Typ" in problems
    assert "'ok'" not in problems  # Funktionen sind erst zur Laufzeit prüfbar


def test_cli_check_survives_non_utf8_console(monkeypatch, creme_home):
    """Bug: `creme check` stürzte bei einer cp1252-Konsole am ✔ in der Schlussmeldung ab."""
    import io
    import sys

    from creme.__main__ import main
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.setattr(sys, "argv", ["creme", "check"])
    assert main() == 0
    sys.stdout.flush()
    assert "keine Probleme" in raw.getvalue().decode("cp1252")
