"""Malediven – Theme (dunkel & hell) mit einem Papageifisch als Maskottchen.

Der Papageifisch schwimmt über dem Korallenriff und knabbert mit seinem Schnabel an den Korallen.
Im seltenen Spezialauftritt taucht ein Hai auf und verschluckt ihn. Der Fisch schmeckt dem Hai
aber offenbar nicht: Er spuckt ihn wieder aus, und der Fisch schwimmt benommen weiter.
"""

from __future__ import annotations

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="malediven",
    name="Malediven-Themes",
    description="Lagune, Korallen und Sandbank – mit einem Papageifisch.",
    icon="≈",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

PALETTE = {
    "T": "#2CC6B4", "t": "#1A8C86", "b": "#A8EEDC",  # Fisch: türkis, Schuppen, Bauch
    "P": "#F27BAA", "p": "#C24E82",                  # Flossen rosa, dunkler Rand
    "Y": "#F6A25A",                                  # orange Gesichtsstreifen
    "B": "#F2E6B0",                                  # Schnabel
    "e": "#0E1418", "W": "#F6FAFA",                  # Auge, Augenweiss
    "S": "#7F8E9C", "s": "#56636F", "w": "#E6ECF0",  # Hai: grau, Rücken, Bauch
    "M": "#6E1C2A", "K": "#FFFFFF",                  # Hai-Maul, Zähne
    "C": "#F2766B", "c": "#F5A86A", "V": "#9C6ADE",  # Korallen rot, orange, violett
    "N": "#E8D8A8", "n": "#CDB98A",                  # Sand
    "O": "#0A1216",                                  # Kontur
    "o": "#9FDDF5",                                  # Luftblasen
    "L": "#FFE08A", "l": "#FFF6CF",                  # Funkeln, Sternchen
    "Z": "#B9D3E0", "D": "#7FBCEB",                  # Schlaf-Zs, Tropfen
}
BODY = set("TtbPpYBeWSswMK")

Grid = list[list[str]]

# Papageifisch in Seitenansicht, Blick nach rechts, mit Schnabel
FISH = [
    ".....pPPPPp.......",
    "....PPPPPPPPp.....",
    "P...TTTTTTTTTT....",
    "PP.TTtTTtTTTYWWT..",
    "PPTTTTtTTtTTYWeTB.",
    "PPPTTtTTtTTTYTTTBB",
    "PPTTTTtTTtTTYTTTB.",
    "PP.bbbbbbbbbbTT...",
    "P....bbbbbbbb.....",
    ".......PPp........",
]
FISH_TOP, FISH_LEFT = 6, 3
EYE = (14, 4)

# Hai in Seitenansicht, Blick nach links – breiter als das Bild, er schwimmt von rechts herein
SHARK = [
    "...........sS.............",
    "..........sSS.............",
    ".........sSSS.............",
    ".....ssssSSSSSSSSSSSSSs...",
    "...sSSSSSSSSSSSSSSSSSSSSs.",
    "..SSeSSSSSSSSSSSSSSSSSSSSS",
    ".SSSSSSSSSSSSSSSSSSSSSSSSS",
    "SSSSSSSSSSSSSSSSSSSSSSSSSS",
    "MMMMMMSSSSSSSSSSSSSSSSSSSS",
    "wwwwwwwwwwwwwwwwwwwwwwwwww",
    ".wwwwwwwwwwwwwwwwwwwwwwww.",
    "....wwwwwwwwww..SS........",
]
JAWS = [                       # aufgerissenes Maul (ersetzt Zeilen 6–10)
    ".SSSSSSSSSSSSSSSSSSSSSSSSS",
    "KSKSKSKSSSSSSSSSSSSSSSSSSS",
    "MMMMMMMMSSSSSSSSSSSSSSSSSS",
    "MMMMMMMMwwwwwwwwwwwwwwwwww",
    "KwKwKwKwwwwwwwwwwwwwwwwww.",
]
SHARK_TOP = 3
REEF = [
    "...C.......V.........c..",
    "..CCC.c...VVV..C....ccc.",
    ".C.C.ccc.V.V.VCCC..c.c.c",
    "NNNNNNNNNNNNNNNNNNNNNNNN",
    "nNNNNnNNNNNNnNNNNNNNnNNN",
]
REEF_TOP = 17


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


def fish(eye: str = "open", tail: int = 0, nibble: bool = False) -> list[str]:
    """Papageifisch. ``eye``: ``open``, ``wide`` (erschrocken), ``closed``, ``happy`` oder ``dizzy``
    (benommen). ``tail`` schlägt mit der Schwanzflosse, ``nibble`` öffnet den Schnabel."""
    s = [list(r) for r in FISH]
    x, y = EYE
    if eye == "wide":                # winzige Pupille oben
        s[y][x - 1], s[y][x] = "W", "W"
        s[y - 1][x] = "e"
    elif eye == "closed":
        s[y - 1][x - 1] = s[y - 1][x] = "T"
        s[y][x - 1] = s[y][x] = "e"
    elif eye == "happy":
        s[y - 1][x - 1] = s[y - 1][x] = "e"
        s[y][x - 1] = s[y][x] = "T"
    elif eye == "dizzy":             # Spirale
        s[y - 1][x - 1], s[y - 1][x] = "e", "W"
        s[y][x - 1], s[y][x] = "W", "e"
    if tail % 2:                     # Schwanzflosse nach oben geschlagen
        for yy in range(2, 9):
            s[yy][0] = s[yy][1] = "."
        for yy, row in ((1, "PP"), (2, "PP"), (3, ".P"), (4, ".P"), (5, ".P"), (6, ".P"), (7, "P.")):
            s[yy][0], s[yy][1] = row
    if nibble:                       # Schnabel auf
        s[5][17] = "."
        s[6][16], s[6][17] = "B", "B"
    return ["".join(r) for r in s]


def shark(jaws: bool = False) -> list[str]:
    s = list(SHARK)
    if jaws:
        s[6:11] = JAWS
    return s


def scene(sprites: list[tuple[list[str], int, int]], effects: list[tuple[list[str], int, int]] = ()) -> str:
    """``sprites`` (Fisch, Hai) bekommen eine Kontur, ``effects`` (Blasen, Sterne) nicht."""
    g = blank()
    put(g, REEF, REEF_TOP, 0)
    for sprite, top, left in sprites:
        put(g, sprite, top, left)
    g = outline(g)
    for fx, t, lft in effects:
        put(g, fx, t, lft)
    return pixel_art(["".join(r) for r in g], PALETTE)


def swim(top: int = FISH_TOP, left: int = FISH_LEFT, **kw) -> tuple[list[str], int, int]:
    return fish(**kw), top, left


BUBBLE = ["o"]
BUBBLES = [".o", "..", "o.", ".o"]
STARS = ["l.L.l", ".....", "L...."]
SPARK = [".l.", "lLl", ".l."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]


def bubbles(phase: int) -> list[tuple[list[str], int, int]]:
    """Einzelne Luftblasen, die vor dem Schnabel aufsteigen."""
    return [(BUBBLE, 8 - phase % 6, 21), (BUBBLE, 12 - (phase + 3) % 6, 22)]


# --------------------------------------------------------------------------- Zustände

IDLE = [scene([swim()]), scene([swim(tail=1)]), scene([swim()]), scene([swim(tail=1)]),
        scene([swim(top=FISH_TOP + 1)]), scene([swim(top=FISH_TOP + 1, tail=1)]),
        scene([swim(top=FISH_TOP + 1)]), scene([swim(eye="closed")]),
        scene([swim()], effects=bubbles(0)), scene([swim(tail=1)], effects=bubbles(1)),
        scene([swim(top=FISH_TOP + 4, nibble=True)]), scene([swim(top=FISH_TOP + 4)]),
        scene([swim(top=FISH_TOP + 4, nibble=True)]), scene([swim(top=FISH_TOP + 2)]),
        scene([swim(tail=1)]), scene([swim()])]

# Spezialauftritt: Hai kommt, schnappt zu, kaut … und spuckt den Fisch wieder aus
SHARK_ATTACK = [
    scene([swim(), (shark(), SHARK_TOP, 21)]),
    scene([swim(eye="wide"), (shark(), SHARK_TOP, 16)]),
    scene([swim(eye="wide", tail=1), (shark(jaws=True), SHARK_TOP, 11)]),
    scene([(shark(jaws=True), SHARK_TOP, 4)]),
    scene([(shark(), SHARK_TOP, 2)], effects=[(BUBBLES, 1, 1)]),
    scene([(shark(), SHARK_TOP - 1, 2)], effects=[(BUBBLES, 0, 2)]),
    scene([(shark(), SHARK_TOP, 2)]),
    scene([(shark(jaws=True), SHARK_TOP, 3), swim(top=FISH_TOP + 2, left=-8, eye="dizzy")],
          effects=[(BUBBLES, 9, 0)]),
    scene([(shark(), SHARK_TOP, 12), swim(top=FISH_TOP + 2, left=-6, eye="dizzy")]),
    scene([(shark(), SHARK_TOP, 19), swim(top=FISH_TOP + 2, left=-2, eye="dizzy")],
          effects=[(STARS, 4, 1)]),
    scene([swim(top=FISH_TOP + 1, left=0, eye="dizzy")], effects=[(STARS, 3, 2)]),
    scene([swim(top=FISH_TOP + 1, left=1, eye="dizzy", tail=1)], effects=[(STARS[::-1], 3, 3)]),
    scene([swim(left=2, eye="closed")]),
    scene([swim(left=3, eye="closed")], effects=[(BUBBLE, 4, 21)]),   # tief durchatmen
]

MASCOT = Mascot(
    frames={
        "idle": IDLE,
        "working": [scene([swim(top=FISH_TOP + (i % 4 == 1) - (i % 4 == 3), tail=i)],
                          effects=bubbles(i)) for i in range(8)],
        "success": [scene([swim(eye="happy", top=FISH_TOP - (i % 2), tail=i)],
                          effects=[(SPARK, 1 + (i % 2), 20 - 2 * (i % 2))]) for i in range(3)],
        "error": [scene([swim(eye="dizzy", top=FISH_TOP + 1)], effects=[(DROP, 2 + i, 21)])
                  for i in range(2)],
        "sleep": [scene([swim(eye="closed", top=FISH_TOP + 3)],
                        effects=[(ZZZ, 3 - (i % 2), 19)] if i % 2 else [(Z_SMALL, 4, 20)])
                  for i in range(4)],
    },
    interval={"idle": 0.6, "working": 0.2, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Blubb.", "Knabber, knabber …", "Ctrl+P – ich schwimm schon mal vor.",
                 "Aus mir wird mal Sandstrand."],
        "working": ["Flossen voraus!", "Blubb, blubb …", "Immer der Strömung nach."],
        "success": ["Blubb!", "Riff-tastisch!", "Erledigt – ab in die Lagune."],
        "error": ["Blubb?!", "Da hat's gerade Wellen geschlagen.", "Ich schwimm im Kreis …"],
        "sleep": ["Zzz … im Schleimkokon.", "Nur kurz unter die Koralle …"],
        "achievement": ['„{title}“ – Blubb-tastisch!', 'Eine Trophäe! Ich mach eine Luftblase.',
                        'Riff-Rekord!', 'Glänzt fast so schön wie Perlmutt.'],
    },
    special=Special(SHARK_ATTACK, quip="Hai-light des Tages: gefressen – und wieder ausgespuckt!",
                    interval=0.4, repeats=1),
)

plugin.add_theme_family(
    "malediven",
    "Malediven",
    dark=Theme(
        name="malediven",
        primary="#3DD6C4",      # Lagune
        secondary="#F27BAA",    # Korallenrosa
        accent="#F6C77A",       # Sandbank
        foreground="#E4F2F2",
        background="#08151C",
        surface="#0E2029",
        panel="#152E3A",
        success="#7FD8A0",
        warning="#F0C66A",
        error="#F07C6C",
        dark=True,
    ),
    light=Theme(
        name="malediven-hell",
        primary="#0B7A70",
        secondary="#B0306A",
        accent="#8A5F14",
        foreground="#10262C",
        background="#F4FAF9",
        surface="#E1F1EF",
        panel="#CDE6E3",
        success="#2C7A3A",
        warning="#8A5F0C",
        error="#B4372C",
        dark=False,
    ),
    dark_description="Nachttauchgang am Hausriff.",
    light_description="Türkise Lagune am Mittag.",
    mascot=MASCOT,
)
