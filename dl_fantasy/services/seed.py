"""Idempotent seed data for the scoring engine.

Ensures exactly one default :class:`ScoringScheme` and the base set of
:class:`Item` modifiers exist. Safe to call on every app start or from a script;
items are only created while there are none. Effect values are tunable by
admins afterwards, so seeding never overwrites existing edits.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    DEFAULT_SCHEME_POINTS,
    Item,
    ItemEffect,
    ScoringScheme,
    Stat,
)

DEFAULT_SCHEME_NAME = "Default"

# name -> description -> list of (stat, multiplier, add_points)
SEED_ITEMS: dict[str, tuple[str, list[tuple[Stat, float, float]]]] = {
    "Glass Cannon": (
        "Boost damage scoring at the cost of points per death.",
        [(Stat.DAMAGE, 1.25, 0.0), (Stat.DEATHS, 1.0, -1.0)],
    ),
    "Close Quarters": ("Slightly boost damage scoring.", [(Stat.DAMAGE, 1.1, 0.0)]),
    "Healing Booster": ("Boost healing scoring.", [(Stat.HEALING, 1.25, 0.0)]),
    "Trophy Collector": ("Boost kill scoring.", [(Stat.KILLS, 1.25, 0.0)]),
    "Golden Goose Egg": (
        "Boost net worth scoring, small damage penalty.",
        [(Stat.NET_WORTH, 1.0, 1.0), (Stat.DAMAGE, 0.9, 0.0)],
    ),
    "Cursed Relic": (
        "Reduce damage scoring and boost assists.",
        [(Stat.DAMAGE, 0.9, 0.0), (Stat.ASSISTS, 1.2, 0.0)],
    ),
}


# Seed item name -> in-game icon key (frontend/src/assets/items/<key>.webp).
SEED_ITEM_ICONS: dict[str, str] = {
    "Glass Cannon": "weapon/glass_cannon",
    "Close Quarters": "weapon/close_quarters",
    "Healing Booster": "vitality/healing_booster",
    "Trophy Collector": "vitality/trophy_collector",
    "Golden Goose Egg": "spirit/goose_egg",
    "Cursed Relic": "spirit/curse",
}


# Seed item name -> its price in the game's shop.
SEED_ITEM_PRICES: dict[str, int] = {
    "Glass Cannon": 6400,
    "Close Quarters": 800,
    "Healing Booster": 1600,
    "Trophy Collector": 1600,
    "Golden Goose Egg": 800,
    "Cursed Relic": 6400,
}


def ensure_default_scheme(db: Session) -> ScoringScheme:
    """Return the default scheme, creating it (and un-setting any others)."""
    scheme = db.scalar(select(ScoringScheme).where(ScoringScheme.is_default.is_(True)))
    if scheme is not None:
        return scheme
    scheme = db.scalar(
        select(ScoringScheme).where(ScoringScheme.name == DEFAULT_SCHEME_NAME)
    )
    if scheme is not None:
        scheme.is_default = True
        db.commit()
        return scheme
    scheme = ScoringScheme(
        name=DEFAULT_SCHEME_NAME,
        points=dict(DEFAULT_SCHEME_POINTS),
        is_default=True,
    )
    db.add(scheme)
    db.commit()
    db.refresh(scheme)
    return scheme


def ensure_seed_items(db: Session) -> list[Item]:
    """Create the seed items in a database without items. Returns the new items.

    Once there are items the admins own the list, so ones they deleted or renamed
    don't come back on the next start.
    """
    items: list[Item] = []
    if db.scalar(select(Item.id).limit(1)) is not None:
        return items
    for name, (description, effects) in SEED_ITEMS.items():
        item = db.scalar(select(Item).where(Item.name == name))
        if item is None:
            item = Item(
                name=name,
                description=description,
                icon=SEED_ITEM_ICONS.get(name),
                price=SEED_ITEM_PRICES[name],
            )
            db.add(item)
            db.flush()
            for stat, multiplier, add_points in effects:
                db.add(
                    ItemEffect(
                        item_id=item.id,
                        stat=stat,
                        multiplier=multiplier,
                        add_points=add_points,
                    )
                )
            items.append(item)
    db.commit()
    return items


def seed_default_scoring(db: Session) -> tuple[ScoringScheme, list[Item]]:
    """Idempotently seed the default scheme and items. Returns ``(scheme, items)``."""
    scheme = ensure_default_scheme(db)
    items = ensure_seed_items(db)
    return scheme, items
