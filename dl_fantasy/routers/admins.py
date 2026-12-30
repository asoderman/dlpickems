"""Who is an admin."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import User, UserRole
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.services import steam_ids, users

router = APIRouter(prefix="/admins", tags=["admins"], dependencies=[AdminOnly])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[schemas.UserSummary])
def list_admins(db: DbSession) -> list[User]:
    return list(
        db.scalars(select(User).where(User.role == UserRole.ADMIN).order_by(User.id))
    )


@router.post("", response_model=schemas.UserSummary)
def add_admin(payload: schemas.AdminAdd, db: DbSession) -> User:
    """Make someone an admin, even if they have never signed in."""
    try:
        steam_id = steam_ids.parse_steam_id(payload.steam)
    except steam_ids.SteamUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    name = steam_ids.fetch_display_name(steam_id)
    return users.save_user(db, steam_id, name, UserRole.ADMIN)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_admin(user_id: schemas.Int32, db: DbSession) -> None:
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Admin not found"
        )
    try:
        users.remove_admin(db, user)
    except users.LastAdminError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
