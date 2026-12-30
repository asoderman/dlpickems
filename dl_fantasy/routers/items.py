"""Admin CRUD for scoring items (player modifiers) and their effects."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Item, ItemEffect
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._checks import ensure_unique_name
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import draft_service

router = APIRouter(prefix="/items", tags=["items"])

DbSession = Annotated[Session, Depends(get_db)]


def _load_item(db: Session, item_id: int) -> Item:
    item = db.scalar(
        select(Item).where(Item.id == item_id).options(selectinload(Item.effects))
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


def _to_item_response(item: Item) -> schemas.Item:
    effects = [
        schemas.StatEffect(
            stat=e.stat, multiplier=e.multiplier, add_points=e.add_points
        )
        for e in sorted(item.effects, key=lambda e: e.stat.value)
    ]
    return schemas.Item(
        id=item.id,
        name=item.name,
        description=item.description,
        icon=item.icon,
        price=item.price,
        effects=effects,
    )


def _replace_effects(
    item: Item, effects: list[schemas.StatEffect], db: Session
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


@router.post(
    "",
    response_model=schemas.Item,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
def create_item(payload: schemas.ItemCreate, db: DbSession) -> schemas.Item:
    ensure_unique_name(db, Item, payload.name, label="item")
    item = Item(
        name=payload.name,
        description=payload.description,
        icon=payload.icon or None,  # "" means no icon, as in update_item
        price=payload.price,
    )
    db.add(item)
    _replace_effects(item, payload.effects, db)
    db.commit()
    return _to_item_response(_load_item(db, item.id))


@router.get("", response_model=list[schemas.Item])
def list_items(db: DbSession) -> list[schemas.Item]:
    items = db.scalars(
        select(Item).options(selectinload(Item.effects)).order_by(Item.id)
    )
    return [_to_item_response(item) for item in items]


@router.get("/{item_id}", response_model=schemas.Item)
def get_item(item_id: schemas.Int32, db: DbSession) -> schemas.Item:
    return _to_item_response(_load_item(db, item_id))


@router.patch("/{item_id}", response_model=schemas.Item, dependencies=[AdminOnly])
def update_item(
    item_id: schemas.Int32, payload: schemas.ItemPatch, db: DbSession
) -> schemas.Item:
    item = _load_item(db, item_id)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        ensure_unique_name(db, Item, payload.name, label="item", exclude_id=item.id)
        item.name = payload.name
    if "description" in fields and payload.description is not None:
        item.description = payload.description
    if "icon" in fields:
        item.icon = payload.icon or None
    if payload.price is not None:
        item.price = payload.price
    if "effects" in fields and payload.effects is not None:
        _replace_effects(item, payload.effects, db)
    db.commit()
    return _to_item_response(_load_item(db, item_id))


@router.delete(
    "/{item_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_item(item_id: schemas.Int32, db: DbSession) -> None:
    item = _load_item(db, item_id)
    draft_service.forget_item(db, item)
    db.delete(item)
    db.commit()
