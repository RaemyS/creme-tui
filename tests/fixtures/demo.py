"""Demo – Test-Plugin für UI-Tests und Snapshots (wird von `make_app` ins temporäre Plugin-Verzeichnis kopiert)."""

from creme.api import CommandContext, Param, Plugin

plugin = Plugin(id="demo", name="Demo", description="Einfacher Befehl mit Parameter für Tests.", icon="◇")


@plugin.command(
    "double",
    "Zahl verdoppeln",
    "Verdoppelt die eingegebene Zahl und zeigt das Ergebnis an.",
    aliases=["double-it"],
    params=[Param("zahl", "Zahl", "z.B. 21 oder 2,5", kind="float", required=True, placeholder="21")],
)
async def double(ctx: CommandContext) -> None:
    x = float(ctx.params["zahl"])
    ctx.success(f"{x:g} × 2 = {2 * x:g}")
