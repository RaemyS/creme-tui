"""Russells Teekanne – Theme (dunkel & hell) mit einer kleinen Porzellankanne im All.

Bertrand Russell: Zwischen Erde und Mars kreist eine Teekanne um die Sonne – zu klein, um sie
mit Teleskopen zu sehen. Hier sieht man sie trotzdem: mit Sternen, dem Mars und viel Dampf.
Seltener Spezialauftritt: „HTTP 418: I'm a teapot.“ (RFC 2324).
"""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="teekanne",
    name="Teekannen-Themes",
    description="Porzellanblau, Gold und Sternennacht – mit Russells Teekanne im Orbit.",
    icon="⌓",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "W": "#F5F2EA", "s": "#C8C2B6",            # Porzellan / Schatten
    "B": "#3E6FB0", "b": "#7FA6DA",            # Blaues Dekor
    "g": "#E2B857",                            # Goldrand
    "e": "#1A1C2A", "P": "#EFA3A0",            # Augen, Wangen
    "K": "#5B3A2A",                            # Mund, Sprung
    "T": "#B8743A",                            # Tee
    "O": "#1E2236",                            # Kontur
    "R": "#D2643A", "r": "#F09A6A",            # Mars
    "Y": "#FFE08A", "y": "#FFF6CF",            # Sterne / Funkeln
    "v": "#BFCBDD",                            # Dampf
    "Z": "#B9C9DA", "D": "#7FBCEB",            # Schlaf-Zs, Tropfen
}
BODY = set("WsBbgePK")

Grid = list[list[str]]

TEAPOT = [
    "..........gg..........",
    "........WWWWWW........",
    "......gggggggggg......",
    ".....WWWWWWWWWWWW.sss.",
    "ss..WWWWWWWWWWWWWs..ss",
    "sss.WWWWWWWWWWWWWs..ss",
    ".sssWWWWWWWWWWWWWs..ss",
    "..ssWWWWWWWWWWWWWssss.",
    "....WWWWWWWWWWWWWs....",
    ".....BbBBbBBbBBbBB....",
    "......sWWWWWWWWss.....",
    ".......gggggggg.......",
]
POT_LEFT = 1

EYES = {
    "open": ["ee", "ee"],
    "up": ["ee", "WW"],
    "closed": ["..", "ee"],
    "happy": [".e", "e."],
    "x": ["eW", "We"],
}
MOUTH = {
    "smile": ["K..K", ".KK."],
    "o": [".KK.", ".KK."],
    "flat": ["....", "KKKK"],
    "sad": [".KK.", "K..K"],
}
STARS = [(1, 1), (6, 0), (13, 2), (22, 7), (0, 12), (21, 14), (3, 20), (11, 21), (19, 20)]
MARS = [".rR.", "rRRR", "RRRR", ".RR."]
SPARK = [".y.", "yYy", ".y."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".T.", "TTT", ".T."]


def blank() -> Grid:
    return [["."] * W for _ in range(H)]


def dot(g: Grid, x: int, y: int, c: str) -> None:
    if 0 <= x < W and 0 <= y < H:
        g[y][x] = c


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


def teapot(eyes: str = "open", mouth: str = "smile", bob: int = 0, crack: bool = False,
           lid_up: bool = False) -> tuple[Grid, int]:
    g = blank()
    top = 6 + bob
    put(g, TEAPOT, top, POT_LEFT)
    if lid_up:  # Deckel hüpft vor Freude
        for x in range(W):
            for y in (top, top + 1):
                if g[y][x] in "gW" and y < top + 2:
                    g[y][x] = "."
        put(g, ["..gg..", "WWWWWW"], top - 1, POT_LEFT + 8)
    put(g, EYES[eyes], top + 5, POT_LEFT + 7)
    put(g, EYES[eyes], top + 5, POT_LEFT + 13)
    put(g, ["P"], top + 7, POT_LEFT + 6)
    put(g, ["P"], top + 7, POT_LEFT + 16)
    put(g, MOUTH[mouth], top + 7, POT_LEFT + 10)
    if crack:
        for x, y in ((6, 4), (7, 5), (6, 6), (7, 7)):
            dot(g, POT_LEFT + x, top + y, "K")
    return g, top


def frame(g: Grid, effects: list[tuple[list[str], int, int]] = (), twinkle: int = 0,
          stars: bool = True, mars: bool = True) -> str:
    g = outline(g)
    if stars:
        covered = {(left + dx, top + dy) for sprite, top, left in effects
                   for dy in range(len(sprite)) for dx in range(len(sprite[0]))}
        for k, (x, y) in enumerate(STARS):
            if g[y][x] == "." and (x, y) not in covered:  # keine Sterne in Effekten (z.B. „418“)
                g[y][x] = "y" if (k + twinkle) % 3 == 0 else "Y" if (k + twinkle) % 3 == 1 else "."
    if mars:
        put(g, MARS, 0, 19)
    for sprite, top, left in effects:
        put(g, sprite, top, left)
    return pixel_art(["".join(r) for r in g], PALETTE)


def steam(top: int, step: int) -> list[tuple[list[str], int, int]]:
    """Dampfwölkchen über der Tülle, steigen mit ``step`` auf."""
    puffs = []
    for k in range(2):
        y = top + 2 - ((step + 2 * k) % 4) - 1
        puffs.append(([".v", "v."] if (step + k) % 2 else ["v.", ".v"], y, POT_LEFT + (k % 2)))
    return puffs


# --------------------------------------------------------------------------- Zustände

# Pixelziffern 3×5 für die 418-Einlage
DIGITS = {
    "4": ["g.g", "g.g", "ggg", "..g", "..g"],
    "1": [".g.", "gg.", ".g.", ".g.", "ggg"],
    "8": ["ggg", "g.g", "ggg", "g.g", "ggg"],
}
CODE_418 = [" ".join(DIGITS[d][row] for d in "418").replace(" ", ".") for row in range(5)]
TEAPOT_418 = "HTTP 418: I'm a teapot."


def _idle() -> list[str]:
    frames = []
    for i in range(12):
        bob = 1 if i % 6 >= 3 else 0
        eyes = "closed" if i == 4 else "up" if i in (8, 9) else "open"
        g, top = teapot(eyes=eyes, bob=bob)
        frames.append(frame(g, steam(top, i) if i >= 10 else [], twinkle=i))
    return frames


# Spezialauftritt (selten): Die Kanne antwortet mit HTTP 418 (RFC 2324) – mit hüpfendem Deckel
TEAPOT_418_FRAMES = [frame(teapot(eyes="happy" if i % 2 else "open", lid_up=i % 2 == 1)[0],
                           [(CODE_418, 0, 5)], twinkle=i)
                     for i in range(4)]


def _working() -> list[str]:
    frames = []
    for i in range(6):
        g, top = teapot(eyes="up", mouth="o", bob=i % 2)
        frames.append(frame(g, steam(top, i), twinkle=i))
    return frames


MASCOT = Mascot(
    frames={
        "idle": _idle(),
        "working": _working(),
        "success": [frame(teapot(eyes="happy", lid_up=i % 2 == 0)[0],
                          [(SPARK, 1 + (i % 2), 6 + 6 * (i % 2))], twinkle=i)
                    for i in range(3)],
        "error": [frame(teapot(eyes="x", mouth="sad", crack=True, bob=1)[0],
                        [(DROP, 11 + i, 0)], twinkle=0) for i in range(2)],
        "sleep": [frame(teapot(eyes="closed", mouth="flat", bob=1)[0],
                        [(ZZZ, 2 - (i % 2), 14)] if i % 2 else [(Z_SMALL, 3, 15)], twinkle=i)
                  for i in range(4)],
    },
    interval={"idle": 0.8, "working": 0.3, "success": 0.4, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Unsichtbar? Ich bin nur klein.", "Beweis mir das Gegenteil.",
                 "Zwischen Erde und Mars – und Ctrl+P.", "Earl Grey, heiss."],
        "working": ["Zieht noch …", "Wasser kocht …", "Ich dreh eine Runde um die Sonne."],
        "success": ["Tee ist fertig!", "Bewiesen – sozusagen.", "Perfekt aufgebrüht."],
        "error": ["Sprung in der Schüssel …", "Übergekocht.", "Das war nicht mein Tee."],
        "sleep": ["Zzz … im Orbit …", "Wird kalt …"],
        "achievement": ['„{title}“ – das verdient eine Tasse.', 'Trophäe empfangen, im Orbit gelagert.',
                        'Bewiesen! Diesmal wirklich.', 'Ich pfeife vor Freude.'],
    },
    special=Special(TEAPOT_418_FRAMES, quip=TEAPOT_418, interval=0.5, repeats=3),
)

plugin.add_theme_family(
    "teekanne",
    "Russells Teekanne",
    dark=Theme(
        name="teekanne",
        primary="#8FB4E8",      # Porzellanblau
        secondary="#E2B857",    # Goldrand
        accent="#E07A4F",       # Mars
        foreground="#E8E6F0",
        background="#0F1220",
        surface="#161A2C",
        panel="#20263C",
        success="#8FD6A4",
        warning="#F2C46D",
        error="#F07A6A",
        dark=True,
    ),
    light=Theme(
        name="teekanne-hell",
        primary="#2F5C9E",
        secondary="#8A6A16",
        accent="#B5482A",
        foreground="#1F2333",
        background="#F6F4EE",
        surface="#ECE8DE",
        panel="#DED8CA",
        success="#2F7D4A",
        warning="#8F6410",
        error="#B83A2E",
        dark=False,
    ),
    dark_description="Sternennacht im Orbit zwischen Erde und Mars.",
    light_description="Feines Porzellan bei Tageslicht.",
    mascot=MASCOT,
)
