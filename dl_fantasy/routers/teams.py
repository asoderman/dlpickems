from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Team, TeamDetails
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import deletion, match_history

router = APIRouter(prefix="/teams", tags=["teams"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "",
    response_model=schemas.Team,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
def create_team(payload: schemas.TeamCreate, db: DbSession) -> Team:
    if db.scalar(select(Team).where(Team.name == payload.name)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A team with this name already exists",
        )
    team = Team(name=payload.name)
    db.add(team)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A team with this name already exists",
        ) from None
    db.refresh(team)
    return team


@router.patch("/{team_id}", response_model=schemas.Team, dependencies=[AdminOnly])
def update_team(team_id: int, payload: schemas.TeamPatch, db: DbSession) -> Team:
    team = db.scalar(
        select(Team).where(Team.id == team_id).options(selectinload(Team.players))
    )
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    if (
        db.scalar(select(Team.id).where(Team.name == payload.name, Team.id != team_id))
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A team with this name already exists",
        )
    team.name = payload.name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A team with this name already exists",
        ) from None
    db.refresh(team)
    return team


@router.get("", response_model=list[schemas.TeamSummary])
def list_teams(db: DbSession) -> list[Team]:
    return list(db.scalars(select(Team).order_by(Team.id)))


# Registered before "/{team_id}", which would otherwise claim this path.
@router.get("/details", response_model=list[schemas.TeamDetailsRow])
def list_team_details(db: DbSession) -> list[TeamDetails]:
    """Every team's saved details; teams without any are left out."""
    return list(db.scalars(select(TeamDetails).order_by(TeamDetails.team_id)))


@router.get("/{team_id}", response_model=schemas.Team)
def get_team(team_id: int, db: DbSession) -> Team:
    team = db.scalar(
        select(Team).where(Team.id == team_id).options(selectinload(Team.players))
    )
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    return team


@router.get("/{team_id}/matches", response_model=list[schemas.MatchSummary])
def list_team_matches(team_id: int, db: DbSession) -> list[schemas.MatchSummary]:
    _ = get_team(team_id, db)
    return match_history.team_matches(db, team_id)


@router.get("/{team_id}/details", response_model=schemas.TeamDetails)
def get_team_details(team_id: int, db: DbSession) -> TeamDetails:
    _ = get_team(team_id, db)
    return db.get(TeamDetails, team_id) or TeamDetails(team_id=team_id)


@router.patch(
    "/{team_id}/details", response_model=schemas.TeamDetails, dependencies=[AdminOnly]
)
def set_team_details(
    team_id: int, payload: schemas.TeamDetails, db: DbSession
) -> TeamDetails:
    """Set the region or Deadfrag page used when reviewing events.

    Only fields present in the request change; an explicit ``null`` clears one.
    """
    _ = get_team(team_id, db)
    details = db.get(TeamDetails, team_id)
    if details is None:
        details = TeamDetails(team_id=team_id)
        db.add(details)
    for name in payload.model_fields_set:
        setattr(details, name, getattr(payload, name))
    db.commit()
    return details


@router.delete(
    "/{team_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_team(team_id: int, db: DbSession) -> None:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    try:
        deletion.delete_team(db, team)
    except deletion.TeamInUseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
    db.commit()
