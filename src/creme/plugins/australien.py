"""Australien – Theme (dunkel & hell) mit einem Känguru als Maskottchen.

Das Känguru steht im roten Outback zwischen Spinifex-Büscheln. Im seltenen Spezialauftritt
taucht ein kleiner Nazi auf. Das Känguru zieht Boxhandschuhe an und boxt ihn aus dem Bild.
"""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="australien",
    name="Australien-Themes",
    description="Rotes Outback, Eukalyptus und Wattle-Gold – mit einem Känguru.",
    icon="⁂",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "B": "#B8642F", "b": "#E3B27E", "d": "#7A3E1C",  # Fell, Bauch, dunkle Partien (Ohren, Lid)
    "e": "#140C08", "N": "#2A1810",                  # Auge, Nase
    "P": "#6B3518",                                  # Pfoten
    "G": "#D9262C", "g": "#F07A6E", "c": "#F4EEE6",  # Boxhandschuh, Glanz, Bündchen
    "n": "#3A3026", "h": "#E8C2A0",                  # Nazi: Haare, Haut
    "u": "#7A5A2E", "a": "#B3161F",                  # Braunhemd, Armbinde
    "p": "#4A4A50", "k": "#16161A",                  # Hose, Stiefel
    "R": "#B8471F", "r": "#8E3416",                  # roter Outback-Boden
    "s": "#C9A43A",                                  # Spinifex
    "O": "#0E0A08",                                  # Kontur
    "L": "#FFD23F", "y": "#FFF3B0",                  # Funkeln / Treffer
    "Z": "#C9B8A8", "D": "#7FBCEB",                  # Schlaf-Zs, Tropfen
}
BODY = set("BbdeNPGgcnhuapk")

Grid = list[list[str]]

# Känguru in Seitenansicht, Blick nach rechts: schmaler Kopf mit langer Schnauze, spitze Ohren,
# nach vorn geneigter Oberkörper mit kurzen Ärmchen, mächtige Keule, langer Fuss, dicker Schwanz
ROO = [
    "..............d.d.......",
    "..............dBdB......",
    "...............dBdB.....",
    "...............BBBBB....",
    "..............BBBeBBBB..",
    "..............BBBBBBBBN.",
    ".............BBBBBBbbb..",
    ".............BBBbb......",
    "............BBBBbb......",
    "...........BBBBBbbB.....",
    "..........BBBBBBbb.P....",
    ".........BBBBBBBbbb.....",
    "........BBBBBBBBBbb.....",
    "......BBBBBBBBBBBbb.....",
    "....BBBBBBBBBBBBBB......",
    "..BBBBBB...BBBBBB.......",
    "BBBB........BBBBBBBBBB..",
]
ROO_TOP = 2             # Platz nach oben fürs Hüpfen
EYE = (17, 4)
ARM = [(18, 9), (19, 10)]  # Arm samt Pfote (wird bei Handschuhen ersetzt)
GROUND = [
    ".s........ss.......s....",
    "rRRRRrRRRRRRRRRrRRRRRRRr",
    ".RRRRRRRRRRRRRRRRRRRRRR.",
]
GROUND_TOP = 19

GLOVE = ["GGg", "GGG", "cc."]           # Boxhandschuh mit Glanz und weissem Bündchen
NAZI = [".nn.", ".hh.", "uuuu", "auuu", "uuuu", ".pp.", ".pp.", ".kk."]
NAZI_TILT = ["nn..", ".hh.", ".uuu", "uauu", "uuuu", "..pp", "..pp", "...k"]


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


def roo(eye: str = "open", gloves: str = "none", joey: bool = False, ears: str = "up") -> list[str]:
    """Känguru-Sprite mit Varianten.

    ``gloves``: ``none`` (Pfote), ``on`` (Handschuh hängt), ``guard`` (Deckung vor dem Kinn),
    ``jab`` (Arm nach vorn gestreckt).
    """
    s = [list(r) for r in ROO]
    x, y = EYE
    if eye == "closed":
        s[y][x - 1] = s[y][x] = s[y][x + 1] = "d"
    elif eye == "angry":             # schräge Braue
        s[y - 1][x - 1] = "d"
        s[y - 1][x] = "d"
    elif eye == "x":
        s[y][x] = "B"
        s[y - 1][x - 1] = s[y - 1][x + 1] = s[y + 1][x - 1] = s[y + 1][x + 1] = "e"
    elif eye == "happy":             # ^
        s[y][x] = "B"
        s[y][x - 1] = s[y - 1][x] = s[y][x + 1] = "e"
    if ears == "flat":               # Ohren angelegt (müde, erschrocken)
        for yy in (0, 1, 2):
            for xx in range(14, 20):
                s[yy][xx] = "."
        s[3][14] = s[3][13] = "B"
        s[2][12] = s[2][13] = "d"
    if joey:                         # Junges schaut aus dem Beutel
        for yy, xx, c in ((10, 16, "d"), (11, 16, "B"), (11, 17, "e"), (11, 18, "N"), (12, 15, "d"),
                          (12, 16, "d"), (12, 17, "d"), (12, 18, "d")):
            s[yy][xx] = c
    if gloves != "none":
        for xx, yy in ARM:
            s[yy][xx] = "."
        if gloves == "on":
            put_list(s, GLOVE, 10, 18)
        elif gloves == "guard":
            put_list(s, GLOVE, 7, 18)
        elif gloves == "jab":
            for xx in range(18, 21):
                s[9][xx] = "B"
            put_list(s, GLOVE, 8, 21)
        # zweiter Handschuh (hinterer Arm) vor der Brust
        put_list(s, GLOVE, 10, 13)
    return ["".join(r) for r in s]


def put_list(s: list[list[str]], sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < len(s) and 0 <= left + dx < W:
                s[top + dy][left + dx] = c


def scene(sprite: list[str] | None, lift: int = 0,
          extra: list[tuple[list[str], int, int]] = (),
          effects: list[tuple[list[str], int, int]] = ()) -> str:
    """Boden + Känguru (um ``lift`` angehoben) + weitere Figuren (mit Kontur) + Effekte."""
    g = blank()
    put(g, GROUND, GROUND_TOP, 0)
    if sprite is not None:
        put(g, sprite, ROO_TOP - lift, 0)
    for sprite_fx, top, left in extra:
        put(g, sprite_fx, top, left)
    g = outline(g)
    for sprite_fx, top, left in effects:
        put(g, sprite_fx, top, left)
    return pixel_art(["".join(r) for r in g], PALETTE)


SPARK = [".y.", "yLy", ".y."]
POW = ["L.y.L", ".LyL.", "yyLyy", ".LyL.", "L.y.L"]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]
NAZI_TOP = 11  # steht mit den Stiefeln auf dem Boden

# --------------------------------------------------------------------------- Zustände

_IDLE = roo()
_BLINK = roo(eye="closed")
_LOOK = roo(ears="flat")

IDLE = [scene(_IDLE), scene(_IDLE), scene(_IDLE), scene(_BLINK), scene(_IDLE), scene(_IDLE),
        scene(_IDLE, lift=1), scene(_IDLE), scene(_IDLE), scene(_BLINK), scene(_IDLE),
        scene(_LOOK), scene(_LOOK), scene(_IDLE), scene(_IDLE), scene(_IDLE)]

# Spezialauftritt: Ein Nazi marschiert herein, das Känguru zieht Boxhandschuhe an und boxt ihn weg
BOXING = [
    scene(roo(), extra=[(NAZI, NAZI_TOP, 23)]),
    scene(roo(eye="angry"), extra=[(NAZI, NAZI_TOP, 21)]),
    scene(roo(eye="angry"), extra=[(NAZI, NAZI_TOP, 20)]),
    scene(roo(eye="angry", gloves="on"), extra=[(NAZI, NAZI_TOP, 20)],
          effects=[(SPARK, 9, 11), (SPARK, 15, 16)]),
    scene(roo(eye="angry", gloves="guard"), extra=[(NAZI, NAZI_TOP, 20)]),
    scene(roo(eye="angry", gloves="guard"), lift=1, extra=[(NAZI, NAZI_TOP, 20)]),
    scene(roo(eye="angry", gloves="jab"), extra=[(NAZI_TILT, NAZI_TOP, 21)], effects=[(POW, 8, 19)]),
    scene(roo(eye="angry", gloves="jab"), extra=[(NAZI_TILT, 5, 22)], effects=[(SPARK, 11, 20)]),
    scene(roo(eye="happy", gloves="guard"), extra=[(NAZI_TILT, 0, 23)]),
    scene(roo(eye="happy", gloves="guard"), lift=2, effects=[(SPARK, 0, 21)]),
    scene(roo(eye="happy", gloves="guard")),
    scene(roo(eye="happy", gloves="guard"), lift=2, effects=[(SPARK, 1, 19)]),
    scene(roo(eye="happy", gloves="on")),
    scene(roo(eye="happy", gloves="on")),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(roo(ears="flat" if i % 2 else "up"), lift=(0, 1, 2, 1)[i % 4])
                    for i in range(8)],
        "success": [scene(roo(eye="happy", joey=True), effects=[(SPARK, 2 + (i % 2), 20 - 2 * (i % 2))])
                    for i in range(3)],
        "error": [scene(roo(eye="x", ears="flat"), effects=[(DROP, 2 + i, 20)]) for i in range(2)],
        "sleep": [scene(roo(eye="closed", ears="flat"),
                        effects=[(ZZZ, 1 - (i % 2), 18)] if i % 2 else [(Z_SMALL, 2, 19)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.15, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["G'day, mate!", "No worries.", "Ctrl+P – ich bin ganz Ohr. Zwei sogar.",
                 "Hier draussen ist es ruhig."],
        "working": ["Hop, hop, hop …", "Quer durchs Outback …", "She'll be right!"],
        "success": ["Ripper! Erledigt.", "Bonzer!", "Sogar der Kleine im Beutel freut sich."],
        "error": ["Strewth! Das ging schief.", "Fair dinkum – ein Fehler.", "Autsch, Kaktus."],
        "sleep": ["Zzz … unter dem Eukalyptus …", "Siesta im Schatten …"],
        "achievement": ['„{title}“ – ein echter Ripper!', 'Ab in den Beutel damit!',
                        'Strewth, eine Trophäe! Hop!', 'Das gibt einen Extrasprung.'],
    },
    special=Special(BOXING, quip="Nazis? Wegboxen!", interval=0.3, repeats=1),
)

plugin.add_theme_family(
    "australien",
    "Australien",
    dark=Theme(
        name="australien",
        primary="#E8873A",      # Ocker
        secondary="#8DBF9A",    # Eukalyptus
        accent="#F2C230",       # Wattle-Gold
        foreground="#F3E6D8",
        background="#1A120E",
        surface="#241914",
        panel="#33231B",
        success="#8FD18A",
        warning="#F2C230",
        error="#F0705A",
        dark=True,
    ),
    light=Theme(
        name="australien-hell",
        primary="#A4470F",
        secondary="#3E7A55",
        accent="#8A6400",
        foreground="#2A1A12",
        background="#FBF4EA",
        surface="#F2E6D6",
        panel="#E6D5BF",
        success="#2F7D3A",
        warning="#8F5A00",
        error="#B8301E",
        dark=False,
    ),
    dark_description="Sternenhimmel über dem Outback.",
    light_description="Mittagssonne am Uluru.",
    mascot=MASCOT,
)
