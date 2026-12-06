from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Player, User, UserTeam

router = APIRouter(prefix="/user-teams", tags=["user-teams"])

DbSession = Annotated[Session, Depends(get_db)]


def _reload_user_team(db: Session, team_id: int) -> UserTeam:
    """Re-query a user team with its players eager-loaded for serialization.

    Returns the team by id; the row is guaranteed to exist after a commit.
    """
    return db.get(UserTeam, team_id, options=[selectinload(UserTeam.players)])


@router.post("", response_model=schemas.UserTeam, status_code=status.HTTP_201_CREATED)
def create_user_team(payload: schemas.UserTeamCreate, db: DbSession) -> UserTeam:
    if db.get(User, payload.user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    duplicate = db.scalar(
        select(UserTeam).where(
            UserTeam.user_id == payload.user_id, UserTeam.name == payload.name
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user already has a team with this name",
        )
    user_team = UserTeam(name=payload.name, user_id=payload.user_id)
    db.add(user_team)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user already has a team with this name",
        ) from None
    return _reload_user_team(db, user_team.id)


@router.get("", response_model=list[schemas.UserTeamSummary])
def list_user_teams(db: DbSession) -> list[UserTeam]:
    return list(db.scalars(select(UserTeam).order_by(UserTeam.id)))


@router.get("/{user_team_id}", response_model=schemas.UserTeam)
def get_user_team(user_team_id: int, db: DbSession) -> UserTeam:
    user_team = db.scalar(
        select(UserTeam)
        .where(UserTeam.id == user_team_id)
        .options(selectinload(UserTeam.players))
    )
    if user_team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User team not found"
        )
    return user_team


@router.post("/{user_team_id}/players", response_model=schemas.UserTeam)
def add_player_to_user_team(
    user_team_id: int, payload: schemas.UserTeamAddPlayer, db: DbSession
) -> UserTeam:
    user_team = db.get(UserTeam, user_team_id)
    if user_team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User team not found"
        )
    player = db.get(Player, payload.player_id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Player not found"
        )
    if player in user_team.players:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Player is already in this user team",
        )
    user_team.players.append(player)
    db.commit()
    return _reload_user_team(db, user_team_id)


@router.delete("/{user_team_id}/players/{player_id}", response_model=schemas.UserTeam)
def remove_player_from_user_team(
    user_team_id: int, player_id: int, db: DbSession
) -> UserTeam:
    user_team = db.get(UserTeam, user_team_id)
    if user_team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User team not found"
        )
    player = db.get(Player, player_id)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Player not found"
        )
    if player not in user_team.players:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Player is not in this user team",
        )
    user_team.players.remove(player)
    db.commit()
    return _reload_user_team(db, user_team_id)
