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

### Updates

Läuft creme aus dem git-Klon (wie oben), prüft es beim Start im Hintergrund, ob `origin/main`
neuer ist. Dann steht **„creme aktualisieren“** hervorgehoben zuoberst in der Befehlsliste. Der Befehl
führt `git pull --ff-only` aus (bei lokalen Änderungen bricht er ab) und bietet danach einen Neustart an.
Geprüft wird nur auf dem Branch `main`. Abschalten lässt sich das in `config.toml` mit `[update] check = false`.
Ändern sich die Abhängigkeiten (`pyproject.toml`, `uv.lock`), weist creme darauf hin, dass
`uv tool install --editable . --force` nötig ist.

## Bedienung

| Taste | Aktion |
|---|---|
| ↑ ↓ / Maus | Befehl wählen |
| Enter | Ausführen |
| Ctrl+P | Befehle suchen (Titel, Alias wie `nup`, ID) |
| Ctrl+E | Einstellungen des gewählten Plugins |
| Ctrl+T | Theme wechseln |
| Ctrl+N | Neue Session: parallel weiterarbeiten, während ein Befehl läuft. Ab zwei Sessions erscheinen Tabs (Klick oder Ctrl+←/→ wechselt, × schliesst; ✔/✖ zeigt, was im Hintergrund fertig wurde) |
| Esc | Laufenden Befehl abbrechen / Dialog schliessen |
| F1 | Hilfe mit allen Befehlen |
| F (im Tab „Achievements“) | Filter: erhaltene → alle → noch offene |
| F5 / F6 / F7 | Notes holen / hochladen / Status |
| Ctrl+Q | Beenden |

## Plugins

| Plugin | Befehle |
|---|---|
| λ **Coding** | Coding-Session starten (F8: Repo wählen, IDE + Agent öffnen), Agent im Repo öffnen, Letzte Session fortsetzen, IDE öffnen, Installierte Agents & IDEs, Repo-Übersicht, Worktree anlegen/entfernen, Repo klonen & starten. Erkennt Claude Code, Codex, OpenCode, Pi u.a. sowie WebStorm, Rider, PyCharm und VS Code; startet Agents in Windows Terminal, tmux oder einem Linux-Terminal |
| ⊕ **Werkstatt** | Plugin erstellen/bearbeiten, Theme erstellen/bearbeiten: öffnet den Coding-Agent mit deinem Wunsch und den Leitfäden als erster Nachricht, wahlweise global im creme-Repo oder nur für diesen Client. Ist der eigene Plugin-Ordner ein Git-Repo, fragt der Agent am Ende, ob er pushen soll |
| ✎ **Obsidian Notes** | Notes holen (`ndown`), Notes hochladen (`nup`), Konflikte lösen (`nfix`), Status, In Obsidian öffnen |
| ⚙ **System** | Konfiguration, Log-Ordner und Plugin-Ordner öffnen |
| ❦ **Faultier-Themes** | Standard-Theme mit dem Faultier am Ast |
| ∿ **Spaghettimonster-Themes** | Das Fliegende Spaghettimonster mit wackelnden Nudelärmchen |
| ⌓ **Teekannen-Themes** | Russells Teekanne im Orbit zwischen Erde und Mars |
| ✧ **Einhorn-Themes** | Das Unsichtbare Rosa Einhorn – meistens nur ein Schimmer |
| ᐃ **Island-Themes** | Nordlicht und Gletscher – mit einem Papageitaucher auf dem Lavafelsen |
| ⁂ **Australien-Themes** | Rotes Outback und Wattle-Gold – mit einem Känguru (samt Beutel) |
| ❧ **Neuseeland-Themes** | Silberfarn und Pounamu-Grün – mit einem Kiwi, der im Boden stochert |
| ᐂ **This-is-fine-Themes** | Rauch und Glut – mit einem Hund, der in aller Ruhe Kaffee trinkt |

Jedes Maskottchen hat einen seltenen Spezialauftritt, der überraschen soll. Was genau passiert,
wird hier nicht verraten.

### Achievements

creme verteilt Achievements – meistens für Unsinn („Putzteufel“: eine leere Ausgabe leeren),
ab und zu für echte Erfolge („Glückssträhne“: zehn Erfolge in Folge). Jedes hat ein kleines
Pixelbild. Der Tab **Achievements** zeigt die erhaltenen; mit **F** (oder Klick auf die Kopfzeile)
erscheinen alle bzw. die noch offenen, mit einem vagen Tipp. Ausschalten lässt sich das unter
Ctrl+P → „Einstellungen: Darstellung“; gezählt wird dann still weiter. Ctrl+P →
„Achievements zurücksetzen“ löscht alle erhaltenen Achievements samt Zählern (mit Rückfrage).

### Einstellungen & Erstkonfiguration

Plugins deklarieren ihre Einstellungen selbst, z.B. den Repository-Pfad oder die Dateiliste für
„Konflikte lösen“. Fehlen Pflichtangaben, öffnet creme beim **ersten Aufruf** automatisch die
Erstkonfiguration. Danach lassen sich die Werte jederzeit mit **Ctrl+E** ändern. In der Palette
(Ctrl+P) sind sie unter „Einstellungen: …“ zu finden.

Was für alle Plugins gilt, die einen Coding-Agent starten (Coding, Werkstatt …), steht unter
Ctrl+P → „Einstellungen: Coding-Agents“: Standard-Agent, Terminal, „Shell offen lassen“ und
Zusatzargumente je Agent. Frühere Werte aus dem Coding-Plugin werden beim ersten Start übernommen.

## Dateien

Alles liegt unter `%APPDATA%\creme`. Mit der Umgebungsvariable `CREME_HOME` lässt sich der Ort ändern.

| Pfad | Inhalt |
|---|---|
| `config.toml` | App-Konfiguration (Theme, Animationen, deaktivierte Plugins, Hotkeys) |
| `settings.json` | Plugin-Einstellungen (verwaltet über Ctrl+E) |
| `plugins\` | eigene Plugins (`*.py` oder Paket-Ordner) samt Leitfaden `AGENTS.md`; Unterordner ohne `__init__.py` sind **Sammlungen** (z.B. je ein Git-Repo), deren Plugins ebenfalls geladen werden |
| `logs\creme.log` | App-Log inkl. **jeder Ausgabezeile** jedes Befehls (rotierend) |
| `logs\history.jsonl` | Verlauf aller Aufrufe mit Parametern, Status, Dauer und Ausgabe |
| `state.json` | zuletzt gewähltes Theme |
| `achievements.json` | erreichte Achievements und die Zähler dafür |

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

Themes sind ebenfalls Plugins (siehe `src/creme/plugins/faultier.py`). **Jedes Theme braucht
eine dunkle und eine helle Variante**, sonst wird es nicht geladen:

```python
from textual.theme import Theme
from creme.api import Plugin, Mascot, Special, pixel_art

plugin = Plugin(id="nacht", name="Nacht-Theme", description="Kühles Blau.")
plugin.add_theme_family(
    "nacht", "Nacht",
    dark=Theme(name="nacht", primary="#88C0D0", accent="#EBCB8B", foreground="#E5E9F0",
               background="#1E222A", surface="#252A33", panel="#2E3440", dark=True),
    light=Theme(name="nacht-hell", primary="#3B6E8F", accent="#A0721D", foreground="#1E222A",
                background="#F2F4F8", surface="#E6EAF0", panel="#D8DEE9", dark=False),
    mascot=Mascot(frames={"idle": [pixel_art([".AA.", "AAAA"], {"A": "#88C0D0"})]},
                  quips={"achievement": ["„{title}“ – sternklar!", "Ein Stern für dich.", "Funkel!"]},
                  special=Special([pixel_art([".YY.", "YYYY"], {"Y": "#EBCB8B"})], quip="Huch!")),
)
```

- Maskottchen-Zustände: `idle`, `working`, `success`, `error`, `sleep`. Für Pixel-Art gibt es `pixel_art(raster, palette)`.
- Pflicht ist ein seltener Spezialauftritt: `Mascot(..., special=Special(frames, quip="…", chance=0.04))`.
- Pflicht sind mindestens 3 Sprüche für erreichte Achievements: `quips={"achievement": [...]}`
  (`{title}` wird durch den Titel ersetzt).
- Der Kontrast Schrift/Hintergrund muss mindestens 4,5:1 betragen. `creme check` prüft das.
- Mit `animations = false` in der config.toml bleibt die Oberfläche ruhig.
- Beim Start erscheint ein animierter Startbildschirm (Startprotokoll mit allen Plugins, Logo,
  Ladebalken; ca. 6 s). Jede Taste oder ein Klick überspringt ihn, `splash = false` schaltet ihn ab.
  Ohne Angabe folgt er `animations`.

### Zufalls-Theme

Unter Ctrl+P → **„Einstellungen: Darstellung“** (oder in der Theme-Auswahl Ctrl+T →
„Zufall & Ausschlüsse …“) lässt sich einstellen:
- ob bei jedem Start zufällig ein Theme gewählt wird,
- welche Varianten in Frage kommen: hell und dunkel, nur dunkel oder nur hell,
- welche Themes vom Zufall ausgeschlossen sind.

## Tests & Qualität

```powershell
uv run pytest --cov                                       # alle Tests, Abdeckung ≥ 85 % Pflicht
uv run creme check                                        # alle Plugins (inkl. eigener) gegen die API prüfen
uv run pytest tests/test_snapshots.py --snapshot-update   # bewusst gewollte UI-Änderungen übernehmen
```

| Ebene | Was wird geprüft |
|---|---|
| Vertragstests (`test_contract.py`) | jedes Plugin gegen die Kern-API: IDs, Beschreibungen, Defaults, Theme-Markup, Kollisionen |
| Plugin-Tests (`test_obsidian.py`, `test_system.py`, …) | Befehle ohne UI über `creme.testing.run_command`, Git gegen temporäre Repos |
| TUI-Tests (`test_app.py`, `test_ui_details.py`) | Bedienabläufe per Pilot: Erstkonfiguration, Dialoge, Abbruch, Palette, Abstürze in Plugins |
| Snapshots (`test_snapshots.py`) | visuelle Regressionen der wichtigsten Ansichten (SVG) |

Die Tests verwenden immer ein temporäres `CREME_HOME`. Echte Einstellungen und Daten bleiben unberührt.
