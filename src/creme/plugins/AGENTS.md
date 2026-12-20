# Checkliste: Plugins & Themes in diesem Ordner

Verbindlich sind die Regeln in `/AGENTS.md` (Repo-Root), Abschnitte 3–6. Kurzfassung:

- [ ] Ein Modul pro Plugin, Variable `plugin = Plugin(id=…, name=…, description=…, icon=…, version=…)`.
- [ ] Importiert nur `creme.api` (+ `creme.paths`; Themes: `textual.theme.Theme`).
- [ ] Handler `async def x(ctx)`: nicht blockierend, Ausgaben nur via `ctx.*`, Fehler als `CommandError(msg, hint=)`.
- [ ] Prozesse via `await ctx.run([...], timeout=…)`, nie `shell=True`, nie interaktiv.
- [ ] Nutzerwerte als `Setting` (Pflicht → `required=True` ⇒ Erstkonfiguration; mit `validate=`).
- [ ] KI nur lesend über `ctx.ask_ai` (Antwort nur anzeigen/bestätigen, nie ausführen); Änderungen per KI nur via `ctx.launch_agent`.
- [ ] Destruktiv ⇒ `confirm="…"`. Titel kurz, Beschreibung mit Nebenwirkungen, alte Shell-Namen als `aliases`.
- [ ] IDs, Setting-Schlüssel und Aliase nie umbenennen.
- [ ] Themes: nur Theme-Farben; Maskottchen ≤ 32 Zellen breit, gleiche Höhe pro Zustand, nur schmale Zeichen.
- [ ] Plugin-ID in `BUILTIN` (`tests/test_contract.py`) eintragen und `tests/test_<id>.py` anlegen
      (`creme.testing.run_command`: Erfolg, jeder Fehlerpfad, jede Setting-Validierung).
- [ ] `uv run creme check` und `uv run pytest --cov` (≥ 85 %) grün; Snapshots nur bewusst aktualisieren.

Vorlagen: `system.py` (einfach), `werkstatt.py` (Parameter, Auswahl, Fehlerfälle), `faultier.py` (Theme + Maskottchen).
Für Settings und Git-Prozesse: `tests/fixtures/obsidian.py` (Testkopie des Obsidian-Plugins aus `creme-tui-plugins-common`).
