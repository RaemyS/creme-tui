<!-- creme-guide v1 – wird von cremetui verwaltet und bei Updates ersetzt. Eigene Notizen in eine andere Datei. -->
# Eigene cremetui-Plugins – Leitfaden für KI-Modelle

Dieser Ordner enthält **private Plugins** für cremetui. Jede `*.py`-Datei (oder jeder Ordner mit
`__init__.py`) wird beim Start geladen. Dateien, die mit `_` oder `.` beginnen, werden ignoriert.

**Sammlungen:** Jeder Unterordner *ohne* `__init__.py` ist eine Sammlung, typischerweise ein
eigenes Git-Repo (z.B. `common\` für alle Geräte, `personal-desktop\` nur für diesen PC). Ihre
Plugins werden genauso geladen, zusammen ergeben sie die eigenen Plugins. Ordner wie `tests`
oder `__pycache__` sind nie Sammlungen. Ein neues Plugin gehört in genau eine Sammlung; Tests
liegen in deren `tests\`. Plugin-IDs müssen über alle Sammlungen hinweg eindeutig sein.
Ein neues Repo als Sammlung klonen: Ctrl+P → „Plugin-Repo hinzufügen“. Sammlungen mit Git-Repo
prüft und aktualisiert die Update-Suche von cremetui mit (`git pull --ff-only`).

## Rahmenbedingungen

- Die vollständigen Regeln stehen in `AGENTS.md` im cremetui-Repository (Abschnitte 3, 5 und 6).
  Sie gelten hier genauso.
- Das Plugin stellt `plugin = Plugin(...)` bereit und importiert **nur** aus `creme.api`
  (Themes zusätzlich `textual.theme.Theme`). Die API ist in `creme/api.py` dokumentiert.
- Handler sind `async def handler(ctx)`. Die Event-Loop nicht blockieren, externe Programme über
  `await ctx.run([...], timeout=…)` starten.
- Ausgaben über `ctx.info/step/success/warn/error/out`, niemals `print()`.
- Text in die Zwischenablage: `await ctx.copy_to_clipboard(text)` (gibt `False` zurück, wenn es
  nicht geht). In Tests mit `run_command` steht der Text in `result.clipboard`.
- Nach einer neueren cremetui-Version fragen: `status = await ctx.check_for_updates()`
  (`status.checked`, `status.commits`, sonst `status.reason`/`status.hint`). Findet die App ein
  Update, erscheint oben in der Liste „cremetui aktualisieren“.
- Meldungen des Betriebssystems am Ende eines Laufs verschickt cremetui, der Nutzer stellt sie pro Befehl
  ein (Ctrl+P → „Einstellungen: Benachrichtigungen“). `ctx.warn` zählt als Warnung, `ctx.error` als Fehler.
- Eigene Meldungen, z.B. für neue PRs: Befehl mit `@plugin.command(..., notifies="Neue PRs, bei denen du
  Reviewer bist")` anmelden und `await ctx.notify("#42 Login reparieren", "Neuer PR zum Review")` aufrufen.
  Der Nutzer schaltet sie pro Befehl in der Spalte „Plugin“ ein (Standard: aus, dann liefert der Aufruf
  `False`). Wichtiges zusätzlich über `ctx.out` ausgeben. In Tests: `result.notifications`.
- Regelmässiges (z.B. „alle 30 Minuten prüfen“) nie selbst mit Timern oder Schleifen lösen: Der Befehl prüft
  einmal, den Zeitplan legt der Nutzer im Tab „Trigger“ an. Befehle müssen deshalb auch ohne Aufsicht laufen.
- cremetui nach dem Befehl neu starten: `ctx.request_restart()` (nur bei Erfolg; in Tests `result.restart`).
- Coding-Agent starten: `await ctx.launch_agent(ctx.params.get("agent"), ordner, prompt="…")`
  mit `agent_param()` als Parameter (Import aus `creme.api`). Der Agent läuft in einem neuen
  Terminal; nimmt er keinen Prompt an, landet dieser in der Zwischenablage. Terminal und
  Standard-Agent stellt der Nutzer unter „Einstellungen: Coding-Agents“ ein. In Tests mit
  `run_command(..., agents=["claude"])` wird nichts gestartet, die Aufrufe stehen in `result.launches`.
- KI lesend fragen (optional): `if ctx.ai_available(): answer = await ctx.ask_ai("…", system="…")`
  liefert `answer.text` (plus `backend`, `model`, `local`). `local_only=True` nutzt nur Backends auf
  diesem Rechner. Backend, Modell und Fallback stellt der Nutzer unter „Einstellungen:
  KI-Funktionen“ ein (Plugins brauchen dort „Anfragen von Plugins“). In Tests
  `run_command(..., ai="Antwort")`, die Prompts stehen in `result.ai_prompts`.
- **KI nur lesend:** Eine Antwort nur anzeigen oder bestätigen lassen, nie als Befehl, Pfad, Code
  oder Argument verwenden. Keine eigenen API-Keys oder HTTP-Aufrufe an Sprachmodelle. Soll eine
  KI etwas ändern (Dateien, Code, Befehle), öffnet das Plugin einen Coding-Agent mit
  `ctx.launch_agent(…, prompt=…)`, dort bestätigt der Nutzer jeden Schritt.
- Erwartete Fehler mit `raise CommandError("…", hint="…")`.
- Nutzerspezifische Werte als `Setting` deklarieren (`required=True`, wenn sie für den ersten Lauf
  nötig sind). Dann erscheint automatisch die Erstkonfiguration, später sind sie über Ctrl+E änderbar.
- Eingaben pro Aufruf sind `Param`s. Feste Wertemengen als Auswahl statt Texteingabe:
  `Param("env", "Environment", kind="choice", choices=[("beta", "Beta"), ("rc", "RC")])`,
  mehrere Werte mit `kind="multi"` (ergibt eine Liste). `choices` darf eine Funktion
  `choices(config)` sein; sie läuft vor dem Dialog in einem Thread und darf langsam sein.
- Destruktive Befehle brauchen `confirm="…"`.
- Themes immer als Familie mit dunkler **und** heller Variante:
  `plugin.add_theme_family("id", "Name", dark=Theme(..., dark=True), light=Theme(..., dark=False))`.
  Unvollständige Themes werden nicht geladen. Der Kontrast Schrift/Hintergrund muss ≥ 4,5:1 sein.
- Ein Maskottchen braucht einen seltenen Spezialauftritt:
  `Mascot(..., special=Special(frames, quip="…", chance=0.04))` (Import aus `creme.api`).
- Optional `Mascot(..., persona="…")`: Charakter der Figur als System-Prompt. Damit erzeugt die KI
  (falls eingeschaltet) nach einem Lauf passende Sprüche; die `quips` bleiben Fallback.
- Viele Einstellungen in Tabs gliedern: `Setting(..., group="Tabname")`.
- Ein Maskottchen braucht mindestens 3 passende Sprüche für erreichte Achievements:
  `quips={"achievement": ["„{title}“ – juhu!", "…", "…"]}` (`{title}` = Titel des Achievements).
- Plugin-ID, Befehls-IDs, Setting-Schlüssel und Aliase nicht umbenennen.
- Echte Daten nie zum Testen verwenden.

## Minimalbeispiel

```python
"""Hallo – Beispiel-Plugin."""
from creme.api import CommandContext, Param, Plugin, Setting

plugin = Plugin(id="hallo", name="Hallo", description="Begrüsst freundlich.", icon="✿",
                settings=[Setting("gruss", "Gruss", "Begrüssungswort.", default="Hallo", required=True)])

@plugin.command("greet", "Grüssen", "Gibt einen Gruss in der Ausgabe aus.",
                params=[Param("name", "Name", "Wen grüssen?", default="Welt")])
async def greet(ctx: CommandContext) -> None:
    ctx.success(f"{ctx.config['gruss']} {ctx.params['name']}!")
```

## Prüfen & Testen

1. `creme check` lädt alle Plugins, auch die aus diesem Ordner, und prüft sie gegen die API:
   Beschreibungen, Defaults, Theme-Markup, Kollisionen.
2. Tests (empfohlen) in `tests/test_<id>.py` neben dem Plugin, ausführbar mit
   `uv run --project <creme-repo> pytest --asyncio-mode=auto <dieser-ordner>/tests`:

   ```python
   import importlib.util, pathlib
   from creme.testing import check_plugin, run_command

   spec = importlib.util.spec_from_file_location("hallo", pathlib.Path(__file__).parents[1] / "hallo.py")
   mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

   def test_vertrag():
       assert check_plugin(mod.plugin) == []

   async def test_greet():
       res = await run_command(mod.plugin, "greet", {"name": "Ada"}, settings={"gruss": "Hoi"})
       assert res.ok and res.has("success", "Hoi Ada!")
   ```

   (`run_command` ist async; dank `--asyncio-mode=auto` laufen solche Tests ohne Decorator.)
3. cremetui neu starten. Probleme erscheinen im Tab **Plugins**, Details stehen in `logs\creme.log`.
