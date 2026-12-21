"""Faultier – Standard-Theme von cremetui (dunkel & hell) mit animiertem Pixel-Art-Maskottchen.

Das Faultier ist ein 24×22-Pixel-Sprite, gerendert mit Halbblock-Zeichen (2 Pixel pro Zelle,
also 24×11 Zellen). Jeder Animations-Frame ist eine kleine Abwandlung des Grund-Sprites.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="faultier",
    name="Sloth themes",
    description="Moss green, fur brown and cream – with a very relaxed mascot.",
    icon="❦",
    version="2.0.0",
    core="2.0.0",
    translations=Path(__file__).parent / "locales" / "faultier",
)

# --------------------------------------------------------------------------- Sprite

PALETTE = {
    "b": "#8E6741", "B": "#5E4129", "k": "#4A321F",  # Ast hell/dunkel, Astknoten
    "L": "#8CC772", "l": "#5C9A4C",            # Blätter
    "F": "#A8825C", "f": "#7A5A3E",            # Fell / Fellkappe & Schatten
    "c": "#C4A27A",                            # heller Bauch
    "C": "#F2E4C8",                            # Gesicht (Creme)
    "E": "#6A4834", "e": "#140D0A", "W": "#FFFFFF",  # Augenstreifen, Pupille, Glanz
    "N": "#2E1F17", "M": "#6B4334", "P": "#E9A49A",  # Nase, Mund, Wangen
    "K": "#E6D8BC",                            # Krallen
    "O": "#2A1D14",                            # Kontur
    "Y": "#FFD86B", "y": "#FFF1B8",            # Funkeln
    "Z": "#B9C9DA", "D": "#7FBCEB",            # Schlaf-Zs, Schweisstropfen
    "G": "#8FC7CF", "g": "#D8F1C4", "T": "#3FA34D",  # Mojito: Glas, Drink, Minze
    "Q": "#B5DE52", "S": "#E8524A", "o": "#FFFFFF",  # Limette, Strohhalm, Bläschen/Eis
}

# Linke Hälfte (12 Pixel), wird gespiegelt → symmetrischer 24-Pixel-Körper.
_LEFT = [
    "............",  # 0  Luft für die erhobene Hand
    "............",  # 1
    "............",  # 2  Fäuste auf dem Ast
    "bbbbbbbbbbbb",  # 3  Ast
    "BBBBBBBBBBBB",  # 4
    ".....FF.....",  # 5  Arme
    ".....FF.ffff",  # 6  Kopf: Fellkappe
    "....FFffffff",  # 7
    "....FfCCCfff",  # 8
    "...FCCCCCCff",  # 9
    "...FCEECCCCf",  # 10 Augenstreifen
    "...EEeeECCCC",  # 11 Augen
    "...EEeeECCCC",  # 12
    "...FEEECCCCN",  # 13 Nase
    "...FCPCCCMCC",  # 14 Wangen, Mundwinkel
    "....FCCCCCMM",  # 15 Lächeln
    "....FFCCCCCC",  # 16
    ".....FFFFFFF",  # 17 Hals
    "....fFFFcccc",  # 18 Körper mit hellem Bauch
    "....fFFFFccc",  # 19
    ".....fFfFFcc",  # 20 zotteliger Rand
    "......K.K...",  # 21 Krallen der Füsse
]
BODY = set("FfcCEeWNMPK")
EYES = {"left": (5, 6), "right": (17, 18)}  # Pupillen-Spalten, Zeilen 11–12
LEAVES = [(5, 1, "l"), (6, 0, "L"), (6, 1, "l"), (7, 1, "L"), (7, 2, "L"), (8, 1, "l"), (9, 0, "L"),
          (9, 1, "l"), (10, 1, "L"), (10, 2, "L"), (11, 1, "l"), (12, 0, "L"),
          (2, 9, "L"), (1, 9, "l"), (1, 10, "L"), (2, 14, "l"), (3, 15, "k"), (3, 16, "k"), (4, 2, "k")]

Grid = list[list[str]]


def base() -> Grid:
    g = [list(row + row[::-1]) for row in _LEFT]
    for y, x, c in LEAVES:
        g[y][x] = c
    hands(g)
    return g


def hands(g: Grid, left_up: bool = False, right_up: bool = False) -> None:
    for (x0, x1, x2), up in (((4, 5, 6), left_up), ((17, 18, 19), right_up)):
        arm = (5, 6) if x0 == 4 else (17, 18)
        for y in (0, 1, 2):
            for x in (x0, x1, x2):
                g[y][x] = "."
        if up:  # Hand greift nach oben, der Arm kreuzt den Ast
            for y in (1, 2, 3, 4):
                for x in arm:
                    g[y][x] = "F"
            g[0][x0], g[0][x2] = "K", "K"
            g[0][x1] = "F"
        else:  # Faust auf dem Ast, Krallen hängen vorne herunter
            for x in (x0, x1, x2):
                g[2][x] = "F"
            g[3][x0] = g[3][x2] = "K"
            g[3][x1] = "f"


def eyes(g: Grid, mode: str) -> None:
    for (a, b) in EYES.values():
        for y in (11, 12):
            g[y][a] = g[y][b] = "E"
        if mode == "open":
            g[11][a], g[11][b], g[12][a], g[12][b] = "W", "e", "e", "e"
        elif mode == "up":  # konzentrierter Blick nach oben
            g[10][a], g[10][b], g[11][a], g[11][b] = "W", "e", "e", "e"
        elif mode == "side":  # Blick zur Seite
            g[11][b], g[11][b + 1], g[12][b], g[12][b + 1] = "W", "e", "e", "e"
        elif mode == "closed":
            g[12][a - 1] = g[12][a] = g[12][b] = "e"
        elif mode == "happy":  # ^ ^
            g[11][a] = g[11][b] = "e"
            g[12][a - 1] = g[12][b + 1] = "e"
        elif mode == "x":
            for y in (10, 11, 12):
                for x in (a - 1, a, b):
                    g[y][x] = "E"
            for y, x in ((10, a - 1), (10, b), (11, a), (12, a - 1), (12, b)):
                g[y][x] = "e"


def mouth(g: Grid, mode: str) -> None:
    for x in range(9, 15):
        for y in (14, 15):
            if g[y][x] == "M":
                g[y][x] = "C"
    if mode == "smile":
        g[14][9] = g[14][14] = "M"
        for x in range(10, 14):
            g[15][x] = "M"
    elif mode == "grin":  # breites, offenes Lächeln
        g[14][9] = g[14][14] = "M"
        for x in range(10, 14):
            g[14][x] = "M"
            g[15][x] = "P" if x in (11, 12) else "M"
    elif mode == "o":
        g[15][11] = g[15][12] = "M"
    elif mode == "wavy":
        for x, y in ((9, 15), (10, 14), (11, 15), (12, 14), (13, 15), (14, 14)):
            g[y][x] = "M"


def breathe(g: Grid) -> None:
    """Einatmen: Körper wird seitlich einen Pixel breiter."""
    for y in (19, 20):
        g[y][3] = g[y][20] = "f"


def outline(g: Grid) -> Grid:
    h, w = len(g), len(g[0])
    out = [row[:] for row in g]
    for y in range(h):
        for x in range(w):
            if g[y][x] != ".":
                continue
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and g[yy][xx] in BODY:
                    out[y][x] = "O"
                    break
    return out


def put(g: Grid, sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < len(g) and 0 <= left + dx < len(g[0]):
                g[top + dy][left + dx] = c


SPARK = [".y.", "yYy", ".y."]
SPARK_SMALL = ["Y"]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DWD", "DDD", ".D."]


def frame(*steps: Callable[[Grid], None], after: Callable[[Grid], None] | None = None) -> str:
    g = base()
    eyes(g, "open")
    mouth(g, "smile")
    for step in steps:
        step(g)
    g = outline(g)
    if after:  # Effekte ohne Kontur (Funkeln, Zs, Tropfen)
        after(g)
    return pixel_art(["".join(r) for r in g], PALETTE)


def _e(mode: str) -> Callable[[Grid], None]:
    return lambda g: eyes(g, mode)


def _m(mode: str) -> Callable[[Grid], None]:
    return lambda g: mouth(g, mode)


def _hands(left: bool, right: bool) -> Callable[[Grid], None]:
    return lambda g: hands(g, left, right)


def _fx(*items: tuple[list[str], int, int]) -> Callable[[Grid], None]:
    def apply(g: Grid) -> None:
        for sprite, top, left in items:
            put(g, sprite, top, left)
    return apply


# --------------------------------------------------------------------------- Animationen

_IDLE = frame()
_IDLE_IN = frame(breathe)
_BLINK = frame(_e("closed"))
_GLANCE = frame(_e("side"))
_GLANCE_IN = frame(_e("side"), breathe)

# --------------------------------------------------------------------------- Spezialauftritt

STRAW = [(13, 15), (14, 15), (15, 15), (16, 15), (17, 14), (18, 14), (19, 13), (20, 13), (21, 12), (22, 11), (22, 12)]


def mojito(level: int, bubble: int | None = None) -> Callable[[Grid], None]:
    """Hohes Mojito-Glas rechts neben dem Kopf, Strohhalm zum Mund. ``level`` 0 = voll."""
    def apply(g: Grid) -> None:
        top, bottom = 12, 20
        for y in range(top, bottom + 1):
            g[y][21] = g[y][23] = "G"
            g[y][22] = "g" if y >= top + 1 + level else "."
        g[bottom][22] = "G"
        if level < 4:
            g[top + 2 + level][22] = "T"            # Minzblatt im Drink
        if level < 2:
            g[top + 5][22] = "o"                    # Eiswürfel
        if bubble is not None and top + 1 + level <= bubble <= bottom - 1:
            g[bubble][22] = "o"
        g[top - 1][23] = "Q"                        # Limettenscheibe am Rand
        g[top - 1][22] = "T"
        for x, y in STRAW:
            g[y][x] = "S"
    return apply


def _sip(i: int) -> str:
    level = min(i // 2, 5)
    if i >= 10:  # „Ahh“ – leer und zufrieden
        return frame(_e("happy"), _m("grin"), after=_combine(mojito(6), _fx((SPARK, 6, 0))))
    return frame(_e("closed" if i % 4 < 3 else "happy"), _m("o"), breathe if i % 2 else (lambda g: None),
                 after=mojito(level, bubble=19 - (i % 4) * 2))


def _combine(*fns: Callable[[Grid], None]) -> Callable[[Grid], None]:
    def apply(g: Grid) -> None:
        for fn in fns:
            fn(g)
    return apply


MOJITO = [_sip(i) for i in range(12)]

MASCOT = Mascot(
    frames={
        # ruhig atmen, ab und zu blinzeln und zur Seite schauen
        "idle": [_IDLE, _IDLE, _IDLE_IN, _IDLE_IN, _IDLE, _BLINK, _IDLE, _IDLE_IN,
                 _IDLE_IN, _IDLE, _IDLE, _GLANCE, _GLANCE_IN, _IDLE_IN, _IDLE, _BLINK],
        # Hand über Hand: abwechselnd nach oben greifen, Blick nach oben
        "working": [frame(_e("up"), _hands(True, False)), frame(_e("up"), _hands(True, False), breathe),
                    frame(_e("up"), breathe), frame(_e("up"), _hands(False, True)),
                    frame(_e("up"), _hands(False, True), breathe), frame(_e("up"))],
        # strahlen + funkeln
        "success": [
            frame(_e("happy"), _m("grin"), after=_fx((SPARK, 7, 0), (SPARK_SMALL, 17, 22))),
            frame(_e("happy"), _m("grin"), breathe, after=_fx((SPARK_SMALL, 8, 1), (SPARK, 15, 21))),
            frame(_e("happy"), _m("grin"), after=_fx((SPARK, 17, 0), (SPARK_SMALL, 7, 22))),
        ],
        # k.o. mit Schweisstropfen
        "error": [frame(_e("x"), _m("wavy"), after=_fx((DROP, 7, 20))),
                  frame(_e("x"), _m("wavy"), after=_fx((DROP, 9, 20)))],
        # schlafen, Zs steigen auf
        "sleep": [frame(_e("closed"), _m("o"), after=_fx((Z_SMALL, 16, 21))),
                  frame(_e("closed"), _m("o"), breathe, after=_fx((ZZZ, 13, 20))),
                  frame(_e("closed"), _m("o"), breathe, after=_fx((ZZZ, 9, 20), (Z_SMALL, 16, 21))),
                  frame(_e("closed"), _m("o"), after=_fx((ZZZ, 5, 20), (ZZZ, 13, 20)))],
    },
    interval={"idle": 0.6, "working": 0.45, "success": 0.35, "error": 0.6, "sleep": 1.1},
    quips={
        "idle": ["Ready. Totally relaxed.", "What will it be?", "Ctrl+P – I'm listening.",
                 "Slow is a speed, too."],
        "working": ["I'm on it already…", "Leisurely, but thorough.", "Branch by branch…"],
        "success": ["All done!", "Made it – time for a nap.", "It works. Slowly, but it works."],
        "error": ["Ouch. Details in the output.", "That nearly knocked me off my branch.",
                  "Whoops – see the output."],
        "sleep": ["zzz…", "Just closing my eyes for a moment…"],
        "achievement": ["“{title}” … wow. Slowly impressed.", "A trophy! Time for a nap.",
                        "I'll clap … soon … veeery soon.", "Well deserved. Without any rush."],
    },
    # selten: genüsslich einen Mojito schlürfen
    special=Special(MOJITO, quip="Ahh … a mojito. Veeery slowly.", interval=0.45, repeats=1),
    # nur mit eingeschalteten KI-Funktionen: Sprüche passend zum Lauf (feste quips bleiben Fallback)
    persona=("You are a cosy sloth hanging from a branch in the terminal. You are friendly, deeply relaxed and a "
             "little sleepy, never hectic, never cynical. You like to stretch words (“veeery”), and you like naps, "
             "leaves and mojitos. When there are errors you comfort calmly, when there are successes you are "
             "slowly delighted."),
)

# --------------------------------------------------------------------------- Themes

plugin.add_theme_family(
    "faultier",
    "Sloth",
    dark=Theme(
        name="faultier",        # Name bleibt stabil (gespeicherte Theme-Wahl)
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
    light=Theme(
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
    dark_description="Forest night with moss and cream.",
    light_description="Sunny morning on the branch – high contrast.",
    mascot=MASCOT,
)
