"""Lappland – Theme (dunkel & hell) mit einem Husky als Maskottchen.

Der Husky sitzt im Schnee, spitzt die Ohren und hechelt. Nachts tanzt das Nordlicht über ihm.
Im seltenen Spezialauftritt rutscht von oben ein grosser Haufen Schnee herab und begräbt ihn
vollständig. Nur seine blauen Augen schauen noch heraus und blinzeln verwirrt.
"""

from __future__ import annotations

import math

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="lappland",
    name="Lappland-Themes",
    description="Polarnacht, Nordlicht und Neuschnee – mit einem Husky.",
    icon="❆",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "G": "#6A727E", "g": "#3E444E",                  # Fell grau, dunkle Kappe/Ohrränder
    "W": "#F3F5F8", "w": "#C5CDD8",                  # weisse Maske/Brust, Schatten
    "P": "#E59AA6", "T": "#E8687E",                  # Ohr innen, Zunge
    "B": "#4FB2F2", "e": "#0E141A", "N": "#16191E",  # Iris, Pupille, Nase
    "s": "#DDE8F2", "S": "#AFC3D7",                  # Schneeboden, Schatten
    "X": "#F7FAFD", "x": "#C2D3E4",                  # Schneehaufen, Schatten
    "O": "#0D1218",                                  # Kontur
    "k": "#FFFFFF",                                  # Schneeflocke
    "a": "#5FE0A8", "A": "#9C7CF0",                  # Nordlicht grün / violett
    "Q": "#FFD34D", "L": "#FFE08A", "l": "#FFF6CF",  # Fragezeichen, Funkeln
    "Z": "#B9C9DA", "D": "#7FBCEB",                  # Schlaf-Zs, Tropfen
}
BODY = set("GgWwPTBeNXx")

Grid = list[list[str]]


def mirrored(left: list[str]) -> list[str]:
    """Linke Hälfte (12 Pixel) zu einer symmetrischen Figur (24 Pixel) spiegeln."""
    return [row + row[::-1] for row in left]


# Husky von vorn, sitzend: Spitzohren, graue Kappe, weisse Maske, blaue Augen
HUSKY = mirrored([
    "..gg........",   # 0  Ohrspitzen
    "..gGg.......",   # 1
    "..gPGg......",   # 2
    "..gPPGg.....",   # 3
    "..gPPGGggGGW",   # 4  Kappe mit weisser Blesse
    "..GGGGGGGGWW",   # 5
    "..GWWgGGGGWW",   # 6  helle Brauen-Punkte
    ".GWWWWgGGGWW",   # 7  dunkle Maske zwischen den Augen
    ".GWWWBegGGWW",   # 8  Augen mit Lidstrich
    ".GWWWWWgGWWW",   # 9
    "..GWWWWWWWWW",   # 10 Wangen
    "..GWWWWWWWWN",   # 11 Nase
    "...wWWWWWeWW",   # 12 Lächeln: Mundwinkel …
    "....wWWWWWee",   # 13 … und Mitte
    "...GGwWWWWWW",   # 14 Kinn/Brust
    "..GGGGWWWWWW",   # 15
    "..GGGGWWWwWW",   # 16 Vorderbeine
    "..GGGgWWWwWW",   # 17
    "..GGgwWWWwWW",   # 18 Pfoten
])
HUSKY_TOP = 1
EYES = [(5, 8), (17, 8)]          # linke Ecke der 2 Pixel breiten Augen (Sprite-Koordinaten)
MOUTH = (11, 14)                   # Mitte unter dem Lächeln
TAIL = [                           # buschige Schwanzspitze, wedelt rechts hinter dem Hinterteil hoch
    ".W.",
    "WWG",
    "GGG",
    ".GG",
]
TAIL_POS = (13, 21)
GROUND = [
    "..s.....s......s.....s..",
    "ssSssssssssSsssssssssSss",
    ".ssssSsssssssssssSsssss.",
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


EYE_SHAPES = {                    # (linkes Auge, rechtes Auge) – Pupillen zur Mitte
    "open": ("Be", "eB"),
    "left": ("eB", "eB"),
    "right": ("Be", "Be"),
    "closed": ("gg", "gg"),
}


def husky(eye: str = "open", tongue: bool = False, ear: str = "up", tail: int = 0) -> list[str]:
    """Husky. ``eye``: ``open``, ``left``/``right`` (Blick zur Seite), ``closed``, ``happy`` (^ ^)
    oder ``x``. ``ear``: ``up``, ``twitch`` (rechtes Ohr knickt) oder ``down`` (angelegt).
    ``tongue`` lässt ihn hecheln, ``tail`` wedelt den Schwanz."""
    s = [list(r) for r in HUSKY]
    if eye in EYE_SHAPES:
        for (x, y), shape in zip(EYES, EYE_SHAPES[eye]):
            s[y][x], s[y][x + 1] = shape
    elif eye == "happy":
        for x, y in EYES:
            s[y][x] = s[y][x + 1] = "W"
            s[y - 1][x] = s[y - 1][x + 1] = "e"
    elif eye == "x":
        for x, y in EYES:
            s[y][x], s[y][x + 1] = "e", "e"
            s[y - 1][x] = s[y + 1][x + 1] = "e"
    if ear in ("twitch", "down"):
        for y in range(0, 3):                       # rechte Ohrspitze knickt weg
            for x in range(18, 22):
                s[y][x] = "."
        s[3][20], s[3][19] = "g", "g"
    if ear == "down":
        for y in range(0, 3):
            for x in range(2, 6):
                s[y][x] = "."
        s[3][3], s[3][4] = "g", "g"
    if tongue:
        x, y = MOUTH
        s[y][x] = s[y][x + 1] = "T"
        s[y + 1][x] = s[y + 1][x + 1] = "T"
    sprite = ["".join(r) for r in s]
    return sprite if tail == 0 else _with_tail(sprite, tail)


def _with_tail(sprite: list[str], phase: int) -> list[str]:
    g = [list(r) for r in sprite]
    top, left = TAIL_POS
    top -= 2 * (phase % 2)         # Schwanz wedelt hoch und runter
    for dy, row in enumerate(TAIL):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < len(g) and left + dx < W:
                g[top + dy][left + dx] = c
    return ["".join(r) for r in g]


def scene(sprite: list[str] | None, effects: list[tuple[list[str], int, int]] = (),
          top: int = HUSKY_TOP, sky: list[tuple[list[str], int, int]] = (),
          snow: tuple[list[str], int] | None = None) -> str:
    """``sky`` liegt hinter allem (Nordlicht), ``snow`` (Sprite, Zeile) bekommt wie der Husky
    eine Kontur (sonst wäre weisser Schnee auf hellem Grund unsichtbar), ``effects`` liegt vorn."""
    g = blank()
    for fx, t, lft in sky:
        put(g, fx, t, lft)
    put(g, GROUND, GROUND_TOP, 0)
    if sprite is not None:
        put(g, sprite, top, 0)
    if snow is not None:
        put(g, snow[0], snow[1], 0)
    g = outline(g)
    for fx, t, lft in effects:
        put(g, fx, t, lft)
    return pixel_art(["".join(r) for r in g], PALETTE)


def snow_pile(height: int = 19) -> list[str]:
    """Schneehaufen (24 breit) als runde Kuppel mit ein paar Buckeln und Schatten rechts."""
    rows = []
    for y in range(height):
        dy = (height - y - 0.5) / height
        half = 12.2 * math.sqrt(max(0.0, 1 - dy * dy)) + (1 if y in (2, 3) else 0)
        row = ""
        for x in range(W):
            d = abs(x - 11.5)
            if d > half:
                row += "."
            elif d > half - 1.5 and x > 11 and y > 3 or y == height - 1:
                row += "x"
            else:
                row += "X"
        rows.append(row)
    return rows


def pile_eyes(eye: str = "open") -> list[str]:
    """Schneehaufen, aus dem nur die Augen des Huskys schauen (an ihrer gewohnten Stelle)."""
    pile = [list(r) for r in snow_pile()]
    if eye in EYE_SHAPES:
        offset = PILE_TOP - HUSKY_TOP
        for (x, y), shape in zip(EYES, EYE_SHAPES[eye]):
            if eye == "closed":
                shape = "xx"
            pile[y - offset][x], pile[y - offset][x + 1] = shape
    return ["".join(r) for r in pile]


PILE_TOP = 1
CLUMP = [
    "....XXXXX..XXXXXX.......",
    "..XXXXXXXXXXXXXXXXXXX...",
    ".XXXXXXXXXXXXXXXXXXXXXX.",
    "XXXXXXXXXXXXXXXXXXXXXXXX",
    "XXXXXXXxXXXXXXXXXXxXXXXX",
    ".XXxXXXXXXXXxXXXXXXXXXX.",
    "..XXXXX.XXXXXXXX.XXXXX..",
]
FLAKES = [(["k"], 0, 4), (["k"], 2, 19), (["k"], 5, 1), (["k"], 1, 12)]
SPLASH = [([".k.", "k.k"], 3, 0), (["k.k", ".k."], 2, 21), (["k"], 6, 0), (["k"], 5, 23)]
QUESTION = ["QQQ", "..Q", ".Q.", "...", ".Q."]
SPARK = [".l.", "lLl", ".l."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]


def aurora(phase: int) -> list[tuple[list[str], int, int]]:
    """Nordlicht als zwei sanft wogende Bänder hinter dem Husky."""
    green = "".join("a" if math.sin((x + phase * 2) / 3.0) > 0.1 and (x + phase) % 2 == 0 else "."
                    for x in range(W))
    violet = "".join("A" if math.sin((x - phase * 2) / 2.5) > 0.5 and (x + phase) % 3 == 0 else "."
                     for x in range(W))
    return [([green], 1, 0), ([violet], 0, 0)]


def flakes(phase: int) -> list[tuple[list[str], int, int]]:
    """Ein paar einzelne Schneeflocken, die langsam fallen (dezent)."""
    return [(f, (top + phase) % 18, left) for f, top, left in FLAKES[:2]]


# --------------------------------------------------------------------------- Zustände

_IDLE = husky()
IDLE = [scene(_IDLE), scene(_IDLE), scene(husky(eye="closed")), scene(_IDLE),
        scene(husky(ear="twitch")), scene(_IDLE), scene(husky(tongue=True)),
        scene(husky(tongue=True, tail=1)), scene(husky(tongue=True)), scene(_IDLE),
        scene(husky(eye="left")), scene(husky(eye="left")), scene(_IDLE),
        scene(husky(eye="right")), scene(_IDLE), scene(husky(eye="closed"))]

# Spezialauftritt: ein paar Flocken, Blick nach oben – und dann rutscht der ganze Haufen herab
AVALANCHE = [
    scene(husky(), effects=[(["k"], 1, 9)]),
    scene(husky(), effects=[(["k"], 3, 9), (["k"], 0, 15)]),
    scene(husky(ear="twitch"), snow=(CLUMP, -5)),
    scene(husky(), snow=(CLUMP, -2)),
    scene(husky(), snow=(CLUMP, 3)),
    scene(snow_pile(), top=PILE_TOP, effects=SPLASH),
    scene(pile_eyes("closed"), top=PILE_TOP, effects=SPLASH[2:]),
    scene(pile_eyes("closed"), top=PILE_TOP),
    scene(pile_eyes("open"), top=PILE_TOP),
    scene(pile_eyes("closed"), top=PILE_TOP),
    scene(pile_eyes("open"), top=PILE_TOP),
    scene(pile_eyes("left"), top=PILE_TOP),
    scene(pile_eyes("right"), top=PILE_TOP),
    scene(pile_eyes("open"), top=PILE_TOP, effects=[(QUESTION, 0, 20)]),
    scene(pile_eyes("closed"), top=PILE_TOP, effects=[(QUESTION, 0, 20)]),
    scene(pile_eyes("open"), top=PILE_TOP, effects=[(QUESTION, 0, 20)]),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(husky(tongue=True, tail=i, ear="twitch" if i % 4 == 3 else "up"),
                          top=HUSKY_TOP - (i % 2)) for i in range(8)],
        "success": [scene(husky(eye="happy", tongue=True, tail=i), top=HUSKY_TOP - (i % 2),
                          effects=[(SPARK, 1 + (i % 2), 20 - 2 * (i % 2))]) for i in range(3)],
        "error": [scene(husky(eye="x", ear="down"), effects=[(DROP, 1 + i, 20)]) for i in range(2)],
        "sleep": [scene(husky(eye="closed", ear="down"), sky=aurora(i),
                        effects=[(ZZZ, 3 - (i % 2), 19)] if i % 2 else [(Z_SMALL, 4, 20)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.2, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Moi!", "Wuff. Wohin geht die Fahrt?", "Ctrl+P – ich zieh den Schlitten.",
                 "Minus 25 Grad? Herrlich."],
        "working": ["Mush, mush!", "Hechel, hechel …", "Ich zieh, du wartest."],
        "success": ["Wuff!", "Angekommen!", "Das war ein guter Lauf."],
        "error": ["Wuu …", "Da ist was eingefroren.", "Falsche Spur."],
        "sleep": ["Zzz … unter dem Nordlicht.", "Polarnacht – noch fünf Minuten …"],
        "achievement": ['„{title}“ – Wuff, wuff!', 'Trophäe im Schlitten verstaut!',
                        'Ich heul vor Freude. Auuuu!', 'Schwanzwedeln auf Maximum.'],
    },
    special=Special(AVALANCHE, quip="… wer hat das Licht ausgemacht? Und wieso ist es so kalt?",
                    interval=0.4, repeats=1),
)

plugin.add_theme_family(
    "lappland",
    "Lappland",
    dark=Theme(
        name="lappland",
        primary="#6FE0B4",      # Nordlicht
        secondary="#A68CF0",    # Nordlicht violett
        accent="#9CD4F2",       # Eisblau
        foreground="#E8EFF6",
        background="#0A0F17",
        surface="#101824",
        panel="#182434",
        success="#7FD88E",
        warning="#F0C66A",
        error="#F07C6C",
        dark=True,
    ),
    light=Theme(
        name="lappland-hell",
        primary="#11795A",
        secondary="#5A43A8",
        accent="#1C6A96",
        foreground="#142030",
        background="#F5F8FB",
        surface="#E5EDF4",
        panel="#D2DEEA",
        success="#2C7A3A",
        warning="#8A5F0C",
        error="#B4372C",
        dark=False,
    ),
    dark_description="Polarnacht mit Nordlicht.",
    light_description="Pulverschnee in der Mittagssonne.",
    mascot=MASCOT,
)
