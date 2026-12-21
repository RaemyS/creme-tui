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
        raise ValueError(f"Symbol {name!r} is defined twice")
    if len(rows) != SYMBOL or any(len(r) != SYMBOL for r in rows):
        raise ValueError(f"Symbol {name!r} must be {SYMBOL}×{SYMBOL}")
    unknown = {c for r in rows for c in r if c != "." and c not in INK}
    if unknown:
        raise ValueError(f"Symbol {name!r}: unknown colours {''.join(sorted(unknown))}")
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


# --------------------------------------------------------------------------- Symbole (Katalog)

_MORE = {
    "accordion": ("rr....rr", "rra..arr", "rr.aa.rr", "rra..arr", "rr.aa.rr", "rra..arr", "rr.aa.rr", "rr....rr"),
    "alarm": ("r..oo..r", ".r.oo.r.", "..rrrr..", ".rryyrr.", ".rryyrr.", ".rrrrrr.", "oooooooo", "oooooooo"),
    "anchor": ("...oo...", "..o..o..", "...oo...", ".oooooo.", "...oo...", "o..oo..o", ".o.oo.o.", "..oooo.."),
    "arrow_up": ("...gg...", "..gggg..", ".gggggg.", "gggggggg", "...gg...", "...gg...", "...gg...", "...gg..."),
    "arrows": ("..p.....", ".pp.....", "pppppppp", ".pp.....", ".....ss.", "ssssssss", ".....ss.", "......s."),
    "balloon": ("..rrrr..", ".rarrrr.", ".rrrrrr.", ".rrrrrr.", "..rrrr..", "...rr...", "....o...", "...o...."),
    "bandage": ("aaa.....", "aaaa....", ".aaaa...", "..amma..", "..amma..", "...aaaa.", "....aaaa", ".....aaa"),
    "battery": ("...oo...", "..oooo..", "..o..o..", "..oggo..", "..oggo..", "..oggo..", "..oggo..", "..oooo.."),
    "bell": ("...yy...", "..yyyy..", ".yyyyyy.", ".yyyyyy.", ".yyyyyy.", "yyyyyyyy", "...oo...", "........"),
    "binoculars": ("........", ".oo..oo.", ".oooooo.", "oooooooo", "oaaooaao", "oaaooaao", "oooooooo", "........"),
    "telescope": ("......oo", ".....ooo", "....ooo.", "...ooo..", "..ooo...", "...o....", "..o.o...", ".o...o.."),
    "black_cat": ("o....o..", "oo..oo..", "oooooo..", "oyooyo..", "oooooo..", ".oooo...", ".oooo..o", ".o..oooo"),
    "bomb": ("......y.", ".....r..", "....o...", "..oooo..", ".oooooo.", ".oaoooo.", ".oooooo.", "..oooo.."),
    "bone": ("........", "oo....oo", "oooooooo", ".oooooo.", "oooooooo", "oo....oo", "........", "........"),
    "book": ("........", ".oo..oo.", "oaaooaao", "oaaooaao", "oaaooaao", "oaaooaao", ".oooooo.", "........"),
    "boomerang": ("ss......", "sss.....", ".sss....", "..sss...", "..sss...", ".sss....", "sss.....", "ss......"),
    "bowtie": ("........", "r......r", "rrr..rrr", "rrraarrr", "rrraarrr", "rrr..rrr", "r......r", "........"),
    "briefcase": ("........", "..ssss..", "..s..s..", "ssssssss", "ssssssss", "sssyysss", "ssssssss", "ssssssss"),
    "cake": ("..y.y.y.", "..r.r.r.", ".pppppp.", ".aaaaaa.", ".pppppp.", ".aaaaaa.", "oooooooo", "........"),
    "calendar": (".o....o.", "rrrrrrrr", "oaaaaaao", "oamamaao", "oaaaaaao", "oamamaao", "oaaaaaao", "oooooooo"),
    "chain": ("........", "........", "ooo..ooo", "o..oo..o", "o..oo..o", "ooo..ooo", "........", "........"),
    "chip": (".o.oo.o.", "oppppppo", ".p....p.", "op.gg.po", "op.gg.po", ".p....p.", "oppppppo", ".o.oo.o."),
    "clipboard": ("..oooo..", "ssommoss", "saaaaaas", "sammmaas", "saaaaaas", "sammmmas", "saaaaaas", "ssssssss"),
    "clock": ("..oooo..", ".oaaaao.", "oaaoaaao", "oaaoaaao", "oaaooaao", "oaaaaaao", ".oaaaao.", "..oooo.."),
    "coffee": (".m.m....", "m.m.....", "oooooo..", "ossssooo", "osssso.o", "ossssooo", "oooooo..", ".oooo..."),
    "confetti": ("r...y..p", "..g...r.", "y..p....", "....g..y", ".r...p..", "p..y...g", "...r.g..", "g......r"),
    "cross": ("rrrrrrrr", "rrroorrr", "rrroorrr", "roooooor", "roooooor", "rrroorrr", "rrroorrr", "rrrrrrrr"),
    "crown": ("........", "y..yy..y", "yy.yy.yy", "yyyyyyyy", "yyryyryy", "yyyyyyyy", "........", "........"),
    "dash": ("........", "ooooo...", "........", ".oooooo.", "........", "oooo..mm", ".....mmm", "......m."),
    "devil": ("r......r", "rr....rr", ".rrrrrr.", "rryrryrr", "rrrrrrrr", "rroooorr", ".rrrrrr.", "..rrrr.."),
    "diamond": ("........", ".pappap.", "pppppppp", ".pppppp.", "..pppp..", "...pp...", "........", "........"),
    "dice": ("aaaaaaaa", "aoaaaaoa", "aaaaaaaa", "aaaooaaa", "aaaooaaa", "aaaaaaaa", "aoaaaaoa", "aaaaaaaa"),
    "eye": ("........", "..oooo..", ".oaaaao.", "oaappaao", "oaappaao", ".oaaaao.", "..oooo..", "........"),
    "eye_closed": ("........", "........", "o......o", ".o....o.", "..oooo..", ".o.oo.o.", "........", "........"),
    "firework": ("y..r..y.", ".y.r.y..", "..yry...", "rrryrrr.", "..yry...", ".y.r.y..", "y..r..y.", "........"),
    "fkey": ("oooooooo", "o......o", "o.oooo.o", "o.o....o", "o.ooo..o", "o.o....o", "o......o", "oooooooo"),
    "fork_knife": ("o.o.o..o", "o.o.o.oo", "ooooo.oo", "..o...oo", "..o...oo", "..o....o", "..o....o", "..o....o"),
    "frog": (".gg..gg.", "gaoggaog", "gggggggg", "gggggggg", "grrrrrrg", "gggggggg", ".gg..gg.", "gg....gg"),
    "gamepad": ("........", ".oooooo.", "ooaooooo", "oaaaoroo", "ooaooogo", ".oooooo.", ".oo..oo.", "........"),
    "gear": ("...oo...", ".oooooo.", ".oo..oo.", "ooo..ooo", "ooo..ooo", ".oo..oo.", ".oooooo.", "...oo..."),
    "ghost": ("..oooo..", ".oooooo.", "oo.oo.oo", "oo.oo.oo", "oooooooo", "oooooooo", "oooooooo", "o.o..o.o"),
    "gift": ("..r..r..", "...rr...", "ppprrppp", "ppprrppp", "rrrrrrrr", "ppprrppp", "ppprrppp", "ppprrppp"),
    "glass": ("........", ".o....o.", ".oyyyyo.", ".oyyyyo.", "..oyyo..", "..oyyo..", "..oooo..", "........"),
    "grumpy": ("..yyyy..", ".yyyyyy.", "yoyyyyoy", "yyoyyoyy", "yyyyyyyy", "yyooooyy", "yoyyyyoy", ".yyyyyy."),
    "halo": (".yyyyyy.", "y......y", ".yyyyyy.", "........", "..aaaa..", ".aaaaaa.", ".aaaaaa.", "..aaaa.."),
    "hammer": ("ooooo...", "oooooo..", "ooooo...", "..ss....", "..ss....", "..ss....", "..ss....", "..ss...."),
    "hammock": ("s......s", "sp....ps", "s.p..p.s", "s.pppp.s", "s......s", "s......s", "s......s", "gggggggg"),
    "handshake": ("........", "........", "aa....ss", "aaaassss", ".aaasss.", "..aass..", "........", "........"),
    "hourglass": ("oooooooo", ".oyyyyo.", "..oyyo..", "...oo...", "...oo...", "..o..o..", ".oyyyyo.", "oooooooo"),
    "jester": ("y......y", "r......g", "rr....gg", ".rr..gg.", "..rrgg..", "..rrgg..", ".oooooo.", "........"),
    "juggle": ("...rr...", "...rr...", ".g....y.", "gg....yy", "........", "o......o", "oo....oo", "........"),
    "leaf": (".....ggg", "...ggggg", "..gggggg", ".ggggsgg", ".gggsggg", ".ggsggg.", ".gsggg..", "s......."),
    "leet": ("........", "...gg...", "...gg...", ".....gg.", ".....gg.", ".gggggg.", ".gggggg.", "........"),
    "lightning": ("....yyy.", "...yyy..", "..yyy...", ".yyyyyy.", "....yy..", "...yy...", "..yy....", ".y......"),
    "magnifier": (".oooo...", "oaaaao..", "oaaaao..", "oaaaao..", ".oooo...", ".....s..", "......s.", ".......s"),
    "mailslot": ("ssssssss", "ssssssss", "ss....ss", "ssssssss", "ssssssss", "sssyysss", "ssssssss", "ssssssss"),
    "moon": ("...yyy..", "..yy....", ".yy.....", ".yy.....", ".yy.....", ".yy.....", "..yy....", "...yyy.."),
    "moon_full": ("..yyyy..", ".yyyyyy.", "yyysyyyy", "yyyyyyyy", "yyyyysyy", "yysyyyyy", ".yyyyyy.", "..yyyy.."),
    "n42": ("........", "o.o.ooo.", "o.o...o.", "ooo.ooo.", "..o.o...", "..o.ooo.", "........", "........"),
    "notebook": (".ppppppp", "op.....p", ".p.mmm.p", "op.....p", ".p.mmm.p", "op.....p", ".p.mmm.p", ".ppppppp"),
    "padlock": ("..oooo..", ".o....o.", ".o....o.", "yyyyyyyy", "yyyooyyy", "yyyooyyy", "yyyyyyyy", "yyyyyyyy"),
    "paintbrush": ("......ss", ".....ss.", "....ss..", "...ss...", "..oo....", ".rro....", "rrr.....", "rr......"),
    "parrot": ("..gggg..", ".ggoggy.", "gggggyy.", "gggggg..", "rgggg...", "rrggg...", ".rr.o...", "..r.o..."),
    "pencil": ("......rr", ".....yrr", "....yyy.", "...yyy..", "..yyy...", ".yyy....", "aay.....", "oa......"),
    "phoenix": ("r......r", "rr.yy.rr", "rrryyrrr", ".rryyrr.", "..yyyy..", "...yy...", "..y..y..", ".r....r."),
    "pi": ("........", "oooooooo", ".oo..oo.", ".oo..oo.", ".oo..oo.", ".oo..oo.", "oo...oo.", "........"),
    "power": ("...gg...", ".g.gg.g.", "g..gg..g", "g..gg..g", "g......g", "g......g", ".g....g.", "..gggg.."),
    "pumpkin": ("...gg...", ".yyyyyy.", "yyoyyoyy", "yyyyyyyy", "yooooooy", "yyoyyoyy", ".yyyyyy.", "........"),
    "puzzle": ("..pp....", ".pppp...", "pppppp..", "pppppppp", "pppppppp", "pppppp..", "pppppp..", "pppppp.."),
    "radar": ("..gggg..", ".g....g.", "g......g", "g..oo..g", "g..oooog", "g....y.g", ".g....g.", "..gggg.."),
    "radio": ("......o.", ".....o..", "oooooooo", "ommoaaao", "ommoaaao", "ommoyyyo", "oooooooo", "........"),
    "rain_cloud": ("..mmm...", ".mmmmmm.", "mmmmmmmm", ".mmmmmm.", "..p..p..", ".p..p...", "...p..p.", "..p..p.."),
    "rainbow": ("..rrrr..", ".ryyyyr.", "ryggggyr", "rygppgyr", "ryg..gyr", "ryg..gyr", "........", "........"),
    "repeat": ("...ooo.o", "..o...oo", ".o...ooo", ".o......", "......o.", "ooo...o.", "oo...o..", "o.ooo..."),
    "rewind": ("........", "...o...o", "..oo..oo", ".ooo.ooo", ".ooo.ooo", "..oo..oo", "...o...o", "........"),
    "rooster": ("..rr....", "..ro....", ".yoo....", "..oo..ss", "..ooo.s.", "..oooss.", "...ooo..", "...y.y.."),
    "sardine": ("........", "mmmmmmmm", "maaaaaom", "mmmmmmmm", "maaaaaom", "mmmmmmmm", "maaaaaom", "mmmmmmmm"),
    "scissors": ("oo....oo", "o.o..o.o", ".oo..oo.", "...oo...", "...oo...", "..o..o..", ".o....o.", "o......o"),
    "scroll": (".aaaaaa.", "aoaaaaaa", ".ammmma.", ".aaaaaa.", ".ammmma.", ".aaaaaa.", "aaaaaaoa", ".aaaaaa."),
    "shrug": ("o......o", ".o.yy.o.", "..yyyy..", "..yyyy..", "..yooy..", "...yy...", "..pppp..", "..pppp.."),
    "sliders": (".yy.....", "oyyooooo", "........", ".....yy.", "oooooyyo", "........", "...yy...", "oooyyooo"),
    "snail": ("........", "....sss.", "o..sooss", ".o.sosss", ".ooooooo", "aaaaaaa.", "........", "........"),
    "snowflake": ("p..pp..p", ".p.pp.p.", "..pppp..", "pppppppp", "pppppppp", "..pppp..", ".p.pp.p.", "p..pp..p"),
    "snowman": ("..mmmm..", ".mmmmmm.", "..aaaa..", "..aoaa..", "..aaaa..", ".aaaaaa.", "aaaaaaaa", ".aaaaaa."),
    "soccer": ("..aaaa..", ".aaooaa.", "aaooooaa", "aoaooaoa", "aaaooaaa", "aoaaaaoa", ".aaooaa.", "..aaaa.."),
    "sofa": ("........", ".ssssss.", ".ssssss.", "ssssssss", "saaaaaas", "ssssssss", "s......s", "........"),
    "sparkle": ("...y....", "...y....", "..yyy...", "yyyyyyy.", "..yyy...", "...y..a.", "...y.aaa", "......a."),
    "speech": (".aaaaaa.", "aaaaaaaa", "aoaoaoaa", "aaaaaaaa", ".aaaaaa.", "..aa....", ".aa.....", "a......."),
    "star": ("...yy...", "...yy...", "yyyyyyyy", ".yyyyyy.", "..yyyy..", ".yyyyyy.", ".yy..yy.", "yy....yy"),
    "stop": ("..rrrr..", ".rrrrrr.", "rrrrrrrr", "roooooor", "roooooor", "rrrrrrrr", ".rrrrrr.", "..rrrr.."),
    "sun": ("y..yy..y", ".y....y.", "..yyyy..", "yyyyyyyy", "yyyyyyyy", "..yyyy..", ".y....y.", "y..yy..y"),
    "sunglasses": ("........", "........", "oooooooo", "ooo..ooo", "ooo..ooo", ".o....o.", "........", "........"),
    "swirl": (".pppppp.", "p......p", "p.pppp.p", "p.p..p.p", "p.p.pp.p", "p.p....p", "p.pppppp", "p......."),
    "sword": (".......o", "......o.", ".....o..", "....o...", ".y.o....", "..y.....", ".s.y....", "s......."),
    "tabs": ("........", "ppp.mmm.", "pppppppp", "p......p", "p......p", "p......p", "pppppppp", "........"),
    "terminal": ("oooooooo", "o......o", "og.....o", "o.g....o", "og..gg.o", "o......o", "oooooooo", "........"),
    "toolbox": ("..oooo..", "..o..o..", "rrrrrrrr", "rrrrrrrr", "rrryyrrr", "rrrrrrrr", "rrrrrrrr", "........"),
    "towel": ("oooooooo", ".pppppp.", ".pppppp.", ".aaaaaa.", ".pppppp.", ".pppppp.", ".aaaaaa.", ".p.p.p.."),
    "trash": ("...oo...", "oooooooo", ".omomom.", ".omomom.", ".omomom.", ".omomom.", ".omomom.", "..oooo.."),
    "tree": ("...yy...", "...gg...", "..gggg..", "..grgg..", ".gggggg.", ".ggggyg.", "gggggggg", "...ss..."),
    "tree_branch": (".o......", ".o....o.", ".o....o.", ".o...o..", ".o.oo...", ".oo.....", ".o......", ".o......"),
    "trophy": ("yyyyyyyy", "oyyyyyyo", "oyyyyyyo", ".oyyyyo.", "..yyyy..", "...yy...", "..yyyy..", ".oooooo."),
    "twins": ("......o.", "...o...o", "o...o..o", "oo..o..o", "oo..o..o", "o...o..o", "...o...o", "......o."),
    "undo": ("..o.....", ".oo.....", "oooooo..", ".oo...o.", "..o....o", ".......o", "......o.", "..oooo.."),
    "updown": ("...oo...", "..oooo..", ".oooooo.", "...oo...", "...oo...", ".oooooo.", "..oooo..", "...oo..."),
    "warning": ("...yy...", "...yy...", "..yooy..", "..yooy..", ".yyooyy.", ".yyyyyy.", "yyyooyyy", "yyyyyyyy"),
    "wave": ("........", ".pp.....", "p..p..pp", "....pp..", "........", ".pp.....", "p..p..pp", "....pp.."),
    "wave_hand": (".a.a.a..", ".a.a.a.a", ".aaaaa.a", ".aaaaaaa", ".aaaaaa.", "..aaaa..", "..aaaa..", "........"),
    "wide": ("........", "oooooooo", "oppppppo", "oppppppo", "oppppppo", "oooooooo", "...oo...", "..oooo.."),
    "wrench": ("o.o.....", "ooo.....", ".ooo....", "..ooo...", "...ooo..", "....ooo.", ".....ooo", "......oo"),
    "yin_yang": ("..aooo..", ".aaaooo.", "aaoaaooo", "aaaaaooo", "aaaooooo", "aaaoooao", ".aaaooo.", "..aaao.."),
    "zipper": ("..yyyy..", ".yyyyyy.", "yyoyyoyy", "yyyyyyyy", "yomomomy", "yyyyyyyy", ".yyyyyy.", "..yyyy.."),
    "zzz": ("....oooo", "......o.", ".....o..", "....oooo", "ooo.....", "..o.....", ".o......", "ooo....."),
    "rocket": ("...aa...", "..aaaa..", "..apaa..", "..aaaa..", "..aaaa..", ".raaaar.", "rr.yy.rr", "...yy..."),
    "door": (".ssssss.", ".s....s.", ".ssssss.", ".ssssss.", ".ssssys.", ".ssssss.", ".ssssss.", "oooooooo"),
    "flame": ("...r....", "...rr...", "..rrr...", "..ryrr..", ".rryyrr.", ".ryyyyr.", ".ryyyyr.", "..rrrr.."),
    "cmdk": ("oooooooo", "o.mm...o", "om..m..o", "om..m..o", "o.mm...o", "o...m..o", "o....m.o", "oooooooo"),
    "keyboard": ("........", "........", "oooooooo", "oaoaoaoo", "ooaoaoao", "oaaaaaoo", "oooooooo", "........"),
    # Trigger, Benachrichtigungen, Neustart, KI
    "robot": ("...rr...", "...mm...", ".mmmmmm.", ".maamam.", ".mmmmmm.", "mmoooomm", ".mmmmmm.", ".mm..mm."),
    "metronome": ("...s..o.", "..sss.o.", "..ssso..", ".ssoos..", ".ssosss.", ".sossss.", "ssyyysss", "ssssssss"),
    "bed": (".....ooo", "......o.", "m....ooo", "m.......", "myy.....", "mssppppp", "mmmmmmmm", "m......m"),
    "cone": ("...rr...", "...rr...", "..oooo..", "..rrrr..", ".oooooo.", ".rrrrrr.", ".rrrrrr.", "yyyyyyyy"),
    "candle": ("...y....", "..yry...", "...y....", "...m....", "..ooo...", "..ooo.s.", "..ooos.s", "sssssss."),
    "megaphone": ("......r.", "....rr.r", "..rrrr.r", "rrrrrr.r", "rrrrrr.r", "..rrrr.r", ".mm.rr.r", ".mm...r."),
    "sticky_note": ("...rr...", "yyyrryyy", "yyyyyyyy", "ymmmmyyy", "yyyyyyyy", "ymmmmmyy", "yyyyyyss", "yyyyyys."),
    "headset": ("..mmmm..", ".m....m.", "m......m", "aa....aa", "aa....aa", "aa....aa", ".......m", "...ommm."),
    "crystal_ball": ("..pppp..", ".poappp.", "poappppp", "papppppp", "pppppapp", ".pppapp.", "..ssss..", ".ssssss."),
    "infinity": ("........", ".gg..gg.", "g..gg..g", "g..gg..g", "g..gg..g", ".gg..gg.", "........", "........"),
    # Maskottchen der Themes
    "sloth": ("gggggggg", ".s....s.", ".ssssss.", "saoaaoas", "saaaaaas", "saaooaas", ".saaaas.", "..ssss.."),
    "noodle": ("o......o", ".o....o.", "..yyyy..", ".ysyysy.", "yyyyyyyy", "y.y..y.y", "y..y.y.y", ".y.y..y."),
    "teapot": ("...pp...", "..pppp..", ".pppppp.", "pppppppy", "pppppp.y", "pppppp..", ".pppp...", "........"),
    "unicorn": ("......y.", ".....y..", "..ppaa..", ".ppaaaa.", ".paoaaaa", ".paaaaaa", "..paaa..", "..aaa..."),
    "puffin": ("..oooo..", ".oaaaoo.", ".oaoaorr", ".oaaaoyr", ".oooooo.", ".oaaaao.", ".oaaaao.", "..r..r.."),
    "kangaroo": ("..s.....", ".sss....", ".sos....", "..sss...", "..ssss..", "..sass..", "s.ssss..", "ssss.ss."),
    "kiwi": ("........", "...ssss.", "..ssssss", "..osssss", "m.ssssss", "mm.ssss.", "m..s..s.", "...y..y."),
    "dog": ("ss....ss", "ssyyyyss", ".yoyyoy.", ".yyyyyy.", ".yyooyy.", "..yrry..", "..yyyy..", "rryrryrr"),
    "cow": ("a......a", ".a.ss.a.", "..ssss..", ".ssssss.", "ssssssss", ".saaaas.", ".saooas.", "..ssss.."),
    "husky": ("o......o", "oo....oo", "oooaaooo", "oapaapao", "oaaaaaao", ".aaooaa.", "..aaaa..", "........"),
    "fish": ("........", "..ppp...", ".ppppp.g", "popppppg", "pppppppg", ".ppppp.g", "..ppp...", "........"),
    "stockfish": ("...o....", "...o....", "..mmmm..", "..momm..", "..mmmm..", "..mmmm..", "...mm...", "..m..m.."),
    "cat": ("..y..y..", "s.yyyy.s", "ss....ss", "ssssssss", "sgssssgs", "ssssssss", ".ssrrss.", "..ssss.."),
}
for _name, _rows in _MORE.items():
    symbol(_name, *_rows)
