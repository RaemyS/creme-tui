"""Pixelbilder der Achievements: Abzeichen-Form + Rand + Symbol (8×8) = 12×12 Pixel.

Ein Bild ist quadratisch: 12×12 Pixel, mit :func:`creme.api.pixel_art` 12 Zellen breit und
6 Zeilen hoch (zwei Pixel pro Zelle) – im Terminal also etwa quadratisch.

Farben sind ausschliesslich Theme-Variablen, damit jedes Bild in jedem Theme (hell und dunkel)
passt. Buchstaben in den Symbolen:

``o`` Schrift/Kontur ($foreground) · ``p`` $primary · ``s`` $secondary · ``a`` $accent ·
``g`` $success · ``y`` $warning · ``r`` $error · ``m`` $text-muted · ``b`` $background
"""

from __future__ import annotations

from creme.achievements.engine import Icon

SIZE = 12
SYMBOL = 8
OFFSET = (SIZE - SYMBOL) // 2

INK = {"o": "$foreground", "p": "$primary", "s": "$secondary", "a": "$accent", "g": "$success",
       "y": "$warning", "r": "$error", "m": "$text-muted", "b": "$background"}

# Rand der Abzeichen: Stufen und Sorten
RIMS = {
    "plain": "$primary",    # einmalige echte Erfolge
    "fun": "$accent",       # Blödsinn
    "bronze": "$secondary", # Stufe 1
    "silver": "$foreground",  # Stufe 2
    "gold": "$warning",     # Stufe 3
    "secret": "$error",     # geheime
    "locked": "$text-muted",
}

SHAPES = {
    # rund: echte Erfolge
    "medal": (
        "....RRRR....",
        "..RRFFFFRR..",
        ".RFFFFFFFFR.",
        ".RFFFFFFFFR.",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        ".RFFFFFFFFR.",
        ".RFFFFFFFFR.",
        "..RRFFFFRR..",
        "....RRRR....",
    ),
    # eckig: Blödsinn
    "tile": (
        ".RRRRRRRRRR.",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        ".RRRRRRRRRR.",
    ),
    # Wappen: geheime und besondere
    "shield": (
        "RRRRRRRRRRRR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        "RFFFFFFFFFFR",
        ".RFFFFFFFFR.",
        ".RFFFFFFFFR.",
        "..RFFFFFFR..",
        "...RRRRRR...",
    ),
}

SYMBOLS: dict[str, tuple[str, ...]] = {}


def symbol(name: str, *rows: str) -> None:
    """Registriert ein 8×8-Symbol (``.`` = durchsichtig)."""
    if name in SYMBOLS:
        raise ValueError(f"Symbol {name!r} doppelt")
    if len(rows) != SYMBOL or any(len(r) != SYMBOL for r in rows):
        raise ValueError(f"Symbol {name!r} muss {SYMBOL}×{SYMBOL} sein")
    unknown = {c for r in rows for c in r if c != "." and c not in INK}
    if unknown:
        raise ValueError(f"Symbol {name!r}: unbekannte Farben {''.join(sorted(unknown))}")
    SYMBOLS[name] = rows


def badge(shape: str, rim: str, name: str) -> Icon:
    """Baut ein Abzeichen aus Form, Rand und Symbol."""
    base = [list(r) for r in SHAPES[shape]]
    for y, row in enumerate(SYMBOLS[name]):
        for x, ch in enumerate(row):
            if ch != ".":
                base[OFFSET + y][OFFSET + x] = ch
    palette = {"R": RIMS[rim], "F": "$panel", **INK}
    return Icon(tuple("".join(r) for r in base), palette, key=f"{shape}/{rim}/{name}")


# --------------------------------------------------------------------------- Symbole

symbol("question",
       "..mmmm..",
       ".mm..mm.",
       ".....mm.",
       "....mm..",
       "...mm...",
       "...mm...",
       "........",
       "...mm...")

symbol("smoke",
       "...mm...",
       "..mmmm.m",
       ".mmmmmmm",
       "mmmmmmmm",
       ".mmmmmm.",
       "...rr...",
       "..rryr..",
       "..ryyr..")

symbol("skid",
       "........",
       "oo....rr",
       "oooo.rr.",
       "......r.",
       "oo...r..",
       "oooo.rr.",
       "......rr",
       "........")

symbol("chameleon",
       "........",
       "..gggg..",
       ".gogggg.",
       "ggggggga",
       ".ggggg.a",
       "..g..g.a",
       "......aa",
       "........")

symbol("owl",
       ".s....s.",
       ".ssssss.",
       "sooasoos",
       "soyasyos",
       "sssyysss",
       ".ssaass.",
       ".ssaass.",
       "..y..y..")

symbol("broom",
       ".....s..",
       "....s...",
       "...s....",
       "..s.....",
       ".yyy....",
       "yyyyy...",
       "yyyyy...",
       "y.y.y...")

symbol("finger",
       "...oo...",
       "...aa...",
       "...aa...",
       "...aaaa.",
       ".aaaaaaa",
       ".aaaaaaa",
       "..aaaaa.",
       "..aaaaa.")

symbol("bolt_clock",
       "..oooo..",
       ".o....o.",
       "o...y..o",
       "o..yy..o",
       "o.yyyy.o",
       "o..yy..o",
       ".o.y..o.",
       "..oooo..")

symbol("lifebuoy",
       "..rroo..",
       ".r....o.",
       "r......o",
       "o......r",
       "o......r",
       "r......o",
       ".o....r.",
       "..oorr..")

symbol("footprint",
       ".s.s.s..",
       "........",
       "..sss...",
       ".sssss..",
       ".sssss..",
       "..ssss..",
       "..sss...",
       "...s....")

symbol("bee",
       "..a..a..",
       "...aa...",
       ".yyoyyo.",
       "yoyyoyyo",
       "yoyyoyyo",
       ".yyoyyo.",
       "...o....",
       "........")

symbol("clover",
       "..gg.gg.",
       ".gggggg.",
       ".ggggggg",
       "..gggg..",
       ".ggggggg",
       ".gggggg.",
       "..gg.gg.",
       "....o...")

symbol("globe",
       "..pppp..",
       ".pggppp.",
       "pggggppp",
       "pppggppp",
       "ppppggpp",
       "pppggggp",
       ".pppggp.",
       "..pppp..")
