"""Theme-Regeln und Theme-Auswahl.

Regel: Jedes Theme ist eine *Familie* aus genau einer dunklen und genau einer hellen Variante
(``ThemeSpec.family``). Nur vollständige Familien werden registriert. So funktioniert jedes Theme
bei Tag und Nacht und auch die zufällige Auswahl nach Variante.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any

from creme.api import ID_RE, Plugin, Setting, ThemeSpec

if TYPE_CHECKING:
    from creme.registry import Registry

VARIANT_LABEL = {"dark": "dunkel", "light": "hell"}


def validate_families(specs: Iterable[ThemeSpec]) -> tuple[list[ThemeSpec], list[str]]:
    """Teilt Theme-Varianten in gültige (vollständige Familien) und Problemmeldungen auf."""
    families: dict[str, list[ThemeSpec]] = {}
    problems: list[str] = []
    for spec in specs:
        if not spec.family:
            problems.append(f"Theme {spec.name!r} gehört zu keiner Familie – "
                            "Themes mit Plugin.add_theme_family(...) anlegen (hell + dunkel).")
            continue
        if not ID_RE.match(spec.family):
            problems.append(f"Theme {spec.name!r}: ungültige Familien-ID {spec.family!r}.")
            continue
        families.setdefault(spec.family, []).append(spec)

    valid: list[ThemeSpec] = []
    for family, members in families.items():
        by_variant: dict[str, list[ThemeSpec]] = {"dark": [], "light": []}
        for spec in members:
            by_variant[spec.variant].append(spec)
        missing = [VARIANT_LABEL[v] for v, items in by_variant.items() if not items]
        doubled = [VARIANT_LABEL[v] for v, items in by_variant.items() if len(items) > 1]
        if missing:
            problems.append(f"Theme {family!r} braucht eine helle und eine dunkle Variante – "
                            f"es fehlt: {', '.join(missing)}.")
        if doubled:
            problems.append(f"Theme {family!r} hat mehrere Varianten für: {', '.join(doubled)}.")
        if not missing and not doubled:
            valid.extend(members)
    return valid, problems


def families(specs: Iterable[ThemeSpec]) -> list[tuple[str, str]]:
    """(Familien-ID, Anzeigename) aller Familien, sortiert nach Anzeigename."""
    seen: dict[str, str] = {}
    for spec in specs:
        if spec.family and spec.family not in seen:
            seen[spec.family] = spec.family_label or spec.family
    return sorted(seen.items(), key=lambda item: item[1].lower())


def pick_random(
    specs: Sequence[ThemeSpec],
    variants: str = "both",
    exclude: Iterable[str] = (),
    rng: random.Random | None = None,
) -> ThemeSpec | None:
    """Zufällige Variante gemäss Filter. ``variants``: 'both', 'dark' oder 'light'.
    ``exclude``: ausgeschlossene Familien-IDs. ``None``, wenn nichts übrig bleibt."""
    excluded = set(exclude)
    pool = [s for s in specs
            if s.family not in excluded and (variants == "both" or s.variant == variants)]
    if not pool:
        return None
    return (rng or random).choice(pool)


# --------------------------------------------------------------------------- Kern-Einstellungen

APPEARANCE_ID = "creme"  # Schlüssel in settings.json

VARIANT_CHOICES = [("both", "Hell und dunkel"), ("dark", "Nur dunkle Varianten"),
                   ("light", "Nur helle Varianten")]


def appearance_settings(registry_getter: Callable[[], Registry]) -> Plugin:
    """Pseudo-Plugin mit den Darstellungs-Einstellungen von cremetui (für den Einstellungs-Dialog).

    Wird nicht registriert – es nutzt nur dieselbe Einstellungs-Mechanik wie Plugins.
    """
    def family_choices() -> list[tuple[str, str]]:
        return families(registry_getter().themes.values())

    return Plugin(
        APPEARANCE_ID,
        "Darstellung",
        "Theme-Auswahl und Anzeige von cremetui.",
        icon="◐",
        settings=[
            Setting("random_theme", "Zufälliges Theme bei jedem Start",
                    "Wählt beim Start zufällig eines der verfügbaren Themes.", kind="bool", default=False),
            Setting("random_variants", "Varianten für den Zufall",
                    "Welche Varianten in Frage kommen.", kind="choice", default="both",
                    choices=VARIANT_CHOICES),
            Setting("random_exclude", "Vom Zufall ausschliessen",
                    "Markierte Themes werden nie zufällig gewählt (manuell bleiben sie wählbar).",
                    kind="multi", default=[], choices=family_choices),
            Setting("achievements", "Achievements anzeigen",
                    "Meldungen, Maskottchen-Sprüche und Tab „Achievements“. Ausgeschaltet wird still "
                    "weitergezählt, nichts geht verloren.", kind="bool", default=True),
        ],
    )


def appearance_values(store_entry: dict[str, Any] | None) -> dict[str, Any]:
    values: dict[str, Any] = {"random_theme": False, "random_variants": "both", "random_exclude": [],
                              "achievements": True}
    values.update(store_entry or {})
    return values
