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

import ast
import inspect
import keyword
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter
from typing import Any

from creme import i18n
from creme.api import ID_RE, AgentLaunch, AiAnswer, CommandError, Plugin, UpdateStatus
from creme.i18n import tr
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


def _placeholders(text: str) -> set[str] | None:
    """Namen der Platzhalter ``{name}``. ``None``: keine gültige Vorlage (z.B. einzelne Klammer)."""
    try:
        return {name for _, name, _, _ in Formatter().parse(text) if name is not None}
    except ValueError:
        return None


def _runtime_texts(plugin: Plugin) -> list[str]:
    """Texte aus ``plugin.t("…")``/``ctx.t("…")`` in den Dateien, in denen die Befehle stehen."""
    found: dict[str, None] = {}
    for file in sorted({cmd.handler.__code__.co_filename for cmd in plugin.commands
                        if hasattr(cmd.handler, "__code__")}):
        try:
            tree = ast.parse(Path(file).read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "t"
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found[node.args[0].value] = None
    return list(found)


def missing_translations(plugin: Plugin, language: str) -> list[str]:
    """Texte des Plugins ohne Eintrag im Sprachpaket ``language`` (sie erscheinen dann auf Englisch).

    Geprüft werden alle festen Texte und die wörtlichen Texte in ``plugin.t(…)``/``ctx.t(…)``. Texte aus dem
    Kern (z.B. von ``agent_param()``) zählen nicht. Gleiches in beiden Sprachen ebenfalls eintragen.
    """
    catalog = plugin.catalog(language)
    core = i18n.load_catalog(i18n.FOLDER, language)
    from_core = {*core, *core.values()} - set(plugin.catalog(language))
    static = [t for t in plugin.fixed_texts() if t not in from_core]
    return [t for t in dict.fromkeys([*static, *_runtime_texts(plugin)]) if t not in catalog]


def check_plugin(plugin: Plugin) -> list[str]:
    """Prüft ein Plugin gegen den Vertrag der Kern-API. Leere Liste = alles in Ordnung."""
    problems: list[str] = []
    p = f"[{getattr(plugin, 'id', '?')}]"

    def bad(msg: str) -> None:
        problems.append(f"{p} {msg}")

    if not isinstance(plugin, Plugin):
        return [tr("{plugin} is not a creme.api.Plugin instance", plugin=p)]
    if not ID_RE.match(plugin.id):
        bad(tr("invalid plugin ID"))
    if not plugin.name.strip():
        bad(tr("name is missing"))
    if not plugin.description.strip():
        bad(tr("description is missing"))
    if not plugin.commands and not plugin.themes:
        bad(tr("provides neither commands nor themes"))
    if not isinstance(plugin.core, str) or (plugin.core and not re.fullmatch(r"\d+\.\d+\.\d+", plugin.core)):
        bad(tr("core must be a version such as \"2.0.0\""))

    # ---- Sprachpakete: gleiche Platzhalter wie im Original, sonst erscheint der englische Text
    if plugin.translations is not None:
        known = (list(plugin.translations) if isinstance(plugin.translations, dict)
                 else [p.stem for p in Path(plugin.translations).glob("*.json")])
        if not known:
            bad(tr("translations contains no language packs (<language>.json)"))
        for language in known:
            catalog = plugin.catalog(language)
            if not catalog:
                bad(tr("Language pack {language!r} is empty or unreadable", language=language))
            for text, translated in catalog.items():
                wanted = _placeholders(text)
                if wanted and wanted != _placeholders(translated):
                    bad(tr("Language pack {language!r}: placeholders differ in {text!r}", language=language, text=text))

    # ---- Einstellungen
    defaults = plugin.defaults
    for st in plugin.settings:
        where = tr("Setting {key!r}", key=st.key)
        if not st.key.isidentifier() or keyword.iskeyword(st.key):
            bad(tr("{where}: the key must be a valid identifier", where=where))
        if st.kind not in SETTING_KINDS:
            bad(tr("{where}: unknown type {kind!r}", where=where, kind=st.kind))
            continue
        if not st.label.strip():
            bad(tr("{where}: label is missing", where=where))
        if st.kind in ("choice", "multi") and st.choices is None:
            bad(tr("{where}: type {kind!r} needs choices", where=where, kind=st.kind))
            continue
        if st.kind in ("choice", "multi") and callable(st.choices):
            continue  # Auswahl steht erst zur Laufzeit fest → Default nicht prüfbar
        if st.default is not None and not st.must_exist:
            # Default muss den eigenen Parser/Validator bestehen (Roundtrip über das Textfeld)
            try:
                st.parse(st.default if st.kind in ("bool", "list", "multi") else st.to_text(st.default))
            except ValueError as exc:
                bad(tr("{where}: invalid default value – {exc}", where=where, exc=exc))
        if st.validate is not None and not callable(st.validate):
            bad(tr("{where}: validate is not callable", where=where))
        if not isinstance(st.group, str):
            bad(tr("{where}: group must be a text (name of the tab)", where=where))

    # ---- Befehle
    seen_aliases: set[str] = set()
    for cmd in plugin.commands:
        where = tr("Command {id!r}", id=cmd.id)
        if not ID_RE.match(cmd.id):
            bad(tr("{where}: invalid ID", where=where))
        if not cmd.title.strip():
            bad(tr("{where}: title is missing", where=where))
        if len(cmd.description.strip()) < 10:
            bad(tr("{where}: description is missing or too short", where=where))
        if not inspect.iscoroutinefunction(cmd.handler):
            bad(tr("{where}: handler is not an async function", where=where))
        elif len(inspect.signature(cmd.handler).parameters) != 1:
            bad(tr("{where}: handler must have exactly one parameter (ctx)", where=where))
        if not isinstance(cmd.notifies, str) or (cmd.notifies and not cmd.notifies.strip()):
            bad(tr("{where}: notifies must briefly describe what is reported (text)", where=where))
        if cmd.plugin is not plugin:
            bad(tr("{where}: does not belong to this plugin", where=where))
        for alias in cmd.aliases:
            if alias in seen_aliases:
                bad(tr("{where}: duplicate alias {alias!r}", where=where, alias=alias))
            seen_aliases.add(alias)
        names = [prm.name for prm in cmd.params]
        if len(names) != len(set(names)):
            bad(tr("{where}: duplicate parameter names", where=where))
        for prm in cmd.params:
            if not prm.name.isidentifier():
                bad(tr("{where}: invalid parameter name {name!r}", where=where, name=prm.name))
            if prm.kind not in PARAM_KINDS:
                bad(tr("{where}: parameter {name!r} has unknown type {kind!r}",
                       where=where, name=prm.name, kind=prm.kind))
            if prm.kind in ("choice", "multi"):
                if prm.choices is None:
                    bad(tr("{where}: parameter {name!r} of type {kind!r} needs choices",
                           where=where, name=prm.name, kind=prm.kind))
                elif not callable(prm.choices):  # Funktionen erst zur Laufzeit prüfbar
                    try:
                        value = prm.default_value(defaults)
                        if value is not None:
                            prm.parse(value, prm.resolve_choices(defaults))
                    except Exception as exc:  # noqa: BLE001
                        bad(tr("{where}: faulty default of parameter {name!r} – {exc}",
                               where=where, name=prm.name, exc=exc))
                continue
            if prm.choices is not None:
                bad(tr("{where}: parameter {name!r}: choices only with type 'choice' or 'multi'",
                       where=where, name=prm.name))
            try:
                value = prm.default_value(defaults)
                if value is not None and prm.kind != "bool":
                    prm.parse(value)
            except Exception as exc:  # noqa: BLE001
                bad(tr("{where}: faulty default of parameter {name!r} – {exc}", where=where, name=prm.name, exc=exc))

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
        problems.append(tr("{where}: label is missing", where=where))
    try:
        spec.theme.to_color_system()
    except Exception as exc:  # noqa: BLE001
        problems.append(tr("{where}: invalid colours – {exc}", where=where, exc=exc))
    else:
        ratio = theme_contrast(spec.theme)
        if ratio is not None and ratio < MIN_CONTRAST:
            problems.append(tr("{where}: text/background contrast only {ratio:.1f}:1 (at least {minimum}:1 for "
                               "good readability)",
                               where=where, ratio=ratio, minimum=MIN_CONTRAST))
    mascot = spec.mascot
    if mascot is None:
        return problems
    if not mascot.frames.get("idle"):
        problems.append(tr("{where}: mascot needs at least frames for 'idle'", where=where))
    for state, frames in mascot.frames.items():
        if state not in MASCOT_STATES:
            problems.append(tr("{where}: unknown mascot state {state!r}", where=where, state=state))
        heights = set()
        for i, frame in enumerate(frames):
            try:
                content = Content.from_markup(frame)
            except Exception as exc:  # noqa: BLE001
                problems.append(tr("{where}: frame {state}[{i}] has invalid markup – {exc}",
                                   where=where, state=state, i=i, exc=exc))
                continue
            lines = content.plain.split("\n")
            heights.add(len(lines))
            width = max(Content(l).cell_length for l in lines)
            if width > MAX_MASCOT_WIDTH:
                problems.append(tr("{where}: frame {state}[{i}] is {width} cells wide (max {maximum})",
                                   where=where, state=state, i=i, width=width, maximum=MAX_MASCOT_WIDTH))
        if len(heights) > 1:
            problems.append(tr("{where}: frames of {state!r} have different heights (flicker)",
                               where=where, state=state))
    special = getattr(mascot, "special", None)
    if special is None:
        problems.append(tr("{where}: mascot needs a rare special appearance (Mascot.special)", where=where))
    else:
        idle_heights = {Content.from_markup(f).plain.count("\n") for f in mascot.frames.get("idle", [])}
        if not special.frames:
            problems.append(tr("{where}: special appearance has no frames", where=where))
        for i, frame in enumerate(special.frames):
            try:
                content = Content.from_markup(frame)
            except Exception as exc:  # noqa: BLE001
                problems.append(tr("{where}: frame special[{i}] has invalid markup – {exc}", where=where, i=i, exc=exc))
                continue
            width = max(Content(l).cell_length for l in content.plain.split("\n"))
            if width > MAX_MASCOT_WIDTH:
                problems.append(tr("{where}: frame special[{i}] is {width} cells wide (max {maximum})",
                                   where=where, i=i, width=width, maximum=MAX_MASCOT_WIDTH))
            if idle_heights and content.plain.count("\n") not in idle_heights:
                problems.append(tr("{where}: frame special[{i}] has a different height than idle (flicker)",
                                   where=where, i=i))
        if not 0 < special.chance <= 0.25:
            problems.append(tr("{where}: special appearance should be rare (chance 0 < x ≤ 0.25, is {chance})",
                               where=where, chance=special.chance))
        if special.interval < 0.05:
            problems.append(tr("{where}: interval of the special appearance is too small ({interval}s)",
                               where=where, interval=special.interval))
    for state, mapping in mascot.frame_quips.items():
        count = len(mascot.frames.get(state, []))
        bad_idx = [i for i in mapping if not 0 <= i < count]
        if state not in mascot.frames or bad_idx:
            problems.append(tr("{where}: frame_quips for {state!r} refers to missing frames {frames}",
                               where=where, state=state, frames=bad_idx))
    for state, value in mascot.interval.items():
        if value < 0.05:
            problems.append(tr("{where}: interval for {state!r} is too small ({value}s)",
                               where=where, state=state, value=value))
    problems.extend(_check_achievement_quips(where, mascot.quips.get("achievement")))
    persona = getattr(mascot, "persona", None)
    if persona is not None:
        if not isinstance(persona, str) or not persona.strip():
            problems.append(tr("{where}: the mascot's persona is empty (omit it or describe it)", where=where))
        elif len(persona) > MAX_PERSONA:
            problems.append(tr("{where}: the mascot's persona is too long ({count} characters, max {maximum})",
                               where=where, count=len(persona), maximum=MAX_PERSONA))
    return problems


def _check_achievement_quips(where: str, quips: Any) -> list[str]:
    """Jedes Maskottchen braucht eigene Sprüche für neu erreichte Achievements."""
    from textual.content import Content

    quips = [q for q in (quips or []) if isinstance(q, str) and q.strip()]
    if len(quips) < MIN_ACHIEVEMENT_QUIPS:
        return [tr('{where}: mascot needs at least {minimum} quips for achievements (quips["achievement"], '
                   "placeholder {{title}} allowed), has {count}",
                   where=where, minimum=MIN_ACHIEVEMENT_QUIPS, count=len(quips))]
    problems = []
    for q in quips:
        rest = q.replace("{title}", "")
        if "{" in rest or "}" in rest:
            problems.append(tr("{where}: achievement quip {quip!r} – only the placeholder {{title}} is allowed",
                               where=where, quip=q))
        try:
            Content.from_markup(q.replace("{title}", tr("Title")))
        except Exception as exc:  # noqa: BLE001
            problems.append(tr("{where}: achievement quip {quip!r} has invalid markup – {exc}",
                               where=where, quip=q, exc=exc))
    return problems


def check_registry(registry: Any) -> list[str]:
    """Prüft alle geladenen Plugins plus Kollisionen über Plugin-Grenzen hinweg."""
    problems = [tr("Load error {source}: {message}", source=e.source, message=e.message) for e in registry.errors]
    aliases: dict[str, str] = {}
    for loaded in registry.plugins.values():
        problems.extend(check_plugin(loaded.plugin))
        for cmd in loaded.plugin.commands:
            for alias in cmd.aliases:
                if alias in aliases and aliases[alias] != cmd.full_id:
                    problems.append(tr("Duplicate alias {alias!r}: {other} and {full_id}",
                                       alias=alias, other=aliases[alias], full_id=cmd.full_id))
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
    settings: list[str] = field(default_factory=list)  # ctx.open_settings(): Bereich, "" = eigenes Plugin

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
    ``ctx.open_settings()`` öffnet nichts, die Wünsche stehen in ``result.settings``.
    ``ctx.notify()`` zeigt nichts an, die Meldungen landen in ``result.notifications``.
    ``notifications=False`` simuliert, dass der Nutzer sie nicht eingeschaltet hat.
    """
    cmd = next((c for c in plugin.commands if c.id == command_id), None)
    if cmd is None:
        raise KeyError(tr("{id} has no command {command_id!r}", id=plugin.id, command_id=command_id))
    plugin.localize()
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
            raise CommandError(tr("No terminal found."), hint=tr("Check Settings: Coding agents."))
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
                raise CommandError(tr("AI functions are switched off."),
                                   hint=tr("Ctrl+P → “Settings: AI functions” → enable."))
            prompts.append(prompt)
            text = ai(prompt) if callable(ai) else str(ai)
            return AiAnswer(text, tr("Test AI"), "fake", True)

    restarts: list[bool] = []
    opened: list[str] = []
    sent: list[SentNotification] = []

    async def fake_notify(text: str, title: str, kind: str) -> bool:
        if notifications:
            sent.append(SentNotification(text, title, kind))
        return notifications

    record = await execute(cmd, dict(params or {}), config, lambda _r, _l: None, fake_clipboard,
                           fake_updates if updates is not None else None, launcher, FakeAi(),
                           lambda: restarts.append(True), fake_notify,
                           opened.append)
    return CommandResult(record, copied, launches, prompts, bool(restarts), sent, opened)
