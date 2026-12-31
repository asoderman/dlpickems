"""Idempotent seed data for the scoring engine.

Ensures exactly one default :class:`ScoringScheme` and the base set of
:class:`Item` modifiers exist. Safe to call on every app start or from a script;
items are only created while there is no set of them. Effect values are tunable by
admins afterwards, so seeding never overwrites existing edits.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import DEFAULT_SCHEME_POINTS, Item, ItemSet, ScoringScheme
from dl_fantasy.services import item_sets

DEFAULT_SCHEME_NAME = "Default"

# As exported from the admin page, so it can also be imported there.
logger = logging.getLogger(__name__)

ITEMS_FILE = Path(__file__).resolve().parent.parent.parent / "seed_data" / "items.json"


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
    """Create the seed item set in a database without any. Returns the new items.

    Once there is a set the admins own it, so items they deleted or renamed
    don't come back on the next start.
    """
    if db.scalar(select(ItemSet.id).limit(1)) is not None:
        return []
    if not ITEMS_FILE.exists():
        # In Docker, seed_data is a volume, which doesn't get files added later.
        logger.warning("%s is missing, so there are no items yet", ITEMS_FILE)
        item_sets.ensure_active(db)
        db.commit()
        return []
    file = schemas.ItemSetFile.model_validate_json(ITEMS_FILE.read_text("utf-8"))
    item_sets.activate(db, item_sets.create(db, file.name, file.items))
    db.commit()
    return list(db.scalars(select(Item).order_by(Item.id)))


def seed_default_scoring(db: Session) -> tuple[ScoringScheme, list[Item]]:
    """Idempotently seed the default scheme and items. Returns ``(scheme, items)``."""
    scheme = ensure_default_scheme(db)
    items = ensure_seed_items(db)
    return scheme, items
