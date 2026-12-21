"""Test-Werkzeuge für cremetui und Plugins.

* :func:`check_plugin` / :func:`check_registry` – Vertragsprüfung: erkennt Inkompatibilitäten
  zwischen Plugin und Kern-API (ungültige IDs, fehlende Beschreibungen, kaputte Defaults,
  unlesbares Theme-Markup, Tasten-/Alias-Kollisionen …).
* :func:`run_command` – führt einen Plugin-Befehl isoliert aus (ohne UI) und liefert
  Ergebnis + Ausgabe, ideal für Plugin-Unit-Tests.

Beispiel für einen Plugin-Test::

    from creme.testing import check_plugin, run_command
    from mein_plugin import plugin

    def test_vertrag():
        assert check_plugin(plugin) == []

    async def test_greet():
        result = await run_command(plugin, "greet", params={"name": "Ada"})
        assert result.ok and "Ada" in result.output

Alle Plugins (inkl. eigener) prüfen: ``creme check``.
"""

from __future__ import annotations

import inspect
import keyword
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from creme.api import ID_RE, AgentLaunch, AiAnswer, CommandError, Plugin, UpdateStatus
from creme.runner import OutputLine, RunRecord, execute

PARAM_KINDS = {"str", "int", "float", "bool", "choice", "multi"}
SETTING_KINDS = {"str", "path", "int", "float", "bool", "list", "choice", "multi"}
MASCOT_STATES = ("idle", "working", "success", "error", "sleep")
MIN_ACHIEVEMENT_QUIPS = 3  # Pflicht: Sprüche des Maskottchens für ein neues Achievement
MAX_MASCOT_WIDTH = 32
MIN_CONTRAST = 4.5  # WCAG AA für normalen Text
MAX_PERSONA = 2000  # Zeichen: System-Prompt des Maskottchens kurz halten


def theme_contrast(theme: Any) -> float | None:
    """Kontrastverhältnis foreground/background eines Themes (None, wenn nicht gesetzt)."""
    from textual.color import Color

    if not theme.foreground or not theme.background:
        return None

    def luminance(c: Color) -> float:
        def ch(v: int) -> float:
            v = v / 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b)

    a, b = luminance(Color.parse(theme.foreground)), luminance(Color.parse(theme.background))
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def check_plugin(plugin: Plugin) -> list[str]:
    """Prüft ein Plugin gegen den Vertrag der Kern-API. Leere Liste = alles in Ordnung."""
    problems: list[str] = []
    p = f"[{getattr(plugin, 'id', '?')}]"

    def bad(msg: str) -> None:
        problems.append(f"{p} {msg}")

    if not isinstance(plugin, Plugin):
        return [f"{p} ist keine creme.api.Plugin-Instanz"]
    if not ID_RE.match(plugin.id):
        bad("ungültige Plugin-ID")
    if not plugin.name.strip():
        bad("Name fehlt")
    if not plugin.description.strip():
        bad("Beschreibung fehlt")
    if not plugin.commands and not plugin.themes:
        bad("stellt weder Befehle noch Themes bereit")

    # ---- Einstellungen
    defaults = plugin.defaults
    for st in plugin.settings:
        where = f"Einstellung {st.key!r}"
        if not st.key.isidentifier() or keyword.iskeyword(st.key):
            bad(f"{where}: Schlüssel muss ein gültiger Bezeichner sein")
        if st.kind not in SETTING_KINDS:
            bad(f"{where}: unbekannter Typ {st.kind!r}")
            continue
        if not st.label.strip():
            bad(f"{where}: Label fehlt")
        if st.kind in ("choice", "multi") and st.choices is None:
            bad(f"{where}: Typ {st.kind!r} braucht choices")
            continue
        if st.kind in ("choice", "multi") and callable(st.choices):
            continue  # Auswahl steht erst zur Laufzeit fest → Default nicht prüfbar
        if st.default is not None and not st.must_exist:
            # Default muss den eigenen Parser/Validator bestehen (Roundtrip über das Textfeld)
            try:
                st.parse(st.default if st.kind in ("bool", "list", "multi") else st.to_text(st.default))
            except ValueError as exc:
                bad(f"{where}: Standardwert ungültig – {exc}")
        if st.validate is not None and not callable(st.validate):
            bad(f"{where}: validate ist nicht aufrufbar")
        if not isinstance(st.group, str):
            bad(f"{where}: group muss ein Text sein (Name des Tabs)")

    # ---- Befehle
    seen_aliases: set[str] = set()
    for cmd in plugin.commands:
        where = f"Befehl {cmd.id!r}"
        if not ID_RE.match(cmd.id):
            bad(f"{where}: ungültige ID")
        if not cmd.title.strip():
            bad(f"{where}: Titel fehlt")
        if len(cmd.description.strip()) < 10:
            bad(f"{where}: Beschreibung fehlt oder ist zu knapp")
        if not inspect.iscoroutinefunction(cmd.handler):
            bad(f"{where}: Handler ist keine async-Funktion")
        elif len(inspect.signature(cmd.handler).parameters) != 1:
            bad(f"{where}: Handler muss genau einen Parameter (ctx) haben")
        if not isinstance(cmd.notifies, str) or (cmd.notifies and not cmd.notifies.strip()):
            bad(f"{where}: notifies muss kurz beschreiben, was gemeldet wird (Text)")
        if cmd.plugin is not plugin:
            bad(f"{where}: gehört nicht zu diesem Plugin")
        for alias in cmd.aliases:
            if alias in seen_aliases:
                bad(f"{where}: Alias {alias!r} doppelt")
            seen_aliases.add(alias)
        names = [prm.name for prm in cmd.params]
        if len(names) != len(set(names)):
            bad(f"{where}: doppelte Parameternamen")
        for prm in cmd.params:
            if not prm.name.isidentifier():
                bad(f"{where}: Parametername {prm.name!r} ungültig")
            if prm.kind not in PARAM_KINDS:
                bad(f"{where}: Parameter {prm.name!r} hat unbekannten Typ {prm.kind!r}")
            if prm.kind in ("choice", "multi"):
                if prm.choices is None:
                    bad(f"{where}: Parameter {prm.name!r} vom Typ {prm.kind!r} braucht choices")
                elif not callable(prm.choices):  # Funktionen erst zur Laufzeit prüfbar
                    try:
                        value = prm.default_value(defaults)
                        if value is not None:
                            prm.parse(value, prm.resolve_choices(defaults))
                    except Exception as exc:  # noqa: BLE001
                        bad(f"{where}: Default von Parameter {prm.name!r} fehlerhaft – {exc}")
                continue
            if prm.choices is not None:
                bad(f"{where}: Parameter {prm.name!r}: choices nur bei Typ 'choice' oder 'multi'")
            try:
                value = prm.default_value(defaults)
                if value is not None and prm.kind != "bool":
                    prm.parse(value)
            except Exception as exc:  # noqa: BLE001
                bad(f"{where}: Default von Parameter {prm.name!r} fehlerhaft – {exc}")

    # ---- Themes: Pflicht ist je Familie genau eine dunkle und eine helle Variante
    from creme.themes import validate_families

    problems.extend(f"{p} {m}" for m in validate_families(plugin.themes)[1])
    for spec in plugin.themes:
        problems.extend(f"{p} {m}" for m in _check_theme(spec))
    return problems


def _check_theme(spec: Any) -> list[str]:
    from textual.content import Content

    problems: list[str] = []
    where = f"Theme {spec.name!r}"
    if not spec.label.strip():
        problems.append(f"{where}: Label fehlt")
    try:
        spec.theme.to_color_system()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"{where}: Farben ungültig – {exc}")
    else:
        ratio = theme_contrast(spec.theme)
        if ratio is not None and ratio < MIN_CONTRAST:
            problems.append(f"{where}: Kontrast Schrift/Hintergrund nur {ratio:.1f}:1 "
                            f"(mindestens {MIN_CONTRAST}:1 für gute Lesbarkeit)")
    mascot = spec.mascot
    if mascot is None:
        return problems
    if not mascot.frames.get("idle"):
        problems.append(f"{where}: Maskottchen braucht mindestens Frames für 'idle'")
    for state, frames in mascot.frames.items():
        if state not in MASCOT_STATES:
            problems.append(f"{where}: unbekannter Maskottchen-Zustand {state!r}")
        heights = set()
        for i, frame in enumerate(frames):
            try:
                content = Content.from_markup(frame)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{where}: Frame {state}[{i}] hat ungültiges Markup – {exc}")
                continue
            lines = content.plain.split("\n")
            heights.add(len(lines))
            width = max(Content(l).cell_length for l in lines)
            if width > MAX_MASCOT_WIDTH:
                problems.append(f"{where}: Frame {state}[{i}] ist {width} Zellen breit (max {MAX_MASCOT_WIDTH})")
        if len(heights) > 1:
            problems.append(f"{where}: Frames von {state!r} sind unterschiedlich hoch (Flackern)")
    special = getattr(mascot, "special", None)
    if special is None:
        problems.append(f"{where}: Maskottchen braucht einen seltenen Spezialauftritt (Mascot.special)")
    else:
        idle_heights = {Content.from_markup(f).plain.count("\n") for f in mascot.frames.get("idle", [])}
        if not special.frames:
            problems.append(f"{where}: Spezialauftritt hat keine Frames")
        for i, frame in enumerate(special.frames):
            try:
                content = Content.from_markup(frame)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{where}: Frame special[{i}] hat ungültiges Markup – {exc}")
                continue
            width = max(Content(l).cell_length for l in content.plain.split("\n"))
            if width > MAX_MASCOT_WIDTH:
                problems.append(f"{where}: Frame special[{i}] ist {width} Zellen breit (max {MAX_MASCOT_WIDTH})")
            if idle_heights and content.plain.count("\n") not in idle_heights:
                problems.append(f"{where}: Frame special[{i}] ist anders hoch als idle (Flackern)")
        if not 0 < special.chance <= 0.25:
            problems.append(f"{where}: Spezialauftritt soll selten sein (chance 0 < x ≤ 0.25, ist {special.chance})")
        if special.interval < 0.05:
            problems.append(f"{where}: Intervall des Spezialauftritts zu klein ({special.interval}s)")
    for state, mapping in mascot.frame_quips.items():
        count = len(mascot.frames.get(state, []))
        bad_idx = [i for i in mapping if not 0 <= i < count]
        if state not in mascot.frames or bad_idx:
            problems.append(f"{where}: frame_quips für {state!r} verweist auf fehlende Frames {bad_idx}")
    for state, value in mascot.interval.items():
        if value < 0.05:
            problems.append(f"{where}: Intervall für {state!r} zu klein ({value}s)")
    problems.extend(_check_achievement_quips(where, mascot.quips.get("achievement")))
    persona = getattr(mascot, "persona", None)
    if persona is not None:
        if not isinstance(persona, str) or not persona.strip():
            problems.append(f"{where}: Persona des Maskottchens ist leer (weglassen oder beschreiben)")
        elif len(persona) > MAX_PERSONA:
            problems.append(f"{where}: Persona des Maskottchens ist zu lang ({len(persona)} Zeichen, "
                            f"max {MAX_PERSONA})")
    return problems


def _check_achievement_quips(where: str, quips: Any) -> list[str]:
    """Jedes Maskottchen braucht eigene Sprüche für neu erreichte Achievements."""
    from textual.content import Content

    quips = [q for q in (quips or []) if isinstance(q, str) and q.strip()]
    if len(quips) < MIN_ACHIEVEMENT_QUIPS:
        return [f"{where}: Maskottchen braucht mindestens {MIN_ACHIEVEMENT_QUIPS} Sprüche für "
                f"Achievements (quips[\"achievement\"], Platzhalter {{title}} erlaubt), hat {len(quips)}"]
    problems = []
    for q in quips:
        rest = q.replace("{title}", "")
        if "{" in rest or "}" in rest:
            problems.append(f"{where}: Achievement-Spruch {q!r} – nur der Platzhalter {{title}} ist erlaubt")
        try:
            Content.from_markup(q.replace("{title}", "Titel"))
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{where}: Achievement-Spruch {q!r} hat ungültiges Markup – {exc}")
    return problems


def check_registry(registry: Any) -> list[str]:
    """Prüft alle geladenen Plugins plus Kollisionen über Plugin-Grenzen hinweg."""
    problems = [f"Ladefehler {e.source}: {e.message}" for e in registry.errors]
    aliases: dict[str, str] = {}
    for loaded in registry.plugins.values():
        problems.extend(check_plugin(loaded.plugin))
        for cmd in loaded.plugin.commands:
            for alias in cmd.aliases:
                if alias in aliases and aliases[alias] != cmd.full_id:
                    problems.append(f"Alias {alias!r} doppelt: {aliases[alias]} und {cmd.full_id}")
                aliases[alias] = cmd.full_id
    return problems


@dataclass
class SentNotification:
    """Eine Meldung über ``ctx.notify``."""

    text: str
    title: str
    kind: str


@dataclass
class CommandResult:
    record: RunRecord
    clipboard: list[str] = field(default_factory=list)  # Texte aus ctx.copy_to_clipboard
    launches: list[AgentLaunch] = field(default_factory=list)  # Aufrufe von ctx.launch_agent
    ai_prompts: list[str] = field(default_factory=list)  # Anfragen über ctx.ask_ai
    restart: bool = False  # ctx.request_restart() aufgerufen
    notifications: list[SentNotification] = field(default_factory=list)  # Aufrufe von ctx.notify

    @property
    def ok(self) -> bool:
        return self.record.status == "ok"

    @property
    def status(self) -> str:
        return self.record.status

    @property
    def message(self) -> str:
        return self.record.message

    @property
    def lines(self) -> list[OutputLine]:
        return self.record.lines

    @property
    def output(self) -> str:
        return "\n".join(l.text for l in self.record.lines)

    def has(self, level: str, text: str) -> bool:
        return any(l.level == level and text in l.text for l in self.record.lines)


async def run_command(
    plugin: Plugin, command_id: str, params: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None, clipboard: bool = True,
    updates: UpdateStatus | None = None,
    agents: Sequence[str] | None = None,
    agent_settings: dict[str, Any] | None = None,
    terminal: str | None = "fake-terminal",
    ai: str | Callable[[str], str] | None = None,
    notifications: bool = True,
) -> CommandResult:
    """Führt einen Befehl ohne UI aus. ``settings`` überschreibt die Plugin-Defaults.

    Die echte Zwischenablage bleibt unberührt: Kopierte Texte landen in ``result.clipboard``.
    ``clipboard=False`` simuliert, dass Kopieren nicht möglich ist.
    ``updates`` ist das Ergebnis von ``ctx.check_for_updates()`` (ohne Angabe: „nicht verfügbar“).
    ``ctx.launch_agent`` startet nichts: Aufrufe landen in ``result.launches``. ``agents`` sind die
    IDs der „installierten“ Agents (ohne Angabe: alle bekannten, ``[]`` = keiner),
    ``agent_settings`` die gemeinsamen Agent-Einstellungen (z.B. ``{"default_agent": "codex"}``),
    ``terminal`` der Name des „gefundenen“ Terminals (``None`` = keins, Start schlägt fehl).
    ``ai`` simuliert ``ctx.ask_ai``: ein fester Antworttext oder eine Funktion ``prompt → text``
    (darf ``CommandError`` werfen, z.B. „kein Backend erreichbar“). Ohne Angabe ist die KI aus.
    Die Prompts landen in ``result.ai_prompts``; es geht nie eine Anfrage nach draussen.
    ``ctx.request_restart()`` startet nichts neu, sondern setzt ``result.restart``.
    ``ctx.notify()`` zeigt nichts an, die Meldungen landen in ``result.notifications``.
    ``notifications=False`` simuliert, dass der Nutzer sie nicht eingeschaltet hat.
    """
    cmd = next((c for c in plugin.commands if c.id == command_id), None)
    if cmd is None:
        raise KeyError(f"{plugin.id} hat keinen Befehl {command_id!r}")
    config = {**plugin.defaults, **(settings or {})}
    copied: list[str] = []

    async def fake_clipboard(text: str) -> bool:
        if clipboard:
            copied.append(text)
        return clipboard

    async def fake_updates() -> UpdateStatus:
        return updates

    from creme.agents import AGENTS, AgentLauncher, agent_values

    known = {a.id: a.exe for a in AGENTS}
    present = {known[i] for i in (known if agents is None else agents) if i in known}
    launches: list[AgentLaunch] = []

    def fake_build(exe: str, args: list[str], cwd: Path, title: str, **_kw: Any) -> tuple[list[str], dict]:
        if not terminal:
            raise CommandError("Kein Terminal gefunden.", hint="Einstellungen: Coding-Agents prüfen.")
        return [terminal, exe, *args], {"cwd": str(cwd)}

    class RecordingLauncher(AgentLauncher):
        def launch(self, *a: Any, **kw: Any) -> AgentLaunch:
            result = super().launch(*a, **kw)
            launches.append(result)
            return result

    launcher = RecordingLauncher(values=lambda: agent_values(agent_settings),
                                 which=lambda exe: f"/fake/bin/{exe}" if exe in present else None,
                                 build=fake_build, start=lambda _cmd, _opts: None)
    prompts: list[str] = []

    class FakeAi:
        def available(self) -> bool:
            return ai is not None

        async def ask(self, prompt: str, *, system: str = "", max_tokens: int | None = None,
                      local_only: bool = False) -> AiAnswer:
            if ai is None:
                raise CommandError("KI-Funktionen sind ausgeschaltet.",
                                   hint="Ctrl+P → „Einstellungen: KI-Funktionen“ → aktivieren.")
            prompts.append(prompt)
            text = ai(prompt) if callable(ai) else str(ai)
            return AiAnswer(text, "Test-KI", "fake", True)

    restarts: list[bool] = []
    sent: list[SentNotification] = []

    async def fake_notify(text: str, title: str, kind: str) -> bool:
        if notifications:
            sent.append(SentNotification(text, title, kind))
        return notifications

    record = await execute(cmd, dict(params or {}), config, lambda _r, _l: None, fake_clipboard,
                           fake_updates if updates is not None else None, launcher, FakeAi(),
                           lambda: restarts.append(True), fake_notify)
    return CommandResult(record, copied, launches, prompts, bool(restarts), sent)
