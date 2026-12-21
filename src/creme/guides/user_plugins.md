<!-- creme-guide v2 – managed by cremetui and replaced on updates. Keep your own notes in another file. -->
# Your own cremetui plugins – guide for AI models

This folder contains **private plugins** for cremetui. Every `*.py` file (or folder with an `__init__.py`) is loaded
on start. Files starting with `_` or `.` are ignored.

**Collections:** Every subfolder *without* `__init__.py` is a collection, typically its own Git repo (e.g. `common\`
for all devices, `personal-desktop\` for this PC only). Their plugins are loaded the same way. Folders such as
`tests`, `locales` or `__pycache__` are never collections. A new plugin belongs in exactly one collection; its tests are
in `tests\`, its language packs in `locales\<id>\`. Plugin IDs must be unique across all collections.
To clone a new repo as a collection: Ctrl+P → “Add plugin repo”. Collections with a Git repo are included in the update
check of cremetui (`git pull --ff-only`).

## Rules

- The complete rules are in `AGENTS.md` in the cremetui repository (sections 3, 5 and 6). They apply here, too.
- The plugin provides `plugin = Plugin(...)` and imports **only** from `creme.api` (themes additionally
  `textual.theme.Theme`). The API is documented in `creme/api.py`.
- **Version:** `Plugin(..., core="2.0.0")` names the cremetui version the plugin was last adapted to; for new plugins
  the current one (`creme --version`). If a later version has breaking changes, cremetui offers a migration for all
  plugins with an older or missing value. The guides are in `creme/guides/migrations/<version>.md`. Only raise `core`
  after working through them.
- **Languages:** Write texts in English in the code, other languages come as language packs:
  `Plugin(..., translations=Path(__file__).parent / "locales" / "<id>")` with `de.json` containing
  `{"English text": "Deutscher Text"}`, or directly `translations={"de": {...}}`. cremetui translates fixed texts
  (titles, descriptions, labels, quips …) when loading. Texts at runtime: `plugin.t("Folder is missing: {folder}",
  folder=folder)` or `ctx.t(...)`, never with f-strings. A missing translation shows the English text. German uses Swiss
  spelling (`ss` instead of `ß`). Check in tests with `missing_translations(plugin, "de") == []`.
- Handlers are `async def handler(ctx)`. Do not block the event loop, start external programs with
  `await ctx.run([...], timeout=…)`.
- Output via `ctx.info/step/success/warn/error/out`, never `print()`.
- Text to the clipboard: `await ctx.copy_to_clipboard(text)` (returns `False` if it is not possible). In tests with
  `run_command` the text is in `result.clipboard`.
- Ask for a newer cremetui version: `status = await ctx.check_for_updates()` (`status.checked`, `status.commits`,
  otherwise `status.reason`/`status.hint`). If the app finds an update, “Update cremetui” appears at the top of the list.
- cremetui sends operating system notifications at the end of a run, the user configures them per command (Ctrl+P →
  “Settings: Notifications”). `ctx.warn` counts as a warning, `ctx.error` as an error.
- Your own notifications, e.g. for new PRs: register the command with `@plugin.command(..., notifies="New PRs with you
  as reviewer")` and call `await ctx.notify("#42 Fix login", "New PR to review")`. The user enables them per command in
  the “Plugin” column (default: off, then the call returns `False`). Always print important things with `ctx.out`, too.
  In tests: `result.notifications`.
- Never solve recurring things (e.g. “check every 30 minutes”) with your own timers or loops: the command checks once,
  the user creates the schedule in the “Triggers” tab. Commands must therefore work unattended.
- Restart cremetui after the command: `ctx.request_restart()` (only on success; in tests `result.restart`).
- Open a settings dialog after the command: `ctx.open_settings("appearance")` (also `"agents"`, `"ai"`,
  `"notifications"`, or no argument for the plugin's own settings; only on success, never from a trigger; in tests
  `result.settings`).
- Start a coding agent: `await ctx.launch_agent(ctx.params.get("agent"), folder, prompt="…")` with `agent_param()` as
  parameter (import from `creme.api`). The agent runs in a new terminal; if it does not accept a prompt, the prompt ends
  up in the clipboard. The user configures terminal and default agent under “Settings: Coding agents”. In tests with
  `run_command(..., agents=["claude"])` nothing is started, the calls are in `result.launches`.
- Ask an AI, read-only (optional): `if ctx.ai_available(): answer = await ctx.ask_ai("…", system="…")` returns
  `answer.text` (plus `backend`, `model`, `local`). `local_only=True` only uses backends on this computer. The user
  configures backend, model and fallback under “Settings: AI functions” (plugins need “Requests from plugins” there). In
  tests `run_command(..., ai="answer")`, the prompts are in `result.ai_prompts`.
- **AI is read-only:** Only display an answer or have it confirmed, never use it as a command, path, code or argument.
  No API keys or HTTP calls to language models of your own. If an AI should change something (files, code, commands), the
  plugin opens a coding agent with `ctx.launch_agent(…, prompt=…)`, where the user confirms every step.
- Expected errors with `raise CommandError("…", hint="…")`.
- Declare user-specific values as `Setting` (`required=True` if needed for the first run). The first-run setup then
  appears automatically, later they can be changed with Ctrl+E.
- Inputs per call are `Param`s. Fixed sets of values as a choice instead of text input:
  `Param("env", "Environment", kind="choice", choices=[("beta", "Beta"), ("rc", "RC")])`, several values with
  `kind="multi"` (returns a list). `choices` may be a function `choices(config)`; it runs in a thread before the dialog
  and may be slow.
- Destructive commands need `confirm="…"`.
- Themes always as a family with a dark **and** a light variant:
  `plugin.add_theme_family("id", "Name", dark=Theme(..., dark=True), light=Theme(..., dark=False))`.
  Incomplete themes are not loaded. The text/background contrast must be ≥ 4.5:1.
- A mascot needs a rare special appearance: `Mascot(..., special=Special(frames, quip="…", chance=0.04))` (import from
  `creme.api`).
- Optional `Mascot(..., persona="…")`: character of the figure as a system prompt. With it the AI (if enabled) creates
  matching quips after a run; the `quips` remain the fallback.
- Structure many settings in tabs: `Setting(..., group="Tab name")`.
- A mascot needs at least 3 matching quips for unlocked achievements:
  `quips={"achievement": ["“{title}” – yay!", "…", "…"]}` (`{title}` = title of the achievement).
- Do not rename plugin IDs, command IDs, setting keys and aliases.
- Never use real data for testing.

## Minimal example

```python
"""Hello – example plugin."""
from creme.api import CommandContext, Param, Plugin, Setting

plugin = Plugin(id="hello", name="Hello", description="Says hello in a friendly way.", icon="✿", core="2.0.0",
                settings=[Setting("greeting", "Greeting", "Word to greet with.", default="Hello", required=True)],
                translations={"de": {"Hello": "Hallo", "Says hello in a friendly way.": "Begrüsst freundlich.",
                                     "Greeting": "Gruss", "Word to greet with.": "Begrüssungswort.",
                                     "Greet": "Grüssen", "Name": "Name", "Prints a greeting.": "Gibt einen Gruss aus.",
                                     "Who should be greeted?": "Wen grüssen?",
                                     "Greeted {name}.": "{name} begrüsst."}})

@plugin.command("greet", "Greet", "Prints a greeting.",
                params=[Param("name", "Name", "Who should be greeted?", default="World")])
async def greet(ctx: CommandContext) -> None:
    ctx.out(f"{ctx.config['greeting']} {ctx.params['name']}!")
    ctx.success(plugin.t("Greeted {name}.", name=ctx.params["name"]))
```

## Checking & testing

1. `creme check` loads all plugins, including those in this folder, and checks them against the API: descriptions,
   defaults, language packs, theme markup, collisions. It also lists pending migrations.
2. Tests (recommended) in `tests/test_<id>.py` next to the plugin, run with
   `uv run --project <creme-repo> pytest --asyncio-mode=auto <this-folder>/tests`:

   ```python
   import importlib.util, pathlib
   from creme.testing import check_plugin, missing_translations, run_command

   spec = importlib.util.spec_from_file_location("hello", pathlib.Path(__file__).parents[1] / "hello.py")
   mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

   def test_contract():
       assert check_plugin(mod.plugin) == []
       assert missing_translations(mod.plugin, "de") == []

   async def test_greet():
       res = await run_command(mod.plugin, "greet", {"name": "Ada"}, settings={"greeting": "Hi"})
       assert res.ok and "Hi Ada!" in res.output
   ```

   (`run_command` is async; thanks to `--asyncio-mode=auto` such tests run without a decorator. Tests run in English
   unless `CREME_LANGUAGE` is set before `creme` is imported.)
3. Restart cremetui. Problems appear in the **Plugins** tab, details are in `logs\creme.log`.
