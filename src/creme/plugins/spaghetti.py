"""Spaghettimonster – Theme (dunkel & hell) mit dem Fliegenden Spaghettimonster als Maskottchen.

Das Monster wird prozedural aus Formen aufgebaut (Nudelknäuel, zwei Fleischbällchen,
Stielaugen, Nudelärmchen). So kann jeder Frame die Ärmchen anders schwingen lassen.
Sein seltener Spezialauftritt: Piratenmodus mit Dreispitz, Augenklappe, Hakenhand und
Holzbein – dann heisst es nur noch „Arrr!“. Piraten sind schliesslich heilig.
"""

from __future__ import annotations

import math

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="spaghetti",
    name="Spaghettimonster-Themes",
    description="Pasta-Gelb, Tomatenrot und Basilikum – mit dem Fliegenden Spaghettimonster.",
    icon="∿",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "N": "#F2C94C", "n": "#C99A2E",            # Nudeln hell / Schatten
    "M": "#8E4A2A", "m": "#C2703F",            # Fleischbällchen / Glanz
    "W": "#FFFFFF", "e": "#1B1410",            # Augapfel / Pupille
    "K": "#5A2E14",                            # Mund
    "O": "#3B2614",                            # Kontur
    "H": "#23232B", "h": "#E3B341", "X": "#EDEDED",  # Piratenhut, Goldkante, Totenkopf
    "P": "#121214", "s": "#9A9AA8",            # Augenklappe, Band
    "J": "#C9CED8", "j": "#7E8494",            # Hakenhand
    "L": "#A8743F", "l": "#6E4A28",            # Holzbein
    "Y": "#FFD86B", "y": "#FFF1B8",            # Funkeln
    "Z": "#B9C9DA", "D": "#7FBCEB", "R": "#D8452F",  # Schlaf-Zs, Tropfen, Tomatensauce
}
BODY = set("NnMmWeKHhXPsJjLl")

Grid = list[list[str]]


def blank() -> Grid:
    return [["."] * W for _ in range(H)]


def dot(g: Grid, x: float, y: float, c: str) -> None:
    xi, yi = round(x), round(y)
    if 0 <= xi < W and 0 <= yi < H:
        g[yi][xi] = c


def put(g: Grid, sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != ".":
                dot(g, left + dx, top + dy, c)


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


# --------------------------------------------------------------------------- Teile

def noodle_ball(g: Grid, top: float) -> None:
    """Nudelknäuel als Ellipse mit gewellter Nudel-Textur."""
    cx, cy, rx, ry = 11.5, top + 4.0, 8.6, 4.3
    for y in range(H):
        for x in range(W):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                wave = (x + 2 * math.sin(y * 1.3)) % 4
                g[y][x] = "n" if wave < 1 else "N"


MEATBALL = [".MMM.", "MmmMM", "MmMMM", "MMMMM", ".MMM."]


def meatballs(g: Grid, top: int) -> None:
    """Zwei Fleischbällchen, die oben aus dem Knäuel ragen (mit Kontur zum Knäuel)."""
    for left in (5, 14):
        for dy, row in enumerate(MEATBALL):
            for dx, c in enumerate(row):
                if c != ".":
                    dot(g, left + dx, top + dy, c)
        # dunkle Fuge unten, damit sich die Bällchen vom Knäuel abheben
        for dx in range(1, 4):
            dot(g, left + dx, top + 5, "O")


def stalk(g: Grid, x0: float, y0: float, x1: float, y1: float) -> None:
    steps = 8
    for i in range(steps + 1):
        t = i / steps
        bend = math.sin(t * math.pi) * (0.8 if x1 < x0 else -0.8)
        dot(g, x0 + (x1 - x0) * t + bend, y0 + (y1 - y0) * t, "N")


EYE = {
    "open": ["WWW", "WeW", "WWW"],
    "left": ["WWW", "eWW", "WWW"],
    "right": ["WWW", "WWe", "WWW"],
    "up": ["WeW", "WWW", "WWW"],
    "closed": ["NNN", "NNN", "eee"],
    "happy": ["NeN", "eNe", "NNN"],
    "x": ["eWe", "WeW", "eWe"],
    "patch": ["sPPPs", ".PPP.", "..P.."],
}

MOUTH = {
    "smile": ["K....K", ".KKKK."],
    "grin": ["KKKKKK", ".KKKK."],
    "o": [".KK.", ".KK."],
    "wavy": [".K..K.", "K.KK.K"],
    "flat": ["", ".KKKK."],
}

HAT = [  # Dreispitz mit Totenkopf und Goldkante, 12 Pixel breit
    "..h......h..",
    ".hHh.hh.hHh.",
    "hHHHhHHhHHHh",
    "hHHHHXXHHHHh",
    ".HHHHXXHHHH.",
    "hhhhhhhhhhhh",
]


HOOK = [".jJ.", "J..J", "...J", "..J."]


def arms(g: Grid, top: int, phase: float, raised: bool = False, droop: bool = False,
         pirate: bool = False) -> None:
    """Nudelärmchen: zwei seitliche Arme und hängende Nudeln. Als Pirat: Hakenhand rechts
    und ein Holzbein in der Mitte."""
    side_y = top + 5
    for i in range(3 if pirate else 5):  # seitliche Arme (Pirat: rechts kürzer, mit Haken)
        t = i / 4
        if raised:
            dy = -t * 4 + math.sin(phase + t * 3) * 0.6
        elif droop:
            dy = t * 3
        else:
            dy = math.sin(phase + t * 3) * 1.2
        dot(g, 2 - i * 0.5, side_y + dy, "N")
        dot(g, 21 + i * 0.5, side_y + (dy if raised or droop else -dy), "N")
    if pirate:
        for i in (3, 4):  # linker Arm bleibt vollständig
            t = i / 4
            dy = -t * 4 + math.sin(phase + t * 3) * 0.6 if raised else math.sin(phase + t * 3) * 1.2
            dot(g, 2 - i * 0.5, side_y + dy, "N")
        hook_y = side_y - 5 if raised else side_y - 2
        put(g, HOOK, hook_y, 20)
    for k, base in enumerate((7, 11.5, 16)):  # hängende Nudeln
        length = 4 if droop else 5 + (k % 2)
        if pirate and k == 1:  # Holzbein
            for j in range(length):
                dot(g, 11, top + 8 + j, "l" if j == length - 1 else "L")
                dot(g, 12, top + 8 + j, "l" if j == length - 1 else "l" if j % 2 else "L")
            continue
        for j in range(length):
            amp = 0.3 if droop else 0.8
            dot(g, base + math.sin(phase + j * 1.1 + k) * amp, top + 8 + j, "n" if j % 3 == 2 else "N")


def monster(
    eyes: str = "open",
    mouth: str = "smile",
    phase: float = 0.0,
    bob: int = 0,
    sway: int = 0,
    pirate: bool = False,
    raised: bool = False,
    droop: bool = False,
) -> Grid:
    g = blank()
    top = 7 + bob  # Oberkante des Knäuels
    # Stielaugen (hinten), dann Knäuel, Fleischbällchen, Gesicht, Ärmchen
    lx, rx, ey = 3 + sway, 18 + sway, 1 + bob
    stalk(g, 7, top + 1, lx + 1, ey + 2)
    stalk(g, 16, top + 1, rx + 1, ey + 2)
    arms(g, top, phase, raised, droop, pirate)
    noodle_ball(g, top)
    meatballs(g, top - 3)
    put(g, EYE[eyes], ey, lx)
    if pirate:
        put(g, EYE["patch"], ey, rx - 1)
        put(g, HAT, top - 7, 6)
    else:
        put(g, EYE[eyes], ey, rx)
    m = MOUTH[mouth]
    put(g, m, top + 5, 12 - len(m[-1]) // 2)
    return g


SPARK = [".y.", "yYy", ".y."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]


def frame(g: Grid, effects: list[tuple[list[str], int, int]] = ()) -> str:
    g = outline(g)
    for sprite, top, left in effects:
        put(g, sprite, top, left)
    return pixel_art(["".join(r) for r in g], PALETTE)


# --------------------------------------------------------------------------- Zustände

ARRR = "Arrr!"


def _idle() -> list[str]:
    frames = []
    looks = ["open"] * 4 + ["left", "left", "open", "right", "right", "open"] + ["open"] * 2
    for i, look in enumerate(looks):
        frames.append(frame(monster(eyes=look, phase=i * 0.5, bob=(i // 3) % 2)))
    frames[3] = frame(monster(eyes="closed", phase=1.5, bob=1))  # blinzeln
    return frames


# Spezialauftritt (selten): Piratenhut, Augenklappe, Hakenhand und Holzbein – Arrr!
PIRATE = [frame(monster(eyes="open", mouth="grin" if i % 3 == 0 else "smile",
                        phase=6 + i * 0.5, bob=(i // 3) % 2, pirate=True,
                        raised=i in (2, 3)))
          for i in range(6)]

MASCOT = Mascot(
    frames={
        "idle": _idle(),
        "working": [frame(monster(eyes=("left", "up", "right", "up")[i % 4], mouth="o",
                                  phase=i * 1.05, sway=(-1, 0, 1, 0)[i % 4]))
                    for i in range(8)],
        "success": [frame(monster(eyes="happy", mouth="grin", phase=i, raised=True),
                          [(SPARK, 1 + (i % 2), 9 + 3 * (i % 2))])
                    for i in range(3)],
        "error": [frame(monster(eyes="x", mouth="wavy", droop=True, bob=1),
                        [(DROP, 2 + i, 21)]) for i in range(2)],
        "sleep": [frame(monster(eyes="closed", mouth="flat", phase=0.3 * i, bob=1, droop=True),
                        [(ZZZ, 2 - (i % 2), 19)] if i % 2 else [(Z_SMALL, 2, 20)])
                  for i in range(4)],
    },
    interval={"idle": 0.7, "working": 0.25, "success": 0.4, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Ramen.", "Mit Nudelarm berührt.", "Bereit, wenn du es bist.",
                 "Bier-Vulkan in Planung.", "Ctrl+P – ich bin ganz Nudel."],
        "working": ["Ich wickle das auf…", "Al dente in Kürze …", "Nudelärmchen am Werk."],
        "success": ["Ramen!", "Perfekt al dente.", "Mit Nudelarm erledigt."],
        "error": ["Sauce verschüttet …", "Das war zerkocht.", "Zu viel Parmesan im Getriebe."],
        "sleep": ["Freitag ist Feiertag …", "Zzz … Fleischbällchen …"],
        "achievement": ['„{title}“ – Ramen!', 'Mit Nudelarm verliehen.',
                        "Dafür gibt's eine Extraportion Sauce.", 'Eine Trophäe, al dente!'],
    },
    special=Special(PIRATE, quip=ARRR, interval=0.5, repeats=3),
)

plugin.add_theme_family(
    "spaghetti",
    "Spaghettimonster",
    dark=Theme(
        name="spaghetti",
        primary="#F2C94C",      # Pasta
        secondary="#E0603F",    # Tomate
        accent="#8CCB72",       # Basilikum
        foreground="#F3E9D8",
        background="#1A1412",
        surface="#231B17",
        panel="#30251F",
        success="#8CCB72",
        warning="#F2B54C",
        error="#F0705A",
        dark=True,
    ),
    light=Theme(
        name="spaghetti-hell",
        primary="#9A6A0E",
        secondary="#B23A26",
        accent="#3F7D32",
        foreground="#2B201A",
        background="#FBF5E6",
        surface="#F3EAD3",
        panel="#E8DABB",
        success="#3D8A4B",
        warning="#986312",
        error="#BF3B2B",
        dark=False,
    ),
    dark_description="Trattoria bei Nacht: Pasta-Gelb auf Espresso.",
    light_description="Sonntagsmittag: Tomatenrot auf Pergament.",
    mascot=MASCOT,
)
