# creme 🦥

Persönliches, erweiterbares Terminal-UI. Der Kern ist nur die Basis. Funktionen und Themes kommen als **Plugins** dazu.

Gebaut mit [Textual](https://textual.textualize.io/) (Python).

## Starten

```powershell
cd C:\Projects\tools\creme-tui
uv run creme
```

Systemweit als Befehl `creme` (editierbar, Änderungen am Code wirken sofort):

```powershell
uv tool install --editable C:\Projects\tools\creme-tui
```

## Bedienung

| Taste | Aktion |
|---|---|
| ↑ ↓ / Maus | Befehl wählen |
| Enter | Ausführen |
| Ctrl+P | Befehle suchen (Titel, Alias wie `nup`, ID) |
| Ctrl+E | Einstellungen des gewählten Plugins |
| Ctrl+T | Theme wechseln |
| Esc | Laufenden Befehl abbrechen / Dialog schliessen |
| F1 | Hilfe mit allen Befehlen |
| F5 / F6 / F7 | Notes holen / hochladen / Status |
| Ctrl+Q | Beenden |

## Plugins

| Plugin | Befehle |
|---|---|
| ✎ **Obsidian Notes** | Notes holen (`ndown`), Notes hochladen (`nup`), Konflikte lösen (`nfix`), Status, In Obsidian öffnen |
| ✈ **Flight Simulator 24** | Luftdruck hPa → inHg (`fs24-convert-pressure`), inHg → hPa |
| ⚙ **System** | Konfiguration, Log-Ordner und Plugin-Ordner öffnen |
| ❦ **Faultier-Themes** | „Faultier (dunkel)“ und „Faultier (hell)“ mit animiertem Maskottchen |

### Einstellungen & Erstkonfiguration

Plugins deklarieren ihre Einstellungen selbst, z.B. den Repository-Pfad oder die Dateiliste für
„Konflikte lösen“. Fehlen Pflichtangaben, öffnet creme beim **ersten Aufruf** automatisch die
Erstkonfiguration. Danach lassen sich die Werte jederzeit mit **Ctrl+E** ändern. In der Palette
(Ctrl+P) sind sie unter „Einstellungen: …“ zu finden.

## Dateien

Alles liegt unter `%APPDATA%\creme`. Mit der Umgebungsvariable `CREME_HOME` lässt sich der Ort ändern.

| Pfad | Inhalt |
|---|---|
| `config.toml` | App-Konfiguration (Theme, Animationen, deaktivierte Plugins, Hotkeys) |
| `settings.json` | Plugin-Einstellungen (verwaltet über Ctrl+E) |
| `plugins\` | eigene Plugins (`*.py` oder Paket-Ordner) samt Leitfaden `AGENTS.md` |
| `logs\creme.log` | App-Log inkl. **jeder Ausgabezeile** jedes Befehls (rotierend) |
| `logs\history.jsonl` | Verlauf aller Aufrufe mit Parametern, Status, Dauer und Ausgabe |
| `state.json` | zuletzt gewähltes Theme |

## Weiterentwickeln (auch mit KI)

Die verbindlichen Regeln für neue Plugins und Themes stehen in **[AGENTS.md](AGENTS.md)**:
Rahmenbedingungen, Vorgehen, Theme-Vorgaben und Definition of Done. KI-Coding-Tools lesen die
Datei automatisch (Claude Code über `CLAUDE.md`). Für private Plugins legt creme einen
Leitfaden in `%APPDATA%\creme\plugins\AGENTS.md` ab.

## Ein Plugin schreiben

Datei `%APPDATA%\creme\plugins\hallo.py` anlegen und creme neu starten:

```python
from creme.api import Plugin, Param, Setting, CommandContext, CommandError

plugin = Plugin(
    id="hallo",
    name="Hallo",
    description="Beispiel-Plugin",
    icon="✿",
    settings=[Setting("gruss", "Gruss", "Begrüssungswort.", default="Hallo", required=True)],
)

@plugin.command(
    "greet", "Grüssen", "Gibt einen Gruss aus.",
    aliases=["hi"],                     # in Ctrl+P suchbar
    hotkey="f8",                        # optional
    params=[Param("name", "Name", "Wen grüssen?", default="Welt")],
    confirm=None,                       # Text = Sicherheitsabfrage vor dem Start
)
async def greet(ctx: CommandContext) -> None:
    ctx.step("Los geht's")
    ctx.success(f"{ctx.config['gruss']} {ctx.params['name']}!")
    res = await ctx.run(["git", "--version"])       # streamt live, wird geloggt
    if "2." not in res.stdout:
        raise CommandError("Unerwartete Git-Version", hint="Git aktualisieren")
```

- **Einstellungen:** `Setting(...)` mit `required=True` lösen die Erstkonfiguration aus. Der Befehl liest sie über `ctx.config`.
- **Ausgabe:** `ctx.out / info / step / success / warn / error`. Alles erscheint in der UI, im Log und im Verlauf.
- **Prozesse:** `await ctx.run([...], cwd=, check=, quiet=, ansi=, timeout=, env=)`. Mit Esc lassen sie sich abbrechen.
- **Fehler:** `CommandError("…", hint="…")` für erwartete Fehler. Alle anderen Exceptions werden abgefangen und mit Traceback geloggt.
- Ein kaputtes Plugin verhindert nie den Start. Probleme stehen im Tab **Plugins**.
- Installierbare Pakete registrieren sich über den Entry-Point `creme.plugins`.

## Ein Theme schreiben

Themes sind ebenfalls Plugins (siehe `src/creme/plugins/faultier.py`):

```python
from textual.theme import Theme
from creme.api import Plugin, ThemeSpec, Mascot

plugin = Plugin(id="mein-theme", name="Mein Theme")
plugin.add_theme(ThemeSpec(
    Theme(name="nacht", primary="#88C0D0", secondary="#B48EAD", accent="#EBCB8B",
          background="#1E222A", surface="#252A33", panel="#2E3440", dark=True),
    label="Nacht",
    mascot=Mascot(frames={"idle": ["(•ᴗ•)", "(-ᴗ-)"]}, quips={"idle": ["Hi!"]}),
))
```

Maskottchen-Zustände: `idle`, `working`, `success`, `error`, `sleep`. Frames sind Textual-Markup (`[$accent]…[/]`). Mit `animations = false` in der config.toml bleibt die Oberfläche ruhig.

## Tests & Qualität

```powershell
uv run pytest --cov                                       # alle Tests, Abdeckung ≥ 85 % Pflicht
uv run creme check                                        # alle Plugins (inkl. eigener) gegen die API prüfen
uv run pytest tests/test_snapshots.py --snapshot-update   # bewusst gewollte UI-Änderungen übernehmen
```

| Ebene | Was wird geprüft |
|---|---|
| Vertragstests (`test_contract.py`) | jedes Plugin gegen die Kern-API: IDs, Beschreibungen, Defaults, Theme-Markup, Kollisionen |
| Plugin-Tests (`test_obsidian.py`, `test_fs24.py`, …) | Befehle ohne UI über `creme.testing.run_command`, Git gegen temporäre Repos |
| TUI-Tests (`test_app.py`, `test_ui_details.py`) | Bedienabläufe per Pilot: Erstkonfiguration, Dialoge, Abbruch, Palette, Abstürze in Plugins |
| Snapshots (`test_snapshots.py`) | visuelle Regressionen der wichtigsten Ansichten (SVG) |

Die Tests verwenden immer ein temporäres `CREME_HOME`. Echte Einstellungen und Daten bleiben unberührt.
