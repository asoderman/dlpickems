"""Reading user teams. They only change through the draft."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import UserTeam, UserTeamPlayer
from dl_fantasy.routers._auth import OptionalUser
from dl_fantasy.services import draft_service

router = APIRouter(prefix="/user-teams", tags=["user-teams"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[schemas.UserTeamSummary])
def list_user_teams(db: DbSession) -> list[UserTeam]:
    return list(db.scalars(select(UserTeam).order_by(UserTeam.id)))


@router.get("/{user_team_id}", response_model=schemas.UserTeam)
def get_user_team(
    user_team_id: schemas.Int32, db: DbSession, user: OptionalUser
) -> schemas.UserTeam:
    roster = selectinload(UserTeam.roster)
    user_team = db.scalar(
        select(UserTeam)
        .where(UserTeam.id == user_team_id)
        .options(
            roster.selectinload(UserTeamPlayer.player),
            roster.selectinload(UserTeamPlayer.items),
        )
    )
    if user_team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User team not found"
        )
    (shown,) = draft_service.visible_teams(db, [user_team], user)
    return shown
