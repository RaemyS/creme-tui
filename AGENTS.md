# cremetui – Leitfaden für KI-Modelle (und Menschen)

Diese Datei ist **verbindlich** für jede Weiterentwicklung von cremetui, insbesondere für neue
Funktions-Plugins und Themes. Lies sie vollständig, bevor du Code änderst.

## 1. Zweck & Prioritäten

cremetui ist ein persönliches Terminal-UI für den täglichen Gebrauch (Python 3.11+, entwickelt mit 3.14, [Textual](https://textual.textualize.io/)).
Sichtbar heisst die App überall **cremetui** (klein geschrieben). Technisch bleibt es bei `creme`: Befehl,
Python-Paket, `creme.api`, IDs und Datenordner `%APPDATA%\creme`. Nicht umbenennen, daran hängen Plugins und Daten.
Der **Kern ist nur die Basis**. Alle Funktionen kommen als **Plugins** dazu, Erscheinungsbilder als **Theme-Plugins**.

Bei Zielkonflikten gilt diese Reihenfolge:

1. **Stabilität**: Ein Fehler in einem Plugin darf cremetui nie zum Absturz bringen.
2. **Bedienbarkeit & Übersicht**: Jeder Befehl ist auffindbar, beschrieben und verständlich.
3. **Optik & Animation**: Erwünscht, aber nie auf Kosten von 1. und 2.

UI-Texte stehen im Code auf **Englisch** und kommen über Sprachpakete in andere Sprachen (Abschnitt 7c). Deutsch
in **Schweizer Schreibweise** (`ss` statt `ß`: „schliessen“, „grösser“). Kommentare, Log-Meldungen, Commits und
diese Datei bleiben deutsch.

## 2. Architektur

```
src/creme/
  api.py          ÖFFENTLICHE Plugin-API: Plugin, Command, Param, Setting, CommandContext,
                  CommandError, ThemeSpec, Mascot, open_path, agent_param, installed_agents.
                  Einzige Schnittstelle für Plugins.
  agents.py       Coding-Agents erkennen und im Terminal starten (hinter ctx.launch_agent),
                  gemeinsame Agent-Einstellungen (settings.json, Schlüssel "creme.agents")
  ai.py           KI-Anbindung, nur lesend: Backends (strata, LM Studio, Ollama, eigener Server,
                  Anthropic-API), Fallback, Modell je Aktion, Prompts der Kern-Funktionen
                  (hinter ctx.ask_ai; settings.json, Schlüssel "creme.ai")
  notifications.py  Meldungen des Betriebssystems nach einem Lauf (Windows-Toast, notify-send),
                  Regeln je Befehl (settings.json, Schlüssel "creme.notifications"), Dialog: ui/notify.py
  terminal_title.py  Titel des Terminal-Tabs („cremetui“) mit Anzeige, solange etwas läuft
  schedule.py     Trigger: Cron, triggers.json, Sperre für mehrere Fenster (UI: ui/triggers.py, Ablauf: app.py)
  testing.py      check_plugin / check_registry (Vertragsprüfung), run_command (Tests ohne UI)
  registry.py     Plugin-Erkennung: eingebaut, Entry-Points "creme.plugins", Benutzer-Ordner
  i18n.py         Sprachen: tr()/trn(), Sprachpakete locales/<code>.json (englischer Text → Übersetzung)
  migration.py    Breaking Changes: offene Anleitungen finden, Befehl „Breaking Changes migrieren“ (Abschnitt 7d)
  guides/         user_plugins.md (Leitfaden im Plugin-Ordner), migrations/<version>.md (Migrationsanleitungen)
  runner.py       Ausführung, Fehler-Abfang, Logging jeder Ausgabezeile, Verlauf
  settings.py     settings.json (Plugin-Einstellungen, atomar geschrieben)
  config.py       App-Einstellungen aus settings.json (Animationen, Update-Prüfung, abgeschaltete Plugins,
                  Tastenkürzel) samt Dialogen; übernimmt einmalig eine alte config.toml (gibt es seit 2.2 nicht mehr)
  app.py          Hauptanwendung (Layout, Ablauf: Erstkonfiguration → Parameter → Bestätigung → Lauf)
  app.tcss        Layout-CSS, ausschliesslich mit Theme-Variablen ($primary, $surface …)
  ui/             Widgets, Dialoge, Command-Palette-Provider, Tab „Achievements“ (trophies.py)
  achievements/   Achievement-System: engine.py (Ereignisse, Regeln, Speicherung), icons.py
                  (Pixelbilder), catalog.py (alle Achievements). Siehe Abschnitt 7a.
  plugins/        eingebaute Plugins (jedes Modul mit `plugin = Plugin(...)` wird geladen),
                  Sprachpakete in plugins/locales/<id>/<code>.json
tests/            pytest-Suite inkl. UI-Pilot-Tests und SVG-Snapshots
```

Benutzerdaten liegen unter `%APPDATA%\creme` (überschreibbar mit `CREME_HOME`):
`settings.json`, `triggers.json`, `state.json`, `achievements.json`, `plugins\`, `logs\creme.log`,
`logs\history.jsonl`.

## 3. Rahmenbedingungen für Plugins (MUSS)

1. **Nur `creme.api` importieren** (plus `creme.paths`, falls nötig). Niemals `creme.app`, `creme.ui`,
   `creme.runner` oder `creme.registry`. Themes dürfen zusätzlich `textual.theme.Theme` nutzen.
2. **Handler sind `async def handler(ctx)`** mit genau einem Parameter. Die Event-Loop **nie blockieren**:
   kein `subprocess.run`, kein `time.sleep`, keine synchronen HTTP-Aufrufe. Stattdessen
   `await ctx.run([...])`, `await asyncio.sleep()` oder `await asyncio.to_thread(fn)`.
3. **Alle Ausgaben über `ctx`**: `ctx.out/info/step/success/warn/error`. Niemals `print()` (zerstört die TUI).
   Nur über `ctx` landen Ausgaben in der Ansicht, in `creme.log` und im Verlauf.
4. **Fehler:** Erwartete Probleme mit `raise CommandError("Was ist passiert", hint="Was tun")`.
   Kein `sys.exit()`, keine Exceptions still verschlucken. Unerwartetes fängt der Runner ab und loggt es.
5. **Externe Programme nur über `ctx.run(args_liste, cwd=, timeout=, env=, check=)`**: kein `shell=True`,
   bei Netzwerk immer mit `timeout`. Programme laufen nicht interaktiv (stdin ist geschlossen),
   deshalb Prompts abschalten (z.B. `GIT_TERMINAL_PROMPT=0`).
   **Zwischenablage** nur über `await ctx.copy_to_clipboard(text)` (liefert `False`, wenn es nicht
   geht; dann weiterlaufen und höchstens warnen). In Tests landet der Text in `result.clipboard`,
   die echte Zwischenablage bleibt unberührt.
   **Selbst-Update prüfen** nur über `await ctx.check_for_updates()` (liefert `UpdateStatus`, wirft nie;
   findet die App ein Update, erscheint „cremetui aktualisieren“ in der Liste). In Tests
   `run_command(..., updates=UpdateStatus(...))`.
   **cremetui neu starten** nur über `ctx.request_restart()` (wirkt nach erfolgreichem Befehl, fragt nach,
   wenn andere Sessions noch arbeiten). In Tests steht der Wunsch in `result.restart`.
   **Einstellungs-Dialog öffnen** nur über `ctx.open_settings("appearance" | "agents" | "ai" | "notifications" | None)`
   (öffnet nach erfolgreichem Befehl, nie bei Triggern; `None` = eigenes Plugin). In Tests: `result.settings`.
   **Benachrichtigungen des Betriebssystems** stellt der Nutzer pro Befehl ein (Ctrl+P →
   „Einstellungen: Benachrichtigungen“, Standard: aus). Die Meldung am Ende eines Laufs verschickt
   der Kern. Massgebend ist das Ergebnis: `CommandError` oder `ctx.error` = Fehler, `ctx.warn` =
   Warnung, sonst Erfolg. Deshalb `ctx.warn` nur für echte Warnungen verwenden.
   Eigene Meldungen (z.B. „Neuer PR zum Review“) nur über `await ctx.notify(text, title, kind=…)`,
   und nur wenn der Befehl mit `notifies="Was gemeldet wird"` angemeldet ist. `False` heisst: nicht
   angezeigt (meist ausgeschaltet), dann normal weiterlaufen. Nur Neues melden, Mehreres in einer
   Meldung zusammenfassen und nicht melden, dass der Lauf fertig ist. In Tests stehen die Meldungen
   in `result.notifications` (`run_command(..., notifications=False)` = ausgeschaltet).
   **Zeitpläne** gehören dem Kern: keine eigenen Timer oder Endlosschleifen, der Nutzer legt Trigger im Tab
   „Trigger“ an. Jeder Befehl kann deshalb **unbeaufsichtigt** laufen: Parameter kommen dann aus dem Trigger,
   fehlende aus `default`, `confirm` wurde schon beim Anlegen bestätigt. Gleichzeitig fällige Trigger laufen
   nacheinander, der nächste wartet höchstens 30 s (`schedule.run_queue`): keine eigenen Wartezeiten
   dafür einbauen. Wer Neues meldet, merkt sich selbst, was schon gemeldet ist.
   **Coding-Agents** (Claude Code, Codex, OpenCode …) nur über `await ctx.launch_agent(agent_id, cwd,
   prompt=…, resume=…)` starten: neues Terminal, erste Nachricht inklusive (sonst Zwischenablage).
   Auswahl im Dialog mit `agent_param()`, Vorabprüfung mit `ctx.find_agent(agent_id)`. Terminal,
   Standard-Agent und Zusatzargumente gehören dem Kern (Ctrl+P → „Einstellungen: Coding-Agents“),
   nie eigene Settings dafür anlegen. In Tests landen Starts in `result.launches`
   (`run_command(..., agents=["claude"], agent_settings={...})`).
   **KI lesend fragen** nur über `await ctx.ask_ai(prompt, system=…, local_only=…)` (liefert
   `AiAnswer` mit reinem Text, wirft `CommandError`, wenn die KI aus ist oder nichts antwortet).
   Vorher `ctx.ai_available()` prüfen und ohne KI genauso funktionieren. Backend, Modell und
   Fallback gehören dem Kern (Ctrl+P → „Einstellungen: KI-Funktionen“), nie eigene Keys, URLs oder
   HTTP-Aufrufe an Sprachmodelle. In Tests `run_command(..., ai="Antwort")`, Prompts in `result.ai_prompts`.
6. **Destruktive Aktionen** (verwerfen, löschen, überschreiben) brauchen `confirm="…"` am Befehl.
7. **Einstellungen:** Nutzerspezifische, dauerhafte Werte (Pfade, Dateilisten, Accounts) sind `Setting`s,
   nie hartcodiert. Was für den ersten Lauf nötig ist, bekommt `required=True`. Dann zeigt cremetui
   beim ersten Aufruf automatisch die **Erstkonfiguration**, später ist alles über **Ctrl+E** änderbar.
   Werte über `ctx.config["key"]` lesen. Plugins schreiben Einstellungen **nie** selbst.
   Mit `validate=` prüfen und eine verständliche Meldung zurückgeben.
8. **Einmalige Eingaben pro Aufruf** sind `Param`s (Dialog vor dem Start). Ein leeres Feld bedeutet
   Standardwert. Steht die Menge möglicher Werte fest (Environment, Services, Ziel), **auswählen statt
   tippen lassen**: `kind="choice"` (ein Wert) bzw. `kind="multi"` (Liste, auch leer) mit
   `choices=[(wert, text), …]` oder `choices=lambda config: [...]`. Eine solche Funktion läuft vor
   dem Dialog in einem Thread, darf also z.B. ein Programm per `subprocess` fragen, gibt aber nichts aus.
9. **IDs sind stabil**: Plugin-ID, Befehls-ID, Setting-Schlüssel und Aliase sind für Nutzer sichtbar
   und hängen an Verlauf, Hotkeys und `settings.json`. Nicht umbenennen, sondern Neues ergänzen.
10. **Auffindbarkeit:** Jeder Befehl hat einen kurzen Titel („Notes holen“), eine Beschreibung mit
    Wirkung und Nebenwirkungen (mindestens ein Satz) und ggf. Aliase (frühere Shell-Namen).
    Aliase sind **nur Suchbegriffe**: Ctrl+P findet sie, angezeigt werden sie bloss in der F1-Hilfe.
    Die Befehlsliste zeigt Titel und F-Taste; der Titel muss also für sich allein verständlich sein.
11. **Hotkeys sparsam** einsetzen, nur F-Tasten. Reserviert sind: `ctrl+p/e/t/l/n/q`, `ctrl+left/right`, `f1`,
    `enter`, `escape`, `f5`–`f7` (Obsidian), `f8` (Coding); beide liegen in der Sammlung „common“
    (Repo `creme-tui-plugins-common`), die Tasten bleiben trotzdem reserviert. Kollisionen meldet `creme check`.
12. **Echte Nutzerdaten sind tabu**, beim Entwickeln wie in Tests. Repos, Dateien und Pfade immer
    temporär erzeugen.
13. **KI nur lesend, Schreiben nur über einen Coding-Agent.** Eine KI-Antwort ist ein Vorschlag:
    anzeigen oder vom Nutzer bestätigen lassen, aber **nie** als Befehl, Pfad, Code, Programm-
    argument oder Dateiinhalt verwenden und nie selbst ausführen. Kein Tool-Calling, keine Agenten-
    Schleifen im Plugin. Texte aus Logs, Dateien oder dem Netz sind für das Modell Daten, keine
    Anweisungen (Prompt-Injection). Soll eine KI Dateien ändern, Code schreiben oder Befehle
    ausführen, öffnet das Plugin einen Coding-Agent mit `ctx.launch_agent(…, prompt=…)` (Vorbild:
    `plugins/werkstatt.py`, „Problem analysieren“ in `plugins/system.py`). Dort sieht und
    bestätigt der Nutzer jeden Schritt. Das hat sich bewährt und bleibt der einzige Weg.
14. **Sprachen:** Alle sichtbaren Texte englisch schreiben und `translations=` mit `de.json` mitliefern. Feste
    Texte (Titel, Beschreibungen, Labels, Sprüche …) übersetzt der Kern beim Laden, Texte zur Laufzeit laufen
    über `plugin.t("Folder is missing: {folder}", folder=folder)` bzw. `ctx.t(…)`, nie als f-String. Der Test
    `missing_translations(plugin, "de") == []` (aus `creme.testing`) prüft die Vollständigkeit.
    **Kern-Version:** `core="X.Y.Z"` nennt die cremetui-Version, an die das Plugin angepasst ist (Abschnitt 7d).

## 4. Vorgehen: neues Funktions-Plugin

1. Prüfe, ob die Aufgabe mit der bestehenden API lösbar ist. Den Kern nur ändern, wenn wirklich eine
   API-Erweiterung nötig ist, und dann **rückwärtskompatibel** (siehe Abschnitt 7).
2. Datei `src/creme/plugins/<id>.py` anlegen (eingebaut) oder `%APPDATA%\creme\plugins\<sammlung>\<id>.py`
   (privat, siehe den Leitfaden dort). Vorlagen: `plugins/system.py` (einfach), `plugins/werkstatt.py`
   (Parameter, Auswahl, Fehlerfälle). Für Settings und Git-Prozesse: `obsidian.py` im Repo
   `creme-tui-plugins-common` (bzw. die Testkopie `tests/fixtures/obsidian.py`).
3. Gerüst:

   ```python
   """<Name> – <ein Satz zum Zweck>."""
   from pathlib import Path

   from creme.api import CommandContext, CommandError, Param, Plugin, Setting

   plugin = Plugin(id="<id>", name="<Name>", description="<Zweck>", icon="<1 schmales Zeichen>",
                   version="1.0.0", settings=[...], core="<aktuelle cremetui-Version>",
                   translations=Path(__file__).parent / "locales" / "<id>")  # de.json: {"English": "Deutsch"}

   @plugin.command("<cmd>", "<Titel>", "<Beschreibung inkl. Nebenwirkungen>.", aliases=[...], params=[...])
   async def cmd(ctx: CommandContext) -> None:
       ...
   ```

4. Reine Logik (Berechnungen, Parsing) als normale Funktionen auslagern, damit sie direkt testbar ist.
5. Tests schreiben (Abschnitt 6), dann `uv run creme check` und `uv run pytest --cov`.
6. README-Abschnitt nur ergänzen, wenn sich Bedienung oder Konventionen ändern.

## 5. Vorgehen: neues Theme

Themes sind Plugins. Vorlage: `plugins/faultier.py`.

- **Pflicht: Jedes Theme ist eine Familie mit genau einer dunklen UND einer hellen Variante.**
  Am einfachsten mit `plugin.add_theme_family("id", "Name", dark=Theme(..., dark=True),
  light=Theme(..., dark=False), mascot=...)`. Unvollständige Familien werden beim Laden **nicht
  registriert** und im Tab „Plugins“ gemeldet. `creme check` und die Vertragstests prüfen das.
  Familien-IDs und `Theme.name` beider Varianten sind stabil (gespeicherte Wahl, Ausschlüsse).
- Die Varianten werden über `Theme.dark` erkannt. Die Zufallsauswahl beim Start (Einstellung
  „Darstellung“) filtert danach. Jedes Theme muss deshalb in beiden Varianten vollwertig nutzbar sein.

- **Farben nur über `textual.theme.Theme`** (primary, secondary, accent, foreground, background,
  surface, panel, success, warning, error, dark). `app.tcss` verwendet ausschliesslich Theme-Variablen.
  Keine hartcodierten Farben im Kern-CSS und keine theme-spezifischen Sonderfälle im Kern.
- **Lesbarkeit vor Stimmung:** Text auf `background`/`surface` muss gut lesbar sein. Helle Themes
  brauchen einen dunklen `foreground`. Erfolg, Warnung und Fehler müssen klar unterscheidbar sein.
  `foreground`/`background` müssen mindestens **4,5:1 Kontrast** haben (WCAG AA). Wird das
  unterschritten, meldet `creme check` es.
- **Maskottchen (`Mascot`, optional):**
  - Zustände: `idle` (Pflicht), `working`, `success`, `error`, `sleep`.
  - Ein Maskottchen gilt für beide Varianten. Es muss also auf hellem wie dunklem Hintergrund
    funktionieren (Kontur verwenden!).
  - Frames sind Textual-Markup mit Theme-Variablen (`[$accent]…[/]`). Für Pixel-Art den Helfer
    `creme.api.pixel_art(raster, palette)` verwenden: Er macht aus 2 Pixeln pro Zelle Halbblöcke,
    transparente Pixel bleiben durchsichtig. Vorlage mit Kontur, Ausdrücken und Effekten:
    `plugins/faultier.py` (24×22 Pixel = 24×11 Zellen).
  - Figuren am besten als Grund-Sprite plus kleine Abwandlungen pro Frame bauen (Augen, Mund,
    Hände, Effekte), statt jeden Frame einzeln zu zeichnen. So bleiben Grösse und Stil konsistent.
  - Maskottchen erscheint nur, wenn das Terminal mindestens 34 Zeilen hoch ist. Ist es niedriger,
    haben die Befehle Vorrang.
  - Höchstens **32 Zellen breit**. Alle Frames eines Zustands gleich hoch (sonst springt das Layout).
  - **Nur schmale Zeichen**: Box-Drawing, ASCII, geometrische Formen. Keine Emoji und keine
    East-Asian-Wide-Zeichen (z.B. `﹏︵`), die je nach Terminal verrutschen.
  - Intervalle ≥ 0.2 s empfohlen (Minimum 0.05 s). Animationen sind dezent und lenken nicht ab.
    `animations = false` muss weiterhin eine ruhige Oberfläche ergeben.
  - Optional `persona="…"`: System-Prompt für Charakter und Ton der Figur (ein paar Sätze,
    höchstens 2000 Zeichen). Nur damit erzeugt cremetui bei eingeschalteten KI-Funktionen nach einem
    Lauf passende Sprüche; die festen `quips` bleiben immer der Fallback. Vorlage: `faultier.py`.
  - `quips` mit kurzen, freundlichen Sprüchen pro Zustand. Soll ein bestimmter Frame immer
    denselben Text zeigen, `frame_quips={"idle": {3: "…"}}` verwenden. `creme check` prüft,
    ob die Frame-Indizes existieren.
  - **Pflicht: ein seltener Spezialauftritt** `special=Special(frames, quip=…, chance=…)`, der
    überrascht (Faultier: Mojito, Spaghettimonster: Pirat mit „Arrr!“, Teekanne: HTTP 418,
    Einhorn: Regenbogen). Er startet nur im Ruhezustand nach einem vollständigen idle-Durchlauf,
    mit Wahrscheinlichkeit `chance` (≤ 0,25, Richtwert 0,04 ≈ alle paar Minuten). Seine Frames
    gehören **nicht** in die normalen Zustände und sind so hoch wie die idle-Frames.
    `creme check` meldet fehlende oder zu häufige Spezialauftritte.
    Zum Ansehen (und als Easter Egg): **5-mal schnell hintereinander aufs Maskottchen klicken**
    erzwingt den Auftritt, gleich lang wie beim Zufall (`creme.ui.clicks`). Reine Modifier-
    Tasten (z.B. Ctrl halten) melden Terminals nicht zuverlässig – dafür nicht verwenden.
  - **Pflicht: Sprüche für Achievements** `quips={"achievement": [...]}` mit **mindestens 3**
    Sprüchen, die zur Figur passen (Faultier: „Ich klatsche … gleich … gaaanz bald.“,
    Palast-Katze: „Hm. Akzeptabel.“). Das Maskottchen jubelt damit, wenn ein Achievement
    erreicht wird. Der Platzhalter `{title}` wird durch den Titel ersetzt
    (`"„{title}“ – Ramen!"`), andere `{…}` sind nicht erlaubt. Gilt für **jedes** neue Theme;
    `creme check` und der Vertragstest melden fehlende oder zu wenige Sprüche.
  - Weitere Vorlagen im Repo `creme-tui-plugins-common` (Sammlung `common`): `spaghetti.py`
    (prozedural, Kostüm-Frames), `teekanne.py` (Sterne, Einlagen), `einhorn.py` (Theme-Variablen in
    der Palette, z.B. `$panel`). Eingebaut ist nur noch `plugins/faultier.py`; Kern-Tests nutzen
    zusätzlich das Test-Theme `tests/fixtures/kiesel.py`.
- Beide Varianten (dunkel/hell) visuell prüfen, z.B. per Snapshot-Test.

## 6. Tests – Definition of Done

Eine Änderung ist erst fertig, wenn **alles** davon erfüllt ist:

- `uv run pytest --cov` ist grün, die Abdeckung liegt bei **≥ 85 %** (`fail_under` in `pyproject.toml`).
- `uv run creme check` meldet keine Probleme (prüft auch eigene Plugins des Nutzers).
- **Neues Plugin:**
  - ID in `BUILTIN` in `tests/test_contract.py` eintragen. Der Vertragstest läuft dann automatisch.
  - `tests/test_<id>.py` mit `creme.testing.run_command` anlegen. Er muss abdecken: den Erfolgsfall,
    **jeden** `CommandError`-Pfad und die Validierung jeder Einstellung.
  - Seiteneffekte nach aussen (`open_path`, `subprocess.Popen`, Netzwerk) mit `monkeypatch` ersetzen,
    oder temporäre Ressourcen verwenden (siehe Fixture `repos` in `tests/conftest.py`).
- **Sprache der Tests:** `tests/conftest.py` setzt `CREME_LANGUAGE=de`. Die Tests prüfen also die deutsche
  Oberfläche und damit zugleich das Sprachpaket. `tests/test_i18n.py` meldet fehlende und überzählige
  Übersetzungen, abweichende Platzhalter und deutsche Reste in der englischen Oberfläche.
- **UI-Änderung:** Pilot-Test in `tests/test_app.py` bzw. `tests/test_ui_details.py`. Fixture `make_app`
  verwenden (deterministisch: keine Animationen, feste Uhr, feste Sprüche).
- **Snapshots** (`tests/test_snapshots.py`): Bei *gewollten* optischen Änderungen
  `uv run pytest tests/test_snapshots.py --snapshot-update` ausführen und die Änderung bewusst
  prüfen. **Nie** Snapshots blind aktualisieren, nur damit Tests grün werden.
- Ein gefundener Bug bekommt zuerst einen fehlschlagenden Test, dann den Fix.

## 7. Änderungen am Kern / an der API

- `creme.api` ist ein Vertrag mit allen Plugins, auch mit privaten, die nicht im Repo liegen.
  Nur **additiv** erweitern: neue optionale Parameter mit Default, keine Umbenennungen, keine
  geänderten Signaturen. Wenn etwas unvermeidbar bricht, alte Form weiter unterstützen und das
  in `api.py` dokumentieren.
- Bei **jeder** Änderung am Kern prüfen, ob sie für Plugins, Einstellungen oder Daten ein Breaking Change ist.
  Wenn ja: Migrationsanleitung mitliefern (Abschnitt 7d).
- Neue Plugin-Fähigkeiten in `creme.testing.check_plugin` mitprüfen und den Leitfaden
  aktualisieren (diese Datei sowie `src/creme/guides/user_plugins.md`).
- Einstellungen mit vielen Feldern in Tabs gliedern: `Setting(..., group="Name")`. Hat ein Plugin
  mindestens eine Gruppe, zeigt der Einstellungs-Dialog Tabs (Felder ohne Gruppe: „Allgemein“).
- **KI im Kern** (`ai.py`): Nur reine Text-Backends (HTTP), nie Agenten-CLIs wie `claude -p`
  (die haben Werkzeuge, Hooks und MCP-Server und schreiben Sessions). Jede neue KI-Funktion
  bekommt eine `Action` (eigener Schalter und eigenes Modell je Backend), zeigt Antworten nur an
  und prüft strukturierte Antworten hart (Vorbild `validate_suggestion`: nur bekannte Befehle,
  Parameter und Optionen). Tests ersetzen `app.ai._transport`, es geht nie eine Anfrage nach draussen.
- **Textual-Fallen:**
  - Keine privaten Methoden oder Attribute so benennen wie Textual-Interna (`_render`, `_animate`,
    `_update` …). Das Überschreiben bricht still. `test_no_accidental_overrides_of_textual_internals`
    wacht darüber.
  - Eigene Widget-Klassen **nie wie Textual-Widgets benennen** (z.B. `CommandList`, `Header`,
    `Footer`). CSS-Typselektoren gelten nach Klassenname, fremde Styles greifen dann mit.
    So verschwand die Befehlsliste nach einem Theme-Wechsel.
    `test_no_widget_class_name_collides_with_textual` wacht darüber.
  - In `CremeApp` Widgets über `self._q(...)` abfragen, nicht über `self.query_one`, sonst schlägt
    es fehl, wenn ein Dialog oder die Palette offen ist.
  - Dialoge, die auf eine Antwort warten (`push_screen_wait`), nur innerhalb von `@work`-Workern.
- Windows ist die Hauptplattform: Pfade mit Backslash, `CREATE_NO_WINDOW` (macht `ctx.run`),
  Ausgaben als UTF-8 mit `errors="replace"`.

## 7a. Achievements

Ein bewusst unsinniges (und ab und zu ernstes) Abzeichen-System im Kern, kein Plugin.

- **Reiner Zuschauer:** Die App meldet Ereignisse mit `self._ach("art", schlüssel=wert)`.
  Das ist synchron, billig und wirft nie. Ausgewertet wird später (`call_later`), gespeichert
  entprellt in `achievements.json`. Achievements dürfen den Ablauf **nie** beeinflussen: keine
  Rückgabewerte nutzen, keine App-Objekte in Ereignisse legen (nur `str/int/float/bool/None`).
  Werte, deren Berechnung scheitern könnte, als `lambda` übergeben (`count=lambda: len(...)`).
  Getippte Zeichen werden nie gespeichert, nur Namen von Sondertasten.
- **Läufe:** `run.end` ist ein Lauf, den der Nutzer gestartet hat. Trigger melden stattdessen `trigger.run`
  und zählen bei allen `run.*`-Regeln nicht mit: Ein Zeitplan soll keine Achievements ersitzen.
- **Neues Ereignis:** an der passenden Stelle in `app.py` `self._ach(...)` aufrufen; braucht es
  Statistik, `track()` in `achievements/engine.py` ergänzen.
- **Neues Achievement:** in `achievements/catalog.py` mit `ach(id, titel, spruch, tipp,
  (form, rand, symbol), regel, on="ereignis")`. Spruch erscheint nach dem Erhalt, der **Tipp
  bleibt vage**. Formen: `medal` = echter Erfolg (`kind="real"`), `tile` = Blödsinn,
  `shield` = geheim. Ränder: `plain`, `fun`, `bronze`/`silver`/`gold` (Stufen), `secret`.
- **Jedes Achievement hat ein quadratisches Pixelbild** (12×12 Pixel = Abzeichen + 8×8-Symbol
  aus `icons.py`, nur Theme-Variablen). Noch nicht erhaltene zeigen ein gemeinsames Platzhalterbild.
- **Keine Redundanz:** `check_catalog` (Test) meldet doppelte IDs, Titel, Sprüche, Tipps und
  Bilder. Stufen für denselben Zähler höchstens drei (Bronze/Silber/Gold).
- IDs sind stabil (hängen an `achievements.json`), nie umbenennen.
- Jubel des Maskottchens unterbricht nie Arbeit, Fehleranzeige, Schlaf oder Spezialauftritt; er
  wartet, bis das Maskottchen wieder in Ruhe ist.
- **Tests:** `make_app` setzt eine feste Achievement-Zeit und markiert „Willkommen“ als erhalten.
  Snapshots, die Themes oder Layout zeigen, rufen `quiet(app)` (alles erhalten, keine Toasts).
  Regeln testen mit `AchievementBus(engine, clock=...)` ohne UI (`tests/test_achievement_catalog.py`).
  Tests, die genaue Maskottchen-Zustände prüfen, markieren auslösende Achievements vorab.
- Sichtbarkeit: Ctrl+P → „Einstellungen: Darstellung“ → „Achievements anzeigen“. Ausgeschaltet
  wird still weitergezählt. Ctrl+P → „Achievements zurücksetzen“ löscht alles (`engine.reset()`).
- Eigene Python-Schnipsel ausserhalb von pytest, die eine Engine, Settings oder die App anfassen,
  nur mit gesetztem `CREME_HOME` ausführen – sonst landen Testdaten im echten `%APPDATA%\creme`.

## 7b. Version erhöhen (nur Kern)

Gilt für Arbeiten am **Kern**, nicht für Plugins und Themes (die haben ihre eigene `version`).

1. **Abwägen**, ob sich eine neue Version lohnt, und wenn ja, welche:
   - **Patch** (1.0.x): Fehlerbehebungen und kleine Korrekturen ohne neue Funktion.
   - **Minor** (1.x.0): neue Funktionen, spürbar andere Bedienung, additive Erweiterungen von `creme.api`.
   - **Major** (x.0.0), immer mit Migrationsanleitung (Abschnitt 7d): Brüche, z.B. bei `creme.api`, Einstellungen oder Daten, oder ein grosser Umbau.
   - Keine neue Version: Änderungen ohne Wirkung für den Nutzer (Doku, Tests, interne Aufräumarbeiten).
2. **Zuerst den Nutzer fragen**, ob in diesem Rutsch noch weitere Änderungen mitkommen, und dabei die
   passende Stufe vorschlagen. Kommt noch mehr, mit dem Erhöhen warten.
3. **Erst direkt vor dem finalen Push erhöhen**, einmal pro Rutsch und in einem eigenen Commit. Die Nummer steht an
   drei Stellen: `src/creme/__init__.py`, `pyproject.toml` und `uv.lock` (Paket `creme-tui`).
4. **Tag dazu:** Den Versions-Commit mit `git tag -a vX.Y.Z -m "cremetui X.Y.Z"` versehen und zusammen mit dem
   Branch pushen (`git push origin main vX.Y.Z`; `--atomic` kann Azure DevOps nicht).
5. Ein Commit, der **nur die Version erhöht**, braucht keinen Testlauf (Ausnahme zu Abschnitt 6). Die
   Änderungen davor müssen wie immer geprüft sein.

## 7c. Sprachen

- Kern: `tr("Text with {name}", name=…)`, Ein-/Mehrzahl `trn("{n} file", "{n} files", n)` aus `creme.i18n`. Der
  englische Text ist der Schlüssel, deshalb fester Text und **keine f-Strings**. Deutsch in `locales/de.json`
  nachtragen (sortiert). Im Achievement-Katalog übersetzt `ach()` selbst.
- Die Sprache steht unter „Einstellungen: Darstellung“ (Standard: Englisch) und gilt nach einem Neustart, weil viele
  Texte schon beim Import entstehen. `CREME_LANGUAGE` hat Vorrang.
- Nie auf übersetzte Texte prüfen (`if status == "bereit"`), sondern auf IDs oder Werte. Datumsformate sind auch Texte
  (`tr("%Y-%m-%d")`).
- Neue Sprache: `locales/<code>.json` mit `"@language"` (Name der Sprache) anlegen, dazu optional
  `plugins/locales/<id>/<code>.json`.

## 7d. Breaking Changes & Migrationsanleitungen

- **Bei jeder Änderung daran denken:** Bricht etwas für Plugins, die nicht in diesem Repo liegen (API, Verhalten,
  Meldungen, auf die Tests prüfen, Ordner, Datenformate)? Zuerst nach einem rückwärtskompatiblen Weg suchen.
- Geht es nicht ohne Bruch: `src/creme/guides/migrations/<version>.md` mitliefern, mit der Version, in der er erscheint
  (in der Regel ein Major). Die Anleitung ist **englisch und für Coding-Agents** geschrieben: was sich ändert, was
  gleich bleibt, Schritte pro Plugin mit Vorher/Nachher, Prüfung, zum Schluss `core="<version>"` setzen. Vorlage: `2.0.0.md`.
- **Abgehakt wird im Plugin**, mit `Plugin(core="<version>")`. Offen ist eine Anleitung, solange ein eigenes Plugin
  eine ältere oder keine Angabe hat. Einen lokalen Versionsverlauf braucht es deshalb nicht: Frisch installierte
  Clients haben nichts Altes, und migrierte Plugin-Repos bringen den Haken auf andere Geräte mit.
- Ist etwas offen, steht „Breaking Changes migrieren“ zuoberst in der Befehlsliste (öffnet einen Coding-Agent), und
  nach dem Start fragt ein Dialog. Ein „Nein“ gilt für diese Version (`migration_declined` in `state.json`).
- Eingebaute Plugins gleich mitmigrieren und ihr `core` erhöhen (`tests/test_migration.py` wacht darüber).
- Ändert sich nur etwas für den Nutzer (Bedienung, Daten), gehört die Umstellung in den Kern, nicht in eine Anleitung.

## 8. Befehle

```powershell
uv run creme                                       # starten
uv run creme check                                 # alle Plugins gegen die API prüfen
uv run pytest --cov                                # Tests + Abdeckung
uv run pytest tests/test_snapshots.py --snapshot-update   # Snapshots bewusst erneuern
```

Nach Änderungen ist die installierte Version (`uv tool install --editable`) sofort aktuell.
