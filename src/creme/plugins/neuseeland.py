"""Neuseeland – Theme (dunkel & hell) mit einem Kiwi als Maskottchen.

Der Kiwi stochert zwischen Silberfarn und Gras. Im seltenen Spezialauftritt verwandelt er sich
in eine Kiwi-Frucht, die sich aufschneidet. Danach ist er wieder Vogel, als wäre nichts gewesen.
"""

from __future__ import annotations

import math

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="neuseeland",
    name="Neuseeland-Themes",
    description="Silberfarn, Pounamu-Grün und Pazifikblau – mit einem Kiwi.",
    icon="❧",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "B": "#8A6440", "d": "#5E4128", "b": "#B08A5E",  # Gefieder, Sprenkel, heller Bauch
    "e": "#0E0B08", "Y": "#E2CFA0",                  # Auge, Schnabel
    "F": "#C8A884",                                  # Füsse
    "S": "#6B4E2E", "s": "#9A7650",                  # Fruchtschale, Härchen
    "G": "#6DB33F", "g": "#A9D86E",                  # Fruchtfleisch aussen / innen
    "k": "#1A1A12", "c": "#F2EBC4",                  # Kerne, heller Kern
    "f": "#7FA88A", "m": "#3F7A4E",                  # Silberfarn hell / dunkel
    "R": "#4C3A2A", "r": "#36291E",                  # Waldboden
    "O": "#0C0A08",                                  # Kontur
    "v": "#D8DEE4", "w": "#AEB8C2",                  # Verwandlungs-Wölkchen
    "L": "#FFE08A", "y": "#FFF6CF",                  # Funkeln
    "Z": "#B9C9DA", "D": "#7FBCEB",                  # Schlaf-Zs, Tropfen
}
BODY = set("BdbeYFSsGgkc")

Grid = list[list[str]]

# Kiwi in Seitenansicht, Blick nach rechts, langer Schnabel nach unten
KIWI = [
    "......BBBBBBB...........",
    "....BBBBBBBBBBB.........",
    "...BBBBBdBBBBBBBB.......",
    "..BBBdBBBBBBdBBBBB......",
    "..BBBBBBBBBBBBBBeBB.....",
    ".BBBBBdBBBBBBBBBBBYY....",
    ".BBdBBBBBBdBBBBBBB.YY...",
    ".BBBBBBBBBBBBBBBB....Y..",
    ".bBBBBdBBBBBBdBBB....Y..",
    "..bBBBBBBBBBBBBB......Y.",
    "...bbBBBBBBBBBb.......Y.",
    ".....bbbbbbbbb..........",
    "........F...F...........",
    ".......FFF.FFFF.........",
]
KIWI_TOP = 5
EYE = (16, 4)
BEAK = [(18, 5), (19, 5), (19, 6), (20, 6), (21, 7), (21, 8), (22, 9), (22, 10)]
GROUND = [
    ".f.m.........m.f.....f..",
    "rRRRRRrRRRRRRRRRRRrRRRRr",
    ".RRRRRRRRRRRRRRRRRRRRRR.",
]
GROUND_TOP = 19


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


def kiwi(eye: str = "open", beak: str = "out", step: int = 0, breathe: bool = False) -> list[str]:
    """Kiwi-Sprite. ``beak``: ``out`` (nach vorn), ``down`` (stochert im Boden), ``short``
    (schrumpft bei der Verwandlung). ``step`` wechselt die Füsse beim Laufen."""
    s = [list(r) for r in KIWI]
    x, y = EYE
    if eye == "closed":
        s[y][x] = "d"
        s[y][x - 1] = "d"
    elif eye == "wide":
        s[y - 1][x] = "e"
        s[y][x - 1] = "e"
    elif eye == "x":
        s[y][x] = "B"
        s[y - 1][x - 1] = s[y - 1][x + 1] = s[y + 1][x - 1] = s[y + 1][x + 1] = "e"
    elif eye == "happy":
        s[y][x] = "B"
        s[y][x - 1] = s[y - 1][x] = s[y][x + 1] = "e"
    if beak != "out":
        for xx, yy in BEAK:
            s[yy][xx] = "."
        if beak == "down":           # Kopf geneigt: Schnabel steil in den Boden
            for yy, xx in ((5, 18), (6, 18), (7, 19), (8, 19), (9, 19), (10, 20), (11, 20), (12, 20),
                           (13, 21)):
                s[yy][xx] = "Y"
        elif beak == "short":
            s[5][18] = "Y"
    if step % 2:                     # Füsse im Schritt
        s[12] = list("..........F...F.........")
        s[13] = list(".........FFF.FFF........")
    if breathe:
        for yy in (6, 7, 8):
            s[yy][0] = "B"
    return ["".join(r) for r in s]


def fruit(cut: bool, face: bool = False) -> list[str]:
    """Kiwi-Frucht (18×16 Pixel): ganz (braun, haarig) oder aufgeschnitten (grün mit Kernen)."""
    w, h = 18, 16
    cx, cy, rx, ry = (w - 1) / 2, (h - 1) / 2, w / 2, h / 2
    seeds = {(round(cx + 0.5 * rx * math.cos(a)), round(cy + 0.5 * ry * math.sin(a)))
             for a in (i * math.pi / 7 for i in range(14))}
    rows = []
    for y in range(h):
        row = ""
        for x in range(w):
            r = math.hypot((x - cx) / rx, (y - cy) / ry)
            if r > 1:
                row += "."
            elif not cut:
                row += "s" if r > 0.93 and (x + y) % 2 else ("d" if (x * 3 + y * 5) % 11 == 0 else "S")
            elif r > 0.88:
                row += "S"
            elif (x, y) in seeds:
                row += "k"
            elif r > 0.62:
                row += "G"
            elif r > 0.3:
                row += "g"
            else:
                row += "c"
        rows.append(row)
    if face:                         # der Kiwi blinzelt aus der Frucht
        grid = [list(r) for r in rows]
        grid[6][7] = grid[6][10] = "e"          # Augen im hellen Kern
        grid[8][7] = grid[8][10] = "e"          # Lächeln
        grid[9][8] = grid[9][9] = "e"
        rows = ["".join(r) for r in grid]
    return rows


def scene(sprite: list[str] | None, top: int = KIWI_TOP, left: int = 0,
          effects: list[tuple[list[str], int, int]] = ()) -> str:
    g = blank()
    put(g, GROUND, GROUND_TOP, 0)
    if sprite is not None:
        put(g, sprite, top, left)
    g = outline(g)
    for sprite_fx, t, lft in effects:
        put(g, sprite_fx, t, lft)
    return pixel_art(["".join(r) for r in g], PALETTE)


SPARK = [".y.", "yLy", ".y."]
PUFF = [
    "...vv.vvv..vv...",
    ".vvvvvvvvvvvvvv.",
    "vvwvvvvwvvvvvwvv",
    "vvvvvvvvvvvvvvvv",
    ".vvwvvvvvvwvvvv.",
    "vvvvvvvvvvvvvvvv",
    "vvvvwvvvvvvvwvvv",
    ".vvvvvvvvvvvvvv.",
    "..vv.vvvvvv.vv..",
]
PUFF_SMALL = [".v.v.", "vvwvv", ".vvv.", "v.v.v"]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]
FRUIT_TOP, FRUIT_LEFT = 3, 3

# --------------------------------------------------------------------------- Zustände

_IDLE = kiwi()
_IN = kiwi(breathe=True)
_BLINK = kiwi(eye="closed")
_PECK = kiwi(beak="down")

IDLE = [scene(_IDLE), scene(_IN), scene(_IN), scene(_IDLE), scene(_BLINK), scene(_IDLE),
        scene(_PECK), scene(_IDLE), scene(_PECK), scene(_IDLE), scene(_IN), scene(_IN),
        scene(_IDLE), scene(_BLINK), scene(_IDLE), scene(_IDLE)]

# Spezialauftritt: Puff! Der Kiwi wird zur Frucht, die sich aufschneidet – und zurück
TRANSFORM = [
    scene(kiwi(), effects=[(["y"], 2, 17)]),      # ein Funke kündigt es an
    scene(kiwi(eye="wide"), effects=[(SPARK, 0, 15)]),
    scene(kiwi(eye="wide", beak="short"), effects=[(SPARK, 2, 1), (SPARK, 0, 20), (SPARK, 13, 19)]),
    scene(None, effects=[(PUFF, 7, 3), (PUFF_SMALL, 3, 17)]),
    scene(fruit(cut=False), FRUIT_TOP, FRUIT_LEFT, effects=[(PUFF_SMALL, 1, 18), (PUFF_SMALL, 16, 0)]),
    scene(fruit(cut=False), FRUIT_TOP, FRUIT_LEFT),
    scene(fruit(cut=False), FRUIT_TOP, FRUIT_LEFT, effects=[(["y"] * 18, 2, 11)]),
    scene(fruit(cut=True), FRUIT_TOP, FRUIT_LEFT, effects=[(SPARK, 1, 20)]),
    scene(fruit(cut=True), FRUIT_TOP, FRUIT_LEFT, effects=[(SPARK, 15, 0)]),
    scene(fruit(cut=True, face=True), FRUIT_TOP, FRUIT_LEFT),
    scene(fruit(cut=True, face=True), FRUIT_TOP, FRUIT_LEFT, effects=[(SPARK, 0, 19)]),
    scene(fruit(cut=True), FRUIT_TOP, FRUIT_LEFT),
    scene(None, effects=[(PUFF, 7, 3), (PUFF_SMALL, 2, 18)]),
    scene(kiwi(eye="happy"), effects=[(PUFF_SMALL, 1, 19)]),
    scene(kiwi(eye="happy")),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(kiwi(step=i, beak="down" if i % 4 == 3 else "out"), left=(i % 4) // 2)
                    for i in range(8)],
        "success": [scene(kiwi(eye="happy"), top=KIWI_TOP - (i % 2),
                          effects=[(SPARK, 1 + (i % 2), 19 - 2 * (i % 2))]) for i in range(3)],
        "error": [scene(kiwi(eye="x", beak="down"), effects=[(DROP, 1 + i, 20)]) for i in range(2)],
        "sleep": [scene(kiwi(eye="closed", breathe=i % 2 == 1),
                        effects=[(ZZZ, 1 - (i % 2), 18)] if i % 2 else [(Z_SMALL, 2, 19)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.2, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Kia ora!", "Sweet as.", "Ctrl+P – ich stochere schon mal.",
                 "Ich kann nicht fliegen, aber Befehle starten."],
        "working": ["Tapp, tapp, tapp …", "Ich grabe danach …", "Hang on, bro."],
        "success": ["Choice!", "Sweet as – erledigt.", "Good as gold."],
        "error": ["Yeah, nah.", "Hmm, da ist ein Wurm drin.", "Auē!"],
        "sleep": ["Zzz … Kiwis sind nachtaktiv, aber trotzdem …", "Nur kurz im Farn …"],
        "achievement": ['„{title}“ – Choice, bro!', 'Sweet as! Eine Trophäe!',
                        'Gold, wie ein Kiwi im Farn.', 'Ich würde fliegen vor Freude. Kann ich aber nicht.'],
    },
    special=Special(TRANSFORM, quip="Moment … bin ich etwa eine Frucht?!", interval=0.3, repeats=1),
)

plugin.add_theme_family(
    "neuseeland",
    "Neuseeland",
    dark=Theme(
        name="neuseeland",
        primary="#6CCB8F",      # Pounamu
        secondary="#7FB8E0",    # Pazifik
        accent="#C9DDCB",       # Silberfarn
        foreground="#E4EEE8",
        background="#0D1612",
        surface="#13201A",
        panel="#1B2D24",
        success="#8FD88A",
        warning="#F0C66A",
        error="#F07C6C",
        dark=True,
    ),
    light=Theme(
        name="neuseeland-hell",
        primary="#1E6E44",
        secondary="#20628F",
        accent="#4E6B55",
        foreground="#16241C",
        background="#F3F7F2",
        surface="#E4EDE5",
        panel="#D2E0D4",
        success="#2C7A3A",
        warning="#8A5F0C",
        error="#B4372C",
        dark=False,
    ),
    dark_description="Sternenklare Nacht im Farnwald.",
    light_description="Morgennebel über den Southern Alps.",
    mascot=MASCOT,
)
