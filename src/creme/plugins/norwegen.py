"""Norwegen – Theme (dunkel & hell) mit einem Stockfisch als Maskottchen.

Ein getrockneter Dorsch hängt an einer Schnur am Trockengestell (Hjell) und schaukelt im Wind.
Ein paar Fliegen kreisen um ihn. Im seltenen Spezialauftritt fällt ihm das ganze Fleisch ab,
und nur noch das Skelett baumelt an der Schnur. Die Fliegen freut's.
"""

from __future__ import annotations

import math

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="norwegen",
    name="Norwegen-Themes",
    description="Fjord, Mitternachtssonne und Trockengestell – mit einem Stockfisch.",
    icon="⌇",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "F": "#BBA982", "d": "#7E6E52", "b": "#DCCFAE",  # Stockfisch: Fleisch, Rücken, Bauch
    "h": "#94845F", "g": "#5E523C", "c": "#6E6048",  # Flossen, Kiemen, Risse
    "e": "#16120C", "m": "#3A2A20",                  # Auge, Maul innen
    "X": "#EEE8D8", "x": "#B8AF98",                  # Skelett, Gelenke
    "Q": "#7A5634", "q": "#4E3620",                  # Trockengestell (Holz)
    "r": "#A88E64",                                  # Schnur
    "k": "#6F7880", "K": "#4C545C",                  # Felsen
    "O": "#110E0A",                                  # Kontur
    "f": "#2E3036", "v": "#BFD4E6",                  # Fliege: Körper, Flügel
    "L": "#FFE08A", "l": "#FFF6CF",                  # Funkeln
    "Z": "#C9C2B8", "D": "#7FBCEB",                  # Schlaf-Zs, Tropfen
}
BODY = set("FdbhgceXxmQq")

Grid = list[list[str]]

# Stockfisch, am Schwanz aufgehängt: Schwanzflosse oben, Kopf mit offenem Maul unten
STOCKFISH = [
    "hhh.....hhh",   # 0  Schwanzflosse
    ".hhh...hhh.",   # 1
    "..hhh.hhh..",   # 2
    "...hhhhh...",   # 3
    "....dFb....",   # 4  Schwanzstiel
    "...hdFFb...",   # 5  Rückenflosse links
    "..hhdFFbb..",   # 6
    "..hdFFFFbh.",   # 7
    "...dFFFFFb.",   # 8
    "..ddFFFFFb.",   # 9
    "..dFFFFFFbh",   # 10 Brustflosse
    "..dggggggb.",   # 11 Kiemen
    "..dFFeFFFb.",   # 12 Auge
    "...dFFFFb..",   # 13
    "...dm.mb...",   # 14 offenes Maul
    "....d..b...",   # 15
]
SKELETON = [
    "XXX.....XXX",
    ".XXX...XXX.",
    "..XXX.XXX..",
    "...XXXXX...",
    ".....X.....",
    "...xXXXx...",
    ".....X.....",
    "..XXXXXXX..",
    ".....X.....",
    ".XXXXXXXXX.",
    ".....X.....",
    "..XXXXXXX..",   # 11 Schädel
    "..XX.XXXX..",   # 12 Augenhöhle
    "..XXXXXXX..",   # 13
    "...X.X.X...",   # 14 Kiefer
    "...X...X...",   # 15
]
EYE = (5, 12)
FISH_TOP, FISH_LEFT = 4, 6
BEAM = [
    "QQQQQQQQQQQQQQQQQQQQQQQQ",
    "qqqqqqqqqqqqqqqqqqqqqqqq",
]
GROUND = [
    "...k....kk.......k...k..",
    "kKkkkKkkkkkKkkkkkKkkkkKk",
]
GROUND_TOP = 20
CRACKS = [(6, 5), (8, 6), (9, 4), (10, 7), (8, 3), (13, 6)]  # Risse vor dem Zerfall (Sprite-Koordinaten)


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


def stockfish(eye: str = "open", cracks: int = 0) -> list[str]:
    """Stockfisch. ``eye``: ``open``, ``closed``, ``happy`` oder ``x``. ``cracks``: so viele Risse."""
    s = [list(r) for r in STOCKFISH]
    x, y = EYE
    s[y][x] = {"open": "e", "closed": "g", "happy": "b", "x": "e"}.get(eye, "e")
    if eye == "happy":
        s[y - 1][x] = "e"
    elif eye == "x":
        s[y - 1][x - 1] = s[y - 1][x + 1] = "e"
    for yy, xx in CRACKS[:cracks]:
        s[yy][xx] = "c"
    return ["".join(r) for r in s]


def hang(sprite: list[str], sway: int = 0) -> list[tuple[list[str], int, int]]:
    """Schnur vom Gestell zur Schwanzwurzel; ``sway`` (-1/0/1) lässt den Fisch pendeln."""
    left = FISH_LEFT + sway
    mid = FISH_LEFT + 5
    string = [(["r"], 2 + dy, mid + (sway if dy >= 3 else 0)) for dy in range(FISH_TOP + 2)]
    return string + [(sprite, FISH_TOP, left)]


def scene(parts: list[tuple[list[str], int, int]], effects: list[tuple[list[str], int, int]] = ()) -> str:
    g = blank()
    put(g, BEAM, 0, 0)
    put(g, GROUND, GROUND_TOP, 0)
    for sprite, top, left in parts:
        put(g, sprite, top, left)
    g = outline(g)
    for fx, t, lft in effects:
        put(g, fx, t, lft)
    return pixel_art(["".join(r) for r in g], PALETTE)


FLY = ["v.v", ".f."]


def flies(phase: int, n: int = 3, radius: float = 1.0, centre: tuple[float, float] = (11.5, 11.0)
          ) -> list[tuple[list[str], int, int]]:
    """Fliegen auf einer Ellipse um den Fisch, ``radius`` < 1 = näher dran."""
    cx, cy = centre
    out = []
    for i in range(n):
        a = phase * 0.7 + i * 2 * math.pi / n
        x = round(cx + 9 * radius * math.cos(a)) - 1
        y = round(cy + 6 * radius * math.sin(a * (1 + 0.3 * (i % 2))))
        out.append((FLY, y, x))
    return out


CHUNKS = [  # Fleischbrocken (Zeile, Spalte relativ zum Fisch) – fallen nach links bzw. rechts
    (["dF", "FF"], 5, 2), (["FFb", "Fb."], 7, 6), (["dF", "dF"], 9, 1),
    (["Fb", "bb"], 10, 8), (["FF", "gg"], 11, 3), (["Fb"], 13, 7),
]
PILES = [(["..dFb", ".dFFFb", "dFbFFF"][::1], 17, 0), (["bFd..", "bFFFd.", "FFFbFd"], 17, 18)]
SPARK = [".l.", "lLl", ".l."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]


def chunks(fall: int, spread: int) -> list[tuple[list[str], int, int]]:
    return [(c, min(FISH_TOP + top + fall, GROUND_TOP - len(c)),
             FISH_LEFT + left + (spread if left > 4 else -spread)) for c, top, left in CHUNKS]


# --------------------------------------------------------------------------- Zustände

_FISH = stockfish()
IDLE = [scene(hang(_FISH, s), effects=flies(i))
        for i, s in enumerate([0, 0, 1, 1, 0, 0, -1, -1, 0, 0, 1, 0, 0, -1, 0, 0])]
IDLE[9] = scene(hang(stockfish(eye="closed")), effects=flies(9))

_SKEL = SKELETON
FALL_APART = [                     # Fliegen-Phasen ab 30: kein Frame gleicht einem normalen
    scene(hang(_FISH), effects=flies(30)),
    scene(hang(_FISH), effects=flies(31, radius=0.7)),
    scene(hang(stockfish(cracks=2), 1), effects=flies(2, radius=0.6)),
    scene(hang(stockfish(cracks=5), -1), effects=flies(3, radius=0.6)),
    scene(hang(_SKEL) + chunks(0, 1), effects=flies(4, radius=0.9)),
    scene(hang(_SKEL) + chunks(2, 3), effects=flies(5, radius=1.1)),
    scene(hang(_SKEL) + chunks(5, 5), effects=flies(6, radius=1.1)),
    scene(hang(_SKEL) + PILES, effects=flies(7, radius=1.0)),
    scene(hang(_SKEL, 1) + PILES, effects=flies(8, n=3, radius=0.35, centre=(11.5, 16))),
    scene(hang(_SKEL, -1) + PILES, effects=flies(9, n=3, radius=0.35, centre=(11.5, 16))),
    scene(hang(_SKEL) + PILES, effects=flies(10, n=3, radius=0.35, centre=(11.5, 16))),
    scene(hang(_SKEL) + PILES, effects=flies(11, n=3, radius=0.35, centre=(11.5, 16))),
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene(hang(_FISH, (0, 1, 0, -1)[i % 4]), effects=flies(i * 2, radius=0.8))
                    for i in range(8)],
        "success": [scene(hang(stockfish(eye="happy"), (1, -1, 0)[i]),
                          effects=[(SPARK, 3 + (i % 2), 19 - 2 * (i % 2))] + flies(i, n=2))
                    for i in range(3)],
        "error": [scene(hang(stockfish(eye="x"), 1 - 2 * i), effects=[(DROP, 3 + i, 18)] + flies(i, n=4))
                  for i in range(2)],
        "sleep": [scene(hang(stockfish(eye="closed")),
                        effects=[(ZZZ, 3 - (i % 2), 18)] if i % 2 else [(Z_SMALL, 4, 19)])
                  for i in range(4)],
    },
    interval={"idle": 0.6, "working": 0.25, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Hei!", "Ich häng hier nur rum.", "Ctrl+P – ich trockne solange weiter.",
                 "Seit Februar an der frischen Luft."],
        "working": ["Schaukel, schaukel …", "Der Wind macht die Arbeit.", "Bzzz – nicht ihr schon wieder."],
        "success": ["Ja vel!", "Bra jobbet!", "Erledigt – haltbar für Jahre."],
        "error": ["Uff da.", "Das ist mir zu trocken.", "Da stinkt was."],
        "sleep": ["Zzz … unter der Mitternachtssonne.", "Ein Nickerchen am Gestell …"],
        "achievement": ['„{title}“ – Ja vel!', 'Eine Trophäe! Haltbar für Jahre.',
                        'Das hänge ich gleich ans Gestell.', 'Bra jobbet, wirklich.'],
    },
    special=Special(FALL_APART, quip="Huch – da ist wohl alles abgefallen. Nur noch Haut und Knochen. "
                                     "Ohne Haut.", interval=0.4, repeats=1),
)

plugin.add_theme_family(
    "norwegen",
    "Norwegen",
    dark=Theme(
        name="norwegen",
        primary="#6FA8DC",      # Fjord
        secondary="#E07A6A",    # rote Fischerhütten (Rorbu)
        accent="#F2C46A",       # Mitternachtssonne
        foreground="#E6EAEE",
        background="#0C1116",
        surface="#131A22",
        panel="#1D2731",
        success="#86CC8A",
        warning="#F0C66A",
        error="#F07C6C",
        dark=True,
    ),
    light=Theme(
        name="norwegen-hell",
        primary="#1D5A8E",
        secondary="#A8342A",
        accent="#8A5C10",
        foreground="#172028",
        background="#F3F5F6",
        surface="#E3E8EB",
        panel="#D1D9DE",
        success="#2C7A3A",
        warning="#8A5F0C",
        error="#B4372C",
        dark=False,
    ),
    dark_description="Polarnacht über den Lofoten.",
    light_description="Sommertag am Fjord.",
    mascot=MASCOT,
)
