"""Dev – pick a Git repo and start a coding session in it (example plugin from the README).

A slimmed-down version of “Start coding session” from a real plugin collection. Drop this file into
the plugin folder (Ctrl+P → “Open plugin folder”) and restart cremetui.
"""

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
