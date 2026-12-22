# cremetui 🦥

**A home base in your terminal for everything you do every day. Your coding agent writes the plugins.**

cremetui turns your scattered scripts, aliases and "how did that command go again?" moments into one
keyboard-driven [Textual](https://textual.textualize.io/) app. Every task is a command with a title, a
description, a dialog for its inputs, live output, a log and a history. The core is deliberately small. Everything
else is a **plugin**, usually one Python file, and you rarely have to write it yourself: describe what you want,
and cremetui opens Claude Code, Codex, OpenCode or another coding agent of your choice. The agent gets your wish and
the plugin guide as its first message.

<p align="center"><img src="docs/screenshots/main.png" alt="cremetui main screen with the built-in plugins and the sloth mascot" width="900"></p>

## Why cremetui

- **Find everything again.** Every command is listed, described and searchable with <kbd>Ctrl+P</kbd>,
  including old shell names as aliases. Frequent commands get an F-key.
- **Dialogs instead of flags.** Inputs become forms. Fixed sets of values become pick lists, filled from live
  data (your repos, your environments, your services).
- **Your coding agent does the work.** "Create plugin", "Edit plugin", "Create theme" and "Analyse a problem" open
  your agent in a new terminal tab with the right context. You review every step there.
- **Built not to break.** A failing plugin never takes the app down. Destructive commands ask first. Every output
  line ends up in the log and the history.
- **Runs while you're busy.** Triggers run commands on a schedule, at start-up or on exit, and system notifications
  tell you what happened.
- **One repo per purpose.** Keep plugins in separate Git repos: one shared by all your machines, one for work, one
  just for the gaming PC. cremetui keeps them up to date.
- **It's fun.** Themes come in dark and light, with animated pixel-art mascots, rare surprise appearances and a
  (mostly silly) achievement system.

Made for people who like living in the terminal. Windows is the main platform, Linux works too.

## Quick start

You need Python 3.11 or newer (3.14 recommended), [uv](https://docs.astral.sh/uv/) and Git.

```powershell
git clone https://github.com/RaemyS/creme-tui.git
cd creme-tui
uv tool install --editable . --python 3.14
creme
```

`--editable` means changes to the code take effect immediately. To switch an existing installation, run the same
command with `--force` (quit cremetui first). Without installing: `uv run creme` inside the clone.

**Updates:** When cremetui runs from a Git clone, it checks `origin/main` in the background. If there is something
new, **"Update cremetui"** appears at the top of the command list (`git pull --ff-only`, then an offer to restart).
Your plugin repos are checked the same way. You can switch this off in <kbd>Ctrl+P</kbd> → "Settings: General".

**Language:** English by default, German under "Settings: General" → "Language / Sprache". Another language is one
JSON file in `src/creme/locales`.

### Keys

| Key | Action |
|---|---|
| <kbd>↑</kbd> <kbd>↓</kbd> / click | Select a command |
| <kbd>Enter</kbd> / double-click / **► Run** | Run the selected command |
| <kbd>Ctrl+P</kbd> | Search commands by title, alias or ID, plus all settings |
| <kbd>Ctrl+E</kbd> | Settings of the selected plugin |
| <kbd>Ctrl+T</kbd> | Switch theme |
| <kbd>Ctrl+N</kbd> | New session: keep working while a command runs (tabs appear, <kbd>Ctrl+←/→</kbd> switches) |
| <kbd>Esc</kbd> | Cancel the running command / close a dialog |
| <kbd>F1</kbd> | Help with all commands and aliases |
| Drag with the mouse, then <kbd>Ctrl+C</kbd> or right-click | Select and copy output (double-click: word, third click: everything) |
| <kbd>Ctrl+L</kbd> | Clear the output |
| <kbd>Ctrl+Q</kbd> | Quit |

<p align="center"><img src="docs/screenshots/palette.png" alt="Command palette searching for plugin" width="900"></p>

## Let your coding agent build it

A fresh clone has three plugins: **System** (settings, logs, updates, restart), **Workshop** and the **Sloth
themes**. Workshop is where cremetui grows:

| Command | What happens |
|---|---|
| **Create plugin** / **Create theme** | Opens your coding agent in a new terminal tab. Its first message is your wish plus pointers to the plugin guide. The agent writes the plugin and its tests and checks them with `creme check`. |
| **Edit plugin** / **Edit theme** | The same for an existing plugin, your own or a built-in one. |
| **Analyse a problem** (System) | Opens the agent in the cremetui data folder, with your description and pointers to the logs and history. |

<p align="center"><img src="docs/screenshots/werkstatt.png" alt="Create plugin dialog: target, coding agent and the wish" width="900"></p>

You choose where the plugin goes. **Client** means your own plugin folder on this machine, or one of its
collections (see [below](#plugin-collections-one-repo-per-purpose)). If the collection is a Git repo, the agent asks
at the end whether to push. **Global** puts it into the cremetui repo for every machine. cremetui itself never
changes a file: the agent does, in a terminal where you see and approve every step. Restart cremetui (System →
"Restart cremetui"), and the new command is in the list.

This works because the rules are written down for agents. [`AGENTS.md`](AGENTS.md) in the repo and a
`plugins/AGENTS.md` that cremetui places next to your own plugins cover the plugin API, conventions, tests and theme
rules. When a new cremetui version changes something your plugins rely on, it ships a migration guide for agents.
**"Migrate breaking changes"** then appears at the top of the list and hands the guide and your affected plugins to
your agent.

**Supported agents:** Claude Code, Codex, OpenCode, Pi, Gemini CLI, GitHub Copilot CLI, Cursor Agent, Qwen Code,
Aider, Amp, Goose and Crush. Only installed agents are offered. Default agent, terminal (Windows Terminal, a new
console, tmux, WezTerm, kitty, Ghostty, GNOME Terminal …) and extra arguments per agent are set once in
<kbd>Ctrl+P</kbd> → "Settings: Coding agents". They apply to every plugin.

## How plugins work: "Start coding session"

A plugin is a Python file with a `Plugin` object and `async` command handlers. Here is a complete one: pick one of
your Git repos, see its status and start your coding agent in it. It is a slimmed-down version of the "Start coding
session" command in my own plugin collection, which also opens the matching IDE, remembers recent repos and can
resume the agent's last session. The core is these 45 lines
([`docs/examples/dev.py`](docs/examples/dev.py)):

```python
from pathlib import Path

from creme.api import CommandContext, CommandError, Param, Plugin, Setting, agent_param


def folder_exists(value: str) -> str | None:
    return None if Path(value).is_dir() else plugin.t("This folder does not exist.")


plugin = Plugin(
    id="dev", name="Dev", icon="λ", version="1.0.0", core="2.2.0",
    description="Pick a Git repo and start a coding agent in it.",
    settings=[
        # required=True: cremetui asks for it on first use, Ctrl+E changes it later
        Setting("root", "Project folder", "Folder that contains your Git repos.",
                required=True, validate=folder_exists),
    ],
)


def repos(config: dict) -> list[tuple[str, str]]:
    """Choices for the dialog: every Git repo directly below the project folder."""
    root = Path(config["root"])
    return [(str(p), p.name) for p in sorted(root.iterdir()) if (p / ".git").exists()]


@plugin.command(
    "session", "Start coding session",
    "Shows the Git status of the chosen repo and starts your coding agent in a new terminal tab.",
    aliases=["code", "agent"], hotkey="f9",
    params=[Param("repo", "Repository", kind="choice", choices=repos, required=True),
            agent_param()],  # installed agents, your default agent preselected
)
async def session(ctx: CommandContext) -> None:
    repo = Path(ctx.params["repo"])
    if not repo.is_dir():
        raise CommandError(plugin.t("{repo} is gone.", repo=repo),
                           hint=plugin.t("Check the project folder with Ctrl+E."))
    ctx.step(plugin.t("Status of {name}", name=repo.name))
    await ctx.run(["git", "status", "--short", "--branch"], cwd=repo, timeout=30)
    await ctx.launch_agent(ctx.params["agent"], repo)
```

Put the file into your plugin folder (System → "Open plugin folder") and restart. Here is what cremetui makes of it.

**1. Settings become a first-run setup.** `Setting(..., required=True)` is something the plugin needs once per
machine. On first use cremetui asks for it and checks it with `validate=`. <kbd>Ctrl+E</kbd> changes it later.
Plugins never write settings themselves.

<p align="center"><img src="docs/screenshots/first-run.png" alt="First-run setup asking for the project folder" width="900"></p>

**2. Parameters become a dialog.** Every `Param` is a field, and `kind="choice"` is a pick list. Its `choices`
function runs right before the dialog, so the list always shows the repos that exist now. `agent_param()` is a
ready-made agent picker. Long lists get a filter field automatically.

<p align="center"><img src="docs/screenshots/session-dialog.png" alt="Dialog with repository and coding agent selection" width="900"></p>

**3. The run is visible, logged and safe.** `ctx.run()` streams the program's output live. <kbd>Esc</kbd> cancels
it, and every line goes to `creme.log` and the history. `ctx.launch_agent()` opens the agent in a new terminal tab.
An expected problem is a `CommandError` with a hint. Anything unexpected is caught, logged with its traceback and
shown, and the app keeps running.

<p align="center"><img src="docs/screenshots/session-run.png" alt="Output of the run: git status and the agent start" width="900"></p>

Because the handler only talks to `ctx`, the same command also runs unattended from a trigger, can send a
notification and can be tested without a UI:

| Building block | Purpose |
|---|---|
| `ctx.out / info / step / success / warn / error` | Output (never `print`, it would wreck the TUI) |
| `await ctx.run([...], cwd=, timeout=, env=, check=)` | External programs, streamed, cancellable, without a shell |
| `await ctx.launch_agent(agent, cwd, prompt=…)` | Start a coding agent in a new terminal, optionally with a first message |
| `await ctx.notify(text)` | Your own system notification ("New PR to review") |
| `await ctx.ask_ai(prompt)` | Ask the configured language model for text (read-only, optional) |
| `await ctx.copy_to_clipboard(text)` | Clipboard |
| `confirm="…"` on the command | Safety question before destructive commands |
| `creme.testing.run_command(plugin, "session", {...})` | Run a command in tests, with fake agents, clipboard and AI |
| `uv run creme check` | Check all plugins (yours included) against the API contract |

The full rules are in [`AGENTS.md`](AGENTS.md) (in German, which your agent will not mind). In practice you rarely
read them: "Create plugin" points your agent there.

## Themes

Themes are plugins too. Each theme is a **family with a dark and a light variant**. It can bring a mascot: pixel art
with moods for idle, working, success, error and sleep, a rare surprise appearance and a few lines to cheer when you
earn an achievement. <kbd>Ctrl+T</kbd> switches themes. "Settings: General" can pick a random one at every start.

<p align="center">
  <img src="docs/screenshots/fjord-dark.png" alt="Fjord theme, dark variant, with a whale mascot" width="49%">
  <img src="docs/screenshots/fjord-light.png" alt="Fjord theme, light variant" width="49%">
</p>

The Fjord theme above is about 90 lines ([`docs/examples/fjord.py`](docs/examples/fjord.py)): a 24 × 16 pixel whale
drawn as text, `pixel_art()` to turn it into half-block characters, and two `Theme` objects:

```python
plugin.add_theme_family(
    "fjord", "Fjord",
    dark=Theme(name="fjord", dark=True, primary="#5FA8D3", foreground="#DCE7EF", background="#0F1A24", ...),
    light=Theme(name="fjord-light", dark=False, primary="#1F6A96", foreground="#13222E", background="#F3F7FA", ...),
    mascot=Mascot(frames={"idle": [...], "working": [...], ...},
                  quips={"achievement": ["A whale of an achievement: {title}.", ...]},
                  special=Special([...], quip="Narwhal mode. Don't tell the others.", chance=0.04)),
)
```

`creme check` makes sure both variants exist, that text has at least 4.5:1 contrast to the background and that the
mascot fits. Or skip all of this: Workshop → **"Create theme"** → *"mountain lake in the morning, ibex mascot"*.

<p align="center">
  <img src="docs/screenshots/main.png" alt="Built-in sloth theme, dark" width="49%">
  <img src="docs/screenshots/faultier-light.png" alt="Built-in sloth theme, light" width="49%">
</p>

## Plugin collections: one repo per purpose

Your plugin folder (`%APPDATA%\creme\plugins`, or `$CREME_HOME/plugins`) loads loose `*.py` files as well as
**collections**: subfolders that are usually Git repos of their own.

```text
plugins\
  AGENTS.md        guide for your coding agent (written by cremetui)
  common\          Git repo: on every machine, e.g. coding sessions, note sync, themes
  work\            Git repo: team tools, shared with colleagues
  desktop\         Git repo: only on the gaming PC, e.g. flight simulator helpers
  quick_hack.py    loose plugin for this machine only
```

- **Add plugin repo** (System) clones a repository as a new collection. Each machine gets exactly the collections it
  needs: the laptop gets `common` and `work`, the home PC gets `common` and `desktop`.
- Collections are part of the **update check**. New commits show up as "Update plugins" and are pulled together with
  cremetui updates.
- **Settings stay per machine.** Paths and accounts are `Setting`s in the local `settings.json`, never in the repo.
  The same plugin asks for the project folder on each machine once.
- Anything you don't need on a machine can be switched off in "Settings: Plugins". **Plugins** in the tabs at the
  bottom shows which plugin came from which collection and reports loading problems.
- "Create plugin" offers each collection as a target, so new tools go straight into the right repo.

<p align="center"><img src="docs/screenshots/plugins.png" alt="Plugins tab: built-in plugins plus dev from the work collection and fjord from the home collection" width="900"></p>

Python packages can also register plugins through the `creme.plugins` entry point.

## More built in

- **Triggers:** In the **Triggers** tab, run any command on a schedule (presets or cron, e.g.
  `*/30 8-17 * * 1-5`), when cremetui starts or before it quits. Commands with an active trigger show ◷ in the
  list. Commands due at the same time run one after another.
- **Notifications:** Per command, choose system notifications for success, warnings and/or errors, brief or sticky.
  Plugins can send their own ("New PR to review"). Toasts on Windows, `notify-send` on Linux. Off by default.
- **Sessions:** <kbd>Ctrl+N</kbd> opens another session, so a long-running command doesn't block you. Tabs show ✔/✖
  for what finished in the background.
- **History:** Every run with its parameters, status, duration and output.
- **AI functions (optional, read-only):** Explain the last error, type a wish in plain language into
  <kbd>Ctrl+P</kbd> and get a matching command suggested, evaluate the history, let the mascot react. Backends:
  local LM Studio, Ollama, strata or any OpenAI-compatible server, and the Anthropic API, with a fallback chain and
  "local only" per function. Answers are only ever shown, never executed. Changing files is the coding agent's job.
- **Achievements:** Mostly for nonsense, sometimes for real streaks, each with a little pixel badge. You can hide
  them.
- **Terminal tab title:** The tab says "cremetui" while it runs and shows activity while a command is running.

## Files

Everything lives in `%APPDATA%\creme` (Linux: `~/.config/creme`). Set `CREME_HOME` to use another location.

| Path | Contents |
|---|---|
| `settings.json` | All settings of cremetui and the plugins (edited through the dialogs) |
| `triggers.json` | Triggers |
| `plugins\` | Your own plugins and collections, plus the guide `AGENTS.md` |
| `logs\creme.log` | App log including **every output line** of every command (rotating) |
| `logs\history.jsonl` | History of all runs |
| `state.json`, `achievements.json` | Last theme, achievements and their counters |

## Development

```powershell
uv run pytest --cov                                       # all tests, coverage ≥ 85 %
uv run creme check                                        # all plugins (yours included) against the API
uv run pytest tests/test_snapshots.py --snapshot-update   # accept intended UI changes
uv run python scripts/readme_screenshots.py               # regenerate the screenshots in this README
```

The tests cover the plugin contract, every built-in command without a UI, UI flows through Textual's pilot and SVG
snapshots of the main views. They always run in a temporary `CREME_HOME`, so your real data stays untouched. CI runs
the same on Windows for every push and pull request.

Contributions are welcome as pull requests. Commit messages, code comments and `AGENTS.md` are in German, the UI
texts are English with a German language pack. Before you send something, `uv run pytest --cov` and
`uv run creme check` should both be green.

## License

[MIT](LICENSE)
