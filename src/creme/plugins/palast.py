"""Palast – Theme (dunkel & hell) mit Gräfin Samtpfote als Maskottchen.

Die Gräfin ist eine silbergetigerte Katze mit Bernsteinaugen. Sie trägt ein goldenes Diadem mit
Rubin und thront auf einem violetten Samtkissen. Gräfin Samtpfote ist eine eigene Figur.

Im seltenen Spezialauftritt wagt es ein roter Laserpunkt, über ihr Kissen zu huschen. Die Gräfin
kneift die Augen zusammen, ihre Augen glühen auf, und sie schiesst den Punkt mit zwei
Laserstrahlen aus den Augen weg.
"""

from __future__ import annotations

from collections.abc import Callable

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="palast",
    name="Palast-Themes",
    description="Samtviolett, Gold und Rubin – mit Gräfin Samtpfote auf ihrem Kissen.",
    icon="♛",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "F": "#A9ADB8", "f": "#5F6470",                  # Fell silbergrau, Tigerstreifen
    "c": "#ECEAE6", "W": "#FFFFFF",                  # heller Latz/Schnauze, weisse Pfoten
    "p": "#E79AAE", "N": "#D9667F", "M": "#4A3A44",  # Ohr innen, Nase, Mund
    "A": "#F2B035", "e": "#17120E",                  # Bernsteinaugen, Pupille/Lid
    "Y": "#F5CB45", "R": "#D8243F", "b": "#3E7BE0",  # Diadem: Gold, Rubin, Saphir
    "V": "#7A3FA0", "v": "#55276F", "T": "#E8B53A",  # Samtkissen, Schatten, Quaste
    "w": "#D8D8DE",                                  # Schnurrhaare
    "O": "#1A1520",                                  # Kontur
    "L": "#FF2A3A", "l": "#FFE3E6",                  # Laser: Strahl, glühender Kern
    "d": "#FF3B30",                                  # der freche Laserpunkt
    "x": "#FFB43A", "X": "#FFF2A8", "s": "#8E8A94",  # Explosion: Funken, Blitz, Rauch
    "y": "#FFF1B8", "Z": "#B9C9DA", "D": "#7FBCEB",  # Funkeln, Schlaf-Zs, Tropfen
}
BODY = set("FfcWpNMAeYRbVvT")

# Linke Hälfte (12 Pixel), wird gespiegelt → symmetrischer 24-Pixel-Körper.
_LEFT = [
    "............",  # 0
    "...........Y",  # 1  Diadem: Mittelzacke
    "..F.....Y..Y",  # 2  Ohrspitze, Seitenzacken
    "..FF....YYYR",  # 3  Rubin
    "..FpF..YbYYY",  # 4  Band mit Saphiren
    "..FppFFFFFFF",  # 5  Kopf
    "..FppFFFfFFf",  # 6  Tigerstreifen auf der Stirn
    ".FFFFFFFfFFf",  # 7
    ".FFFFFFFFFFF",  # 8
    ".FFFAeAFFFFF",  # 9  Augen
    ".FFFAeAFFFFF",  # 10
    "wFcFFFFFFFFN",  # 11 Schnurrhaare, Nase
    ".FccFFFFFFFM",  # 12
    "w.FcccFFFMMc",  # 13 Mund (ω)
    "...FFccccccc",  # 14 Kinn
    ".....FFccccc",  # 15 Hals mit Latz
    "....FFFccccc",  # 16
    "...FFFFccccc",  # 17
    "...FFFFFcccc",  # 18
    "...FFFFccccc",  # 19
    "TVVVVVWWWVVV",  # 20 Pfoten auf dem Kissen
    "TvvvvvvvvvvV",  # 21
]
EYES = (4, 17)        # linke Spalte jedes Auges (3 breit), Zeilen 9–10
EYE_CENTERS = ((5, 10), (18, 10))

Grid = list[list[str]]


def base() -> Grid:
    return [list(row + row[::-1]) for row in _LEFT]


def eyes(g: Grid, mode: str) -> None:
    for x in EYES:
        a, m, b = x, x + 1, x + 2
        for y in (8, 9, 10):
            for xx in (a, m, b):
                g[y][xx] = "F"
        top, bottom = {
            "open": ("AeA", "AeA"),
            "side": ("AAe", "AAe"),
            "closed": ("FFF", "eee"),
            "happy": ("FeF", "eFe"),
            "narrow": ("eee", "AeA"),   # Lider halb zu: hochmütig bis bedrohlich
            "glow": ("LlL", "LlL"),
            "x": ("FeF", "eFe"),
        }[mode]
        for i, xx in enumerate((a, m, b)):
            g[9][xx], g[10][xx] = top[i], bottom[i]
        if mode == "x":  # drei Zeilen hohes ×
            g[8][a] = g[8][b] = "e"
            g[9][a], g[9][m], g[9][b] = "F", "e", "F"
            g[10][a], g[10][m], g[10][b] = "e", "F", "e"


def mouth(g: Grid, mode: str) -> None:
    for x in range(8, 16):
        for y in (12, 13, 14):
            if g[y][x] in "MP":
                g[y][x] = "c" if y > 12 or x not in (11, 12) else "F"
    g[12][11] = g[12][12] = "M"
    if mode == "smile":
        g[13][9] = g[13][10] = g[13][13] = g[13][14] = "M"
    elif mode == "smug":  # einseitig hochgezogener Mundwinkel
        g[13][10] = g[13][13] = "M"
        g[12][14] = "M"
    elif mode == "open":
        g[13][10] = g[13][13] = "M"
        g[13][11] = g[13][12] = "N"
        g[14][11] = g[14][12] = "M"
    elif mode == "wavy":
        for x, y in ((9, 14), (10, 13), (11, 14), (12, 14), (13, 13), (14, 14)):
            g[y][x] = "M"


def breathe(g: Grid) -> None:
    """Einatmen: Brust wird seitlich einen Pixel breiter."""
    for y in (17, 18):
        g[y][2] = g[y][21] = "F"


def ear_twitch(g: Grid) -> None:
    """Linkes Ohr zuckt: Spitze kippt nach aussen."""
    g[2][2] = "."
    g[3][2], g[3][1] = "F", "F"


TAILS = {
    "down": [(19, 21), (19, 22), (18, 23), (17, 23), (16, 23)],
    "up": [(19, 21), (18, 22), (17, 22), (16, 22), (15, 23), (14, 23)],
}


def tail(g: Grid, pose: str = "down") -> None:
    cells = TAILS[pose]
    for y, x in cells:
        g[y][x] = "F"
    y, x = cells[-1]
    g[y][x] = "f"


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


def put(g: Grid, sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < H and 0 <= left + dx < W:
                g[top + dy][left + dx] = c


def line(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Pixel einer Geraden (Bresenham), vom Start zum Ziel."""
    pts = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


SPARK = [".y.", "yYy", ".y."]
SPARK_SMALL = ["y"]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]
BOOM = ["x.X.x", ".xXx.", "XXlXX", ".xXx.", "x.X.x"]
BOOM_BIG = ["x..X..x", ".x.X.x.", "..xXx..", "XXXlXXX", "..xXx..", ".x.X.x.", "x..X..x"]
SMOKE = [".s.s", "s.s.", ".ss."]
PUFF = ["s.", ".s"]


def frame(*steps: Callable[[Grid], None], tail_pose: str = "down",
          after: Callable[[Grid], None] | None = None) -> str:
    g = base()
    tail(g, tail_pose)
    eyes(g, "open")
    mouth(g, "smile")
    for step in steps:
        step(g)
    g = outline(g)
    if after:  # Effekte ohne Kontur (Funkeln, Laser, Zs)
        after(g)
    return pixel_art(["".join(r) for r in g], PALETTE)


def _e(mode: str) -> Callable[[Grid], None]:
    return lambda g: eyes(g, mode)


def _m(mode: str) -> Callable[[Grid], None]:
    return lambda g: mouth(g, mode)


def _fx(*items: tuple[list[str], int, int]) -> Callable[[Grid], None]:
    def apply(g: Grid) -> None:
        for sprite, top, left in items:
            put(g, sprite, top, left)
    return apply


def _combine(*fns: Callable[[Grid], None]) -> Callable[[Grid], None]:
    def apply(g: Grid) -> None:
        for fn in fns:
            fn(g)
    return apply


# --------------------------------------------------------------------------- Spezialauftritt

def dot(x: int, y: int = 20) -> Callable[[Grid], None]:
    def apply(g: Grid) -> None:
        g[y][x] = "d"
    return apply


def lasers(target: tuple[int, int], length: float = 1.0) -> Callable[[Grid], None]:
    """Zwei Strahlen von den Augen zum Ziel. ``length`` 0–1 = wie weit sie schon reichen."""
    def apply(g: Grid) -> None:
        for ex, ey in EYE_CENTERS:
            pts = line(ex, ey, *target)
            n = max(1, round(len(pts) * length))
            for i, (x, y) in enumerate(pts[:n]):
                g[y][x] = "l" if i == n - 1 else "L"
        for ex, ey in EYE_CENTERS:          # Augen glühen weiter
            g[ey][ex] = "l"
    return apply


TARGET = (12, 20)

LASER = [
    frame(after=dot(23)),                                              # da ist er, der Punkt
    frame(_e("side"), after=dot(20)),
    frame(_e("side"), tail_pose="up", after=dot(17)),
    frame(_e("narrow"), tail_pose="up", after=dot(14)),                # Moment mal …
    frame(_e("narrow"), _m("smug"), tail_pose="up", after=dot(12)),
    frame(_e("glow"), _m("smug"), tail_pose="up", after=dot(12)),      # Augen glühen auf
    frame(_e("glow"), _m("open"), tail_pose="up", after=_combine(dot(12), lasers(TARGET, 0.4))),
    frame(_e("glow"), _m("open"), tail_pose="up", after=_combine(dot(12), lasers(TARGET, 0.8))),
    frame(_e("glow"), _m("open"), tail_pose="up", after=lasers(TARGET)),          # PEW PEW
    frame(_e("glow"), _m("open"), tail_pose="up", after=_combine(lasers(TARGET), _fx((BOOM, 17, 10)))),
    frame(_e("narrow"), _m("smug"), tail_pose="up", after=_fx((BOOM_BIG, 15, 9))),
    frame(_e("narrow"), _m("smug"), after=_fx((SMOKE, 17, 10), (PUFF, 6, 4), (PUFF, 6, 18))),
    frame(_e("closed"), _m("smug"), after=_fx((SMOKE, 15, 10), (PUFF, 5, 5), (PUFF, 5, 19))),
    frame(_e("happy"), _m("smile"), after=_fx((SPARK, 1, 0), (SPARK_SMALL, 3, 22))),  # majestätisch
]

# --------------------------------------------------------------------------- Zustände

_IDLE = frame()
_IDLE_IN = frame(breathe)
_BLINK = frame(_e("closed"))
_GLANCE = frame(_e("side"))
_TWITCH = frame(ear_twitch)
_SWISH = frame(tail_pose="up")
_SMUG = frame(_e("narrow"), _m("smug"))

MASCOT = Mascot(
    frames={
        # thronen, atmen, Ohr zucken, Schwanz schwingen, ab und zu herablassend schauen
        "idle": [_IDLE, _IDLE, _IDLE_IN, _IDLE_IN, _IDLE, _BLINK, _IDLE, _SWISH,
                 _IDLE, _IDLE_IN, _TWITCH, _IDLE, _GLANCE, _GLANCE, _SMUG, _BLINK],
        # konzentriert, Schwanz peitscht hin und her
        "working": [frame(_e("narrow"), tail_pose="up"), frame(_e("narrow"), breathe),
                    frame(_e("narrow"), tail_pose="up", after=_fx((SPARK_SMALL, 1, 4))),
                    frame(_e("narrow"), breathe, after=_fx((SPARK_SMALL, 1, 19)))],
        # zufrieden, das Diadem funkelt
        "success": [
            frame(_e("happy"), _m("open"), after=_fx((SPARK, 0, 6), (SPARK_SMALL, 14, 22))),
            frame(_e("happy"), _m("open"), breathe, tail_pose="up", after=_fx((SPARK, 0, 15), (SPARK_SMALL, 13, 0))),
            frame(_e("happy"), _m("smile"), after=_fx((SPARK, 1, 0), (SPARK_SMALL, 1, 21))),
        ],
        # empört
        "error": [frame(_e("x"), _m("wavy"), after=_fx((DROP, 4, 20))),
                  frame(_e("x"), _m("wavy"), ear_twitch, after=_fx((DROP, 6, 20)))],
        # Schönheitsschlaf
        "sleep": [frame(_e("closed"), after=_fx((Z_SMALL, 6, 21))),
                  frame(_e("closed"), breathe, after=_fx((ZZZ, 3, 20))),
                  frame(_e("closed"), breathe, after=_fx((ZZZ, 0, 20), (Z_SMALL, 6, 21))),
                  frame(_e("closed"), after=_fx((ZZZ, 1, 0)))],
    },
    interval={"idle": 0.6, "working": 0.35, "success": 0.4, "error": 0.6, "sleep": 1.2},
    quips={
        "idle": ["Ihre Hoheit lässt bitten.", "Ctrl+P – aber zackig.", "Ich bin nicht faul, ich residiere.",
                 "Das Kissen bleibt meins."],
        "working": ["Das Personal arbeitet. Gut so.", "Ich beaufsichtige.", "Schneller, wenn ich bitten darf."],
        "success": ["Selbstverständlich gelungen.", "Wie von mir erwartet.", "Applaus ist erlaubt."],
        "error": ["Wer war das? Ich will Namen!", "Unerhört. Siehe Ausgabe.", "Das melde ich dem Hofstaat."],
        "sleep": ["Schönheitsschlaf. Nicht stören.", "zzz … auf Samt …"],
        "achievement": ['„{title}“? Hm. Akzeptabel.', 'Eine Trophäe. Stell sie neben meine.',
                        'Der Hof ist beeindruckt. Ich weniger.', 'Wir gewähren dir unsere Anerkennung.'],
    },
    frame_quips={"idle": {14: "Hm. Du darfst weitermachen."}},
    special=Special(LASER, quip="Rote Punkte werden hier nicht geduldet. PEW PEW!", interval=0.35, repeats=1),
)

# --------------------------------------------------------------------------- Themes

plugin.add_theme_family(
    "palast",
    "Palast",
    dark=Theme(
        name="palast",
        primary="#E9B949",      # Diadem-Gold
        secondary="#B57AD8",    # Samtviolett
        accent="#F06A82",       # Rubin, aufgehellt
        foreground="#EEE8F2",
        background="#140E1A",
        surface="#1D1525",
        panel="#2A1F35",
        success="#86D69A",
        warning="#F2C46D",
        error="#FF6B6B",
        dark=True,
    ),
    light=Theme(
        name="palast-hell",
        primary="#6A2E8E",
        secondary="#9A6A12",
        accent="#B4223E",
        foreground="#241A2C",
        background="#FAF6FB",
        surface="#F0E8F3",
        panel="#E3D5EA",
        success="#2E7D43",
        warning="#8F5E0A",
        error="#C0352B",
        dark=False,
    ),
    dark_description="Thronsaal bei Kerzenlicht.",
    light_description="Marmorsaal am Morgen – hoher Kontrast.",
    mascot=MASCOT,
)
