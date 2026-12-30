from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Team, TeamDetails, TeamLogo
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import deletion, match_history, team_logos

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
def update_team(
    team_id: schemas.Int32, payload: schemas.TeamPatch, db: DbSession
) -> Team:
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
def get_team(team_id: schemas.Int32, db: DbSession) -> Team:
    team = db.scalar(
        select(Team).where(Team.id == team_id).options(selectinload(Team.players))
    )
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    return team


@router.get("/{team_id}/matches", response_model=list[schemas.MatchSummary])
def list_team_matches(
    team_id: schemas.Int32, db: DbSession
) -> list[schemas.MatchSummary]:
    _ = get_team(team_id, db)
    return match_history.team_matches(db, team_id)


@router.get("/{team_id}/details", response_model=schemas.TeamDetails)
def get_team_details(team_id: schemas.Int32, db: DbSession) -> TeamDetails:
    _ = get_team(team_id, db)
    return db.get(TeamDetails, team_id) or TeamDetails(team_id=team_id)


@router.patch(
    "/{team_id}/details", response_model=schemas.TeamDetails, dependencies=[AdminOnly]
)
def set_team_details(
    team_id: schemas.Int32, payload: schemas.TeamDetails, db: DbSession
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


async def _read_logo(request: Request) -> bytes:
    """The request's body, refused as soon as it turns out to be too large."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > team_logos.MAX_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="The logo can be at most 1 MB",
            )
    return bytes(data)


@router.put(
    "/{team_id}/logo",
    response_model=schemas.TeamSummary,
    dependencies=[AdminOnly],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
def set_team_logo(
    team_id: schemas.Int32, data: Annotated[bytes, Depends(_read_logo)], db: DbSession
) -> Team:
    """Set or replace the logo. The request's body is the image file."""
    team = get_team(team_id, db)
    try:
        team_logos.set_logo(team, data)
    except team_logos.LogoError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    db.commit()
    return team


@router.get("/{team_id}/logo", response_class=Response)
def get_team_logo(
    team_id: schemas.Int32, db: DbSession, v: str | None = None
) -> Response:
    logo = db.get(TeamLogo, team_id)
    if logo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This team has no logo"
        )
    current = v == logo.version
    return Response(
        logo.data,
        media_type=logo.content_type,
        headers={
            "Cache-Control": (
                "public, max-age=31536000, immutable" if current else "no-cache"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete(
    "/{team_id}/logo",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[AdminOnly],
)
def delete_team_logo(team_id: schemas.Int32, db: DbSession) -> None:
    get_team(team_id, db).logo = None
    db.commit()


@router.delete(
    "/{team_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_team(team_id: schemas.Int32, db: DbSession) -> None:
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
