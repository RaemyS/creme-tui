"""Kiesel – kleines Test-Theme für die UI-Tests des Kerns (wird ins temporäre Plugin-Verzeichnis kopiert).

Seit nur noch das Faultier eingebaut ist, braucht es für Tests wie „Theme-Wechsel erreicht alle
Sessions“ oder den Spezialauftritt eine zweite Familie mit eigenem Maskottchen. Absichtlich schlicht.
"""

from textual.theme import Theme

from creme.api import Mascot, Plugin, Special, pixel_art

PALETTE = {"K": "$foreground", "s": "#9A9A9A", "e": "#202020", "r": "#E0457B"}
BODY = [
    "..KKKKKK..",
    ".KssssssK.",
    "KsseeseesK",
    "KssssssssK",
    ".KssssssK.",
    "..KKKKKK..",
]
BLUSH = [row.replace("ss", "rr", 1) if i == 3 else row for i, row in enumerate(BODY)]

MASCOT = Mascot(
    frames={"idle": [pixel_art(BODY, PALETTE), pixel_art(BLUSH, PALETTE)]},
    interval={"idle": 0.6},
    quips={"idle": ["Ich liege hier gut."],
           "achievement": ["„{title}“ – rollt!", "Steinhart verdient: {title}.", "Kiesel nickt."]},
    special=Special([pixel_art(BLUSH, PALETTE)], quip="Kiesel errötet.", chance=0.04),
)

plugin = Plugin(id="kiesel", name="Kiesel", description="Test-Theme mit kleinem Maskottchen.", icon="•")
plugin.add_theme_family(
    "kiesel", "Kiesel",
    dark=Theme(name="kiesel", primary="#8FA3B8", foreground="#E6E6E6", background="#1E2226", dark=True),
    light=Theme(name="kiesel-hell", primary="#4E6175", foreground="#1E2226", background="#F2F2EE", dark=False),
    mascot=MASCOT,
)
