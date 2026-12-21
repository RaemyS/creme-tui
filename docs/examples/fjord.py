"""Fjord – example theme from the README: cold water, warm light and a small whale.

A complete theme family: a dark and a light variant plus a pixel-art mascot with moods, a rare
special appearance and quips for achievements. Drop it into the plugin folder and press Ctrl+T.
"""

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

plugin = Plugin(id="fjord", name="Fjord theme", icon="≈", version="1.0.0", core="2.2.0",
                description="Cold water, warm light and a small whale.")

PALETTE = {
    "O": "#12202B",  # outline: keeps the whale visible on dark and light backgrounds
    "b": "#3F78A6", "m": "#CFE2EF",  # body, belly
    "e": "#0A1117", "W": "#FFFFFF",  # eye, highlight
    "w": "#2A86B0", "v": "#7CC6E3",  # water
    "s": "#A7DDF2", "h": "#EDE4C8",  # spout, narwhal horn
    "Z": "$foreground",              # sleep
}

WHALE = [  # 24 × 16 pixels = 24 × 8 cells; rows 0–3 are room for the spout
    "........................",
    "........................",
    "........................",
    "........................",
    "......OOOOOOOO..........",
    "....OObbbbbbbbOO.....OO.",
    "...ObbbbbbbbbbbbO...ObbO",
    "..ObbbbbbbbbbbbbbO.ObbO.",
    ".ObbWebbbbbbbbbbbbObbO..",
    ".ObbeebbbbbbbbbbbbbbO...",
    "ObbbbbbbbbbbbbbbbbbbO...",
    "OmmmmmmmmmmmmbbbbbO.....",
    ".OmmmmmmmmmmmmmmOO......",
    "..OOOOOOOOOOOOOO........",
]
WAVES = ["wwvwwwwvwwwwvwwwwvwwwwvw", "vwwwwvwwwwvwwwwvwwwwvwww"]
EYES = {"open": ("We", "ee"), "closed": ("bb", "ee"), "happy": ("ee", "bb"), "dizzy": ("eb", "be")}
SPOUTS = {
    "small": {2: (8, "s.s"), 3: (9, "s")},
    "big": {0: (5, "s...s...s"), 1: (6, "s..s..s"), 2: (7, "s.s.s"), 3: (9, "s")},
    "sleep": {0: (16, "Z.Z"), 1: (17, "Z"), 2: (14, "Z")},
    "horn": {1: (0, "h"), 2: (1, "h"), 3: (2, "h"), 4: (3, "h")},
}


def paint(rows: list[str], row: int, col: int, text: str) -> None:
    line = rows[row]
    painted = "".join(old if new == "." else new for old, new in zip(line[col:], text))
    rows[row] = line[:col] + painted + line[col + len(text):]


def frame(eyes: str = "open", extra: tuple[str, ...] = (), wave: int = 0) -> str:
    rows = list(WHALE)
    top, bottom = EYES[eyes]
    rows[8] = rows[8][:4] + top + rows[8][6:]
    rows[9] = rows[9][:4] + bottom + rows[9][6:]
    for name in extra:
        for row, (col, text) in SPOUTS[name].items():
            paint(rows, row, col, text)
    rows += [WAVES[wave % 2], WAVES[(wave + 1) % 2]]
    return pixel_art(rows, PALETTE)


MASCOT = Mascot(
    frames={
        "idle": [frame(wave=0), frame(wave=1), frame(wave=0), frame("closed", wave=1)],
        "working": [frame(extra=("small",), wave=0), frame(extra=("big",), wave=1)],
        "success": [frame("happy", ("big",), 0), frame("happy", ("big",), 1)],
        "error": [frame("dizzy", wave=0), frame("dizzy", wave=0)],
        "sleep": [frame("closed", ("sleep",), 0), frame("closed", wave=1)],
    },
    interval={"idle": 0.9, "working": 0.4, "sleep": 1.4},
    quips={
        "idle": ["The fjord is calm.", "Deep breath, deep dive.", "Anything to haul up today?"],
        "working": ["Diving …", "Down in the deep end."],
        "success": ["Splash!", "Back at the surface."],
        "error": ["Ran aground.", "That water was murky."],
        "sleep": ["Drifting …"],
        "achievement": ["“{title}” – worth a splash!", "A whale of an achievement: {title}.", "Spout of joy!"],
    },
    special=Special([frame(extra=("horn",), wave=0), frame("happy", ("horn",), 1)],
                    quip="Narwhal mode. Don't tell the others.", chance=0.04),
)

plugin.add_theme_family(
    "fjord", "Fjord",
    dark=Theme(name="fjord", dark=True, primary="#5FA8D3", secondary="#7FB7A4", accent="#F2B66D",
               foreground="#DCE7EF", background="#0F1A24", surface="#152330", panel="#1D3142",
               success="#7FC98F", warning="#F2C14E", error="#E4687A"),
    light=Theme(name="fjord-light", dark=False, primary="#1F6A96", secondary="#3F7F6B", accent="#B5651D",
                foreground="#13222E", background="#F3F7FA", surface="#E7EFF5", panel="#D6E3EC",
                success="#2E7D46", warning="#9A6A00", error="#B3263E"),
    mascot=MASCOT,
)
