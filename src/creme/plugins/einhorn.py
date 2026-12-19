"""Unsichtbares Einhorn – Theme (dunkel & hell) mit dem Unsichtbaren Rosa Einhorn als Maskottchen.

Das Einhorn ist rosa UND unsichtbar. Darum sieht man meistens nur Glanzpunkte entlang seiner
Kontur auf einem schwachen Schemen (in der Panel-Farbe des Themes). Ganz zu sehen ist es nur
bei einem Erfolg – und bei seinem seltenen Spezialauftritt: Dann erbricht es einen Regenbogen.
"""

from __future__ import annotations

import math

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(
    id="einhorn",
    name="Einhorn-Themes",
    description="Rosa, Lavendel und Glitzer – mit dem Unsichtbaren Rosa Einhorn (meistens unsichtbar).",
    icon="✧",
    version="1.0.0",
)

W, H = 24, 22  # Pixel → 24×11 Zellen

# Grund-Sprite, Blick nach rechts. P Fell, p Schatten, M Mähne/Schweif, h Horn, k Hufe, e Auge
SPRITE = [
    ".....................h..",
    "....................hh..",
    "...................hh...",
    "..............MMPPPh....",
    ".............MMPPPPPP...",
    "............MMPPPPePPP..",
    "...........MMMPPPPPPPPP.",
    "...........MMPPPP..PPpp.",
    "..........MMPPPP........",
    "..........MPPPPP........",
    "...MM....PPPPPPP........",
    "..MMM.PPPPPPPPPP........",
    ".MM..PPPPPPPPPPPP.......",
    ".M...PPPPPPPPPPPPp......",
    ".M...pPPPPPPPPPPPp......",
    "......PPPPPPPPPPp.......",
    "......PP.PP...PP.PP.....",
    "......PP.PP...PP.PP.....",
    "......pP.pP...pP.pP.....",
    "......PP.PP...PP.PP.....",
    "......kk.kk...kk.kk.....",
    "........................",
]

VISIBLE = {  # die seltene Sichtbarkeits-Panne
    "P": "#F7A8C8", "p": "#DE7FAA", "M": "#B9479A", "h": "#F3D36B", "k": "#9C6A8C",
    "e": "#2A1A2A", "O": "#5A2A4A",
}
GHOST = {  # fast unsichtbar: nur Theme-Farben, passt auf hell und dunkel
    "P": "$panel", "p": "$panel", "M": "$panel", "h": "$panel", "k": "$panel",
    "e": "$panel", "O": "$panel",
}
RAINBOW = {"1": "#E84A4A", "2": "#F59A3A", "3": "#F6D84A", "4": "#5CC46A", "5": "#4A8FE0",
           "6": "#9A5AD0"}
GLINTS = {**RAINBOW, "g": "$primary", "G": "#FFFFFF", "q": "#FFC3DD", "Y": "#FFE08A", "y": "#FFF6CF",
          "Z": "#B9C9DA", "D": "#7FBCEB"}
BODY = set("PpMhke")

Grid = list[list[str]]


def grid() -> Grid:
    return [list(r) for r in SPRITE]


def put(g: Grid, sprite: list[str], top: int, left: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, c in enumerate(row):
            if c != "." and 0 <= top + dy < H and 0 <= left + dx < W:
                g[top + dy][left + dx] = c


def outline_cells() -> list[tuple[int, int]]:
    """Konturpunkte rund um das Einhorn, im Uhrzeigersinn sortiert (für Glanz-Läufe)."""
    g = grid()
    cells = []
    for y in range(H):
        for x in range(W):
            if g[y][x] == "." and any(
                0 <= y + dy < H and 0 <= x + dx < W and g[y + dy][x + dx] in BODY
                for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0))
            ):
                cells.append((x, y))
    cx = sum(x for x, _ in cells) / len(cells)
    cy = sum(y for _, y in cells) / len(cells)
    return sorted(cells, key=lambda c: math.atan2(c[1] - cy, c[0] - cx))


OUTLINE = outline_cells()


def with_outline(g: Grid) -> Grid:
    out = [row[:] for row in g]
    for x, y in OUTLINE:
        out[y][x] = "O"
    return out


def render(g: Grid, palette: dict[str, str]) -> str:
    return pixel_art(["".join(r) for r in g], {**palette, **GLINTS})


def invisible(seed: int = 0, sweep: int | None = None, color: str = "g", eye: str = "p",
              effects: list[tuple[list[str], int, int]] = ()) -> str:
    """Fast unsichtbar: Körper in der Panel-Farbe des Themes (kaum Kontrast zum Hintergrund),
    dazu ein paar Glanzpunkte auf der Kontur – verteilt (``seed``) oder als Lauf (``sweep``)."""
    g = grid()
    g[5][18] = eye
    n = len(OUTLINE)
    if sweep is None:
        for j in range(4):
            x, y = OUTLINE[(seed * 11 + j * (n // 4)) % n]
            g[y][x] = "G" if (seed + j) % 2 else color
    else:
        for j in range(5):
            x, y = OUTLINE[(sweep - j) % n]
            g[y][x] = "G" if j == 0 else color
    g[0][21] = "Y" if seed % 2 else "y"  # die Hornspitze funkelt immer ein bisschen
    for sprite, top, left in effects:
        put(g, sprite, top, left)
    return render(g, GHOST)


def visible(eye: str = "e", effects: list[tuple[list[str], int, int]] = ()) -> str:
    """Sichtbarkeits-Panne: das ganze rosa Einhorn mit Kontur."""
    g = with_outline(grid())
    g[5][18] = eye
    for sprite, top, left in effects:
        put(g, sprite, top, left)
    return render(g, VISIBLE)


SPARK = [".y.", "yYy", ".y."]
HEART = ["q.q", "qqq", ".q."]
ZZZ = ["ZZZZ", "..Z.", ".Z..", "ZZZZ"]
Z_SMALL = ["ZZ", "ZZ"]
DROP = [".D.", "DDD", ".D."]

_IDLE = [invisible(i) for i in range(18)]


def rainbow(length: int, flow: int, puddle: int) -> list[tuple[list[str], int, int]]:
    """Regenbogen-Strahl aus dem Maul (ab Zeile 8, Spalten 20–23) und Pfütze am Boden."""
    bands = "123456"
    band = (bands[flow:] + bands[:flow])[:4]  # saubere Bänder, die von Frame zu Frame schimmern
    rows = [band] * min(length, 13)
    effects = [(rows, 8, 20)] if rows else []
    if puddle:
        pool = "123456"[:min(6, puddle + 2)]
        effects.append(([pool[-4:].rjust(4, ".")], 20, 20))
        effects.append(([pool], 21, 24 - len(pool)))
    return effects


# Spezialauftritt (selten): plötzlich sichtbar – und ihm wird schlecht
RAINBOW_FRAMES = [
    visible(),                                   # Ups, sichtbar!
    visible(eye="O"),                            # Augen zu … oh nein
    visible(eye="O", effects=rainbow(3, 0, 0)),
    visible(eye="O", effects=rainbow(8, 1, 0)),
    visible(eye="O", effects=rainbow(13, 2, 1)),
    visible(eye="O", effects=rainbow(13, 0, 3)),
    visible(eye="O", effects=rainbow(13, 1, 4)),
    visible(eye="O", effects=rainbow(13, 2, 4)),
    visible(effects=rainbow(0, 0, 4)),           # fertig – und stolz
    visible(effects=[*rainbow(0, 0, 4), (SPARK, 1, 3)]),
]

MASCOT = Mascot(
    frames={
        "idle": _IDLE,
        "working": [invisible(i, sweep=i * 3) for i in range(len(OUTLINE) // 3)],
        "success": [visible(effects=[(SPARK, 1, 3), (HEART, 9, 19)]),
                    visible(effects=[(SPARK, 3, 6), (HEART, 8, 20)]),
                    visible(effects=[(SPARK, 2, 4)])],
        "error": [invisible(i, color="q", effects=[(DROP, 7 + i, 20)]) for i in range(2)],
        "sleep": [invisible(i, color="Z", effects=[(ZZZ, 1 - (i % 2), 15)] if i % 2 else [(Z_SMALL, 2, 16)])
                  for i in range(4)],
    },
    interval={"idle": 0.6, "working": 0.12, "success": 0.45, "error": 0.6, "sleep": 1.4},
    quips={
        "idle": ["Du siehst mich nicht? Eben.", "Rosa. Und unsichtbar. Beides.",
                 "Ich bin genau hier.", "Ctrl+P – ich hör zu. Unsichtbar."],
        "working": ["Unsichtbar am Werk …", "Ich galoppiere …", "Glitzer wird verteilt …"],
        "success": ["Ups – jetzt hast du mich gesehen!", "Geschafft. Rosa!", "Magie."],
        "error": ["Das war … nicht ich.", "Selbst Magie hat Grenzen.", "Unsichtbar enttäuscht."],
        "sleep": ["Zzz … (unsichtbar)", "Träume in Rosa …"],
        "achievement": ['„{title}“ – unsichtbar verliehen.', 'Glitzer für dich!',
                        'Eine Trophäe. Rosa natürlich.', "Ich hab applaudiert. Hast du's gesehen? Eben."],
    },
    special=Special(RAINBOW_FRAMES, quip="Blöööarg … ein Regenbogen!", interval=0.4, repeats=1),
)

plugin.add_theme_family(
    "einhorn",
    "Unsichtbares Einhorn",
    dark=Theme(
        name="einhorn",
        primary="#F49AC2",      # Rosa
        secondary="#B9A2E8",    # Lavendel
        accent="#FFD6E8",
        foreground="#F1E6F0",
        background="#17121C",
        surface="#211A28",
        panel="#2E2438",
        success="#8FD6A4",
        warning="#F2C46D",
        error="#F07A8A",
        dark=True,
    ),
    light=Theme(
        name="einhorn-hell",
        primary="#B83A78",
        secondary="#6A4BB0",
        accent="#A8326A",
        foreground="#2B1F2A",
        background="#FFF6FA",
        surface="#F8E8F0",
        panel="#EED6E3",
        success="#2F7D4A",
        warning="#8F6410",
        error="#B8303E",
        dark=False,
    ),
    dark_description="Mitternachtsviolett mit rosa Glitzer.",
    light_description="Zuckerwatte bei Tageslicht.",
    mascot=MASCOT,
)
