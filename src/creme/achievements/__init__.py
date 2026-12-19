"""Achievements: ein bewusst unsinniges (und ab und zu ernstes) Abzeichen-System.

Die App meldet Ereignisse an den :class:`AchievementBus`; Regeln im Katalog entscheiden, was
erreicht ist. Siehe ``engine.py`` (Ablauf, Garantien), ``icons.py`` (Pixelbilder) und
``catalog.py`` (alle Achievements).
"""

from creme.achievements.engine import (
    FILTER_LABEL,
    FILTERS,
    Achievement,
    AchievementBus,
    AchievementEngine,
    AppEvent,
    Icon,
    Stats,
    check_catalog,
    track,
)

__all__ = ["FILTERS", "FILTER_LABEL", "Achievement", "AchievementBus", "AchievementEngine", "AppEvent",
           "Icon", "Stats", "check_catalog", "default_catalog", "placeholder_icon", "track"]


def default_catalog() -> list[Achievement]:
    from creme.achievements.catalog import CATALOG

    return list(CATALOG)


def placeholder_icon() -> Icon:
    """Gemeinsames Bild für noch nicht erhaltene Achievements."""
    from creme.achievements.icons import badge

    return badge("medal", "locked", "question")
