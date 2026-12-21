"""KI in der App: Anzeige oben rechts, Einstellungen mit Tabs, Fehler erklären, Verlauf, Befehlsvorschlag,
Maskottchen-Sprüche. Es geht nie eine echte Anfrage nach draussen (Attrappe statt HTTP)."""

import json
from datetime import datetime

from textual.widgets import Input, TabbedContent

from creme import ai
from creme.runner import OutputLine, RunRecord
from creme.ui.dialogs import ConfirmDialog, ParamDialog, SettingsDialog
from creme.ui.widgets import MascotView, OutputView, TopBar
from conftest import wait_until


class Fake:
    """HTTP-Attrappe: strata antwortet mit ``reply`` (Text oder Funktion(prompt) → Text)."""

    def __init__(self, reply="Antwort der KI", up=True):
        self.reply = reply
        self.up = up
        self.prompts = []

    def __call__(self, method, url, headers, body, timeout):
        if not self.up or ":8080" not in url:
            raise ai.BackendError("nicht erreichbar (refused)")
        if method == "GET":
            return {"data": [{"id": "strata"}]}
        prompt = body["messages"][-1]["content"]
        self.prompts.append((body["model"], prompt))
        text = self.reply(prompt) if callable(self.reply) else self.reply
        return {"choices": [{"message": {"content": text}}]}


def ai_app(make_app, configure, fake=None, **values):
    configure(ai.AI_ID, **{"enabled": True, "order": ["strata"],
                           "features": ["explain", "command", "history", "mascot"], **values})
    app = make_app()
    app.ai._transport = fake or Fake()
    return app


def output_text(app):
    return "\n".join(p.text for kind, p in app.query_one(OutputView)._entries if kind == "line")


def failed(run_id="r1"):
    return RunRecord(id=run_id, command_id="demo.double", title="Zahl verdoppeln", params={},
                     started=datetime(2026, 1, 2, 9, 0), status="error", message="kaputt",
                     lines=[OutputLine("error", "kaputt")], duration=0.2)


# --------------------------------------------------------------------------- Anzeige


async def test_indicator_hidden_when_ai_off(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        bar = app.query_one(TopBar)
        assert bar.ai_text == "" and not bar.query_one("#ai-status").display
        commands = [c.title for c in app.get_system_commands(app.screen)]
        assert not any(t.startswith("KI:") for t in commands)


async def test_indicator_shows_backend_and_model(make_app, configure):
    app = ai_app(make_app, configure, strata_model="qwen-next")
    async with app.run_test() as pilot:
        bar = app.query_one(TopBar)
        await wait_until(pilot, lambda: bar.ai_text, what="KI-Anzeige")
        assert bar.ai_text == "✦ strata · qwen-next (lokal)"
        assert bar.query_one("#ai-status").display
        app.ai._transport.up = False
        app.ai.forget()
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text == "✦ KI offline", what="offline")
        bar.refresh_theme()
        await pilot.click("#ai-status")
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Einstellungen")
        assert app.screen.plugin.name == "KI-Funktionen"


# --------------------------------------------------------------------------- Einstellungen


async def test_ai_settings_dialog_has_tabs_and_shows_errors(make_app, creme_home):
    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        await pilot.press(*"ki-funktionen"); await pilot.pause(0.5)
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Dialog")
        dlg = app.screen
        tabs = dlg.query_one("#settings-tabs", TabbedContent)
        assert [name for name, _ in dlg.groups()][:2] == ["Allgemein", "strata"]
        # Fehler in einem verdeckten Tab → Dialog wechselt dorthin
        dlg.query_one("#s-lmstudio_url", Input).value = "kaputt"
        await pilot.press("ctrl+s")
        # Feste Pause war auf dem CI-Runner zu kurz: warten, bis der Dialog zum Tab mit dem Fehler wechselt
        await wait_until(pilot, lambda: tabs.active == "sg-2", what="Wechsel zum Tab mit dem Fehler")
        assert isinstance(app.screen, SettingsDialog)
        dlg.query_one("#s-lmstudio_url", Input).value = "http://127.0.0.1:1234/v1"
        dlg.query_one("#s-enabled").value = True
        dlg.query_one("#s-strata_model_explain", Input).value = "gross"
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: not isinstance(app.screen, SettingsDialog), what="gespeichert")
    saved = json.loads((creme_home / "settings.json").read_text(encoding="utf-8"))[ai.AI_ID]
    assert saved["enabled"] is True and saved["strata_model_explain"] == "gross"
    assert saved["order"] == ["strata", "lmstudio"]


async def test_settings_without_groups_have_no_tabs(make_app):
    app = make_app()
    async with app.run_test(size=(110, 44)) as pilot:
        app.action_core_settings("creme.plugins")  # ein Feld, keine Gruppen
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Dialog")
        assert not app.screen.query("#settings-tabs")
        assert app.screen.collect() is not None


# --------------------------------------------------------------------------- Fehler erklären, Verlauf


async def test_failed_run_offers_explanation_and_mascot_quip(make_app, configure):
    fake = Fake(lambda prompt: "Gaaanz ruhig, das wird." if "Maskottchen" in prompt else "x")
    app = ai_app(make_app, configure, fake)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app._finish(failed())
        assert "Tipp: Ctrl+P → „KI: Letzten Fehler erklären“" in output_text(app)
        mascot = app.query_one(MascotView)
        await wait_until(pilot, lambda: mascot._quip == "Gaaanz ruhig, das wird.", what="KI-Spruch")
        assert mascot.state == "error"
        assert not mascot.say("zu spät", "success")  # Zustand passt nicht mehr → bleibt


async def test_mascot_quip_needs_persona_and_feature(make_app, configure):
    fake = Fake("Spruch")
    app = ai_app(make_app, configure, fake, features=["explain"])
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app._finish(failed())
        await pilot.pause(0.3)
        assert fake.prompts == []
    fake = Fake("Spruch")
    app = ai_app(make_app, configure, fake)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.session.mascot = None
        app._finish(failed())
        await pilot.pause(0.3)
        assert fake.prompts == []


async def test_explain_last_error(make_app, configure):
    fake = Fake("Die Zahl fehlte.\nNochmals mit 21 versuchen.")
    app = ai_app(make_app, configure, fake, features=["explain"], strata_model_explain="gross")
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.action_ai_explain()  # leerer Verlauf
        app.history.append(failed())
        app.action_ai_explain()
        await wait_until(pilot, lambda: "Nur ein Vorschlag" in output_text(app), what="Antwort")
        text = output_text(app)
        assert "Nochmals mit 21 versuchen." in text and "strata · gross (lokal)" in text
        model, prompt = fake.prompts[-1]
        assert model == "gross" and "Zahl verdoppeln (demo.double)" in prompt and "[error] kaputt" in prompt
        assert app.query_one(TopBar).ai_text == "✦ strata · gross (lokal)"
        assert not app.session.busy
        assert app.trophies.is_unlocked("orakel")


async def test_explain_reports_unreachable_backend(make_app, configure):
    app = ai_app(make_app, configure, Fake(up=False))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.history.append(failed())
        app.action_ai_explain()
        await wait_until(pilot, lambda: "Kein KI-Backend hat geantwortet." in output_text(app), what="Fehler")
        assert "Tipp: strata: nicht erreichbar" in output_text(app)


async def test_ai_blocked_while_session_busy(make_app, configure):
    app = ai_app(make_app, configure)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.history.append(failed())
        app.session.busy = True
        app.action_ai_explain()
        app.action_ai_history()
        app.action_ai_command("verdopple 21")
        await pilot.pause(0.2)
        assert app.ai._transport.prompts == []
        app.session.busy = False


async def test_history_analysis_and_backend_check(make_app, configure):
    fake = Fake("1. Zahl verdoppeln scheitert oft.")
    app = ai_app(make_app, configure, fake)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.history = []
        app.action_ai_history()  # leer → Hinweis
        app.history = [failed("a"), failed("b")]
        app.action_ai_history()
        await wait_until(pilot, lambda: "scheitert oft" in output_text(app), what="Auswertung")
        assert "| Zahl verdoppeln (demo.double) | error |" in fake.prompts[-1][1]
        app.action_ai_check()
        await wait_until(pilot, lambda: "erreichbar · Modell strata" in output_text(app), what="Prüfung")
        assert "Gemeldete Modelle: strata" in output_text(app)


async def test_backend_check_without_backends(make_app, configure):
    app = ai_app(make_app, configure, order=[])
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.action_ai_check()
        await wait_until(pilot, lambda: "Kein Backend eingetragen" in output_text(app), what="Hinweis")


async def test_cancel_ai_request(make_app, configure):
    import threading

    gate = threading.Event()

    def slow(prompt):
        gate.wait(5)
        return "spät"

    app = ai_app(make_app, configure, Fake(slow))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.history.append(failed())
        app.action_ai_explain()
        await wait_until(pilot, lambda: app.session.busy, what="läuft")
        await pilot.pause(0.3)  # Anfrage wartet im Thread auf die Antwort
        await pilot.press("escape")
        await wait_until(pilot, lambda: "Abgebrochen." in output_text(app), what="abgebrochen")
        gate.set()
        assert not app.session.busy


# --------------------------------------------------------------------------- Befehle in Alltagssprache


async def test_palette_offers_ai_for_wishes_on_top(make_app, configure):
    from textual.command import CommandList

    from creme.ui.palette import AiProvider

    app = ai_app(make_app, configure)
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        provider = AiProvider(app.screen)
        hits = [h async for h in provider.search("verdopple bitte 21")]
        assert hits[0].score > 1 and hits[0].text == "KI: „verdopple bitte 21“ als Befehl verstehen"
        assert hits[0].match_display.plain.startswith(" ✦ KI  „verdopple")  # Abzeichen davor
        assert not any("als Befehl" in (h.text or "") for h in [h async for h in provider.search("verdopple")])
        # in der echten Liste zuoberst, vor dem passenden Plugin-Befehl
        await pilot.press(*"zahl verdoppeln"); await pilot.pause(0.8)
        first = app.screen.query_one(CommandList).get_option_at_index(0)
        assert "als Befehl verstehen" in str(first.prompt)
        await pilot.press("escape")


async def test_palette_lists_ai_functions_with_badge(make_app, configure):
    from creme.ui.palette import AiProvider

    app = ai_app(make_app, configure)
    async with app.run_test() as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        provider = AiProvider(app.screen)
        found = [h async for h in provider.discover()]
        assert [h.text for h in found] == ["KI: Letzten Fehler erklären", "KI: Verlauf auswerten",
                                          "KI: Backends prüfen"]
        assert all(h.display.plain.startswith(" ✦ KI ") for h in found)
        hits = [h async for h in provider.search("fehler erkl")]
        assert hits[0].text.endswith("als Befehl verstehen")  # Wunsch zuoberst, Funktionen danach
        explain = next(h for h in hits if h.text == "KI: Letzten Fehler erklären")
        assert explain.match_display.plain == " ✦ KI  Letzten Fehler erklären"
        explain.command()
        await pilot.press("escape")
        # nicht mehr doppelt als System-Befehl
        assert not any(c.title.startswith("KI:") for c in app.get_system_commands(app.screen))


async def test_palette_hides_ai_when_feature_off(make_app, configure):
    from creme.ui.palette import AiProvider

    app = ai_app(make_app, configure, features=["explain"])
    async with app.run_test() as pilot:
        await pilot.press("ctrl+p"); await pilot.pause(0.2)
        assert [h async for h in AiProvider(app.screen).search("verdopple bitte 21")] == []
        await pilot.press("escape")


async def test_ai_suggestion_prefills_dialog_and_never_runs_alone(make_app, configure):
    reply = json.dumps({"command": "demo.double", "params": {"zahl": "21", "evil": "rm"}, "reason": "Rechnen"})
    fake = Fake(reply)
    app = ai_app(make_app, configure, fake)
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause(0.2)
        app.action_ai_command("verdopple 21")
        await wait_until(pilot, lambda: isinstance(app.screen, ParamDialog), what="Dialog")
        dlg = app.screen
        await wait_until(pilot, lambda: bool(dlg.query("#p-zahl")) and bool(dlg.query("#ok")), what="Felder")
        assert dlg.query_one("#p-zahl", Input).value == "21"
        assert str(dlg.query_one(".dialog-note").render()) == "✦ Vorschlag der KI: Rechnen. Bitte prüfen."
        assert str(dlg.query_one(".dialog-title").render()) == "◇ Demo · Zahl verdoppeln"
        assert "demo.double: Zahl verdoppeln." in fake.prompts[-1][1]
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: "21 × 2 = 42" in output_text(app), what="Ergebnis")


async def test_ai_suggestion_without_params_asks_first(make_app, configure, monkeypatch):
    opened = []
    import creme.plugins.system as system
    monkeypatch.setattr(system, "open_path", lambda p: opened.append(p))
    app = ai_app(make_app, configure, Fake('{"command": "system.logs", "reason": "Logs"}'))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.action_ai_command("zeig mir die logs")
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Rückfrage")
        assert app.screen.title_text.endswith("System · Log-Ordner öffnen")
        await pilot.press("n")
        await wait_until(pilot, lambda: not app.session.busy, what="abgebrochen")
        assert opened == []


async def test_ai_suggestion_unknown_or_unreachable(make_app, configure):
    app = ai_app(make_app, configure, Fake('{"command": null, "reason": "gibt es nicht"}'))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.action_ai_command("bestelle pizza")
        await wait_until(pilot, lambda: app.session.status == "bereit", what="fertig")
        assert not isinstance(app.screen, (ParamDialog, ConfirmDialog))
        app.ai._transport.up = False
        app.ai.forget()
        app.action_ai_command("bestelle pizza")
        await wait_until(pilot, lambda: app.session.status.startswith("✖ KI"), what="Fehler")


async def test_cancel_while_reading_log_frees_session(make_app, configure, monkeypatch):
    """Abbruch, bevor die Frage gestellt ist (Log wird noch gelesen): Session darf nicht hängen bleiben."""
    import asyncio

    import creme.app

    started = asyncio.Event()

    async def stuck(fn, *a, **kw):
        started.set()
        await asyncio.sleep(30)

    app = ai_app(make_app, configure)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        monkeypatch.setattr(creme.app.asyncio, "to_thread", stuck)
        app.history.append(failed())
        app.action_ai_explain()
        await wait_until(pilot, started.is_set, what="liest Log")
        app.action_cancel_run()
        await wait_until(pilot, lambda: not app.session.busy, what="Session frei")
        assert app.session.worker is None


# --------------------------------------------------------------------------- Wechsel zwischen Backends


class TwoBackends(Fake):
    """strata und LM Studio, einzeln ein-/ausschaltbar."""

    def __init__(self, strata=False, lmstudio=True):
        super().__init__("ok")
        self.on = {":8080": strata, ":1234": lmstudio}

    def __call__(self, method, url, headers, body, timeout):
        port = next((p for p in self.on if p in url), None)
        if port is None or not self.on[port]:
            raise ai.BackendError("nicht erreichbar (refused)")
        if method == "GET":
            return {"data": [{"id": "strata" if port == ":8080" else "qwen"}]}
        return {"choices": [{"message": {"content": "ok"}}]}


def notices(app):
    return [n.message for n in app._notifications]


async def test_switches_to_strata_once_it_is_started(make_app, configure):
    fake = TwoBackends()
    app = ai_app(make_app, configure, fake, order=["strata", "lmstudio"])
    async with app.run_test() as pilot:
        bar = app.query_one(TopBar)
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ LM Studio"), what="LM Studio aktiv")
        fake.on[":8080"] = True  # strata gestartet
        app.ai.forget_probes()  # eine Minute später
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text == "✦ strata · strata (lokal)", what="Wechsel")
        assert any("KI wechselt auf strata (statt LM Studio)" in m for m in notices(app))
        fake.on[":8080"] = False  # strata wieder weg
        app.ai.forget_probes()
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ LM Studio"), what="zurück")
        assert any("strata nicht erreichbar – LM Studio übernimmt" in m for m in notices(app))
        fake.on[":1234"] = False
        app.ai.forget_probes()
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text == "✦ KI offline", what="offline")
        assert any("LM Studio nicht erreichbar – KI offline" in m for m in notices(app))
        fake.on[":1234"] = True
        app.ai.forget_probes()
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ LM Studio"), what="wieder da")
        assert any(m == "KI wieder erreichbar: LM Studio." for m in notices(app))


async def test_no_switch_or_refresh_during_request(make_app, configure):
    fake = TwoBackends()
    app = ai_app(make_app, configure, fake, order=["strata", "lmstudio"])
    async with app.run_test() as pilot:
        bar = app.query_one(TopBar)
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ LM Studio"), what="LM Studio aktiv")
        fake.on[":8080"] = True
        app.ai.forget_probes()
        app.ai.busy = 1
        app._tick_ai_status()
        await pilot.pause(0.3)
        assert bar.ai_text.startswith("✦ LM Studio") and app.ai.active == "lmstudio"
        app.ai.busy = 0
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ strata"), what="Wechsel danach")


async def test_status_tick_does_nothing_when_ai_off(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        app._tick_ai_status()
        await pilot.pause(0.2)
        assert app.query_one(TopBar).ai_text == ""


async def test_announces_backend_that_appears_after_offline_start(make_app, configure):
    fake = TwoBackends(lmstudio=False)
    app = ai_app(make_app, configure, fake, order=["strata", "lmstudio"])
    async with app.run_test() as pilot:
        bar = app.query_one(TopBar)
        await wait_until(pilot, lambda: bar.ai_text == "✦ KI offline", what="offline beim Start")
        assert not any(n for n in notices(app) if "KI" in n)
        fake.on[":8080"] = True
        app.ai.forget_probes()
        app._tick_ai_status()
        await wait_until(pilot, lambda: bar.ai_text.startswith("✦ strata"), what="strata da")
        assert "KI wieder erreichbar: strata." in notices(app)


def suggestions_ready(app):
    """Auswahl offen *und* aufgebaut (Knöpfe da) – sonst greift der Test unter Last zu früh zu."""
    from creme.ui.dialogs import SuggestionDialog

    return isinstance(app.screen, SuggestionDialog) and bool(app.screen.query("#discard"))


async def test_ambiguous_wish_offers_a_choice(make_app, configure):
    from creme.ui.dialogs import SuggestionDialog

    reply = json.dumps({"candidates": [
        {"command": "system.logs", "reason": "Logs ansehen"},
        {"command": "demo.double", "params": {"zahl": 4}, "reason": "Rechnen"}]})
    app = ai_app(make_app, configure, Fake(reply))
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause(0.2)
        app.action_ai_command("mach was mit vier")
        await wait_until(pilot, lambda: suggestions_ready(app), what="Auswahl")
        assert app.screen.options == [("⚙ System · Log-Ordner öffnen", "Logs ansehen"),
                                      ("◇ Demo · Zahl verdoppeln", "Rechnen · Zahl: 4")]
        await pilot.press("down", "enter")
        await wait_until(pilot, lambda: isinstance(app.screen, ParamDialog), what="Dialog")
        assert app.screen.query_one("#p-zahl", Input).value == "4"
        await pilot.press("escape")
        await wait_until(pilot, lambda: not app.session.busy, what="abgebrochen")

        app.action_ai_command("mach was mit vier")
        await wait_until(pilot, lambda: suggestions_ready(app), what="Auswahl")
        await pilot.press("escape")  # alle verwerfen
        await pilot.pause(0.3)
        assert not isinstance(app.screen, (SuggestionDialog, ParamDialog, ConfirmDialog))

        app.action_ai_command("mach was mit vier")
        await wait_until(pilot, lambda: suggestions_ready(app), what="Auswahl")
        app.screen.query_one("#discard").press()
        await pilot.pause(0.3)
        assert not isinstance(app.screen, SuggestionDialog)

        app.action_ai_command("mach was mit vier")
        await wait_until(pilot, lambda: suggestions_ready(app), what="Auswahl")
        app.screen.query_one("#pick").press()  # erster Kandidat: ohne Parameter → Rückfrage
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmDialog), what="Rückfrage")
        await pilot.press("n")


# --------------------------------------------------------------------------- KI in der Befehlsliste links


def menu_ids(app):
    from creme.ui.widgets import CommandMenu

    menu = app.query_one(CommandMenu)
    return [menu.get_option_at_index(i).id for i in range(menu.option_count)]


async def test_command_list_shows_ai_section_only_when_enabled(make_app, configure):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        assert menu_ids(app)[:3] == ["plugin:creme.ai", "ai:enable", None]  # KI aus: nur „Aktivieren …“
    app = ai_app(make_app, configure, features=["explain"])
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        ids = menu_ids(app)
        assert ids[:3] == ["plugin:creme.ai", "ai:explain", "ai:check"]  # zuoberst, nur Eingeschaltetes
        assert "ai:history" not in ids


async def test_ai_entries_run_and_ctrl_e_opens_ai_settings(make_app, configure):
    from creme.ui.widgets import CommandMenu

    fake = Fake("Erklärung")
    app = ai_app(make_app, configure, fake)
    async with app.run_test(size=(110, 40)) as pilot:
        await pilot.pause(0.2)
        app.history.append(failed())
        menu = app.query_one(CommandMenu)
        menu.focus()
        menu.select_command("ai:explain")
        await pilot.pause(0.1)
        detail = str(app.query_one("#detail").render())
        assert "KI · Letzten Fehler erklären" in detail and "Ctrl+E" in detail
        await pilot.press("enter")
        await wait_until(pilot, lambda: "Erklärung" in output_text(app), what="Antwort")
        menu.select_command("ai:history")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.prompts) == 2, what="Verlauf")
        await wait_until(pilot, lambda: not app.session.busy, what="fertig")
        menu.highlighted = 0  # Abschnittskopf
        app._update_detail()
        assert "KI-Funktionen" in str(app.query_one("#detail").render())
        menu.select_command("ai:check")
        await pilot.press("ctrl+e")
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Einstellungen")
        assert app.screen.plugin.name == "KI-Funktionen"
        app.screen.query_one("#s-enabled").value = False
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: "ai:check" not in menu_ids(app), what="ausgeblendet")
        assert "ai:enable" in menu_ids(app)
        app.request_run("ai:unbekannt")  # verschwundene Funktion: nichts passiert


async def test_enable_entry_opens_settings_with_switch_on(make_app, creme_home):
    from creme.ui.widgets import CommandMenu

    app = make_app()
    async with app.run_test(size=(110, 46)) as pilot:
        await pilot.pause(0.2)
        menu = app.query_one(CommandMenu)
        menu.focus()
        menu.select_command("ai:enable")
        await pilot.pause(0.1)
        assert "Enter ⏎ Einstellungen öffnen" in str(app.query_one("#detail").render())
        await pilot.press("enter")
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Einstellungen")
        assert app.screen.query_one("#s-enabled").value is True  # vorbelegt …
        await pilot.press("escape")
        await wait_until(pilot, lambda: not isinstance(app.screen, SettingsDialog), what="abgebrochen")
        assert app.ai.enabled is False  # … aber erst gespeichert, wenn du willst
        app.request_run("ai:enable")
        await wait_until(pilot, lambda: isinstance(app.screen, SettingsDialog), what="Einstellungen")
        await pilot.press("ctrl+s")
        await wait_until(pilot, lambda: "ai:explain" in menu_ids(app), what="eingeschaltet")
        assert app.ai.enabled is True and "ai:enable" not in menu_ids(app)


async def test_enable_entry_waits_while_busy(make_app):
    app = make_app()
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.session.busy = True
        app.action_ai_enable()
        await pilot.pause(0.2)
        assert not isinstance(app.screen, SettingsDialog)
        app.session.busy = False


async def test_ai_section_survives_theme_change(make_app, configure):
    app = ai_app(make_app, configure)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.apply_theme("faultier-hell")
        await pilot.pause(0.2)
        assert "ai:explain" in menu_ids(app)
