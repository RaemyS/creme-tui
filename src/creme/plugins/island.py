"""Island – Theme (dunkel & hell) mit einem Papageitaucher (Puffin) als Maskottchen.

Der Puffin steht auf einem moosigen Lavafelsen. Im seltenen Spezialauftritt bricht unter ihm
ein Geysir aus und schleudert ihn aus dem Bild – zurück bleibt nur eine Feder.
"""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="island",
    name="Island-Themes",
    description="Nordlicht, Gletscherblau und Lava – mit einem Papageitaucher auf dem Felsen.",
    icon="ᐃ",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "K": "#1B1B22", "k": "#34343F",            # Gefieder schwarz / Flügel
    "W": "#F4F4F0", "w": "#C9CCD2",            # Gesicht & Bauch / Schatten
    "B": "#F0692A", "b": "#C23E28",            # Schnabel orange / rot
    "Y": "#F4C542", "g": "#8D929C",            # Schnabelwurzel gelb, graues Band
    "e": "#111114", "r": "#E0503C",            # Auge, roter Augenring
    "F": "#F28C3A",                            # Füsse
    "R": "#4B4B52", "S": "#6C6C74",            # Lavafels dunkel / hell
    "M": "#7DB462", "m": "#4F7F3E",            # Moos
    "O": "#0E0E12",                            # Kontur
    "f": "#B8C7D6", "t": "#7E92A8",            # Fische (Erfolg)
    "A": "#A8DDF5", "a": "#4FA3D6", "v": "#9FBCCF",  # Geysir-Wasser, Gischt/Dampf
    "q": "#8A8FA0",                            # Feder (mittelgrau: hell wie dunkel sichtbar)
    "L": "#FFE08A", "y": "#FFF6CF",            # Funkeln
    "Z": "#B9C9DA", "D": "#7FBCEB",            # Schlaf-Zs, Tropfen
}
BODY = set("KkWwBbYgerFAa")

Grid = list[list[str]]

# Puffin in Seitenansicht, Blick nach rechts (Rücken links schwarz, Bauch rechts weiss)
PUFFIN = [
    "........KKKKK...........",
    ".......KKKKKKK..........",
    "......KKWWWWWKK.........",
    "......KWWWWWWWYgBB......",
    ".....KKWWWreWWYgBBB.....",
    ".....KKWWWWWWWYgBBBB....",
    ".....KKwWWWWWWYgbBB.....",
    ".....KKKwWWWWWWYbb......",
    "....KKKKKwWWWW..........",
    "....KKKKKKKKKKK.........",
    "....KKkkKKWWWWWW........",
    "...KKkkkkKWWWWWWW.......",
    "...KKkkkkKWWWWWWW.......",
    "..KKKkkkkKWWWWWWW.......",
    "..KK.KkkKKwWWWWW........",
    ".....KKKKKwwWWW.........",
    "......KKKKwwww..........",
    ".......FF...FF..........",
    "......FFFF.FFFF.........",
]
PUFFIN_TOP = 1          # Zeile der Kopfoberkante in der Grundstellung
EYE = (11, 4)           # Spalte/Zeile des Auges im Sprite (Ring links davon)
ROCK = [
    "...mMMm.......Mm........",
    "..SRRRRSRRRRRRRRSRR.....",
    ".RRRRRRRRRRRSRRRRRRR....",
]
ROCK_TOP = 19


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


def puffin(eye: str = "open", wing: str = "rest", lift: int = 0, fish: bool = False,
           breathe: bool = False) -> list[str]:
    """Puffin-Sprite mit Varianten. ``lift`` verschiebt ihn nach oben (für den Geysir)."""
    s = [list(r) for r in PUFFIN]
    x, y = EYE
    if eye == "closed":              # Lid zu: kurzer Strich
        s[y][x - 1] = s[y][x] = s[y][x + 1] = "e"
    elif eye == "wide":              # erschrocken: Ring rundum
        s[y - 1][x] = "r"
        s[y][x + 1] = "r"
    elif eye == "x":
        s[y - 1][x - 1] = s[y - 1][x + 1] = s[y + 1][x - 1] = s[y + 1][x + 1] = "e"
        s[y][x - 1] = "W"
    elif eye == "happy":
        s[y][x], s[y][x - 1] = "W", "W"
        s[y - 1][x], s[y][x - 1], s[y][x + 1] = "e", "e", "e"
    if wing == "up":                 # Flügelschlag: Flügel ragt nach hinten oben
        for yy, xx in ((9, 2), (9, 3), (10, 1), (10, 2), (10, 3), (11, 0), (11, 1), (11, 2)):
            s[yy][xx] = "k"
    elif wing == "out":
        for yy, xx in ((12, 0), (12, 1), (12, 2), (13, 0), (13, 1)):
            s[yy][xx] = "k"
    if breathe:                      # Bauch wölbt sich einen Pixel
        for yy in (11, 12, 13):
            s[yy][17] = "W"
    if fish:                         # Sandaale im Schnabel (typisch Puffin)
        for yy, xx, c in ((7, 18, "f"), (8, 18, "f"), (9, 18, "t"), (7, 19, "t"), (8, 20, "f"),
                          (9, 20, "f"), (10, 20, "t")):
            s[yy][xx] = c
    return ["".join(r) for r in s]


def scene(sprite: list[str] | None, lift: int = 0, effects: list[tuple[list[str], int, int]] = (),
          before: list[tuple[list[str], int, int]] = ()) -> str:
    """Felsen + (optional) Puffin um ``lift`` Pixel angehoben + Effekte."""
    g = blank()
    put(g, ROCK, ROCK_TOP, 0)
    for sprite_fx, top, left in before:  # hinter dem Puffin (z.B. Geysir-Säule)
        put(g, sprite_fx, top, left)
    if sprite is not None:
        put(g, sprite, PUFFIN_TOP - lift, 0)
    g = outline(g)
    for sprite_fx, top, left in effects:
        put(g, sprite_fx, top, left)
    return pixel_art(["".join(r) for r in g], PALETTE)


SPARK = [".y.", "yLy", ".y."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]
FEATHER = ["..q", ".q.", "q.."]


def geyser(height: int, spray: bool = True) -> list[tuple[list[str], int, int]]:
    """Wassersäule aus dem Felsen (Spalten 7–12) mit Gischt oben."""
    if height <= 0:
        return []
    top = ROCK_TOP + 1 - height
    column = [("aAAAAa" if (i % 2) else "AAaaAA") for i in range(height)]
    fx = [(column, top, 7)]
    if spray:
        fx.append(([".a.A.a.", "a.A.A.a", ".A...A."], max(0, top - 2), 6))
    return fx


def steam(step: int) -> list[tuple[list[str], int, int]]:
    """Kleine Dampfwölkchen, die aus Felsritzen steigen."""
    return [(["v."] if step % 2 else [".v"], ROCK_TOP - 1 - (step % 3), 4),
            (["v"], ROCK_TOP - 2 - ((step + 1) % 3), 15)]


# --------------------------------------------------------------------------- Zustände

_IDLE = puffin()
_IN = puffin(breathe=True)
_BLINK = puffin(eye="closed")

IDLE = [scene(_IDLE), scene(_IDLE), scene(_IN), scene(_IN), scene(_IDLE), scene(_BLINK),
        scene(_IDLE), scene(_IN), scene(_IN), scene(_IDLE), scene(puffin(wing="out")),
        scene(_IDLE), scene(_IN), scene(_IDLE), scene(_IDLE), scene(_BLINK)]

# Spezialauftritt: es grollt, der Geysir bricht unter dem Puffin aus und schleudert ihn aus dem Bild
GEYSER = [
    scene(puffin(), effects=steam(0)),
    scene(puffin(eye="wide"), effects=steam(1)),
    scene(puffin(eye="wide", wing="out"), lift=1, before=geyser(2, spray=False), effects=steam(2)),
    scene(puffin(eye="wide", wing="up"), lift=4, before=geyser(5)),
    scene(puffin(eye="wide", wing="up"), lift=9, before=geyser(10)),
    scene(puffin(eye="x", wing="up"), lift=15, before=geyser(16)),
    scene(puffin(eye="x", wing="up"), lift=21, before=geyser(20)),
    scene(None, before=geyser(20)),
    scene(None, before=geyser(14)),
    scene(None, before=geyser(6, spray=False), effects=steam(0)),
    scene(None, effects=[*steam(1), (FEATHER, 0, 14)]),
    scene(None, effects=[*steam(2), (FEATHER, 5, 12)]),
    scene(None, effects=[(FEATHER, 10, 13)]),
    scene(None, effects=[(FEATHER, 15, 11)]),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(puffin(wing="up" if i % 2 else "out", eye="open"), lift=i % 2)
                    for i in range(6)],
        "success": [scene(puffin(eye="happy", fish=True), effects=[(SPARK, 1 + (i % 2), 18 - 2 * (i % 2))])
                    for i in range(3)],
        "error": [scene(puffin(eye="x"), effects=[(DROP, 2 + i, 18)]) for i in range(2)],
        "sleep": [scene(puffin(eye="closed", breathe=i % 2 == 1),
                        effects=[(ZZZ, 1 - (i % 2), 17)] if i % 2 else [(Z_SMALL, 2, 18)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.18, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Góðan daginn!", "Bereit. Ganz ruhig, wie ein Fjord.", "Ctrl+P – ich hör zu.",
                 "Þetta reddast – das wird schon."],
        "working": ["Flattern, flattern …", "Ich hole das aus dem Nordatlantik …", "Gleich da!"],
        "success": ["Fang des Tages!", "Erledigt – mit Fisch.", "Frábært!"],
        "error": ["Bei dem Wind? Nein.", "Das ist ins Meer gefallen.", "Ojojoj."],
        "sleep": ["Zzz … Mitternachtssonne …", "Nur kurz die Augen zu …"],
        "achievement": ['„{title}“ – Frábært!', 'Das ist mein Fang des Jahres!',
                        'Eine Trophäe! Þetta reddast.', 'Ich flatter vor Stolz.'],
    },
    special=Special(GEYSER, quip="Strokkur bricht aus – huiii!", interval=0.25, repeats=1),
)

plugin.add_theme_family(
    "island",
    "Island",
    dark=Theme(
        name="island",
        primary="#6FE3B0",      # Nordlicht
        secondary="#8EC9E8",    # Gletscher
        accent="#F08A3C",       # Puffin-Schnabel
        foreground="#E6EEF0",
        background="#0E1518",
        surface="#152027",
        panel="#1E2C35",
        success="#7FD8A0",
        warning="#F2C46D",
        error="#F07A6A",
        dark=True,
    ),
    light=Theme(
        name="island-hell",
        primary="#1F7A5C",
        secondary="#2D6E99",
        accent="#B5521A",
        foreground="#1C2A30",
        background="#F2F6F7",
        surface="#E4ECEF",
        panel="#D3DFE4",
        success="#2F7D4A",
        warning="#8F6410",
        error="#B83A2E",
        dark=False,
    ),
    dark_description="Polarnacht mit Nordlicht.",
    light_description="Mitternachtssonne über dem Gletscher.",
    mascot=MASCOT,
)
