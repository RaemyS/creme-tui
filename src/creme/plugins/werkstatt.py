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
    name="Workshop",
    description="Have a coding agent build new plugins and themes or change existing ones.",
    icon="⊕",
    version="1.0.0",
    core="2.0.0",
    translations=Path(__file__).parent / "locales" / "werkstatt",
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
    choices = [(f"client:{c.name}", f"Client · {c.name}" + (plugin.t(" (Git repo)") if is_git_repo(c) else ""))
               for c in paths.plugin_collections(client_dir())]
    choices.append(("client", plugin.t("Client · main folder (no collection)")))
    if paths.source_repo() is not None:
        choices.append(("global", plugin.t("Global (cremetui repo, for all clients)")))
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
        parts.append(plugin.t("Create a new cremetui {noun}. Wish: {wish}", noun=noun, wish=wish))
    else:
        parts.append(plugin.t("Change the existing cremetui {noun} in {file}. Requested change: {wish}",
                              noun=noun, file=file, wish=wish))

    sections = plugin.t("3, 5 and 6") if kind == "theme" else plugin.t("3, 4 and 6")
    if scope == "global":
        assert repo is not None
        where = (plugin.t("Create it as a built-in plugin in the cremetui repo (src/creme/plugins/<id>.py, choose "
                          "a suitable ID).") if file is None
                 else plugin.t("It is a built-in plugin in the cremetui repo."))
        parts.append(plugin.t("{where} First read AGENTS.md in the repo, sections {sections} are binding, plus "
                              "src/creme/plugins/AGENTS.md and the API in src/creme/api.py.",
                              where=where, sections=sections))
    else:
        guide = client_dir() / "AGENTS.md"
        where = (plugin.t("Create it for this client only: as a separate file <id>.py in {folder} (choose a "
                          "suitable ID), not in the cremetui repo and not in other folders next to it.",
                          folder=folder) if file is None
                 else plugin.t("It is this client's own plugin in {folder}; do not change anything in the cremetui "
                               "repo.", folder=folder))
        repo_hint = (plugin.t("AGENTS.md in the cremetui repo {repo}",
                              repo=repo) if repo is not None else plugin.t("AGENTS.md in the cremetui repo"))
        parts.append(plugin.t("{where} First read the guide {guide} and {repo_hint} (sections {sections}) and the "
                              "API in creme/api.py.",
                              where=where, guide=guide, repo_hint=repo_hint, sections=sections))

    templates = builtin_dir(repo) if scope == "client" and repo is not None else Path("src/creme/plugins")
    if kind == "theme":
        more = next((c for c in paths.plugin_collections(client_dir()) if (c / "spaghetti.py").is_file()), None)
        examples = (plugin.t(" More examples in {folder}: spaghetti.py (procedural, costumes), teekanne.py, "
                             "einhorn.py.", folder=more)
                    if more is not None else "")
        parts.append(plugin.t("Template in {templates}: faultier.py (theme + mascot as pixel art).{examples} "
                              "Mandatory: family with a dark and a light variant (add_theme_family), "
                              "text/background contrast of at least 4.5:1, mascot at most 32 cells wide with an "
                              "outline, a rare special appearance and at least 3 achievement quips.",
                              templates=templates, examples=examples))
    else:
        parts.append(plugin.t("Templates in {templates}: system.py (simple) and werkstatt.py (parameters, choices, "
                              "error cases). Only import creme.api, handlers are async, output only via ctx.",
                              templates=templates))
    if file is not None:
        parts.append(plugin.t("Do not rename plugin IDs, command IDs, setting keys, aliases or theme names."))

    if scope == "global":
        done = (plugin.t("It is only finished when uv run pytest --cov (at least 85 % coverage) and uv run creme "
                         "check are green."))
        if file is None:
            done += plugin.t(" Add the new plugin ID to BUILTIN in tests/test_contract.py and create "
                             "tests/test_<id>.py.")
        if kind == "theme":
            done += plugin.t(" Check both variants with a snapshot, only update snapshots deliberately.")
    else:
        check = f"uv run --project {repo} creme check" if repo is not None else "creme check"
        done = (plugin.t("It is only finished when {check} reports no problems and the tests in {folder} are green "
                         "(instructions in the guide).", check=check, folder=folder / 'tests'))
    parts.append(done)
    if git:
        parts.append(plugin.t("The folder is a Git repo: ask me at the end whether you should commit and push the "
                              "changes. Do not push anything without my yes."))
    parts.append(plugin.t("Clarify anything unclear with me before you start."))
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- Ablauf


def _wish(ctx: CommandContext) -> str:
    wish = str(ctx.params.get("wish") or "").strip()
    if not wish:
        raise CommandError(plugin.t("No wish given."), hint=plugin.t("Briefly describe what should be created or "
                                                                   "changed."))
    return wish


async def _launch(ctx: CommandContext, kind: Kind, wish: str, scope: str, file: Path | None) -> None:
    """``scope``: ``global``, ``client`` (Hauptordner) oder ``client:<sammlung>``."""
    agent = ctx.find_agent(ctx.params.get("agent"))
    repo = paths.source_repo()
    if scope == "global":
        if repo is None:
            raise CommandError(plugin.t("cremetui repo not found."),
                               hint=plugin.t("cremetui is not running from a git clone. Choose a “Client” target."))
        folder, cwd, git = builtin_dir(repo), repo, False
    else:
        folder = client_target(scope)
        if scope == "client":
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise CommandError(plugin.t("Plugin folder cannot be created: {folder}", folder=folder),
                                   hint=str(exc)) from exc
        elif not folder.is_dir():
            raise CommandError(plugin.t("Collection not found: {folder}", folder=folder),
                               hint=plugin.t("Create a subfolder in the plugin folder (e.g. clone a Git repo)."))
        cwd, git = folder, is_git_repo(folder)
    prompt = build_prompt(kind, wish, scope="global" if scope == "global" else "client", folder=folder,
                          repo=repo, file=file, git=git)
    title = (plugin.t("Create {noun} · {agent}", noun=NOUN[kind], agent=agent.name) if file is None
             else plugin.t("Edit {noun} · {agent}", noun=NOUN[kind], agent=agent.name))
    target = plugin.t("cremetui repo {repo}", repo=repo) if scope == "global" else folder
    ctx.info(plugin.t("Target: {target}", target=target)
             + (plugin.t(" (Git repo: the agent asks about pushing at the end)") if git else ""))
    await ctx.launch_agent(agent.id, cwd, prompt=prompt, title=title)


def _valid_scope(scope: str) -> bool:
    if scope in ("client", "global"):
        return True
    prefix, _, name = scope.partition(":")
    return prefix == "client" and bool(name) and "/" not in name and "\\" not in name and name not in (".", "..")


async def _create(ctx: CommandContext, kind: Kind) -> None:
    wish = _wish(ctx)
    scope = str(ctx.params.get("scope") or default_scope(ctx.config))
    if not _valid_scope(scope):
        raise CommandError(plugin.t("Unknown target: {scope}", scope=scope))
    await _launch(ctx, kind, wish, scope, None)


async def _edit(ctx: CommandContext, kind: Kind) -> None:
    raw = ctx.params.get("item")
    if not raw:
        raise CommandError(plugin.t("No {noun} selected.", noun=NOUN[kind]),
                           hint=plugin.t("None there yet? Use “Create {noun}”.", noun=NOUN[kind]))
    file = Path(raw)
    if not file.exists():
        raise CommandError(plugin.t("Not found: {file}", file=file))
    wish = _wish(ctx)
    if not _inside(file, client_dir()):
        scope = "global"
    else:
        collection = next((c for c in paths.plugin_collections(client_dir()) if _inside(file, c)), None)
        scope = f"client:{collection.name}" if collection is not None else "client"
    await _launch(ctx, kind, wish, scope, file)


SCOPE = Param("scope", "Target", "Client: a folder (often its own Git repo) under your own plugins. Global ends up "
                               "in the cremetui repo and applies to all clients after an update.",
              kind="choice", choices=scope_choices, default=default_scope)
AGENT = agent_param(prompt=True)


def WISH(label: str, placeholder: str) -> Param:  # noqa: N802 – liest sich wie die anderen Parameter
    return Param("wish", label, "Passed to the agent as the first message.", required=True,
                 placeholder=placeholder)


# --------------------------------------------------------------------------- Befehle


@plugin.command(
    "plugin-new", "Create plugin",
    "Opens the coding agent in a new terminal, with your wish and pointers to the guides as the first message. The "
    "agent creates the plugin globally in the cremetui repo or for this client only. cremetui itself does not "
    "change any files.",
    aliases=["neues-plugin", "werkstatt"],
    params=[SCOPE, AGENT, WISH("What should the plugin be able to do?", "e.g. list and restart Docker containers")],
)
async def plugin_new(ctx: CommandContext) -> None:
    await _create(ctx, "plugin")


@plugin.command(
    "plugin-edit", "Edit plugin",
    "Opens the coding agent with the selected plugin (your own or built-in) and your requested change as the first "
    "message. cremetui itself does not change any files.",
    aliases=["plugin-aendern"],
    params=[Param("item", "Plugin", "Your own plugins (client) are at the top.", kind="choice",
                  choices=item_choices("plugin"), required=True),
            AGENT, WISH("What should change?", "e.g. an additional command for tidying up")],
)
async def plugin_edit(ctx: CommandContext) -> None:
    await _edit(ctx, "plugin")


@plugin.command(
    "theme-new", "Create theme",
    "Opens the coding agent with your theme wish (colours, mascot, mood) and the theme rules as the first message. "
    "Globally in the cremetui repo or for this client only. cremetui itself does not change any files.",
    aliases=["neues-theme"],
    params=[SCOPE, AGENT, WISH("What should the theme look like?", "e.g. mountain lake in the morning, ibex mascot")],
)
async def theme_new(ctx: CommandContext) -> None:
    await _create(ctx, "theme")


@plugin.command(
    "theme-edit", "Edit theme",
    "Opens the coding agent with the selected theme (your own or built-in) and your requested change as the first "
    "message. cremetui itself does not change any files.",
    aliases=["theme-aendern"],
    params=[Param("item", "Theme", "Your own themes (client) are at the top.", kind="choice",
                  choices=item_choices("theme"), required=True),
            AGENT, WISH("What should change?", "e.g. light variant a little warmer")],
)
async def theme_edit(ctx: CommandContext) -> None:
    await _edit(ctx, "theme")
