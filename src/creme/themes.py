"""Theme-Regeln und Theme-Auswahl.

Regel: Jedes Theme ist eine *Familie* aus genau einer dunklen und genau einer hellen Variante
(``ThemeSpec.family``). Nur vollständige Familien werden registriert. So funktioniert jedes Theme
bei Tag und Nacht und auch die zufällige Auswahl nach Variante.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any

from creme import i18n
from creme.api import ID_RE, Plugin, Setting, ThemeSpec
from creme.i18n import tr

if TYPE_CHECKING:
    from creme.registry import Registry

VARIANT_LABEL = {"dark": tr("dark"), "light": tr("light")}


def validate_families(specs: Iterable[ThemeSpec]) -> tuple[list[ThemeSpec], list[str]]:
    """Teilt Theme-Varianten in gültige (vollständige Familien) und Problemmeldungen auf."""
    families: dict[str, list[ThemeSpec]] = {}
    problems: list[str] = []
    for spec in specs:
        if not spec.family:
            problems.append(tr("Theme {name!r} belongs to no family – create themes with "
                               "Plugin.add_theme_family(...) (light + dark).",
                               name=spec.name))
            continue
        if not ID_RE.match(spec.family):
            problems.append(tr("Theme {name!r}: invalid family ID {family!r}.", name=spec.name, family=spec.family))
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
            problems.append(tr("Theme {family!r} needs a light and a dark variant – missing: {variants}.",
                               family=family, variants=', '.join(missing)))
        if doubled:
            problems.append(tr("Theme {family!r} has several variants for: {variants}.",
                               family=family, variants=', '.join(doubled)))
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

VARIANT_CHOICES = [("both", tr("Light and dark")), ("dark", tr("Dark variants only")),
                   ("light", tr("Light variants only"))]


def appearance_settings(registry_getter: Callable[[], Registry]) -> Plugin:
    """Pseudo-Plugin mit den Darstellungs-Einstellungen von cremetui (für den Einstellungs-Dialog).

    Wird nicht registriert – es nutzt nur dieselbe Einstellungs-Mechanik wie Plugins.
    """
    def family_choices() -> list[tuple[str, str]]:
        return families(registry_getter().themes.values())

    return Plugin(
        APPEARANCE_ID,
        tr("General"),
        tr("Language, display, random theme and updates of cremetui."),
        icon="◐",
        settings=[
            Setting("language", "Language / Sprache", tr("Takes effect after a restart."), kind="choice",
                    default=i18n.language(), choices=i18n.languages, group=tr("Display")),
            Setting("animations", tr("Animations"),
                    tr("Mascot, logo and small effects. Off = calm interface. Takes effect after a restart."),
                    kind="bool", default=True, group=tr("Display")),
            Setting("splash", tr("Start screen"),
                    tr("Animated start log with all plugins (about 6 s, any key skips it)."), kind="bool",
                    default=True, group=tr("Display")),
            Setting("random_theme", tr("Random theme on every start"),
                    tr("Picks one of the available themes at random on start."), kind="bool", default=False,
                    group=tr("Random theme")),
            Setting("random_variants", tr("Variants for the random pick"),
                    tr("Which variants are eligible."), kind="choice", default="both",
                    choices=VARIANT_CHOICES, group=tr("Random theme")),
            Setting("random_exclude", tr("Exclude from the random pick"),
                    tr("Marked themes are never picked at random (you can still select them by hand)."),
                    kind="multi", default=[], choices=family_choices, group=tr("Random theme")),
            Setting("achievements", tr("Show achievements"),
                    tr("Messages, mascot quips and the “Achievements” tab. When off, counting continues silently "
                       "and nothing is lost."), kind="bool", default=True, group=tr("Display")),
            Setting("update_check", tr("Check for updates on start"),
                    tr("Asks origin/main and the plugin repos in the background (only when installed from git). If there "
                       "is something, “Update cremetui” appears at the top of the list."),
                    kind="bool", default=True, group=tr("Updates")),
        ],
    )


def appearance_values(store_entry: dict[str, Any] | None) -> dict[str, Any]:
    values: dict[str, Any] = {"language": i18n.language(), "random_theme": False,
                              "random_variants": "both", "random_exclude": [],
                              "achievements": True, "animations": True, "splash": True, "update_check": True}
    values.update(store_entry or {})
    if values["language"] not in dict(i18n.languages()):  # z.B. entferntes Sprachpaket
        values["language"] = i18n.language()
    return values
