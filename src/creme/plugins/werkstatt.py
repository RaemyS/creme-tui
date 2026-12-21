"""Werkstatt – neue Plugins und Themes vom Coding-Agent bauen oder ändern lassen.

cremetui ändert dabei selbst keine Dateien: Es öffnet den gewählten Agent in einem neuen Terminal,
im richtigen Ordner und mit dem Wunsch samt Hinweis auf die Leitfäden als erster Nachricht.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Literal

from creme import paths
from creme.api import CommandContext, CommandError, Param, Plugin, agent_param

Kind = Literal["plugin", "theme"]
Scope = Literal["global", "client"]  # für build_prompt; Ziele im Dialog: global, client, client:<sammlung>

plugin = Plugin(
    id="werkstatt",
    name="Werkstatt",
    description="Neue Plugins und Themes vom Coding-Agent bauen oder bestehende ändern lassen.",
    icon="⊕",
    version="1.0.0",
)

NOUN = {"plugin": "Plugin", "theme": "Theme"}
THEME_MARKERS = ("add_theme_family(", "add_theme(")


# --------------------------------------------------------------------------- Ordner & Dateien


def client_dir() -> Path:
    """Eigene Plugins dieses Clients (%APPDATA%\\creme\\plugins)."""
    return paths.user_plugin_dir()


def client_target(scope: str) -> Path:
    """Ordner zu einem Ziel ``client`` (Hauptordner) bzw. ``client:<sammlung>``."""
    _, _, name = scope.partition(":")
    return client_dir() / name if name else client_dir()


def builtin_dir(repo: Path) -> Path:
    return repo / "src" / "creme" / "plugins"


def is_git_repo(folder: Path) -> bool:
    return (folder / ".git").exists()


def scope_choices(_config: dict[str, Any]) -> list[tuple[str, str]]:
    """Sammlungen dieses Clients (je ein Unterordner, oft ein eigenes Git-Repo), Hauptordner, global."""
    choices = [(f"client:{c.name}", f"Client · {c.name}" + (" (Git-Repo)" if is_git_repo(c) else ""))
               for c in paths.plugin_collections(client_dir())]
    choices.append(("client", "Client · Hauptordner (ohne Sammlung)"))
    if paths.source_repo() is not None:
        choices.append(("global", "Global (cremetui-Repo, für alle Clients)"))
    return choices


def default_scope(config: dict[str, Any]) -> str:
    return scope_choices(config)[0][0]


def _source(path: Path) -> str:
    """Quelltext eines Plugins (Modul oder Paket). Unlesbares zählt als leer."""
    files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
    text = []
    for file in files:
        try:
            text.append(file.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass
    return "\n".join(text)


THEME_CALLS = {"add_theme_family", "add_theme"}


def is_theme(path: Path) -> bool:
    """Registriert das Plugin ein Theme? Zählt nur ein echter Aufruf (``plugin.add_theme_family(…)``),
    nicht das Wort in Texten oder Kommentaren (sonst galt z.B. die Werkstatt selbst als Theme).
    Ist eine Datei syntaktisch kaputt, entscheidet die einfache Textsuche."""
    files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
    for file in files:
        source = _source(file)
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError):
            if any(marker in source for marker in THEME_MARKERS):
                return True
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in THEME_CALLS):
                return True
    return False


def existing(kind: Kind, repo: Path | None = None) -> list[tuple[str, Path]]:
    """Bestehende Plugins (ohne Themes) bzw. Themes als (Herkunft, Pfad): zuerst die eigenen
    (Hauptordner, dann Sammlungen), danach die eingebauten."""
    found: list[tuple[str, Path]] = [(f"Client · {c.name}" if c else "Client", p)
                                     for c, p in paths.user_plugin_entries(client_dir())]
    if repo is not None:
        found += [("Global", p) for p in paths.plugin_entries(builtin_dir(repo))]
    return [(origin, path) for origin, path in found if is_theme(path) == (kind == "theme")]


def item_choices(kind: Kind) -> Any:
    def choices(_config: dict[str, Any]) -> list[tuple[str, str]]:
        return [(str(path), f"{origin} · {path.stem}") for origin, path in existing(kind, paths.source_repo())]
    return choices


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except (OSError, ValueError):
        return False


# --------------------------------------------------------------------------- Prompt


def build_prompt(kind: Kind, wish: str, *, scope: Scope, folder: Path, repo: Path | None,
                 file: Path | None = None, git: bool = False) -> str:
    """Erste Nachricht an den Agent. ``file`` gesetzt = bestehendes Plugin/Theme ändern."""
    noun = NOUN[kind]
    wish = wish.strip()
    parts: list[str] = []
    if file is None:
        parts.append(f"Erstelle ein neues cremetui-{noun}. Wunsch: {wish}")
    else:
        parts.append(f"Ändere das bestehende cremetui-{noun} in {file}. Änderungswunsch: {wish}")

    sections = "3, 5 und 6" if kind == "theme" else "3, 4 und 6"
    if scope == "global":
        assert repo is not None
        where = ("Lege es als eingebautes Plugin im cremetui-Repo an (src/creme/plugins/<id>.py, die ID passend "
                 "wählen)." if file is None else "Es ist ein eingebautes Plugin im cremetui-Repo.")
        parts.append(f"{where} Lies zuerst AGENTS.md im Repo, verbindlich sind die Abschnitte {sections}, "
                     "dazu src/creme/plugins/AGENTS.md und die API in src/creme/api.py.")
    else:
        guide = client_dir() / "AGENTS.md"
        where = (f"Lege es nur für diesen Client an: als eigene Datei <id>.py in {folder} (die ID passend "
                 "wählen), nicht im cremetui-Repo und nicht in anderen Ordnern daneben." if file is None
                 else f"Es ist ein eigenes Plugin dieses Clients in {folder}; ändere nichts im cremetui-Repo.")
        repo_hint = (f"AGENTS.md im cremetui-Repo {repo}" if repo is not None else "AGENTS.md im cremetui-Repo")
        parts.append(f"{where} Lies zuerst den Leitfaden {guide} sowie {repo_hint} (Abschnitte {sections}) "
                     "und die API in creme/api.py.")

    templates = builtin_dir(repo) if scope == "client" and repo is not None else Path("src/creme/plugins")
    if kind == "theme":
        more = next((c for c in paths.plugin_collections(client_dir()) if (c / "spaghetti.py").is_file()), None)
        examples = (f" Weitere Beispiele in {more}: spaghetti.py (prozedural, Kostüme), teekanne.py, einhorn.py."
                    if more is not None else "")
        parts.append(f"Vorlage in {templates}: faultier.py (Theme + Maskottchen als Pixel-Art).{examples} "
                     "Pflicht: Familie mit dunkler und heller Variante "
                     "(add_theme_family), Kontrast Schrift/Hintergrund mindestens 4,5:1, Maskottchen höchstens "
                     "32 Zellen breit mit Kontur, seltener Spezialauftritt und mindestens 3 Achievement-Sprüche.")
    else:
        parts.append(f"Vorlagen in {templates}: system.py (einfach) und werkstatt.py (Parameter, Auswahl, "
                     "Fehlerfälle). Nur creme.api importieren, Handler async, Ausgaben nur über ctx.")
    if file is not None:
        parts.append("Plugin-ID, Befehls-IDs, Setting-Schlüssel, Aliase und Theme-Namen nicht umbenennen.")

    if scope == "global":
        done = ("Fertig ist es erst, wenn uv run pytest --cov (Abdeckung mindestens 85 %) und "
                "uv run creme check grün sind.")
        if file is None:
            done += " Neue Plugin-ID in BUILTIN in tests/test_contract.py eintragen und tests/test_<id>.py anlegen."
        if kind == "theme":
            done += " Beide Varianten per Snapshot prüfen, Snapshots nur bewusst aktualisieren."
    else:
        check = f"uv run --project {repo} creme check" if repo is not None else "creme check"
        done = (f"Fertig ist es erst, wenn {check} keine Probleme meldet und die Tests unter "
                f"{folder / 'tests'} grün sind (Anleitung im Leitfaden).")
    parts.append(done)
    if git:
        parts.append("Der Ordner ist ein Git-Repo: Frag mich am Ende, ob du die Änderungen committen und pushen "
                     "sollst. Ohne mein Ja nichts pushen.")
    parts.append("Kläre Unklarheiten zuerst mit mir, bevor du loslegst.")
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- Ablauf


def _wish(ctx: CommandContext) -> str:
    wish = str(ctx.params.get("wish") or "").strip()
    if not wish:
        raise CommandError("Kein Wunsch angegeben.", hint="Kurz beschreiben, was entstehen oder sich ändern soll.")
    return wish


async def _launch(ctx: CommandContext, kind: Kind, wish: str, scope: str, file: Path | None) -> None:
    """``scope``: ``global``, ``client`` (Hauptordner) oder ``client:<sammlung>``."""
    agent = ctx.find_agent(ctx.params.get("agent"))
    repo = paths.source_repo()
    if scope == "global":
        if repo is None:
            raise CommandError("cremetui-Repo nicht gefunden.",
                               hint="cremetui läuft nicht aus einem git-Klon. Ein Ziel „Client“ wählen.")
        folder, cwd, git = builtin_dir(repo), repo, False
    else:
        folder = client_target(scope)
        if scope == "client":
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise CommandError(f"Plugin-Ordner nicht anlegbar: {folder}", hint=str(exc)) from exc
        elif not folder.is_dir():
            raise CommandError(f"Sammlung nicht gefunden: {folder}",
                               hint="Unterordner im Plugin-Ordner anlegen (z.B. ein Git-Repo klonen).")
        cwd, git = folder, is_git_repo(folder)
    prompt = build_prompt(kind, wish, scope="global" if scope == "global" else "client", folder=folder,
                          repo=repo, file=file, git=git)
    action = "erstellen" if file is None else "bearbeiten"
    ctx.info(f"Ziel: {'cremetui-Repo ' + str(repo) if scope == 'global' else folder}"
             + (" (Git-Repo: Der Agent fragt am Ende nach dem Push)" if git else ""))
    await ctx.launch_agent(agent.id, cwd, prompt=prompt, title=f"{NOUN[kind]} {action} · {agent.name}")


def _valid_scope(scope: str) -> bool:
    if scope in ("client", "global"):
        return True
    prefix, _, name = scope.partition(":")
    return prefix == "client" and bool(name) and "/" not in name and "\\" not in name and name not in (".", "..")


async def _create(ctx: CommandContext, kind: Kind) -> None:
    wish = _wish(ctx)
    scope = str(ctx.params.get("scope") or default_scope(ctx.config))
    if not _valid_scope(scope):
        raise CommandError(f"Unbekanntes Ziel: {scope}")
    await _launch(ctx, kind, wish, scope, None)


async def _edit(ctx: CommandContext, kind: Kind) -> None:
    raw = ctx.params.get("item")
    if not raw:
        raise CommandError(f"Kein {NOUN[kind]} gewählt.",
                           hint=f"Noch keins vorhanden? „{NOUN[kind]} erstellen“ verwenden.")
    file = Path(raw)
    if not file.exists():
        raise CommandError(f"Nicht gefunden: {file}")
    wish = _wish(ctx)
    if not _inside(file, client_dir()):
        scope = "global"
    else:
        collection = next((c for c in paths.plugin_collections(client_dir()) if _inside(file, c)), None)
        scope = f"client:{collection.name}" if collection is not None else "client"
    await _launch(ctx, kind, wish, scope, file)


SCOPE = Param("scope", "Ziel", "Client: ein Ordner (oft ein eigenes Git-Repo) unter den eigenen Plugins. "
              "Global landet im cremetui-Repo und gilt nach einem Update für alle Clients.",
              kind="choice", choices=scope_choices, default=default_scope)
AGENT = agent_param(prompt=True)


def WISH(label: str, placeholder: str) -> Param:  # noqa: N802 – liest sich wie die anderen Parameter
    return Param("wish", label, "Wird dem Agent als erste Nachricht übergeben.", required=True,
                 placeholder=placeholder)


# --------------------------------------------------------------------------- Befehle


@plugin.command(
    "plugin-new", "Plugin erstellen",
    "Öffnet den Coding-Agent in einem neuen Terminal, mit deinem Wunsch und dem Hinweis auf die "
    "Leitfäden als erster Nachricht. Der Agent legt das Plugin global im cremetui-Repo oder nur für diesen "
    "Client an. cremetui selbst ändert keine Dateien.",
    aliases=["neues-plugin", "werkstatt"],
    params=[SCOPE, AGENT, WISH("Was soll das Plugin können?", "z.B. Docker-Container auflisten und neu starten")],
)
async def plugin_new(ctx: CommandContext) -> None:
    await _create(ctx, "plugin")


@plugin.command(
    "plugin-edit", "Plugin bearbeiten",
    "Öffnet den Coding-Agent mit dem gewählten Plugin (eigenes oder eingebautes) und deinem "
    "Änderungswunsch als erster Nachricht. cremetui selbst ändert keine Dateien.",
    aliases=["plugin-aendern"],
    params=[Param("item", "Plugin", "Eigene Plugins (Client) stehen oben.", kind="choice",
                  choices=item_choices("plugin"), required=True),
            AGENT, WISH("Was soll sich ändern?", "z.B. zusätzlich einen Befehl zum Aufräumen")],
)
async def plugin_edit(ctx: CommandContext) -> None:
    await _edit(ctx, "plugin")


@plugin.command(
    "theme-new", "Theme erstellen",
    "Öffnet den Coding-Agent mit deinem Theme-Wunsch (Farben, Maskottchen, Stimmung) und den "
    "Theme-Regeln als erster Nachricht. Global im cremetui-Repo oder nur für diesen Client. "
    "cremetui selbst ändert keine Dateien.",
    aliases=["neues-theme"],
    params=[SCOPE, AGENT, WISH("Wie soll das Theme aussehen?", "z.B. Bergsee am Morgen, Maskottchen Steinbock")],
)
async def theme_new(ctx: CommandContext) -> None:
    await _create(ctx, "theme")


@plugin.command(
    "theme-edit", "Theme bearbeiten",
    "Öffnet den Coding-Agent mit dem gewählten Theme (eigenes oder eingebautes) und deinem "
    "Änderungswunsch als erster Nachricht. cremetui selbst ändert keine Dateien.",
    aliases=["theme-aendern"],
    params=[Param("item", "Theme", "Eigene Themes (Client) stehen oben.", kind="choice",
                  choices=item_choices("theme"), required=True),
            AGENT, WISH("Was soll sich ändern?", "z.B. helle Variante etwas wärmer")],
)
async def theme_edit(ctx: CommandContext) -> None:
    await _edit(ctx, "theme")
