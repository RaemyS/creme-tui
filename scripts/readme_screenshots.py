"""Erzeugt die Screenshots fürs README in einer Sandbox.

    uv run python scripts/readme_screenshots.py

Alles läuft in einem temporären CREME_HOME mit erfundenen Demo-Repos: echte Einstellungen, Plugins und
Repos bleiben unberührt, Coding-Agents werden nur vorgetäuscht und nie gestartet. Die Oberfläche ist
englisch, wie nach einer frischen Installation. Ergebnis: docs/screenshots/*.png, gerendert mit Edge oder
Chrome (GitHub zeigt SVGs ohne die eingebettete Schrift an). Ohne Browser bleiben die SVGs liegen.
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Vor dem ersten `import creme`: Texte entstehen beim Import, Daten liegen nur in der Sandbox.
SANDBOX = Path(tempfile.mkdtemp(prefix="creme-readme-"))
HOME = SANDBOX / "home"
os.environ["CREME_HOME"] = str(HOME)
os.environ["CREME_LANGUAGE"] = "en"

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
EXAMPLES = ROOT / "docs" / "examples"
PROJECTS = SANDBOX / "projects"
SIZE = (118, 38)  # ab 34 Zeilen erscheint das Maskottchen
TALL = (118, 48)  # für Dialoge mit mehreren Feldern

import creme.agents as agents  # noqa: E402
import creme.ui.widgets as widgets  # noqa: E402
from creme import paths  # noqa: E402
from creme.api import AgentInfo  # noqa: E402
from creme.app import CremeApp  # noqa: E402
from creme.config import Config  # noqa: E402
from textual.widgets import RadioButton, TabbedContent  # noqa: E402

FAKE_AGENTS = [AgentInfo("claude", "Claude Code", "claude", can_resume=True, can_prompt=True),
               AgentInfo("codex", "Codex", "codex", can_resume=True, can_prompt=True),
               AgentInfo("opencode", "OpenCode", "opencode", can_resume=True, can_prompt=True)]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=demo", "-c", "user.email=demo@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


def demo_repo(name: str, files: dict[str, str], changes: dict[str, str] | None = None) -> None:
    repo = PROJECTS / name
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    for file, text in files.items():
        (repo / file).write_text(text, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "init")
    for file, text in (changes or {}).items():
        (repo / file).write_text(text, encoding="utf-8")


def setup_projects() -> None:
    demo_repo("api-gateway", {"README.md": "# api\n"})
    demo_repo("dotfiles", {"README.md": "# dotfiles\n"})
    demo_repo("web-shop", {"README.md": "# shop\n", "cart.py": "x = 1\n"},
              {"cart.py": "x = 2\n", "checkout.py": "y = 1\n"})


def add_collections() -> None:
    """Zwei Plugin-Sammlungen wie zwei eigene Git-Repos: „work“ (Dev-Plugin) und „home“ (Fjord-Theme)."""
    for collection, example in (("work", "dev.py"), ("home", "fjord.py")):
        folder = HOME / "plugins" / collection
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(EXAMPLES / example, folder / example)
        git(folder, "init", "-q", "-b", "main")
        git(folder, "add", ".")
        git(folder, "commit", "-qm", "init")


def configure(values: dict) -> None:
    file = HOME / "settings.json"
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    data.update(values)
    file.write_text(json.dumps(data), encoding="utf-8")


def make_app(theme: str | None = None) -> CremeApp:
    app = CremeApp(config=Config({"animations": False, "update": {"check": False}}))
    for aid in app.trophies.catalog:  # keine Achievement-Toasts in den Bildern
        app.trophies.unlocked.setdefault(aid, "2026-01-01T00:00:00")
    app.agent_launcher._start = lambda args, options: None  # nie ein echtes Terminal öffnen
    app.agent_launcher._which = lambda name: f"C:\\Tools\\{name}.exe"
    if theme:
        app.apply_theme(theme)
    return app


async def wait_idle(pilot, timeout: float = 10.0) -> None:
    for _ in range(int(timeout / 0.05)):
        await pilot.pause(0.05)
        if not pilot.app._busy:
            return
    raise TimeoutError("Lauf wurde nicht fertig")


async def open_dialog(pilot, command: str) -> None:
    pilot.app.query_one("#commands").select_command(command)
    await pilot.press("enter")
    await pilot.pause(0.4)


# Sandbox-Pfade verraten Benutzername und Temp-Ordner: In den Bildern stehen neutrale Pfade.
NEUTRAL = {str(HOME): r"C:\Users\you\AppData\Roaming\creme", str(PROJECTS): r"C:\Projects"}
CELL = 12.2  # Breite einer Zelle in Textuals SVG
LINE = 24.4  # Höhe einer Zelle
BASELINE = 18.5  # Abstand der Grundlinie von der Oberkante der Zelle
BLOCKS = {"▀": (0.0, 0.5), "▄": (0.5, 0.5), "█": (0.0, 1.0)}  # Anteil oben, Höhe


def blocks_to_rects(svg: str) -> str:
    """Halb- und Vollblöcke als Rechtecke zeichnen.

    Die Browser rendern das SVG mit einer Ersatzschrift (die Webschrift lädt im <img> nicht), deren Blockzeichen
    niedriger als eine Zeile sind: Pixel-Art bekäme Lücken. Rechtecke schliessen lückenlos an.
    """
    fills = dict(re.findall(r"\.(terminal-\d+-r\d+) \{ fill: (#[0-9a-fA-F]+)", svg))

    def fix(match: re.Match) -> str:
        cls, x, y, text = match.group(1), float(match.group(2)), float(match.group(3)), html.unescape(match.group(4))
        if cls not in fills or not text.strip() or any(c not in BLOCKS and c not in " \xa0" for c in text):
            return match.group(0)
        top = y - BASELINE
        rects = []
        for i, char in enumerate(text):
            if char in BLOCKS:
                start, height = BLOCKS[char]
                rects.append(f'<rect fill="{fills[cls]}" x="{x + i * CELL:g}" y="{top + start * LINE:g}" '
                             f'width="{CELL + 0.25:g}" height="{height * LINE + 0.25:g}" shape-rendering="crispEdges"/>')
        return "".join(rects)

    return re.sub(r'<text class="([^"]+)" x="([\d.]+)" y="([\d.]+)"[^>]*>([^<]*)</text>', fix, svg)


def neutralize(svg: str) -> str:
    def fix(match: re.Match) -> str:
        attrs, text = match.group(1), html.unescape(match.group(2))
        new = text
        for real, fake in NEUTRAL.items():
            new = new.replace(real, fake)
        if new == text:
            return match.group(0)
        attrs = re.sub(r'textLength="[\d.]+"', f'textLength="{len(new) * CELL:g}"', attrs)
        return f"<text{attrs}>{html.escape(new, quote=False).replace(' ', '&#160;')}</text>"

    svg = blocks_to_rects(re.sub(r"<text([^>]*)>([^<]*)</text>", fix, svg))
    leaks = [s for s in (str(SANDBOX), SANDBOX.name, os.environ.get("USERNAME"), os.environ.get("USER")) if s]
    found = [s for s in leaks if s.lower() in svg.lower()]
    if found:
        raise SystemExit(f"Screenshot enthaelt private Angaben: {found}")
    return svg


async def shoot(name: str, scene, theme: str | None = None, size: tuple[int, int] = SIZE) -> None:
    app = make_app()
    async with app.run_test(size=size) as pilot:
        await pilot.pause(0.3)
        if theme:
            app.apply_theme(theme)
            await pilot.pause(0.2)
        await scene(pilot)
        await pilot.pause(0.3)
        svg = app.export_screenshot(title="cremetui")
    (OUT / f"{name}.svg").write_text(neutralize(svg), encoding="utf-8")
    print(f"  {name}.svg")


# --------------------------------------------------------------------------- Szenen


async def idle(pilot) -> None:
    pass


async def palette(pilot) -> None:
    await pilot.press("ctrl+p")
    await pilot.pause(0.3)
    await pilot.press(*"plugin")
    await pilot.pause(0.5)


async def werkstatt(pilot) -> None:
    await open_dialog(pilot, "werkstatt.plugin-new")
    pilot.app.screen.query_one("#p-wish").value = "Pick one of my Git repos and start my coding agent in it"
    pilot.app.screen.query_one("#ok").focus()
    pilot.app.screen.query_one(".dialog-body").scroll_end(animate=False)


async def first_run(pilot) -> None:
    await open_dialog(pilot, "dev.session")


async def session_dialog(pilot) -> None:
    await open_dialog(pilot, "dev.session")
    buttons = list(pilot.app.screen.query_one("#p-repo").query(RadioButton))
    buttons[2].value = True  # web-shop


async def session_run(pilot) -> None:
    await session_dialog(pilot)
    await pilot.pause(0.2)
    pilot.app.screen.query_one("#ok").press()
    await pilot.pause(0.3)
    await wait_idle(pilot)
    pilot.app.query_one("#commands").focus()


async def plugins_tab(pilot) -> None:
    pilot.app.query_one(TabbedContent).active = "tab-plugins"


# --------------------------------------------------------------------------- PNG


def find_browser() -> str | None:
    candidates = [shutil.which(n) for n in ("msedge", "chrome", "google-chrome", "chromium")] + [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    return next((c for c in candidates if c and Path(c).exists()), None)


def to_png(browser: str, svg: Path) -> None:
    width, height = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg.read_text("utf-8")).groups())
    page = SANDBOX / f"{svg.stem}.html"
    page.write_text(f'<html><body style="margin:0;background:transparent">'
                    f'<img src="{svg.as_uri()}" width="{width}" height="{height}"></body></html>', encoding="utf-8")
    subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    "--default-background-color=00000000", f"--window-size={int(width)},{int(height)}",
                    f"--screenshot={svg.with_suffix('.png')}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
    print(f"  {svg.stem}.png")


# --------------------------------------------------------------------------- Ablauf


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    paths.ensure_dirs()
    agents.find_agents = lambda which=None: list(FAKE_AGENTS)  # „installierte“ Agents, ohne PATH zu fragen
    widgets.random.choice = lambda seq: seq[0]  # feste Sprüche
    setup_projects()
    configure({agents.AGENTS_ID: {"default_agent": "claude"}})

    print("Frische Installation (nur eingebaute Plugins):")
    await shoot("main", idle)
    await shoot("palette", palette)
    await shoot("werkstatt", werkstatt, size=TALL)

    print("Mit den Sammlungen work und home:")
    add_collections()
    await shoot("first-run", first_run)
    configure({"dev": {"root": str(PROJECTS)}})
    await shoot("session-dialog", session_dialog, size=TALL)
    await shoot("session-run", session_run)
    await shoot("plugins", plugins_tab)
    await shoot("fjord-dark", idle, theme="fjord")
    await shoot("fjord-light", idle, theme="fjord-light")
    await shoot("faultier-light", idle, theme="faultier-hell")

    browser = find_browser()
    if browser:
        print("PNG:")
        for svg in sorted(OUT.glob("*.svg")):
            to_png(browser, svg)
            svg.unlink()  # das README nutzt nur die PNGs
    else:
        print("Kein Edge/Chrome gefunden: nur SVG.")
    shutil.rmtree(SANDBOX, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
    sys.exit(0)
