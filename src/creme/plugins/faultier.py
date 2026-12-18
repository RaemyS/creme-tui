"""Faultier – Standard-Theme von creme (dunkel & hell) mit animiertem Maskottchen."""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, ThemeSpec

plugin = Plugin(
    id="faultier",
    name="Faultier-Themes",
    description="Moosgrün, Fellbraun und Creme – mit einem sehr entspannten Maskottchen.",
    icon="❦",
    version="1.0.0",
)

FUR = "$secondary"
FACE = "$accent"
LEAF = "$primary"


def sloth(l: str = "◉", r: str = "◉", mouth: str = "‿", dx: int = 0,
          left: str = " ", right: str = " ", below: str = "") -> str:
    """Ein am Ast hängendes Faultier. dx verschiebt es entlang des Asts."""
    p = " " * dx
    rows = [
        f"[{LEAF}]❦[/][{FUR}]━━━━━━━━━━━━━━━━━━━━━[/][{LEAF}]❦[/]",
        f"{p}     [{FUR}]┃         ┃[/]",
        f"{p}  {left} [{FUR}]╭┸━━━━━━━━━┸╮[/] {right}",
        f"{p}    [{FUR}]┃[/][{FACE}] ◢{l}     {r}◣ [/][{FUR}]┃[/]",
        f"{p}    [{FUR}]┃[/][{FACE}]     {mouth}     [/][{FUR}]┃[/]",
        f"{p}    [{FUR}]╰━┳━━━━━━━┳━╯[/]",
        f"{p}      [{FUR}]╹[/]{below:^7}[{FUR}]╹[/]",
    ]
    return "\n".join(rows)


SPARK = f"[{LEAF}]✦[/]"
MASCOT = Mascot(
    frames={
        "idle": [sloth(), sloth(), sloth(), sloth(l="─", r="─"), sloth(), sloth(dx=1), sloth(dx=1),
                 sloth(dx=1, l="─", r="─"), sloth(dx=1)],
        "working": [sloth(l="◔", r="◔", mouth="o", dx=d) for d in (0, 1, 2, 3, 3, 2, 1, 0)],
        "success": [sloth(l="^", r="^", mouth="◡", left=SPARK, right=" "),
                    sloth(l="^", r="^", mouth="◡", left=" ", right=SPARK)],
        "error": [sloth(l="×", r="×", mouth="~"), sloth(l="×", r="×", mouth="~", dx=1)],
        "sleep": [sloth(l="─", r="─", right="[dim]z[/]"), sloth(l="─", r="─", right="[dim]Z[/]"),
                  sloth(l="─", r="─", right="[dim]z Z[/]")],
    },
    interval={"idle": 0.7, "working": 0.25, "success": 0.4, "error": 0.5, "sleep": 1.2},
    quips={
        "idle": ["Bereit. Ganz entspannt.", "Was darf's sein?", "Ctrl+P – ich hör zu.",
                 "Langsam ist auch eine Geschwindigkeit."],
        "working": ["Ich mach ja schon…", "Gemächlich, aber gründlich.", "Ast für Ast…"],
        "success": ["Erledigt!", "Geschafft – Zeit für ein Nickerchen.", "Läuft. Langsam, aber läuft."],
        "error": ["Autsch. Details in der Ausgabe.", "Da hat's mich vom Ast gehauen.",
                  "Hoppla – siehe Ausgabe."],
        "sleep": ["zzz…", "Nur kurz die Augen zu…"],
    },
)

plugin.add_theme(ThemeSpec(
    Theme(
        name="faultier",
        primary="#9CCB7A",      # Moos
        secondary="#C49A6C",    # Fell
        accent="#F4DDB0",       # Creme
        foreground="#ECE5D5",
        background="#141511",
        surface="#1C1E18",
        panel="#272B21",
        success="#8FD694",
        warning="#F2C46D",
        error="#F07A6A",
        dark=True,
    ),
    label="Faultier (dunkel)",
    description="Waldnacht mit Moos und Creme.",
    mascot=MASCOT,
))

plugin.add_theme(ThemeSpec(
    Theme(
        name="faultier-hell",
        primary="#4E7A34",
        secondary="#8A5E3B",
        accent="#A86A22",
        foreground="#2A2822",
        background="#F7F1E3",
        surface="#EFE6D1",
        panel="#E3D6BA",
        success="#3D8A4B",
        warning="#9C6B12",
        error="#BF4336",
        dark=False,
    ),
    label="Faultier (hell)",
    description="Sonniger Morgen am Ast – hoher Kontrast.",
    mascot=MASCOT,
))
