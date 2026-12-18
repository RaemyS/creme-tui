"""Flight Simulator 24 – Helfer fürs Fliegen im MSFS 2024.

Erste Funktion: Luftdruck-Umrechnung (aus dem PowerShell-Profil: fs24-convert-pressure).
Weitere Werkzeuge (z.B. Einheiten, Checklisten) lassen sich hier ergänzen.
"""

from __future__ import annotations

from creme.api import CommandContext, Param, Plugin, Setting

HPA_TO_INHG = 0.02953  # 1 hPa = 0.02953 inHg (wie im ursprünglichen Profil-Befehl)


def hpa_to_inhg(hpa: float) -> float:
    return hpa * HPA_TO_INHG


def inhg_to_hpa(inhg: float) -> float:
    return inhg / HPA_TO_INHG


def _plausible_pressure(value: float, unit: str) -> str | None:
    """Warnt bei Werten ausserhalb realistischer QNH-Bereiche (870–1085 hPa)."""
    hpa = value if unit == "hPa" else inhg_to_hpa(value)
    return None if 870 <= hpa <= 1085 else f"{value:g} {unit} liegt ausserhalb des üblichen QNH-Bereichs."


def _decimals(value: int) -> str | None:
    return None if 0 <= value <= 4 else "zwischen 0 und 4"


plugin = Plugin(
    id="fs24",
    name="Flight Simulator 24",
    description="Werkzeuge für den Microsoft Flight Simulator 2024.",
    icon="✈",
    version="1.0.0",
    settings=[
        Setting("decimals", "Nachkommastellen", "Genauigkeit der Ergebnisse.", kind="int",
                default=2, validate=_decimals),
    ],
)


@plugin.command(
    "hpa-to-inhg",
    "Luftdruck hPa → inHg",
    "Rechnet einen QNH-Wert von Hektopascal in Inch Quecksilber um (für US-Höhenmesser).",
    aliases=["fs24-convert-pressure", "qnh"],
    params=[Param("hpa", "Luftdruck (hPa)", "z.B. 1013 oder 1013,25", kind="float", required=True,
                  placeholder="1013")],
)
async def hpa_cmd(ctx: CommandContext) -> None:
    hpa = float(ctx.params["hpa"])
    d = int(ctx.config.get("decimals", 2))
    ctx.success(f"{hpa:g} hPa = {hpa_to_inhg(hpa):.{d}f} inHg")
    if warning := _plausible_pressure(hpa, "hPa"):
        ctx.warn(warning)


@plugin.command(
    "inhg-to-hpa",
    "Luftdruck inHg → hPa",
    "Rechnet einen Altimeter-Wert von Inch Quecksilber in Hektopascal um.",
    aliases=["altimeter"],
    params=[Param("inhg", "Luftdruck (inHg)", "z.B. 29,92", kind="float", required=True,
                  placeholder="29.92")],
)
async def inhg_cmd(ctx: CommandContext) -> None:
    inhg = float(ctx.params["inhg"])
    d = int(ctx.config.get("decimals", 2))
    ctx.success(f"{inhg:g} inHg = {inhg_to_hpa(inhg):.{d}f} hPa")
    if warning := _plausible_pressure(inhg, "inHg"):
        ctx.warn(warning)
