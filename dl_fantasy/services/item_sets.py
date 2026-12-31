"""Sets of items, one of which is active: the draft only offers items from that one."""

from collections.abc import Iterable, Sequence

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Item, ItemEffect, ItemSet
from dl_fantasy.services.draft import changes

DEFAULT_NAME = "Default"


def replace_effects(
    item: Item, effects: Iterable[schemas.StatEffect], db: Session
) -> None:
    """Replace the item's effects with the given list.

    Clearing the collection marks the old rows for deletion via the
    ``delete-orphan`` cascade. They are flushed out first: a single flush inserts
    before it deletes, which breaks the one-effect-per-stat constraint.
    """
    item.effects.clear()
    db.flush()
    for effect in effects:
        item.effects.append(
            ItemEffect(
                stat=effect.stat,
                multiplier=effect.multiplier,
                add_points=effect.add_points,
            )
        )
    db.flush()


def create(db: Session, name: str, entries: Sequence[schemas.ItemSetEntry]) -> ItemSet:
    """Add a set with these items. It isn't active yet. The caller commits."""
    item_set = ItemSet(name=name, is_active=False)
    db.add(item_set)
    db.flush()
    for entry in entries:
        item = Item(
            item_set_id=item_set.id,
            name=entry.name,
            description=entry.description,
            icon=entry.icon or None,
            price=entry.price,
        )
        db.add(item)
        replace_effects(item, entry.effects, db)
    return item_set


def lock(db: Session) -> None:
    """Wait for others who switch or delete sets. Call it before reading any.

    An update that changes nothing, because SQLite has no ``SELECT ... FOR UPDATE``.
    """
    db.execute(update(ItemSet).values(is_active=ItemSet.is_active))


def activate(db: Session, item_set: ItemSet) -> None:
    """Offer items from this set from now on. The caller commits.

    Players who were drafted or are on offer keep the items they have.
    """
    db.execute(update(ItemSet).values(is_active=ItemSet.id == item_set.id))
    db.expire(item_set, ["is_active"])


def ensure_active(db: Session) -> ItemSet:
    """The active set. There is one, unless the database is still empty."""
    active = db.scalar(select(ItemSet).where(ItemSet.is_active))
    if active is None:
        first = db.scalar(select(ItemSet).order_by(ItemSet.id).limit(1))
        active = first or create(db, DEFAULT_NAME, [])
        activate(db, active)
    return active


def delete(db: Session, item_set: ItemSet) -> None:
    """Delete a set, also taking its items off drafted players. The caller commits."""
    for item in db.scalars(select(Item).where(Item.item_set_id == item_set.id)):
        changes.forget_item(db, item)
    db.delete(item_set)
