# cremetui 🦥

Persönliches, erweiterbares Terminal-UI. Der Kern ist nur die Basis. Funktionen und Themes kommen als **Plugins** dazu.

Gebaut mit [Textual](https://textual.textualize.io/) (Python).

## Starten

```powershell
cd C:\Projects\tools\creme-tui
uv run creme
```

Systemweit als Befehl `creme` (editierbar, Änderungen am Code wirken sofort):

```powershell
uv tool install --editable C:\Projects\tools\creme-tui --python 3.14
```

Nötig ist Python 3.11 oder neuer, empfohlen 3.14. Eine bestehende Installation wechselt mit demselben Befehl und
`--force` (cremetui vorher beenden).

### Updates

Läuft cremetui aus dem git-Klon (wie oben), prüft es beim Start im Hintergrund, ob `origin/main`
neuer ist. Dann steht **„cremetui aktualisieren“** hervorgehoben zuoberst in der Befehlsliste. Der Befehl
führt `git pull --ff-only` aus (bei lokalen Änderungen bricht er ab) und bietet danach einen Neustart an.
Geprüft wird nur auf dem Branch `main`. Abschalten lässt sich das unter Ctrl+P → „Einstellungen: Darstellung“ → „Updates“.

Ebenso geprüft werden die **Git-Repos im Plugin-Ordner** (jede Sammlung mit `.git`, gegen ihren
Upstream-Branch). Haben sie neue Commits, heisst der Eintrag „Plugins aktualisieren“ bzw.
„cremetui und Plugins aktualisieren“. Ein Plugin-Repo mit lokalen Änderungen oder abweichendem Stand
wird übersprungen und gemeldet, die übrigen werden trotzdem aktualisiert. „Nach Updates prüfen“
(System) listet alles einzeln auf, auch Repos ohne Upstream oder ohne Verbindung.
Ändern sich die Abhängigkeiten (`pyproject.toml`, `uv.lock`), weist cremetui darauf hin, dass
`uv tool install --editable . --force --python 3.14` nötig ist.

### Sprache

Standard ist **Englisch**. Deutsch gibt es unter Ctrl+P → „Settings: Appearance“ → „Language / Sprache“; cremetui bietet
danach einen Neustart an. Weitere Sprachen sind je eine JSON-Datei in `src/creme/locales`. Diese README nennt die
deutschen Bezeichnungen.

### Breaking Changes

Ändert eine neue Version etwas, woran eigene Plugins angepasst werden müssen, liegt ihr eine Migrationsanleitung für
Coding-Agents bei (`src/creme/guides/migrations`). Nach dem Start fragt cremetui dann, ob jetzt migriert werden soll, und
zeigt zuoberst in der Befehlsliste **„Breaking Changes migrieren“**: Der Befehl öffnet einen Coding-Agent mit der
Anleitung und den betroffenen Plugins. „Nein“ gilt auf eigene Gefahr und für diese Version, der Eintrag bleibt aber
stehen, bis alle eigenen Plugins mit `core="<version>"` als angepasst markiert sind.

## Bedienung

| Taste | Aktion |
|---|---|
| ↑ ↓ / Klick | Befehl wählen (startet ihn noch nicht) |
| Enter / Doppelklick / Knopf **► Ausführen** | Gewählten Befehl ausführen |
| Ctrl+P | Befehle suchen (Titel, Alias wie `nup`, ID) |
| Ctrl+E | Einstellungen des gewählten Plugins |
| Ctrl+T | Theme wechseln |
| Ctrl+N | Neue Session: parallel weiterarbeiten, während ein Befehl läuft. Ab zwei Sessions erscheinen Tabs (Klick oder Ctrl+←/→ wechselt, × schliesst; ✔/✖ zeigt, was im Hintergrund fertig wurde) |
| Esc | Laufenden Befehl abbrechen / Dialog schliessen |
| Tippen (im Dialog, lange Auswahl) | Ab 9 Optionen (z.B. Repositorys) filtert ein Feld über der Liste; ↓ oder Enter springt in die Liste, Enter wählt einen einzelnen Treffer gleich aus |
| F1 | Hilfe mit allen Befehlen |
| F (im Tab „Achievements“) | Filter: erhaltene → alle → noch offene |
| F5 / F6 / F7 | Notes holen / hochladen / Status |
| Ctrl+Q | Beenden |

## Plugins

| Plugin | Befehle |
|---|---|
| ⊕ **Werkstatt** | Plugin erstellen/bearbeiten, Theme erstellen/bearbeiten: öffnet den Coding-Agent mit deinem Wunsch und den Leitfäden als erster Nachricht, wahlweise global im cremetui-Repo oder in einer Sammlung dieses Clients. Ist die Sammlung ein Git-Repo, fragt der Agent am Ende, ob er pushen soll |
| ⚙ **System** | Darstellung einstellen (Sprache, Zufalls-Theme, Achievements), Konfiguration, Log-Ordner und Plugin-Ordner öffnen, cremetui neu starten, Nach Updates prüfen (cremetui und Plugin-Repos), Plugin-Repo hinzufügen (klont ein Git-Repo als neue Sammlung) |
| ❦ **Faultier-Themes** | Standard-Theme mit dem Faultier am Ast |

**Coding** (Repo wählen, IDE und Coding-Agent starten, Worktrees, F8), **Obsidian Notes**
(Notes holen/hochladen/Konflikte lösen, F5–F7) und alle Themes ausser dem Faultier (Spaghettimonster,
Teekanne, Einhorn, Island, Australien, Neuseeland, This is fine, Schottland, Lappland, Malediven,
Norwegen, Palast) sind nicht mehr eingebaut. Sie liegen im Repo `creme-tui-plugins-common` und
werden als Sammlung in `%APPDATA%\creme\plugins\common` geklont.

Jedes Maskottchen hat einen seltenen Spezialauftritt, der überraschen soll. Was genau passiert,
wird hier nicht verraten.

### Achievements

cremetui verteilt Achievements – meistens für Unsinn („Putzteufel“: eine leere Ausgabe leeren),
ab und zu für echte Erfolge („Glückssträhne“: zehn Erfolge in Folge). Jedes hat ein kleines
Pixelbild. Der Tab **Achievements** zeigt die erhaltenen; mit **F** (oder Klick auf die Kopfzeile)
erscheinen alle bzw. die noch offenen, mit einem vagen Tipp. Ausschalten lässt sich das unter
Ctrl+P → „Einstellungen: Darstellung“; gezählt wird dann still weiter. Ctrl+P →
„Achievements zurücksetzen“ löscht alle erhaltenen Achievements samt Zählern (mit Rückfrage).

### Einstellungen & Erstkonfiguration

Alle Einstellungen werden in cremetui selbst gemacht, eine Konfigurationsdatei zum Bearbeiten gibt es nicht mehr
(eine alte `config.toml` übernimmt cremetui einmalig und löscht sie). Unter Ctrl+P → „Einstellungen: …“:
**Darstellung** (Sprache, Animationen, Startbildschirm, Zufalls-Theme, Achievements, Update-Prüfung; auch über
System → „Darstellung einstellen“), **Plugins** (abschalten, gilt nach einem Neustart), **Tastenkürzel** (F2–F12 je
Befehl, nach Plugin in Tabs), dazu Coding-Agents, KI-Funktionen und Benachrichtigungen.

Plugins deklarieren ihre Einstellungen selbst, z.B. den Repository-Pfad oder die Dateiliste für
„Konflikte lösen“. Fehlen Pflichtangaben, öffnet cremetui beim **ersten Aufruf** automatisch die
Erstkonfiguration. Danach lassen sich die Werte jederzeit mit **Ctrl+E** ändern. In der Palette
(Ctrl+P) sind sie unter „Einstellungen: …“ zu finden.

Was für alle Plugins gilt, die einen Coding-Agent starten (Werkstatt, Coding …), steht unter
Ctrl+P → „Einstellungen: Coding-Agents“: Standard-Agent, Terminal, „Shell offen lassen“ und
Zusatzargumente je Agent. Frühere Werte aus dem Coding-Plugin werden beim ersten Start übernommen.

### Titel des Terminal-Tabs

Der Tab heisst **cremetui**, solange die App läuft, danach wieder wie vorher. Läuft in irgendeiner Session eine
Aktion, erscheint links davon in Windows Terminal (PowerShell, cmd, WSL) der Fortschrittsring, in anderen
Terminals unter Windows, Linux und macOS ein `●` („● cremetui“).

### Trigger: Aktionen automatisch ausführen

Im Tab **Trigger** lassen sich für jede Aktion beliebig viele Auslöser anlegen: links die Aktion wählen,
dann **N** (oder „+ Neu“). Weitere Tasten: Enter/E bearbeiten, Leertaste ein/aus, R jetzt ausführen,
Entf löschen, F alle Trigger zeigen. Möglich sind:

- **Zeitplan**: Vorlagen (halbstündlich, stündlich, täglich, werktags …) oder ein eigener Cron-Ausdruck
  mit fünf Feldern, z.B. `*/30 8-17 * * 1-5`. Der Dialog zeigt die nächsten Läufe.
- **Beim Starten von cremetui** (auch nach einem Neustart).
- **Beim Beenden von cremetui**: cremetui wartet, bis die Aktion fertig ist; nochmals Ctrl+Q beendet sofort.
  Wird nur das Terminalfenster geschlossen, läuft sie nicht.

Aktionen mit aktivem Trigger tragen links in der Liste ein ◷. Ist eine davon gewählt, zeigt auch der Tab
ihre Anzahl („Trigger ◷ 2“). Ausgeschaltete Trigger zählen nicht.

Sind mehrere Trigger gleichzeitig fällig (gleicher Zeitpunkt, Starten oder Beenden), laufen sie **nacheinander**,
damit z.B. Azure DevOps nicht alle Anfragen auf einmal bekommt. Der Nächste in der Warteschlange wartet
höchstens 30 Sekunden, dann startet er parallel zu dem, was noch läuft. Danach rückt der Übernächste nach und
wartet wieder höchstens 30 Sekunden. Was wartet, steht im Tab „Trigger“. Beim Beenden von cremetui verfallen
wartende Zeitplan- und Start-Trigger.

Jede Aktion hat für ihre Trigger eine gemeinsame Session im Hintergrund (Tab mit ◷), die bei jedem Lauf
wiederverwendet wird. Läuft dort noch dasselbe, wird der neue Lauf ausgelassen; mit anderen Parametern läuft er
in einer eigenen Session. Beim Beenden wird stattdessen gewartet. Parameter und Sicherheitsabfrage werden beim
Anlegen erledigt, danach fragt der Trigger nicht mehr. Zeitpläne laufen nur, solange cremetui offen ist. Nach
dem Standby wird höchstens ein verpasster Lauf nachgeholt. Bei mehreren cremetui-Fenstern führt nur eines die
Zeitpläne aus. Wer Ergebnisse als Meldung will: „Einstellungen: Benachrichtigungen“.

### Benachrichtigungen des Betriebssystems

Standardmässig aus. Ctrl+P → „Einstellungen: Benachrichtigungen“ zeigt alle Aktionen nach Plugin
gruppiert. Pro Aktion lässt sich wählen, ob cremetui bei **Erfolg**, **Warnungen**, **Fehlern** oder
allem eine Meldung des Betriebssystems schickt, und ob sie **kurz** erscheint oder **bleibend** ist,
bis man sie wegklickt. „Warnungen“ heisst: erfolgreich, aber mit Warnungen in der Ausgabe.
Abgebrochene Aktionen melden nichts. „Testen“ schickt eine Probemeldung.

Mit **F** lässt sich die Liste filtern (Aktion, Plugin oder ID). Die Zeile eines Plugins und „Angezeigte
aus“ wirken dann nur auf das, was sichtbar ist.

Aktionen mit eingeschalteter Meldung tragen links in der Liste ein ♪. Der Tab **Meldungen** zeigt sie alle
auf einen Blick, dazu die links gewählte Aktion. Dort wird nur angezeigt: Enter/E öffnet die Einstellungen,
gefiltert auf die markierte Aktion, A öffnet sie für alle.

Manche Aktionen können selbst entscheiden, wann sie etwas melden (z.B. „Neuer PR zum Review“). Dafür
gibt es die Spalte **Plugin**: ein Schalter pro Aktion für alle ihre eigenen Meldungen, ebenfalls
standardmässig aus. Bleibt die Zelle leer, hat die Aktion keine. Was sie meldet, steht unter der
Tabelle, sobald die Zeile markiert ist.

Unter Windows sind das normale Toasts mit dem Absender „cremetui“ (dafür entsteht ein Eintrag unter
`HKCU\Software\Classes\AppUserModelId\creme.tui`). Unter Linux braucht es `notify-send`
(Paket `libnotify-bin` bzw. `libnotify`). „Bitte nicht stören“ kann Meldungen unterdrücken.

### KI-Funktionen (optional, nur lesend)

Standardmässig aus. Ctrl+P → „Einstellungen: KI-Funktionen“ (Tabs: Allgemein und je ein Tab pro
Backend) schaltet sie ein. Angebunden sind reine Text-Schnittstellen: **strata**, **LM Studio**,
**Ollama**, ein **eigener OpenAI-kompatibler Server** und die **Anthropic-API** (eigener API-Key).
Die Reihenfolge ist die Fallback-Kette: Das erste erreichbare Backend antwortet, gewechselt wird
nur bei technischen Fehlern. Funktionen unter „Nur lokale Backends“ fallen nie auf die Cloud zurück.
Einmal pro Minute prüft cremetui von oben, welches Backend erreichbar ist. Wird ein höher eingestuftes
erreichbar (z.B. strata gestartet), wechselt cremetui automatisch darauf, aber nie während einer Anfrage.
Wechsel in beide Richtungen werden kurz gemeldet.
Das Modell lässt sich pro Backend und pro Funktion festlegen.

Die eingeschalteten KI-Funktionen stehen zuoberst in der Befehlsliste (Abschnitt **✦ KI**, Enter
führt aus, Ctrl+E öffnet die KI-Einstellungen) und in Ctrl+P. Ist die KI aus, steht dort nur
„Aktivieren …“: öffnet die KI-Einstellungen mit eingeschaltetem Hauptschalter, aktiv wird erst nach
dem Speichern. Beide Male tragen sie das farbige
Abzeichen **✦ KI**, damit sie sich von Plugin-Befehlen (z.B. „KI-Apps“) abheben.

Die KI **berät nur**: Antworten werden angezeigt, nie ausgeführt. Was Dateien ändern soll, läuft
weiterhin über einen Coding-Agent.

| Funktion | Wo |
|---|---|
| Fehler erklären | Ctrl+P → „✦ KI Letzten Fehler erklären“ (Hinweis erscheint nach einem Fehler) |
| Befehle in Alltagssprache | Wunsch in Ctrl+P tippen → zuoberst „✦ KI „…“ als Befehl verstehen“ → Vorschlag im normalen Dialog bestätigen. Ist der Wunsch mehrdeutig, erscheint zuerst eine Auswahl mehrerer Befehle (wählen oder alle verwerfen) |
| Verlauf auswerten | Ctrl+P → „✦ KI Verlauf auswerten“ (standardmässig nur lokal) |
| Maskottchen-Sprüche | nach einem Lauf, nur bei Themes mit `Mascot.persona` (z.B. Faultier); standardmässig nur lokal |
| Anfragen von Plugins | Plugins dürfen per `ctx.ask_ai()` lesend fragen (standardmässig aus) |

Oben rechts zeigt `✦ Backend · Modell (lokal/remote)`, welches Backend erreichbar ist bzw. zuletzt
geantwortet hat (`✦ KI offline`, wenn keins). Ein Klick darauf öffnet die Einstellungen.
Ctrl+P → „KI: Backends prüfen“ listet alle Backends samt gemeldeten Modellen.

## Dateien

Alles liegt unter `%APPDATA%\creme`. Mit der Umgebungsvariable `CREME_HOME` lässt sich der Ort ändern.

| Pfad | Inhalt |
|---|---|
| `settings.json` | alle Einstellungen von cremetui und den Plugins (verwaltet über die Dialoge, Ctrl+E und Ctrl+P → „Einstellungen: …“) |
| `triggers.json` | Trigger (verwaltet im Tab „Trigger“) |
| `plugins\` | eigene Plugins (`*.py` oder Paket-Ordner) samt Leitfaden `AGENTS.md`; Unterordner ohne `__init__.py` sind **Sammlungen** (z.B. je ein Git-Repo), deren Plugins ebenfalls geladen werden |
| `logs\creme.log` | App-Log inkl. **jeder Ausgabezeile** jedes Befehls (rotierend) |
| `logs\history.jsonl` | Verlauf aller Aufrufe mit Parametern, Status, Dauer und Ausgabe |
| `state.json` | zuletzt gewähltes Theme, abgelehnte Migration |
| `achievements.json` | erreichte Achievements und die Zähler dafür |

## Weiterentwickeln (auch mit KI)

Die verbindlichen Regeln für neue Plugins und Themes stehen in **[AGENTS.md](AGENTS.md)**:
Rahmenbedingungen, Vorgehen, Theme-Vorgaben und Definition of Done. KI-Coding-Tools lesen die
Datei automatisch (Claude Code über `CLAUDE.md`). Für private Plugins legt cremetui einen
Leitfaden in `%APPDATA%\creme\plugins\AGENTS.md` ab.

## Ein Plugin schreiben

Datei `%APPDATA%\creme\plugins\hallo.py` anlegen und cremetui neu starten:

```python
from creme.api import Plugin, Param, Setting, CommandContext, CommandError

plugin = Plugin(
    id="hallo",
    name="Hallo",
    description="Beispiel-Plugin",
    icon="✿",
    settings=[Setting("gruss", "Gruss", "Begrüssungswort.", default="Hallo", required=True)],
    core="2.0.0",                       # an diese cremetui-Version angepasst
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

- **Sprachen:** Texte englisch schreiben und `translations=` mitgeben, zur Laufzeit `plugin.t("…")` (Details im Leitfaden). Ohne Sprachpaket erscheinen die Texte, wie sie im Code stehen.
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
- Mit „Animationen“ aus (Ctrl+P → „Einstellungen: Darstellung“) bleibt die Oberfläche ruhig.
- Beim Start erscheint ein animierter Startbildschirm (Startprotokoll mit allen Plugins, Logo,
  Ladebalken; ca. 6 s). Jede Taste oder ein Klick überspringt ihn. Abschalten: „Startbildschirm“ in
  den Darstellungs-Einstellungen.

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
| Plugin-Tests (`test_system.py`, `test_werkstatt.py`, …) | Befehle ohne UI über `creme.testing.run_command`, Git gegen temporäre Repos |
| TUI-Tests (`test_app.py`, `test_ui_details.py`) | Bedienabläufe per Pilot: Erstkonfiguration, Dialoge, Abbruch, Palette, Abstürze in Plugins |
| Snapshots (`test_snapshots.py`) | visuelle Regressionen der wichtigsten Ansichten (SVG) |

Die Tests verwenden immer ein temporäres `CREME_HOME`. Echte Einstellungen und Daten bleiben unberührt.
