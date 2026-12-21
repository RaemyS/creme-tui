"""Kern: KI-Anbindung (creme.ai) – nur lesend, Fallback, lokal/entfernt, Modell je Aktion, Plugin-API."""

import io
import json
import urllib.error

import pytest

from creme import ai
from creme.api import AiAnswer, Command, CommandContext, CommandError, Mascot, Param, Plugin, Setting, Special
from creme.testing import check_plugin, run_command


# --------------------------------------------------------------------------- Helfer


class FakeTransport:
    """Antworten je (Methode, URL-Ende). Wert: dict, Exception oder Funktion(body) → dict."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, body, timeout))
        for (m, suffix), value in self.routes.items():
            if m == method and url.endswith(suffix):
                if isinstance(value, Exception):
                    raise value
                return value(body) if callable(value) else value
        raise ai.BackendError("nicht erreichbar (connection refused)")


def chat(text):
    return {"choices": [{"message": {"content": text}}]}


def client(values=None, routes=None, clock=None, env=None):
    vals = ai.ai_values({"enabled": True, **(values or {})})
    transport = FakeTransport(routes or {})
    now = [0.0]
    c = ai.AiClient(lambda: vals, transport, clock=clock or (lambda: now[0]), env=env or {})
    return c, transport, vals, now


# --------------------------------------------------------------------------- Einstellungen


def setting(key):
    return next(s for s in ai.ai_settings().settings if s.key == key)


def test_ai_settings_pass_contract_and_use_tabs():
    plugin = ai.ai_settings()
    assert check_plugin(plugin) == ["[creme-ai] stellt weder Befehle noch Themes bereit"]
    groups = list(dict.fromkeys(s.group for s in plugin.settings))
    assert groups == ["Allgemein", "strata", "LM Studio", "Ollama", "Eigener Server", "Anthropic-API"]
    # Modell je Backend und je Aktion
    for b in ai.BACKENDS:
        for a in ai.ACTIONS:
            assert setting(ai.model_key(b.id, a.id)).group == b.name


def test_ai_defaults_are_off_and_local_first():
    values = ai.ai_values(None)
    assert values["enabled"] is False
    assert values["order"] == ["strata", "lmstudio"]
    assert values["local_only"] == ["history", "mascot"]  # Verlauf und Sprüche nie in die Cloud
    assert ai.ai_values({"enabled": True, "unbekannt": 1}) == {**values, "enabled": True}


def test_ai_setting_validation():
    with pytest.raises(ValueError, match="unbekannt: chatgpt"):
        setting("order").parse("strata\nchatgpt")
    with pytest.raises(ValueError, match="nur einmal"):
        setting("order").parse("strata\nstrata")
    assert setting("order").parse("anthropic\nstrata") == ["anthropic", "strata"]
    with pytest.raises(ValueError, match="http"):
        setting("strata_url").parse("127.0.0.1:8080")
    assert setting("strata_url").parse("http://localhost:9000/v1") == "http://localhost:9000/v1"
    with pytest.raises(ValueError, match="600"):
        setting("timeout").parse("0")
    assert setting("timeout").parse("30") == 30


# --------------------------------------------------------------------------- Antworten


def test_clean_answer_strips_reasoning():
    assert ai.clean_answer("<think>hmm\nja</think>\nAntwort ") == "Antwort"
    assert ai.clean_answer("Teil <think>endlos …") == "Teil"
    assert ai.clean_answer(None) == ""


async def test_disabled_ai_refuses():
    c, transport, vals, _ = client()
    vals["enabled"] = False
    with pytest.raises(CommandError, match="ausgeschaltet"):
        await c.ask("hi")
    assert transport.calls == []
    assert not c.feature_on("explain")


async def test_no_backend_configured():
    c, *_ = client({"order": []})
    with pytest.raises(CommandError, match="Kein KI-Backend eingetragen"):
        await c.ask("hi")


async def test_fallback_to_next_backend_and_remembers_failure():
    c, transport, *_ = client({"lmstudio_model": "m"}, {("POST", ":1234/v1/chat/completions"): chat("Hallo")})
    answer = await c.ask("hi", system="sys", action="explain")
    assert answer == AiAnswer("Hallo", "LM Studio", "m", True)
    assert transport.calls[0][1].endswith(":8080/v1/chat/completions")  # strata zuerst versucht
    assert transport.calls[1][3]["messages"][0] == {"role": "system", "content": "sys"}
    assert c.last is answer


async def test_lmstudio_without_model_uses_first_reported_model():
    routes = {("GET", ":1234/v1/models"): {"data": [{"id": "qwen-7b"}, {"id": "llama"}]},
              ("POST", ":1234/v1/chat/completions"): lambda body: chat(f"Modell {body['model']}")}
    c, transport, *_ = client({"order": ["lmstudio"]}, routes)
    answer = await c.ask("hi")
    assert answer.text == "Modell qwen-7b" and answer.model == "qwen-7b"
    post = next(call for call in transport.calls if call[0] == "POST")
    assert post[2] == {"Authorization": "Bearer lm-studio"}
    assert post[3]["messages"] == [{"role": "user", "content": "hi"}]


async def test_failed_backend_is_skipped_until_probe_expires():
    calls = {"n": 0}

    def strata(body):
        calls["n"] += 1
        return chat("von strata")

    routes = {("POST", ":1234/v1/chat/completions"): chat("von lmstudio")}
    c, transport, vals, now = client({"lmstudio_model": "m"}, routes)
    assert (await c.ask("a")).backend == "LM Studio"
    strata_calls = sum(1 for call in transport.calls if ":8080" in call[1])
    await c.ask("b")
    assert sum(1 for call in transport.calls if ":8080" in call[1]) == strata_calls  # übersprungen
    transport.routes[("POST", ":8080/v1/chat/completions")] = strata
    now[0] = ai.AiClient.PROBE_TTL + 1
    assert (await c.ask("c")).backend == "strata" and calls["n"] == 1


async def test_model_per_action_overrides_default():
    seen = []
    routes = {("POST", ":8080/v1/chat/completions"): lambda body: (seen.append(body["model"]), chat("ok"))[1]}
    c, *_ = client({"order": ["strata"], "strata_model_explain": "gross"}, routes)
    await c.ask("x", action="explain")
    await c.ask("x", action="history")
    assert seen == ["gross", "strata"]


async def test_local_only_never_falls_back_to_cloud():
    routes = {("POST", "/v1/messages"): {"content": [{"type": "text", "text": "Cloud"}]}}
    c, transport, *_ = client({"order": ["strata", "anthropic"], "anthropic_key": "k"}, routes)
    with pytest.raises(CommandError) as exc:
        await c.ask("geheim", local_only=True)
    assert "Anthropic-API: übersprungen (nur lokal)" in exc.value.hint
    assert not any("anthropic" in call[1] for call in transport.calls)
    # über die Einstellung „Nur lokal“ (Standard: Verlauf auswerten) genauso
    with pytest.raises(CommandError):
        await c.ask("verlauf", action="history")
    assert (await c.ask("ok", action="explain")).text == "Cloud"


async def test_anthropic_protocol_and_key_from_environment():
    seen = {}

    def messages(body):
        seen.update(body)
        return {"content": [{"type": "text", "text": "Grüezi"}, {"type": "tool_use"}]}

    c, transport, *_ = client({"order": ["anthropic"]}, {("POST", "/v1/messages"): messages},
                              env={"ANTHROPIC_API_KEY": "sk-env"})
    answer = await c.ask("hi", system="sei knapp", max_tokens=50)
    assert answer == AiAnswer("Grüezi", "Anthropic-API", "claude-haiku-5-5", False)
    method, url, headers, *_ = transport.calls[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "sk-env" and headers["anthropic-version"]
    assert seen["system"] == "sei knapp" and seen["max_tokens"] == 50


async def test_anthropic_without_key_is_skipped():
    c, transport, *_ = client({"order": ["anthropic"]})
    with pytest.raises(CommandError) as exc:
        await c.ask("hi")
    assert "kein API-Key" in exc.value.hint and transport.calls == []
    assert (await c.probe(ai.backend_by_id("anthropic"))).error == "kein API-Key"


async def test_broken_openai_answer_is_a_technical_error():
    c, *_ = client({"order": ["strata"]}, {("POST", "/chat/completions"): {"choices": []}})
    with pytest.raises(CommandError) as exc:
        await c.ask("hi")
    assert "unerwartete Antwort" in exc.value.hint


@pytest.mark.parametrize("reply", [chat("   "), chat("<think>nur Gedanken, abgeschnitten")])
async def test_empty_answer_does_not_fall_back(reply):
    """Bug: Reasoning-Modell denkt alle Tokens auf → „leer“ galt als technischer Fehler, cremetui fiel
    auf die Cloud zurück und meldete danach ständig „KI wechselt auf strata“."""
    routes = {("POST", ":8080/v1/chat/completions"): reply,
              ("POST", "/v1/messages"): {"content": [{"type": "text", "text": "Cloud"}]}}
    c, transport, *_ = client({"order": ["strata", "anthropic"], "anthropic_key": "k"}, routes)
    with pytest.raises(CommandError, match="strata hat keine verwertbare Antwort geliefert") as exc:
        await c.ask("hi", action="mascot")
    assert "Maskottchen-Sprüche" in exc.value.hint
    assert not any("anthropic" in call[1] for call in transport.calls)  # nie in die Cloud
    assert c._probes.get("strata") is None or c._probes["strata"].ok  # strata gilt als erreichbar


async def test_local_backends_get_room_for_reasoning():
    seen = []
    routes = {("POST", ":8080/v1/chat/completions"): lambda body: (seen.append(body["max_tokens"]), chat("ok"))[1],
              ("POST", "/v1/messages"): lambda body: (seen.append(body["max_tokens"]),
                                                      {"content": [{"type": "text", "text": "ok"}]})[1]}
    c, *_ = client({"order": ["strata"], "anthropic_key": "k"}, routes)
    await c.ask("hi", action="mascot")
    c._values()["order"] = ["anthropic"]
    await c.ask("hi", action="command")  # entfernt: Limit der Aktion, kein Zuschlag
    assert seen == [ai.LOCAL_MIN_TOKENS, ai.action_by_id("command").max_tokens]
    with pytest.raises(CommandError, match="Kein KI-Backend"):
        await c.ask("hi", action="mascot")  # Sprüche standardmässig nur lokal


async def test_broken_anthropic_answer():
    c, *_ = client({"order": ["anthropic"], "anthropic_key": "k"}, {("POST", "/v1/messages"): {"nope": 1}})
    with pytest.raises(CommandError, match="Kein KI-Backend hat geantwortet"):
        await c.ask("hi")


async def test_custom_backend_needs_url_and_can_be_local():
    c, transport, vals, _ = client({"order": ["custom"]})
    with pytest.raises(CommandError) as exc:
        await c.ask("hi")
    assert "keine Adresse" in exc.value.hint
    vals["custom_url"] = "http://box:8000/v1"
    vals["custom_model"] = "m"
    transport.routes[("POST", "box:8000/v1/chat/completions")] = chat("ok")
    c.forget()
    assert (await c.ask("hi")).local is False
    vals["custom_local"] = True
    c.forget()
    assert (await c.ask("hi", local_only=True)).local is True


async def test_status_shows_first_reachable_backend():
    routes = {("GET", ":1234/v1/models"): {"data": [{"id": "qwen"}]}}
    c, transport, vals, now = client(routes=routes)
    status = await c.status()
    assert status == ai.AiStatus(True, "LM Studio", "qwen", True) and status.online
    n = len(transport.calls)
    await c.status()  # zwischengespeichert
    assert len(transport.calls) == n
    await c.status(fresh=True)
    assert len(transport.calls) > n
    vals["order"] = ["strata"]
    offline = await c.status(fresh=True)
    assert not offline.online and "strata: nicht erreichbar" in offline.error
    vals["order"] = []
    assert (await c.status()).error == "kein Backend eingetragen"
    vals["enabled"] = False
    assert await c.status() == ai.AiStatus(False)


async def test_probe_handles_strange_answers():
    c, *_ = client({"order": ["strata"]}, {("GET", "/models"): ["keine", "liste"]})
    probe = await c.probe(ai.backend_by_id("strata"))
    assert not probe.ok and "unerwartete Antwort" in probe.error
    c, *_ = client({"custom_url": None})
    assert (await c.probe(ai.backend_by_id("custom"))).error == "keine Adresse eingetragen"


async def test_backend_reporting_no_model():
    c, *_ = client({"order": ["lmstudio"]}, {("GET", ":1234/v1/models"): {"data": []}})
    with pytest.raises(CommandError) as exc:
        await c.ask("hi")
    assert "meldet kein Modell" in exc.value.hint


async def test_describe_probes_all_backends():
    c, *_ = client(routes={("GET", ":8080/v1/models"): {"data": [{"id": "strata"}]}})
    result = await c.describe()
    assert [(b.id, p.ok) for b, p in result] == [("strata", True), ("lmstudio", False)]


# --------------------------------------------------------------------------- HTTP


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_http_json_success_and_errors(monkeypatch):
    def ok(req, timeout):
        assert req.get_method() == "POST" and json.loads(req.data) == {"a": 1}
        return _Resp(b'{"ok": true}')
    monkeypatch.setattr(ai.urllib.request, "urlopen", ok)
    assert ai.http_json("POST", "http://x", {}, {"a": 1}, 1) == {"ok": True}

    def http_error(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "nope", {}, io.BytesIO(b"bad key"))
    monkeypatch.setattr(ai.urllib.request, "urlopen", http_error)
    with pytest.raises(ai.BackendError, match="HTTP 401: bad key"):
        ai.http_json("GET", "http://x", {}, None, 1)

    def refused(req, timeout):
        raise urllib.error.URLError("refused")
    monkeypatch.setattr(ai.urllib.request, "urlopen", refused)
    with pytest.raises(ai.BackendError, match="nicht erreichbar"):
        ai.http_json("GET", "http://x", {}, None, 1)

    def slow(req, timeout):
        raise TimeoutError("timed out")
    monkeypatch.setattr(ai.urllib.request, "urlopen", slow)
    with pytest.raises(ai.BackendError, match="keine Antwort"):
        ai.http_json("GET", "http://x", {}, None, 1)

    monkeypatch.setattr(ai.urllib.request, "urlopen", lambda req, timeout: _Resp(b"<html>"))
    with pytest.raises(ai.BackendError, match="kein JSON"):
        ai.http_json("GET", "http://x", {}, None, 1)


# --------------------------------------------------------------------------- Plugin-API


async def test_plugin_access_requires_feature():
    c, _, vals, _ = client({"order": ["strata"]}, {("POST", "/chat/completions"): chat("ok")})
    access = ai.PluginAiAccess(c)
    assert not access.available()  # „Anfragen von Plugins“ ist standardmässig aus
    with pytest.raises(CommandError, match="Plugins dürfen"):
        await access.ask("hi")
    vals["features"] = ["plugins"]
    assert access.available() and (await access.ask("hi")).text == "ok"
    vals["enabled"] = False
    with pytest.raises(CommandError, match="ausgeschaltet"):
        await access.ask("hi")


helper = Plugin(id="helfer", name="Helfer", description="Testet ctx.ask_ai.")


@helper.command("frag", "Fragen", "Fragt die KI und zeigt die Antwort an.")
async def frag(ctx: CommandContext) -> None:
    if not ctx.ai_available():
        ctx.warn("ohne KI")
        return
    answer = await ctx.ask_ai("Wie spät?", system="knapp", local_only=True)
    ctx.out(f"{answer.text} ({answer.backend})")


async def test_ctx_ask_ai_with_fake():
    result = await run_command(helper, "frag", ai="Zeit für Kaffee")
    assert result.ok and result.has("out", "Zeit für Kaffee (Test-KI)")
    assert result.ai_prompts == ["Wie spät?"]
    assert (await run_command(helper, "frag")).has("warn", "ohne KI")

    def broken(prompt):
        raise CommandError("Kein KI-Backend hat geantwortet.", hint="strata: nicht erreichbar")
    result = await run_command(helper, "frag", ai=broken)
    assert result.status == "error" and result.has("info", "strata: nicht erreichbar")


async def test_ctx_ask_ai_without_access_and_when_disabled():
    cmd = helper.commands[0]
    ctx = CommandContext(cmd, {}, {}, lambda *a, **k: None)
    assert ctx.ai_available() is False
    with pytest.raises(CommandError, match="nicht verfügbar"):
        await ctx.ask_ai("x")

    class Broken:
        def available(self):
            raise RuntimeError

    assert CommandContext(cmd, {}, {}, lambda *a, **k: None, ai=Broken()).ai_available() is False

    plain = Plugin(id="plain", name="P", description="Fragt ohne Prüfung.")

    @plain.command("x", "X", "Fragt die KI direkt.")
    async def x(ctx):
        await ctx.ask_ai("x")

    result = await run_command(plain, "x")
    assert result.status == "error" and "ausgeschaltet" in result.message


# --------------------------------------------------------------------------- Vertrag


def _mascot(**kw):
    frames = {"idle": ["[$accent]o[/]"]}
    return Mascot(frames, quips={"achievement": ["a", "b", "c"]}, special=Special(["[$accent]O[/]"]), **kw)


def test_check_plugin_persona_and_group():
    from textual.theme import Theme

    def theme_plugin(mascot):
        p = Plugin(id="t", name="T", description="Theme")
        p.add_theme_family("t", "T", dark=Theme(name="t", primary="#888888", foreground="#ffffff",
                                                 background="#000000", dark=True),
                           light=Theme(name="t-hell", primary="#888888", foreground="#000000",
                                       background="#ffffff", dark=False), mascot=mascot)
        return p

    assert check_plugin(theme_plugin(_mascot(persona="Ein Kiesel."))) == []
    assert any("Persona" in m and "leer" in m for m in check_plugin(theme_plugin(_mascot(persona=" "))))
    assert any("zu lang" in m for m in check_plugin(theme_plugin(_mascot(persona="x" * 2001))))

    p = Plugin(id="g", name="G", description="Gruppen", settings=[Setting("a", "A", group=3)])  # type: ignore[arg-type]

    @p.command("c", "C", "Macht nichts Besonderes.")
    async def c(ctx):
        pass

    assert any("group muss ein Text sein" in m for m in check_plugin(p))


# --------------------------------------------------------------------------- Hilfen


def test_parse_json_answer_and_one_line():
    assert ai.parse_json_answer('Klar!\n```json\n{"command": "a.b", "params": {"x": {"y": 1}}}\n```') == \
        {"command": "a.b", "params": {"x": {"y": 1}}}
    assert ai.parse_json_answer("{kaputt} dann {\"ok\": 1}") == {"ok": 1}
    assert ai.parse_json_answer("nichts") is None
    assert ai.parse_json_answer("[1, 2]") is None
    assert ai.one_line(' „Hallo\n [b]Welt[/b]“ ') == "Hallo (b)Welt(/b)"
    assert ai.one_line("x" * 100, 10) == "x" * 9 + "…"


def test_log_tail_picks_run_with_traceback():
    log = "\n".join([
        "2026-01-01 10:00:00 INFO    creme.run: [aaa] START x",
        "2026-01-01 10:00:01 INFO    creme.run: [bbb] START y",
        "2026-01-01 10:00:02 ERROR   creme.run: [aaa] Unerwarteter Fehler",
        "Traceback (most recent call last):",
        "  File \"x.py\", line 1",
        "2026-01-01 10:00:03 INFO    creme.run: [bbb] ENDE y",
    ])
    tail = ai.log_tail(log, "aaa")
    assert len(tail) == 4 and tail[-1].strip().startswith("File")
    assert ai.log_tail(log, "zzz") == []


def _cmd():
    p = Plugin(id="demo", name="D", description="d")

    @p.command("run", "Lauf", "Startet etwas Bestimmtes.",
               params=[Param("env", "Umgebung", kind="choice", choices=[("beta", "Beta"), ("rc", "RC")]),
                       Param("tags", "Tags", kind="multi", choices=[("a", "A"), ("b", "B")]),
                       Param("n", "Anzahl", kind="int"), Param("dry", "Probe", kind="bool"),
                       Param("text", "Text")])
    async def run(ctx):
        pass

    return p.commands[0]


def test_catalog_entry_lists_parameters_and_options():
    entry = ai.catalog_entry(_cmd(), {"env": [("beta", "Beta"), ("rc", "rc")], "tags": []})
    assert "- demo.run: Lauf. Startet etwas Bestimmtes." in entry
    assert "env (Umgebung, eine Option): beta=Beta, rc" in entry
    assert "tags (Tags, Liste von Optionen): keine" in entry
    assert "n (Anzahl, ganze Zahl)" in entry and "dry (Probe, true/false)" in entry


def test_validate_suggestion_keeps_only_known_values():
    cmd = _cmd()
    commands = {cmd.full_id: cmd}
    choices = {cmd.full_id: {"env": [("beta", "Beta"), ("rc", "RC")], "tags": [("a", "A"), ("b", "B")]}}
    answer = json.dumps({"command": "demo.run", "reason": "passt",
                         "params": {"env": "Beta", "tags": ["a", "B", "zzz", "a"], "n": "3", "dry": True,
                                    "text": "hallo", "fremd": 1}})
    s = ai.validate_suggestion(answer, commands, choices)
    assert s.command == "demo.run" and s.reason == "passt"
    assert s.params == {"env": "beta", "tags": ["a", "b"], "n": 3, "dry": True, "text": "hallo"}
    bad = ai.validate_suggestion(json.dumps({"command": "demo.run", "params": {
        "env": "prod", "tags": "zzz", "n": "drei", "dry": "ja", "text": None}}), commands, choices)
    assert bad.params == {}
    assert ai.validate_suggestion('{"command": "rm.rf", "reason": "weg"}', commands, choices) == \
        ai.Suggestion(None, {}, "weg")
    assert ai.validate_suggestion("Ich weiss nicht", commands, choices).reason == "Antwort nicht verständlich"
    assert ai.validate_suggestion('{"command": null}', commands, choices).reason == "kein passender Befehl"
    assert ai.validate_suggestion('{"command": "demo.run", "params": [1]}', commands, choices).params == {}


def test_prompts_contain_the_essentials():
    p = ai.explain_prompt("Notes holen", "obsidian.pull", "Holt Notes.", "git failed", ["a", "b"], ["log"])
    assert "Notes holen (obsidian.pull)" in p and "<ausgabe>\na\nb\n</ausgabe>" in p and "log" in p
    assert "<verlauf>\nx\n</verlauf>" in ai.history_prompt(["x"])
    assert '"command"' in ai.command_prompt("tu was", "- a.b") and "<wunsch>tu was</wunsch>" in \
        ai.command_prompt("tu was", "- a.b")
    assert "fehlgeschlagen (kaputt)" in ai.mascot_prompt("error", "X", "kaputt")
    assert "erfolgreich" in ai.mascot_prompt("success", "X", "kaputt")
    assert ai.action_by_id("nope") is None and ai.backend_by_id("nope") is None


async def test_strata_key_from_field_environment_or_default():
    seen = []
    routes = {("POST", ":8080/v1/chat/completions"):
              lambda body: chat("ok")}

    async def key_used(values, env):
        c, transport, *_ = client({"order": ["strata"], **values}, routes, env=env)
        await c.ask("hi")
        return transport.calls[-1][2]["Authorization"]

    assert ai.ai_values(None)["strata_key"] is None  # Feld standardmässig leer
    assert await key_used({}, {"STRATA_API_KEY": "sk-strata"}) == "Bearer sk-strata"
    assert await key_used({"strata_key": "aus-feld"}, {"STRATA_API_KEY": "sk-strata"}) == "Bearer aus-feld"
    assert await key_used({}, {}) == "Bearer strata-local"
    assert "STRATA_API_KEY" in setting("strata_key").description
    assert "strata-local" in setting("strata_key").description


# --------------------------------------------------------------------------- Wechsel auf ein höheres Backend


async def test_status_switches_to_higher_backend_when_it_comes_up():
    routes = {("GET", ":1234/v1/models"): {"data": [{"id": "m"}]}}
    c, transport, _, now = client(routes=routes)
    assert (await c.status()).backend == "LM Studio" and c.active == "lmstudio"
    transport.routes[("GET", ":8080/v1/models")] = {"data": [{"id": "strata"}]}
    assert (await c.status()).backend == "LM Studio"  # Ergebnis noch zwischengespeichert
    now[0] = ai.AiClient.CHECK_INTERVAL  # nächste Prüfung (eine Minute später)
    assert (await c.status()).backend == "strata" and c.active == "strata"
    assert ai.AiClient.CHECK_INTERVAL >= ai.AiClient.PROBE_TTL  # jede Prüfung fragt frisch


async def test_status_stops_at_first_reachable_backend():
    c, transport, *_ = client({"order": ["strata", "lmstudio", "ollama"]},
                              {("GET", ":8080/v1/models"): {"data": [{"id": "strata"}]}})
    await c.status()
    assert [url for _, url, *_ in transport.calls] == ["http://127.0.0.1:8080/v1/models"]


async def test_requests_track_busy_and_active_backend():
    seen = []

    def answer(body):
        seen.append(c.busy)
        return chat("ok")

    c, transport, vals, _ = client({"lmstudio_model": "m"}, {("POST", ":1234/v1/chat/completions"): answer})
    await c.ask("hi")
    # strata fiel aus, LM Studio sprang ein: Das aktive Backend bestimmt nur die Statusprüfung
    assert seen == [1] and c.busy == 0 and c.active is None


async def test_local_only_request_does_not_change_active_backend():
    routes = {("POST", ":1234/v1/chat/completions"): chat("ok"),
              ("POST", "/v1/messages"): {"content": [{"type": "text", "text": "Cloud"}]},
              ("GET", "/v1/models"): {"data": [{"id": "claude"}]}}
    c, *_ = client({"order": ["anthropic", "lmstudio"], "anthropic_key": "k", "lmstudio_model": "m"}, routes)
    assert (await c.status()).backend == "Anthropic-API"
    assert (await c.ask("geheim", local_only=True)).backend == "LM Studio"
    assert c.active == "anthropic"  # Anfragen ändern das aktive Backend nie
    c.forget()
    assert c.active is None


async def test_failed_request_resets_busy():
    c, *_ = client({"order": ["strata"]})
    with pytest.raises(CommandError):
        await c.ask("hi")
    assert c.busy == 0


def test_validate_suggestions_with_several_candidates():
    cmd = _cmd()
    other = Plugin(id="x", name="X", description="x")

    @other.command("go", "Los", "Macht etwas anderes.")
    async def go(ctx):
        pass

    commands = {cmd.full_id: cmd, "x.go": other.commands[0]}
    choices = {cmd.full_id: {"env": [("beta", "Beta")]}}
    answer = json.dumps({"candidates": [
        {"command": "demo.run", "params": {"env": "beta"}, "reason": "eher das"},
        {"command": "rm.rf", "reason": "gibt es nicht"},
        {"command": "x.go", "reason": "oder das"},
        {"command": "demo.run", "reason": "doppelt"},
        "kaputt",
    ]})
    found, reason = ai.validate_suggestions(answer, commands, choices)
    assert [(s.command, s.reason) for s in found] == [("demo.run", "eher das"), ("x.go", "oder das")]
    assert found[0].params == {"env": "beta"} and reason == ""
    many = json.dumps({"candidates": [{"command": "x.go"}, {"command": "demo.run"}] * 3})
    assert len(ai.validate_suggestions(many, commands, choices)[0]) == 2
    assert ai.validate_suggestions('{"candidates": [], "reason": "nichts da"}', commands, choices) == ([], "nichts da")
    assert ai.validate_suggestions('{"candidates": [{"command": "rm", "reason": "weg"}]}', commands, choices) == \
        ([], "weg")
    assert "bis zu 4" in ai.command_prompt("x", "- a") and '"candidates"' in ai.command_prompt("x", "- a")
