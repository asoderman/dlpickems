from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import User, UserTeam, UserTeamPlayer
from dl_fantasy.routers._auth import AdminOnly, OptionalUser
from dl_fantasy.services import draft_service

router = APIRouter(prefix="/users", tags=["users"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[schemas.UserSummary], dependencies=[AdminOnly])
def list_users(db: DbSession) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)))


@router.get("/{user_id}", response_model=schemas.User)
def get_user(
    user_id: schemas.Int32, db: DbSession, viewer: OptionalUser
) -> schemas.User:
    roster = selectinload(User.user_teams).selectinload(UserTeam.roster)
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            roster.selectinload(UserTeamPlayer.player),
            roster.selectinload(UserTeamPlayer.items),
        )
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    return schemas.User(
        id=user.id,
        display_name=user.display_name,
        user_teams=draft_service.visible_teams(db, user.user_teams, viewer),
    )
