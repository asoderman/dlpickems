"""Admin routes for sets of items: creating, importing and switching between them."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Item, ItemSet
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._checks import ensure_unique_name
from dl_fantasy.routers._db import DbSession, get_or_404
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.routers.items import items_of
from dl_fantasy.services import item_sets

router = APIRouter(prefix="/item-sets", tags=["items"], dependencies=[AdminOnly])


def _size(db: Session, item_set: ItemSet) -> int:
    query = select(func.count(Item.id)).where(Item.item_set_id == item_set.id)
    return db.scalar(query) or 0


def _to_response(db: Session, item_set: ItemSet) -> schemas.ItemSetSummary:
    return schemas.ItemSetSummary(
        id=item_set.id,
        name=item_set.name,
        is_active=item_set.is_active,
        size=_size(db, item_set),
    )


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


@router.get("", response_model=list[schemas.ItemSetSummary])
def list_item_sets(db: DbSession) -> list[schemas.ItemSetSummary]:
    rows = db.scalars(select(ItemSet).order_by(ItemSet.id)).all()
    return [_to_response(db, row) for row in rows]


@router.post(
    "", response_model=schemas.ItemSetSummary, status_code=status.HTTP_201_CREATED
)
def create_item_set(
    payload: schemas.ItemSetCreate, db: DbSession
) -> schemas.ItemSetSummary:
    """Add a set: empty, a copy of another, or from a file. It isn't active yet."""
    ensure_unique_name(db, ItemSet, payload.name, label="item set")
    item_set = item_sets.create(db, payload.name, payload.items)
    db.commit()
    return _to_response(db, item_set)


@router.get("/{set_id}/items", response_model=list[schemas.Item])
def list_items_of_set(set_id: schemas.Int32, db: DbSession) -> list[schemas.Item]:
    return items_of(db, get_or_404(db, ItemSet, set_id, "Item set").id)


@router.patch("/{set_id}", response_model=schemas.ItemSetSummary)
def rename_item_set(
    set_id: schemas.Int32, payload: schemas.ItemSetPatch, db: DbSession
) -> schemas.ItemSetSummary:
    item_set = get_or_404(db, ItemSet, set_id, "Item set")
    ensure_unique_name(
        db, ItemSet, payload.name, label="item set", exclude_id=item_set.id
    )
    item_set.name = payload.name
    db.commit()
    return _to_response(db, item_set)


@router.post("/{set_id}/activate", response_model=schemas.ItemSetSummary)
def activate_item_set(set_id: schemas.Int32, db: DbSession) -> schemas.ItemSetSummary:
    """Use this set in the draft from now on, instead of the active one."""
    item_sets.lock(db)
    item_set = get_or_404(db, ItemSet, set_id, "Item set")
    if _size(db, item_set) == 0:
        raise _conflict("This set has no items yet")
    item_sets.activate(db, item_set)
    db.commit()
    return _to_response(db, item_set)


@router.delete("/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
@retry_if_changed
def delete_item_set(set_id: schemas.Int32, db: DbSession) -> None:
    item_sets.lock(db)
    item_set = get_or_404(db, ItemSet, set_id, "Item set")
    if item_set.is_active:
        raise _conflict("Make another set active before deleting this one")
    item_sets.delete(db, item_set)
    db.commit()
