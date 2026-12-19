"""Schottland – Theme (dunkel & hell) mit einem zotteligen Hochlandrind als Maskottchen.

Das Rind steht im Heidekraut, die Stirnfransen hängen ihm über die Augen, und es kaut gemütlich.
Im seltenen Spezialauftritt kommt die Sonne heraus: Es setzt sich eine Sonnenbrille auf, und in
wenigen Augenblicken ist das ganze Fell krebsrot. Sommerferien halt.
"""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="schottland",
    name="Schottland-Themes",
    description="Saltire-Blau, Heidekraut und Whisky-Bernstein – mit einem Hochlandrind.",
    icon="╳",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "F": "#C99A5E", "f": "#94683A", "g": "#E6C28A",  # Fell, dunkle Strähnen, helle Spitzen
    "R": "#E04A36", "r": "#A8301F", "p": "#F48A6E",  # Sonnenbrand: Fell, Strähnen, Spitzen
    "H": "#EDE2C8", "h": "#5C4A36",                  # Hörner, Hornspitzen
    "M": "#5A3E34", "m": "#7C5A4C", "n": "#1E140F",  # Schnauze, Schnauze hell, Nüstern
    "e": "#120C08", "W": "#F4F0E6", "K": "#2E241C",  # Auge, Glanzpunkt, Hufe
    "S": "#101010", "s": "#6FA6D6",                  # Sonnenbrille, Spiegelung
    "G": "#5C8A3C", "u": "#8A5AAE", "U": "#C08EDC",  # Gras, Heidekraut dunkel/hell
    "T": "#7A6A9E", "t": "#4E7A36",                  # Distelblüte, Distelstiel
    "O": "#140E0A",                                  # Kontur
    "Y": "#FFD34D", "y": "#FFF2B0",                  # Sonne, Sonnenstrahlen
    "L": "#FFE08A", "l": "#FFF6CF",                  # Funkeln
    "Z": "#C9C2B8", "D": "#7FBCEB", "w": "#DDE6EE",  # Schlaf-Zs, Tropfen, Atemwölkchen
}
BODY = set("FfgRrpHhMmnKSWe")

Grid = list[list[str]]

def mirrored(left: list[str]) -> list[str]:
    """Linke Hälfte (12 Pixel) zu einer symmetrischen Figur (24 Pixel) spiegeln."""
    return [row + row[::-1] for row in left]


# Hochlandrind von vorn: geschwungene Hörner, Stirnfransen über den Augen, zottiges Fell
COW = mirrored([
    "h...........",   # 0  Hornspitzen
    "Hh........gg",   # 1  Haarschopf
    ".HH.....gFgF",   # 2
    "..HHH.gFfFFf",   # 3
    "...HHHFFfFFf",   # 4  Hornansatz
    ".fff.FfFfFFf",   # 5  Ohren
    ".ff..FfFfFFf",   # 6  Fransen
    ".....FfFfFFf",   # 7
    ".....fFfFfFf",   # 8  gezackte Fransen-Enden, Augen darunter
    "......FFFFFm",   # 9  Schnauze
    "......FmmmmM",   # 10
    "......fMMnMM",   # 11 Nüstern
    "...ff.FMMMMM",   # 12
    ".gFfFFfFMMMM",   # 13 Körper hinter dem Kopf
    "FfFFfFFfFFFF",   # 14
    "FfFfFFfFfFFf",   # 15
    "fFFfFfFFfFfF",   # 16
    ".f.FfF.fFfF.",   # 17 zottiger Saum
    "..KK....KK..",   # 18 Hufe unter dem Fell
])
COW_TOP = 1
EYES = [(7, 8), (16, 8)]           # unter den Fransen (Sprite-Koordinaten)
FRINGE_ROWS = (6, 7, 8)
MOUTH_ROW = 12
GROUND = [
    ".U..G.u...G..T..u.G..U..",
    "GGuGGGGGUGGGGGGGGuGGGGUG",
    ".GGGGGGGGGGGGGGGGGGGGGG.",
]
GROUND_TOP = 19  # Beine stehen im Heidekraut
SUNBURN = {"F": "R", "f": "r", "g": "p"}
CHEW = "...ff.FFMMMMMMMMMMF.ff.."
GLASSES = [            # 14 breit, ab Spalte 5
    "SSSSSSSSSSSSSS",
    "SsSS.SSSS.SsSS",
    "SSSS......SSSS",
]


def blank() -> Grid:
    return [["."] * W for _ in range(H)]


def put(g: Grid, sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < H and 0 <= left + dx < W:
                g[top + dy][left + dx] = c


def outline(g: Grid) -> Grid:
    out = [row[:] for row in g]
    for y in range(H):
        for x in range(W):
            if g[y][x] != ".":
                continue
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < H and 0 <= xx < W and g[yy][xx] in BODY:
                    out[y][x] = "O"
                    break
    return out


def cow(eye: str = "peek", wind: int = 0, chew: bool = False, burn: float = 0.0,
        glasses: int = -1) -> list[str]:
    """Hochlandrind.

    ``eye``: ``peek`` (rechtes Auge blinzelt durch die Fransen), ``hidden``, ``closed``, ``both``
    (beide Augen frei), ``happy`` (^ ^) oder ``x`` (Fehler). ``wind`` verschiebt die Fransen,
    ``chew`` verschiebt das Maul. ``burn`` 0…1 färbt das Fell von unten nach oben rot.
    ``glasses`` ist die Zeile der Sonnenbrille (-1 = keine).
    """
    s = [list(r) for r in COW]
    if wind % 2:                     # Fransen wehen: Strähnen wechseln die Farbe
        for y in FRINGE_ROWS:
            s[y] = [{"F": "f", "f": "F"}.get(c, c) if 5 <= x <= 18 else c for x, c in enumerate(s[y])]
    (lx, ly), (rx, ry) = EYES
    if eye in ("peek", "both"):      # Pupille mit Glanzpunkt
        s[ry][rx - 1], s[ry][rx] = "W", "e"
    if eye == "both":
        s[ly][lx], s[ly][lx + 1] = "e", "W"
    elif eye == "closed":
        s[ry][rx - 1] = s[ry][rx] = "e"
    elif eye == "happy":
        for x, y in EYES:
            s[y][x - 1] = s[y][x + 1] = "e"
            s[y - 1][x] = "e"
    elif eye == "x":
        for x, y in EYES:
            s[y][x] = s[y - 1][x - 1] = s[y - 1][x + 1] = "e"
    if chew:                         # Unterkiefer mahlt seitlich
        s[MOUTH_ROW] = list(CHEW)
    if burn > 0:                     # Sonnenbrand breitet sich von unten aus
        limit = len(s) - round(burn * len(s))
        for y in range(limit, len(s)):
            s[y] = [SUNBURN.get(c, c) for c in s[y]]
    if glasses >= 0:
        for dy, row in enumerate(GLASSES):
            for dx, c in enumerate(row):
                if c != "." and 0 <= glasses + dy < len(s):
                    s[glasses + dy][5 + dx] = c
    return ["".join(r) for r in s]


def scene(sprite: list[str], effects: list[tuple[list[str], int, int]] = (), top: int = COW_TOP) -> str:
    g = blank()
    put(g, GROUND, GROUND_TOP, 0)
    put(g, sprite, top, 0)
    g = outline(g)
    for fx, t, lft in effects:
        put(g, fx, t, lft)
    return pixel_art(["".join(r) for r in g], PALETTE)


SPARK = [".l.", "lLl", ".l."]
SUN = [".y.y.", "yYYYy", ".YYY.", "yYYYy", ".y.y."]
SUN_SMALL = [".Y.", "YYY", ".Y."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]
PUFF = ["w.w", ".w."]
HEART = ["U.U", "UUU", ".U."]

# --------------------------------------------------------------------------- Zustände

_IDLE = cow()
IDLE = [scene(_IDLE), scene(cow(wind=1)), scene(_IDLE), scene(cow(chew=True)), scene(_IDLE),
        scene(cow(chew=True)), scene(_IDLE), scene(cow(eye="closed")), scene(_IDLE),
        scene(cow(eye="hidden", wind=1)), scene(cow(eye="hidden")), scene(_IDLE),
        scene(cow(eye="both", wind=1)), scene(cow(eye="both")), scene(_IDLE), scene(_IDLE)]

# Spezialauftritt: Sonne kommt raus, Sonnenbrille auf, und schon ist es krebsrot
SUNBATH = [
    scene(cow(), effects=[(SUN_SMALL, 0, 0)]),
    scene(cow(eye="both"), effects=[(SUN, 0, 0)]),
    scene(cow(eye="both", glasses=1), effects=[(SUN, 0, 0)]),
    scene(cow(eye="both", glasses=4), effects=[(SUN, 0, 0)]),
    scene(cow(glasses=6), effects=[(SUN, 0, 0)]),
    scene(cow(glasses=6, burn=0.3), effects=[(SUN, 0, 0)]),
    scene(cow(glasses=6, burn=0.6), effects=[(SUN, 0, 0)]),
    scene(cow(glasses=6, burn=1.0), effects=[(SUN, 0, 0)]),
    scene(cow(glasses=6, burn=1.0, chew=True), effects=[(SUN, 0, 0), (SPARK, 1, 20)]),
    scene(cow(glasses=6, burn=1.0), effects=[(SUN, 0, 0), (DROP, 1, 20)]),
    scene(cow(glasses=6, burn=1.0, chew=True), effects=[(SUN, 0, 0), (DROP, 2, 20)]),
    scene(cow(glasses=6, burn=1.0), effects=[(SUN, 0, 0)]),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(cow(chew=i % 2 == 1, wind=i // 2), top=COW_TOP - (i % 4 == 1))
                    for i in range(8)],
        "success": [scene(cow(eye="happy"), top=COW_TOP - (i % 2),
                          effects=[(HEART, 1 + (i % 2), 19 - 2 * (i % 2))]) for i in range(3)],
        "error": [scene(cow(eye="x"), effects=[(DROP, 1 + i, 20)]) for i in range(2)],
        "sleep": [scene(cow(eye="closed", wind=i % 2),
                        effects=[(ZZZ, 1 - (i % 2), 19)] if i % 2 else [(Z_SMALL, 2, 20)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.25, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Och aye!", "Ich seh nix, aber ich hör zu.", "Ctrl+P – dann wird's bonnie.",
                 "Kaut sich so durch."],
        "working": ["Mampf, mampf …", "Gemach, gemach …", "Durch Wind und Wetter."],
        "success": ["Braw!", "Pure dead brilliant!", "Erledigt – darauf einen Dram."],
        "error": ["Och naw.", "Das war wohl nix.", "Haar in der Suppe."],
        "sleep": ["Zzz … nur kurz im Heidekraut.", "Döst im Nieselregen …"],
        "achievement": ['„{title}“ – Pure dead brilliant!', 'Darauf einen Dram!',
                        'Eine Trophäe! Ich seh sie nicht, aber ich glaub dir.', 'Och aye, gut gemacht.'],
    },
    special=Special(SUNBATH, quip="Zwei Minuten Sonne – Sonnenbrand! Sommerferien halt.",
                    interval=0.45, repeats=1),
)

plugin.add_theme_family(
    "schottland",
    "Schottland",
    dark=Theme(
        name="schottland",
        primary="#6FA6E8",      # Saltire-Blau, aufgehellt
        secondary="#B994D6",    # Heidekraut
        accent="#E3AE62",       # Whisky
        foreground="#E7E9EF",
        background="#0F131B",
        surface="#161B26",
        panel="#212838",
        success="#8CCB7A",
        warning="#F0C66A",
        error="#F07C6C",
        dark=True,
    ),
    light=Theme(
        name="schottland-hell",
        primary="#1F57A0",
        secondary="#6B4790",
        accent="#8E5716",
        foreground="#1A1E28",
        background="#F4F3EF",
        surface="#E7E5DF",
        panel="#D7D3CA",
        success="#2E7A34",
        warning="#8A5F0C",
        error="#B4372C",
        dark=False,
    ),
    dark_description="Lange Nacht in den Highlands.",
    light_description="Nebel über dem Loch.",
    mascot=MASCOT,
)
