"""Öffentliche Plugin-API von cremetui.

Ein Plugin ist ein Python-Modul, das eine Variable ``plugin`` (eine :class:`Plugin`-Instanz)
bereitstellt. Ein Plugin kann Befehle und/oder Themes beitragen::

    from creme.api import Plugin, Param, CommandContext

    plugin = Plugin(id="hello", name="Hallo", description="Beispiel")

    @plugin.command("greet", "Grüssen", "Gibt einen Gruss aus.",
                    params=[Param("name", "Name", default="Welt")])
    async def greet(ctx: CommandContext) -> None:
        ctx.success(f"Hallo {ctx.params['name']}!")

Erwartete Fehler meldet ein Befehl über ``raise CommandError("…", hint="…")`` –
sie erscheinen ohne Traceback. Alles andere wird als Plugin-Fehler inkl. Traceback geloggt.
"""

from __future__ import annotations

import asyncio
import inspect
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

from creme import i18n
from creme.i18n import tr

if TYPE_CHECKING:
    from textual.theme import Theme

__all__ = [
    "AgentInfo",
    "AiAnswer",
    "AgentLaunch",
    "Command",
    "CommandContext",
    "CommandError",
    "Mascot",
    "Special",
    "Param",
    "Plugin",
    "ProcessResult",
    "Setting",
    "ThemeSpec",
    "UpdateStatus",
    "agent_param",
    "installed_agents",
    "open_path",
    "pixel_art",
]

SETTINGS_AREAS = ("general", "appearance", "agents", "ai", "notifications", "plugins", "hotkeys")  # für CommandContext.open_settings
ID_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
Level = Literal["out", "err", "cmd", "info", "step", "success", "warn", "error"]
ParamKind = Literal["str", "int", "float", "bool", "choice", "multi"]
SettingKind = Literal["str", "path", "int", "float", "bool", "list", "choice", "multi"]
Choices = Sequence[tuple[str, str]]  # (Wert, Anzeigetext)


def _normalize_choices(raw: Choices | None) -> list[tuple[str, str]]:
    return [(str(v), str(label)) for v, label in (raw or ())]


class CommandError(Exception):
    """Erwarteter, verständlicher Fehler eines Befehls (ohne Traceback angezeigt)."""

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


# --------------------------------------------------------------------------- Parameter


@dataclass(frozen=True)
class Param:
    """Eingabeparameter eines Befehls; wird vor dem Ausführen per Dialog abgefragt.

    Auswahl statt Tippen: ``kind="choice"`` (genau ein Wert, Liste mit Optionsfeldern) bzw.
    ``kind="multi"`` (beliebig viele Werte, Liste mit Häkchen; Ergebnis ist eine Liste, auch leer).
    ``choices`` sind (Wert, Anzeigetext)-Paare oder eine Funktion ``choices(config)``, die sie
    liefert. Eine solche Funktion läuft vor dem Dialog in einem Hintergrund-Thread: Sie darf also
    langsam sein (z.B. ein Programm aufrufen), aber nichts ausgeben. Wirft sie eine Exception,
    zeigt der Dialog eine leere Liste mit Fehlerhinweis. ``default`` wählt vor (bei ``multi`` eine
    Liste). Ohne Auswahl gilt wie bei Textfeldern der Standardwert.
    """

    name: str
    label: str
    description: str = ""
    kind: ParamKind = "str"
    default: Any = None  # Wert oder Callable(config) -> Wert
    required: bool = False
    placeholder: str = ""
    choices: Choices | Callable[[dict[str, Any]], Choices] | None = field(default=None, compare=False)

    def default_value(self, config: dict[str, Any]) -> Any:
        return self.default(config) if callable(self.default) else self.default

    def resolve_choices(self, config: dict[str, Any]) -> list[tuple[str, str]]:
        """Optionen als (Wert, Anzeigetext). Ruft eine ``choices``-Funktion mit der Konfiguration auf."""
        raw = self.choices(config) if callable(self.choices) else self.choices
        return _normalize_choices(raw)

    def parse(self, raw: Any, choices: Choices | None = None) -> Any:
        """Wandelt eine Eingabe in den Zieltyp. Wirft ValueError mit Klartext-Meldung.

        Bei ``choice``/``multi`` prüft ``choices`` (die aufgelösten Optionen) die Auswahl.
        """
        if self.kind == "bool":
            return bool(raw)
        if self.kind in ("choice", "multi"):
            allowed = None if choices is None else {v for v, _ in _normalize_choices(choices)}
            if self.kind == "multi":
                items = list(raw) if isinstance(raw, (list, tuple, set)) else ([] if raw in (None, "") else [raw])
                value = [str(i) for i in items]
                unknown = [v for v in value if allowed is not None and v not in allowed]
                if unknown:
                    raise ValueError(tr("“{label}”: unknown choice {values}.",
                                        label=self.label, values=', '.join(unknown)))
                if self.required and not value:
                    raise ValueError(tr("“{label}” needs at least one choice.", label=self.label))
                return value
            if raw in (None, ""):
                return None  # Aufrufer setzt ggf. den Standardwert ein
            if allowed is not None and str(raw) not in allowed:
                raise ValueError(tr("“{label}”: invalid choice {raw!r}.", label=self.label, raw=raw))
            return str(raw)
        text = "" if raw is None else str(raw).strip()
        if not text:
            return None  # Aufrufer setzt ggf. den Standardwert ein
        try:
            if self.kind == "int":
                return int(text)
            if self.kind == "float":
                return float(text.replace(",", "."))
        except ValueError:
            kind = tr("a whole number") if self.kind == "int" else tr("a number")
            raise ValueError(tr("“{label}” must be {kind}.", label=self.label, kind=kind)) from None
        return text


# --------------------------------------------------------------------------- Einstellungen


@dataclass(frozen=True)
class Setting:
    """Dauerhafte Plugin-Einstellung, bearbeitbar über den Einstellungs-Dialog (Ctrl+E).

    Hat ein Plugin mindestens eine ``required``-Einstellung, wird der Dialog bei der ersten
    Verwendung automatisch gezeigt (Erstkonfiguration). Werte landen in ``settings.json``.

    ``validate`` kann zusätzlich prüfen und gibt eine Fehlermeldung oder ``None`` zurück.
    """

    key: str
    label: str
    description: str = ""
    kind: SettingKind = "str"
    default: Any = None
    required: bool = False
    must_exist: bool = False  # nur 'path': Pfad muss existieren
    validate: Callable[[Any], str | None] | None = field(default=None, compare=False)
    # nur 'choice' (genau ein Wert) und 'multi' (Liste von Werten): erlaubte Werte als
    # (Wert, Anzeigetext). Darf eine Funktion sein, wenn die Auswahl erst zur Laufzeit feststeht.
    choices: Choices | Callable[[], Choices] | None = field(default=None, compare=False)
    # additiv ergänzt: Tab im Einstellungs-Dialog. Hat mindestens eine Einstellung eines Plugins
    # eine Gruppe, zeigt der Dialog Tabs (Reihenfolge wie das erste Auftreten). Ohne Gruppe: „Allgemein“.
    group: str = ""

    def resolve_choices(self) -> list[tuple[str, str]]:
        raw = self.choices() if callable(self.choices) else (self.choices or ())
        return [(str(v), str(label)) for v, label in raw]

    def to_text(self, value: Any) -> str:
        """Wert → Text für ein Eingabefeld (Listen: ein Eintrag pro Zeile)."""
        if value is None:
            return ""
        if self.kind == "list":
            return "\n".join(str(v) for v in value) if isinstance(value, (list, tuple)) else str(value)
        return str(value)

    def parse(self, raw: Any) -> Any:
        """Eingabe → Wert inkl. Prüfung. Wirft ValueError mit Klartext-Meldung."""
        if self.kind == "bool":
            value: Any = bool(raw)
        elif self.kind == "choice":
            allowed = [v for v, _ in self.resolve_choices()]
            value = None if raw in (None, "") else str(raw)
            if value is None:
                if self.required:
                    raise ValueError(tr("“{label}”: please choose an option.", label=self.label))
                return None
            if value not in allowed:
                raise ValueError(tr("“{label}”: invalid choice {value!r}.", label=self.label, value=value))
        elif self.kind == "multi":
            allowed = {v for v, _ in self.resolve_choices()}
            items = list(raw) if isinstance(raw, (list, tuple, set)) else ([] if not raw else [raw])
            value = [str(i) for i in items]
            unknown = [v for v in value if v not in allowed]
            if unknown:
                raise ValueError(tr("“{label}”: unknown choice {values}.", label=self.label, values=', '.join(unknown)))
            if self.required and not value:
                raise ValueError(tr("“{label}” needs at least one choice.", label=self.label))
        elif self.kind == "list":
            items = raw if isinstance(raw, (list, tuple)) else str(raw or "").splitlines()
            value = [str(i).strip() for i in items if str(i).strip()]
            if self.required and not value:
                raise ValueError(tr("“{label}” needs at least one entry.", label=self.label))
        else:
            text = "" if raw is None else str(raw).strip()
            if not text:
                if self.required:
                    raise ValueError(tr("“{label}” is required.", label=self.label))
                return None
            if self.kind == "int":
                try:
                    value = int(text)
                except ValueError:
                    raise ValueError(tr("“{label}” must be a whole number.", label=self.label)) from None
            elif self.kind == "float":
                try:
                    value = float(text.replace(",", "."))
                except ValueError:
                    raise ValueError(tr("“{label}” must be a number.", label=self.label)) from None
            elif self.kind == "path":
                value = str(Path(text.strip('"')).expanduser())
                if self.must_exist and not Path(value).exists():
                    raise ValueError(tr("“{label}”: path does not exist: {value}", label=self.label, value=value))
            else:
                value = text
        if self.validate is not None:
            problem = self.validate(value)
            if problem:
                raise ValueError(tr("“{label}”: {problem}", label=self.label, problem=problem))
        return value


# --------------------------------------------------------------------------- Befehle

Handler = Callable[["CommandContext"], Awaitable[None]]


@dataclass
class Command:
    id: str
    title: str
    description: str
    handler: Handler
    params: tuple[Param, ...] = ()
    aliases: tuple[str, ...] = ()
    hotkey: str | None = None
    confirm: str | None = None  # Text einer Sicherheitsabfrage vor dem Ausführen
    plugin: Plugin | None = field(default=None, repr=False)
    # Meldet der Befehl selbst etwas über ``ctx.notify``? Dann hier kurz, was (für die Einstellungen),
    # z.B. "Neue PRs, bei denen du Reviewer bist". Leer = nein. (additiv ergänzt)
    notifies: str = ""

    @property
    def full_id(self) -> str:
        return f"{self.plugin.id}.{self.id}" if self.plugin else self.id


# --------------------------------------------------------------------------- Themes


@dataclass
class Special:
    """Seltener Spezialauftritt eines Maskottchens (z.B. Piratenmodus, HTTP 418).

    Wird nur im Ruhezustand gezeigt: Nach jedem vollständigen ``idle``-Durchlauf startet er mit
    Wahrscheinlichkeit ``chance``. Er läuft ``repeats``-mal durch, dann geht es normal weiter.
    Solange er läuft, steht ``quip`` in der Sprechblase. Er soll überraschen, also selten sein.
    """

    frames: list[str]
    quip: str = ""
    interval: float = 0.5
    repeats: int = 2
    chance: float = 0.04  # bei ~12 s pro idle-Durchlauf ≈ alle 5 Minuten


@dataclass
class Mascot:
    """Animiertes Maskottchen. Frames sind Textual-Markup (``[$accent]…[/]`` erlaubt).

    Zustände: ``idle``, ``working``, ``success``, ``error``, ``sleep``.
    """

    frames: dict[str, list[str]]
    interval: dict[str, float] = field(default_factory=dict)
    quips: dict[str, list[str]] = field(default_factory=dict)
    # Optional: fester Spruch für einzelne Frames, z.B. {"idle": {12: "Arrr!"}}. Solange ein
    # solcher Frame zu sehen ist, ersetzt er den zufälligen Spruch des Zustands.
    frame_quips: dict[str, dict[int, str]] = field(default_factory=dict)
    # Pflicht für eingebaute Maskottchen (creme check meldet das Fehlen): seltener Spezialauftritt
    special: Special | None = None
    # additiv ergänzt, optional: System-Prompt für Charakter und Ton der Figur. Nur damit (und mit
    # eingeschalteten KI-Funktionen) erzeugt cremetui nach einem Lauf passende Sprüche per KI; die
    # festen ``quips`` bleiben immer der Fallback.
    persona: str | None = None

    def quip_for(self, state: str, frame: int) -> str | None:
        if state == "special":
            return self.special.quip if self.special and self.special.quip else None
        frames = self.frames_for(state)
        return self.frame_quips.get(state if state in self.frames else "idle", {}).get(frame % len(frames))

    def frames_for(self, state: str) -> list[str]:
        if state == "special" and self.special and self.special.frames:
            return self.special.frames
        return self.frames.get(state) or self.frames.get("idle") or [""]

    def interval_for(self, state: str) -> float:
        if state == "special" and self.special:
            return self.special.interval
        return self.interval.get(state, 0.8)


def pixel_art(rows: Sequence[str], palette: dict[str, str], transparent: str = ".") -> str:
    """Wandelt Pixel-Art in Maskottchen-Markup um (2 Pixel übereinander pro Terminal-Zelle).

    ``rows`` ist ein Raster aus Zeichen, ``palette`` ordnet jedem Zeichen eine Farbe zu
    (``#rrggbb`` oder Theme-Variable wie ``$accent``). ``transparent`` bleibt durchsichtig,
    so passt die Figur auf jeden Hintergrund. Eine ungerade Zeilenzahl wird unten aufgefüllt.

    Beispiel: ``pixel_art([".RR.", "RRRR"], {"R": "#ff0000"})`` ergibt ein rotes Halbrund.
    """
    rows = [str(r) for r in rows]
    width = max((len(r) for r in rows), default=0)
    rows = [r.ljust(width, transparent) for r in rows]
    if len(rows) % 2:
        rows.append(transparent * width)
    unknown = {c for r in rows for c in r if c != transparent and c not in palette}
    if unknown:
        raise ValueError(tr("Colours missing from the palette: {colours}", colours=''.join(sorted(unknown))))

    lines: list[str] = []
    for top, bottom in zip(rows[0::2], rows[1::2]):
        cells: list[tuple[str, str]] = []  # (Stil, Zeichen)
        for t, b in zip(top, bottom):
            ct = palette.get(t) if t != transparent else None
            cb = palette.get(b) if b != transparent else None
            if ct and cb:
                cells.append((ct if ct == cb else f"{ct} on {cb}", "█" if ct == cb else "▀"))
            elif ct:
                cells.append((ct, "▀"))
            elif cb:
                cells.append((cb, "▄"))
            else:
                cells.append(("", " "))
        # gleiche Stile zusammenfassen → kompaktes Markup
        out, style, run = [], None, ""
        for s, ch in cells + [("\0", "")]:
            if s != style:
                if run:
                    out.append(f"[{style}]{run}[/]" if style else run)
                style, run = s, ""
            run += ch
        lines.append("".join(out))
    return "\n".join(lines)


@dataclass
class ThemeSpec:
    """Eine Theme-Variante. Jedes Theme ist eine *Familie* aus genau einer dunklen und einer
    hellen Variante – am einfachsten mit :meth:`Plugin.add_theme_family` anlegen.
    Unvollständige Familien werden beim Laden abgewiesen."""

    theme: Theme
    label: str
    description: str = ""
    mascot: Mascot | None = None
    family: str | None = None       # gemeinsame ID beider Varianten, z.B. "faultier"
    family_label: str = ""          # Anzeigename der Familie, z.B. "Faultier"

    @property
    def name(self) -> str:
        return self.theme.name

    @property
    def variant(self) -> str:
        """'dark' oder 'light' – abgeleitet aus Theme.dark."""
        return "dark" if self.theme.dark else "light"


# --------------------------------------------------------------------------- Plugin


class Plugin:
    def __init__(
        self,
        id: str,
        name: str,
        description: str = "",
        *,
        icon: str = "◆",
        version: str = "0.1.0",
        default_config: dict[str, Any] | None = None,
        settings: Sequence[Setting] = (),
        core: str = "",
        translations: Path | dict[str, dict[str, str]] | None = None,
    ) -> None:
        """``core`` (additiv ergänzt): cremetui-Version, an die das Plugin zuletzt angepasst wurde, z.B.
        ``"2.0.0"``. Gibt es für neuere Versionen Migrationsanleitungen, bietet cremetui die Migration an.

        ``translations`` (additiv ergänzt, optional): Sprachpakete des Plugins, entweder ein Ordner mit
        ``<sprache>.json`` oder direkt ``{"de": {"English text": "Deutscher Text"}}``. Alle festen Texte
        (Name, Titel, Beschreibungen, Labels, Sprüche …) übersetzt cremetui beim Laden, Texte zur
        Laufzeit laufen über :meth:`t`. Ohne Übersetzung erscheint der Text, wie er im Code steht.
        """
        if not ID_RE.match(id):
            raise ValueError(tr("Invalid plugin ID {id!r} (allowed: a-z, 0-9, _ and -)", id=id))
        self.id = id
        self.name = name
        self.description = description
        self.icon = icon
        self.version = version
        self.core = core
        self.translations = translations
        self._catalog: dict[str, str] | None = None
        self._localized = False
        self._texts: list[str] = []
        self.default_config = default_config or {}
        self.settings: tuple[Setting, ...] = tuple(settings)
        keys = [st.key for st in self.settings]
        if len(keys) != len(set(keys)):
            raise ValueError(tr("Duplicate setting keys in plugin {id!r}", id=id))
        self.commands: list[Command] = []
        self.themes: list[ThemeSpec] = []

    def command(
        self,
        id: str,
        title: str,
        description: str,
        *,
        params: Sequence[Param] = (),
        aliases: Sequence[str] = (),
        hotkey: str | None = None,
        confirm: str | None = None,
        notifies: str = "",
    ) -> Callable[[Handler], Handler]:
        """Decorator: registriert eine async-Funktion als Befehl.

        ``notifies`` beschreibt, was der Befehl über ``ctx.notify`` meldet (Pflicht, wenn er es nutzt).
        """
        if not ID_RE.match(id):
            raise ValueError(tr("Invalid command ID {id!r} in plugin {plugin!r}", id=id, plugin=self.id))
        if any(c.id == id for c in self.commands):
            raise ValueError(tr("Command {id!r} is defined twice in plugin {plugin!r}", id=id, plugin=self.id))

        def decorator(fn: Handler) -> Handler:
            if not inspect.iscoroutinefunction(fn):
                raise TypeError(tr("Command {plugin}.{command} must be an async function", plugin=self.id, command=id))
            self.commands.append(
                Command(id, title, description, fn, tuple(params), tuple(aliases), hotkey, confirm, self,
                        notifies)
            )
            return fn

        return decorator

    # ---- Sprache
    def catalog(self, language: str) -> dict[str, str]:
        """Sprachpaket des Plugins für eine Sprache (leer, wenn es keines gibt). Wirft nie."""
        if isinstance(self.translations, dict):
            return dict(self.translations.get(language) or {})
        return i18n.load_catalog(Path(self.translations), language) if self.translations else {}

    def t(self, text: str, /, **values: Any) -> str:
        """Text in der eingestellten Sprache (additiv ergänzt). Platzhalter: ``plugin.t("{n} files", n=3)``."""
        if self._catalog is None:
            self._catalog = self.catalog(i18n.language())
        return i18n.fill(text, self._catalog.get(text, text), values)

    def localize(self) -> None:
        """Übersetzt alle festen Texte an Ort und Stelle. Ruft der Kern beim Laden auf, wirkt nur einmal."""
        if not self._localized:
            self._localized = True
            self._texts = self.fixed_texts()
            self.map_texts(self.t)

    def fixed_texts(self) -> list[str]:
        """Alle festen Texte, wie sie im Code stehen (auch nach :meth:`localize`)."""
        if self._texts:
            return list(self._texts)
        found: dict[str, None] = {}
        self.map_texts(lambda text: found.setdefault(text, None) or text)
        return list(found)

    def map_texts(self, fn: Callable[[str], str]) -> None:
        """Schickt jeden festen, sichtbaren Text durch ``fn`` (leere ausgenommen) und übernimmt das Ergebnis."""
        def one(text: Any) -> Any:
            return fn(text) if isinstance(text, str) and text else text

        def choices(raw: Any) -> Any:
            return raw if raw is None or callable(raw) else [(value, one(label)) for value, label in raw]

        self.name, self.description = one(self.name), one(self.description)
        self.settings = tuple(replace(st, label=one(st.label), description=one(st.description),
                                      group=one(st.group), choices=choices(st.choices)) for st in self.settings)
        for cmd in self.commands:
            cmd.title, cmd.description = one(cmd.title), one(cmd.description)
            cmd.confirm, cmd.notifies = one(cmd.confirm), one(cmd.notifies)
            cmd.params = tuple(replace(p, label=one(p.label), description=one(p.description),
                                       placeholder=one(p.placeholder), choices=choices(p.choices))
                               for p in cmd.params)
        mascots: dict[int, Mascot] = {}
        for spec in self.themes:
            label = one(spec.family_label)
            if label and spec.label.startswith(spec.family_label):  # „Name (dunkel)“ aus add_theme_family
                spec.label = label + spec.label[len(spec.family_label):]
            else:
                spec.label = one(spec.label)
            spec.family_label, spec.description = label, one(spec.description)
            if spec.mascot is not None:
                mascots[id(spec.mascot)] = spec.mascot
        for mascot in mascots.values():
            mascot.quips = {state: [one(q) for q in quips] for state, quips in mascot.quips.items()}
            mascot.frame_quips = {state: {i: one(q) for i, q in quips.items()}
                                  for state, quips in mascot.frame_quips.items()}
            mascot.persona = one(mascot.persona)
            if mascot.special is not None:
                mascot.special.quip = one(mascot.special.quip)

    @property
    def defaults(self) -> dict[str, Any]:
        """Standardwerte: default_config, ergänzt um die Defaults der Einstellungen."""
        merged = dict(self.default_config)
        merged.update({st.key: st.default for st in self.settings})
        return merged

    def needs_setup(self, saved: dict[str, Any] | None, effective: dict[str, Any]) -> bool:
        """Erstkonfiguration nötig? (nie gespeichert + Pflichtfelder, oder Pflichtwert fehlt)"""
        required = [st for st in self.settings if st.required]
        if not required:
            return False
        if saved is None:
            return True
        return any(effective.get(st.key) in (None, "", []) for st in required)

    def add_theme(self, spec: ThemeSpec) -> None:
        """Einzelne Variante hinzufügen (mit ``family``). Bevorzugt: :meth:`add_theme_family`."""
        self.themes.append(spec)

    def add_theme_family(
        self,
        family: str,
        label: str,
        *,
        dark: Theme,
        light: Theme,
        description: str = "",
        dark_description: str = "",
        light_description: str = "",
        mascot: Mascot | None = None,
    ) -> None:
        """Ein Theme mit dunkler und heller Variante registrieren (Pflicht für jedes Theme)."""
        if not ID_RE.match(family):
            raise ValueError(tr("Invalid theme family ID {family!r}", family=family))
        for theme, variant, text in ((dark, tr("dark"), dark_description), (light, tr("light"), light_description)):
            self.themes.append(ThemeSpec(theme, f"{label} ({variant})", text or description, mascot,
                                         family=family, family_label=label))


# --------------------------------------------------------------------------- Laufzeit-Kontext


class OutputSink(Protocol):
    def __call__(self, level: Level, text: str, ansi: bool = False) -> None: ...


@dataclass
class ProcessResult:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str
    duration: float

    @property
    def ok(self) -> bool:
        return self.returncode == 0


Clipboard = Callable[[str], Awaitable[bool]]


@dataclass
class UpdateStatus:
    """Ergebnis von ``ctx.check_for_updates()`` (additiv ergänzt, ``plugins`` später ebenfalls).

    ``reason`` ist gesetzt, wenn gar nicht geprüft werden konnte (z.B. kein git-Klon, anderer
    Branch, kein Netz), ``hint`` sagt dann, was zu tun ist. Sonst enthält ``commits`` die neuen
    Änderungen (Betreffzeilen, neueste zuerst); leer heisst: cremetui ist aktuell.
    """

    commits: list[str] = field(default_factory=list)
    reason: str = ""
    hint: str = ""
    # additiv ergänzt: Git-Repos im eigenen Plugin-Ordner (Sammlungen). Name → neue Commits
    # (nur Repos mit Neuerungen) und Meldungen zu Repos, die nicht geprüft werden konnten.
    plugins: dict[str, list[str]] = field(default_factory=dict)
    plugin_problems: list[str] = field(default_factory=list)

    @property
    def checked(self) -> bool:
        """cremetui selbst konnte geprüft werden (Plugin-Repos: siehe ``plugin_problems``)."""
        return not self.reason

    @property
    def available(self) -> bool:
        """Ein Update ist da – für cremetui oder mindestens ein Plugin-Repo."""
        return bool(self.commits) or bool(self.plugins)


UpdateChecker = Callable[[], Awaitable[UpdateStatus]]

NotifyKind = Literal["info", "warn", "error"]
Notifier = Callable[[str, str, NotifyKind], Awaitable[bool]]  # (Text, Titel, Art) → angezeigt?


# --------------------------------------------------------------------------- KI (nur lesend)


@dataclass(frozen=True)
class AiAnswer:
    """Antwort von ``ctx.ask_ai()`` (additiv ergänzt): reiner Text plus Herkunft.

    ``text`` ist ein Vorschlag eines Sprachmodells. Ihn nie als Befehl, Pfad, Code oder
    Programmargument verwenden, nur anzeigen (oder vom Nutzer bestätigen lassen).
    """

    text: str
    backend: str  # Anzeigename, z.B. „strata“
    model: str
    local: bool  # True = Daten haben den Rechner nicht verlassen


class AiAccess(Protocol):
    def available(self) -> bool: ...

    async def ask(self, prompt: str, *, system: str = "", max_tokens: int | None = None,
                  local_only: bool = False) -> AiAnswer: ...


# --------------------------------------------------------------------------- Coding-Agents


@dataclass(frozen=True)
class AgentInfo:
    """Ein installierter Coding-Agent (additiv ergänzt), z.B. aus :func:`installed_agents`."""

    id: str             # stabil, z.B. "claude", "codex", "opencode"
    name: str           # Anzeigename, z.B. "Claude Code"
    path: str           # gefundenes Programm
    can_resume: bool = False  # kann die letzte Session fortsetzen
    can_prompt: bool = False  # nimmt eine erste Nachricht entgegen und bleibt interaktiv


@dataclass(frozen=True)
class AgentLaunch:
    """Ergebnis von ``ctx.launch_agent()`` (additiv ergänzt)."""

    agent_id: str
    agent_name: str
    cwd: Path
    command: list[str]  # Programm und Argumente des Agents (ohne Terminal drumherum)
    prompt_passed: bool = False  # False: Prompt nicht übergeben (dann ggf. in der Zwischenablage)


class AgentLauncher(Protocol):
    """Startet Agents für ``ctx.launch_agent`` (Kern: ``creme.agents.AgentLauncher``)."""

    def installed(self) -> list[AgentInfo]: ...

    def resolve(self, agent_id: str | None, *, resume: bool = False) -> AgentInfo: ...

    def launch(self, info: AgentInfo, cwd: Path, *, prompt: str | None = None, resume: bool = False,
               title: str | None = None) -> AgentLaunch: ...

    def terminal(self) -> str: ...


def installed_agents() -> list[AgentInfo]:
    """Installierte Coding-Agents (im PATH), in fester Reihenfolge (additiv ergänzt).

    Gedacht für ``choices``-Funktionen und Übersichten. Starten nur über ``ctx.launch_agent``.
    """
    from creme.agents import find_agents

    return find_agents()


def agent_param(name: str = "agent", label: str = tr("Coding agent"),
                description: str = tr("Only installed agents are shown."), *,
                resume: bool = False, prompt: bool = False) -> Param:
    """Fertiger Auswahl-Parameter mit den installierten Agents (additiv ergänzt).

    Vorausgewählt ist der Standard-Agent aus „Einstellungen: Coding-Agents“. ``resume=True``
    bietet nur Agents an, die eine Session fortsetzen können. ``prompt=True`` setzt Agents, die eine
    erste Nachricht annehmen, an den Anfang (die anderen bekommen sie über die Zwischenablage).
    """

    def choices(_config: dict[str, Any]) -> list[tuple[str, str]]:
        found = [a for a in installed_agents() if a.can_resume or not resume]
        if prompt:
            found.sort(key=lambda a: not a.can_prompt)
            return [(a.id, a.name if a.can_prompt else tr("{name} (prompt via clipboard)", name=a.name)) for a in found]
        return [(a.id, a.name) for a in found]

    def default(_config: dict[str, Any]) -> str | None:
        from creme.agents import load_values

        return load_values().get("default_agent") or None

    return Param(name, label, description, kind="choice", choices=choices, default=default)


class CommandContext:
    """Wird jedem Befehl übergeben: Parameter, Konfiguration, Ausgabe und Prozess-Helfer.

    Alles, was über den Kontext ausgegeben wird, landet in der Ausgabe-Ansicht, im Log
    und im Verlauf.
    """

    def __init__(
        self,
        command: Command,
        params: dict[str, Any],
        config: dict[str, Any],
        sink: OutputSink,
        clipboard: Clipboard | None = None,
        updates: UpdateChecker | None = None,
        agents: AgentLauncher | None = None,
        ai: AiAccess | None = None,
        restart: Callable[[], None] | None = None,
        notifier: Notifier | None = None,
        settings: Callable[[str], None] | None = None,
    ) -> None:
        self.command = command
        self.params = params
        self.config = config
        self._sink = sink
        self._clipboard = clipboard
        self._updates = updates
        self._agents = agents
        self._ai = ai
        self._restart = restart
        self._notifier = notifier
        self._settings = settings

    # ---- Sprache
    def t(self, text: str, /, **values: Any) -> str:
        """Text in der eingestellten Sprache, kurz für ``plugin.t`` (additiv ergänzt)."""
        plugin = self.command.plugin
        return plugin.t(text, **values) if plugin else i18n.fill(text, text, values)

    # ---- KI (nur lesend)
    def ai_available(self) -> bool:
        """Darf dieses Plugin die KI fragen? (additiv ergänzt, optional, prüft keine Erreichbarkeit)

        True, wenn der Nutzer die KI-Funktionen und „Anfragen von Plugins“ eingeschaltet hat.
        Plugins sollten ohne KI genauso funktionieren und sie nur als Zusatz anbieten.
        """
        try:
            return self._ai is not None and bool(self._ai.available())
        except Exception:  # noqa: BLE001
            return False

    async def ask_ai(self, prompt: str, *, system: str = "", max_tokens: int | None = None,
                     local_only: bool = False) -> AiAnswer:
        """Fragt das eingestellte Sprachmodell, **nur lesend** (additiv ergänzt, optional).

        Liefert eine :class:`AiAnswer` mit reinem Text. cremetui führt nie etwas aus, was das Modell
        antwortet, und das Plugin darf es auch nicht: Antwort anzeigen oder vom Nutzer bestätigen
        lassen, nie als Befehl, Pfad oder Argument verwenden. Für Arbeit, die Dateien ändert, einen
        Coding-Agent öffnen (``launch_agent``). ``local_only=True`` nutzt nur Backends auf diesem
        Rechner (z.B. für Inhalte, die ihn nicht verlassen sollen). Backend, Modell und Fallback
        stellt der Nutzer ein (Ctrl+P → „Einstellungen: KI-Funktionen“).

        Wirft ``CommandError`` mit Hinweis, wenn die KI aus ist, Plugins sie nicht nutzen dürfen
        oder kein Backend antwortet. Unter ``creme.testing.run_command(..., ai=...)`` antwortet
        eine Attrappe, die Anfragen stehen in ``CommandResult.ai_prompts``.
        """
        if self._ai is None:
            raise CommandError(tr("AI is not available here."), hint=tr("Only possible in the running cremetui app."))
        self.step(tr("Asking the AI …"))
        answer = await self._ai.ask(str(prompt), system=system, max_tokens=max_tokens, local_only=local_only)
        return answer

    # ---- Coding-Agents
    def _launcher(self) -> AgentLauncher:
        if self._agents is None:
            raise CommandError(tr("Coding agents cannot be started here."),
                               hint=tr("Only possible in the running cremetui app."))
        return self._agents

    def find_agent(self, agent_id: str | None = None, *, resume: bool = False) -> AgentInfo:
        """Prüft vor dem Start, ob ein Agent da ist (additiv ergänzt). Startet nichts.

        Ohne ``agent_id`` gilt der Standard-Agent aus „Einstellungen: Coding-Agents“, sonst der
        erste gefundene. Wirft ``CommandError`` mit Hinweis, wenn keiner (passend) installiert ist.
        """
        return self._launcher().resolve(agent_id, resume=resume)

    async def launch_agent(
        self,
        agent_id: str | None,
        cwd: str | Path,
        *,
        prompt: str | None = None,
        resume: bool = False,
        title: str | None = None,
    ) -> AgentLaunch:
        """Startet einen Coding-Agent interaktiv in einem neuen Terminal (additiv ergänzt).

        ``prompt`` ist die erste Nachricht an den Agent (Zeilenumbrüche werden zu Leerzeichen).
        Kann der Agent keine annehmen, landet sie in der Zwischenablage und es erscheint ein
        Hinweis. Terminal, Zusatzargumente und „Shell offen lassen“ kommen aus „Einstellungen:
        Coding-Agents“. cremetui wartet nicht auf das Ende des Agents. Fehler (Agent oder Terminal
        fehlt) als ``CommandError``. Unter ``creme.testing.run_command`` wird nichts gestartet:
        Die Aufrufe landen in ``CommandResult.launches``.
        """
        launcher = self._launcher()
        info = launcher.resolve(agent_id, resume=resume)
        folder = Path(cwd)
        if not folder.is_dir():
            raise CommandError(tr("Folder not found: {folder}", folder=folder))
        self.step(tr("Starting {name} (last session)", name=info.name) if resume
                  else tr("Starting {name}", name=info.name))
        result = launcher.launch(info, folder, prompt=prompt, resume=resume, title=title)
        self.success(tr("{name} is running in a new terminal: {folder}", name=info.name, folder=folder))
        if prompt and not result.prompt_passed:
            if await self.copy_to_clipboard(prompt):
                self.warn(tr("{name} does not accept a start prompt. It is in the clipboard: paste it in the agent "
                             "(Ctrl+V).", name=info.name))
            else:
                self.warn(tr("{name} does not accept a start prompt. Please enter it by hand:", name=info.name))
                self.out(prompt)
        return result

    def agent_terminal(self) -> str:
        """Name des Terminals, in dem Agents starten (additiv ergänzt). CommandError, wenn keins da ist."""
        return self._launcher().terminal()

    # ---- Selbst-Update
    async def check_for_updates(self) -> UpdateStatus:
        """Fragt nach einer neueren cremetui-Version (additiv ergänzt, optional). Wirft nie.

        In der App: ``git fetch`` von origin/main. Ist ein Update da, erscheint zusätzlich oben in
        der Befehlsliste „cremetui aktualisieren“. Geändert wird dabei noch nichts. Unter
        ``creme.testing.run_command`` liefert es den Wert des Parameters ``updates``.
        """
        if self._updates is None:
            return UpdateStatus(reason=tr("The update check is not available here."),
                                hint=tr("Only possible in the running cremetui app."))
        try:
            return await self._updates()
        except Exception as exc:  # noqa: BLE001 – Update-Prüfung ist nie ein Grund für einen Absturz
            return UpdateStatus(reason=tr("Update check failed: {exc}", exc=exc), hint=tr("Details in creme.log."))

    # ---- Neustart
    def request_restart(self) -> None:
        """Bittet cremetui, nach diesem Befehl neu zu starten (additiv ergänzt, optional).

        Der Befehl läuft normal zu Ende, neu gestartet wird erst danach und nur bei Erfolg. Laufen in
        anderen Sessions noch Befehle, fragt cremetui vorher nach. Wirft ``CommandError``, wenn es keine
        laufende App gibt. Unter ``creme.testing.run_command`` steht der Wunsch in
        ``CommandResult.restart``.
        """
        if self._restart is None:
            raise CommandError(tr("Restarting is not possible here."),
                               hint=tr("Only possible in the running cremetui app."))
        self._restart()

    # ---- Einstellungen
    def open_settings(self, area: str | None = None) -> None:
        """Öffnet nach diesem Befehl einen Einstellungs-Dialog (additiv ergänzt, optional).

        ``area``: ``"general"`` (Sprache, Darstellung, Updates; ``"appearance"`` ist dasselbe), ``"agents"``, ``"ai"``, ``"notifications"``, ``"plugins"`` (abschalten),
        ``"hotkeys"`` (Tastenkürzel; diese Einstellungen gehören dem Kern) oder
        ``None`` für die Einstellungen des eigenen Plugins. Wie bei :meth:`request_restart` läuft der Befehl zu
        Ende, der Dialog erscheint erst danach und nur bei Erfolg, nie bei einem Lauf durch einen Trigger.
        Wirft ``CommandError`` bei unbekanntem ``area`` oder ohne laufende App. Unter
        ``creme.testing.run_command`` stehen die Wünsche in ``CommandResult.settings``.
        """
        if area is not None and area not in SETTINGS_AREAS:
            raise CommandError(tr("Unknown settings: {area!r}", area=area), hint=", ".join(SETTINGS_AREAS))
        if self._settings is None:
            raise CommandError(tr("Settings cannot be opened here."), hint=tr("Only possible in the running cremetui app."))
        self._settings(area or "")

    # ---- Benachrichtigung des Betriebssystems
    async def notify(self, text: str, title: str | None = None, *, kind: NotifyKind = "info") -> bool:
        """Schickt eine eigene Meldung ans Betriebssystem (additiv ergänzt, optional).

        Das Plugin entscheidet, wann und was, z.B. „Neuer PR zum Review“. Der Befehl muss dafür mit
        ``notifies="…"`` angemeldet sein, sonst ``CommandError``. Ob etwas erscheint und ob es stehen
        bleibt, bestimmt der Nutzer pro Befehl (Ctrl+P → „Einstellungen: Benachrichtigungen“, Spalte
        „Plugin“, standardmässig aus). Liefert ``False``, wenn nichts angezeigt wurde; das ist
        normal, der Befehl läuft weiter. Wichtiges deshalb immer auch über ``ctx.out`` & Co. ausgeben.
        ``title`` ist ohne Angabe der Titel des Befehls. Unter ``creme.testing.run_command`` stehen
        die Meldungen in ``CommandResult.notifications``.
        """
        if not self.command.notifies:
            raise CommandError(tr("Command “{title}” is not registered for notifications.", title=self.command.title),
                               hint=tr('Add @plugin.command(..., notifies="What is reported") in the plugin.'))
        if kind not in ("info", "warn", "error"):
            raise CommandError(tr("Unknown kind of notification: {kind!r}", kind=kind), hint=tr("info, warn or error."))
        if self._notifier is None:
            return False
        try:
            return bool(await self._notifier(str(text), str(title or self.command.title), kind))
        except Exception:  # noqa: BLE001 – eine Benachrichtigung ist nie ein Grund für einen Absturz
            return False

    # ---- Zwischenablage
    async def copy_to_clipboard(self, text: str) -> bool:
        """Kopiert Text in die Zwischenablage des Systems (additiv ergänzt, optional).

        Liefert False, wenn das nicht möglich war (z.B. ohne UI oder ohne passendes Programm).
        Der Befehl sollte dann weiterlaufen und höchstens eine Warnung ausgeben.
        In der App wird zuerst ein Programm des Systems versucht (clip, pbcopy, wl-copy, xclip,
        xsel), sonst OSC 52 ans Terminal. Unter ``creme.testing.run_command`` landet der Text
        in ``CommandResult.clipboard``.
        """
        if self._clipboard is None:
            return False
        try:
            return bool(await self._clipboard(str(text)))
        except Exception:  # noqa: BLE001 – Zwischenablage ist nie ein Grund für einen Absturz
            return False

    # ---- Ausgabe
    def out(self, text: str, ansi: bool = False) -> None:
        self._sink("out", text, ansi)

    def info(self, text: str) -> None:
        self._sink("info", text)

    def step(self, text: str) -> None:
        self._sink("step", text)

    def success(self, text: str) -> None:
        self._sink("success", text)

    def warn(self, text: str) -> None:
        self._sink("warn", text)

    def error(self, text: str) -> None:
        self._sink("error", text)

    # ---- Externe Prozesse
    async def run(
        self,
        args: Sequence[str],
        *,
        cwd: str | Path | None = None,
        check: bool = True,
        quiet: bool = False,
        ansi: bool = False,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> ProcessResult:
        """Startet ein Programm, streamt stdout/stderr live in die Ausgabe.

        ``quiet`` unterdrückt die Live-Ausgabe (Ergebnis bleibt im Rückgabewert).
        ``check`` wirft CommandError bei Exit-Code ≠ 0. Abbruch (Esc) beendet den Prozess.
        """
        args = [str(a) for a in args]
        exe = shutil.which(args[0])
        if exe is None:
            raise CommandError(
                tr("Program not found: {program}", program=args[0]), hint=tr("Is it installed and in PATH?")
            )
        if not quiet:
            self._sink("cmd", " ".join(_quote(a) for a in args))

        full_env = {**os.environ, **(env or {})}
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        start = time.monotonic()
        try:
            proc = await asyncio.create_subprocess_exec(
                exe,
                *args[1:],
                cwd=str(cwd) if cwd else None,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=full_env,
                limit=4 * 1024 * 1024,
                **kwargs,
            )
        except OSError as exc:
            raise CommandError(tr("{program} could not be started: {exc}", program=args[0], exc=exc)) from exc

        out_lines: list[str] = []
        err_lines: list[str] = []

        async def pump(stream: asyncio.StreamReader, level: Level, store: list[str]) -> None:
            while True:
                raw = await stream.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                store.append(line)
                if not quiet:
                    self._sink(level, line, ansi)

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    pump(proc.stdout, "out", out_lines),  # type: ignore[arg-type]
                    pump(proc.stderr, "err", err_lines),  # type: ignore[arg-type]
                    proc.wait(),
                ),
                timeout,
            )
        except (asyncio.CancelledError, TimeoutError) as exc:
            _kill(proc)
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except (TimeoutError, asyncio.CancelledError):
                pass
            if isinstance(exc, TimeoutError):
                raise CommandError(tr("Timed out after {timeout:.0f}s: {program}", timeout=timeout,
                                      program=args[0])) from None
            raise

        result = ProcessResult(
            args, proc.returncode or 0, "\n".join(out_lines), "\n".join(err_lines),
            time.monotonic() - start,
        )
        if check and not result.ok:
            raise CommandError(tr("“{command}” failed (exit code {code})",
                                  command=' '.join(args[:3]), code=result.returncode))
        return result


def _kill(proc: asyncio.subprocess.Process) -> None:
    try:
        proc.kill()
    except ProcessLookupError:
        pass


def _quote(arg: str) -> str:
    return f'"{arg}"' if (not arg or any(c in arg for c in ' "\'')) else arg


def open_path(target: str | Path) -> None:
    """Öffnet Datei, Ordner oder URI mit der Standard-Anwendung des Systems."""
    target = str(target)
    try:
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except OSError as exc:
        raise CommandError(tr("Could not be opened: {target} ({exc})", target=target, exc=exc)) from exc
