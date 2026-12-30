"""Admins changing what someone drafted. Users change their own through ``draft``."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import UserTeam, UserTeamPlayer
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.services import draft_service
from dl_fantasy.services.draft_service import DraftError

router = APIRouter(prefix="/drafts", tags=["drafts"], dependencies=[AdminOnly])

DbSession = Annotated[Session, Depends(get_db)]


def _to_schema(team: UserTeam) -> schemas.AdminDraft:
    return schemas.AdminDraft(
        id=team.id,
        user_id=team.user_id,
        user_name=team.user.display_name,
        souls=team.souls,
        autofilled=team.autofilled,
        players=draft_service.user_team_to_schema(team).players,
        score=None if team.score is None else team.score.total,
    )


def _change(db: Session, draft_id: int, work: Callable[[UserTeam], None]) -> UserTeam:
    team = db.get(UserTeam, draft_id)
    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found"
        )
    try:
        work(team)
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The user just changed this draft; look again",
        ) from None
    except DraftError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
    return team


@router.get("", response_model=list[schemas.AdminDraft])
def list_drafts(week_id: schemas.Int32, db: DbSession) -> list[schemas.AdminDraft]:
    """Everyone's draft of a week, also while others can't see the players yet."""
    roster = selectinload(UserTeam.roster)
    teams = db.scalars(
        select(UserTeam)
        .where(UserTeam.week_id == week_id)
        .order_by(UserTeam.id)
        .options(
            selectinload(UserTeam.user),
            selectinload(UserTeam.score),
            roster.selectinload(UserTeamPlayer.player),
            roster.selectinload(UserTeamPlayer.items),
        )
    )
    return [_to_schema(team) for team in teams]


@router.delete("/{draft_id}/players/{slot_id}", response_model=schemas.AdminDraft)
def remove_drafted_player(
    draft_id: schemas.Int32, slot_id: schemas.Int32, reimburse: bool, db: DbSession
) -> schemas.AdminDraft:
    """Take a player off a team, giving back their full price or nothing."""
    return _to_schema(
        _change(
            db,
            draft_id,
            lambda team: draft_service.take_back(
                db, team, slot_id, reimburse=reimburse
            ),
        )
    )


@router.post("/{draft_id}/souls", response_model=schemas.AdminDraft)
def give_souls(
    draft_id: schemas.Int32, payload: schemas.SoulsGift, db: DbSession
) -> schemas.AdminDraft:
    """Add souls, or take some with a negative amount."""
    return _to_schema(
        _change(
            db, draft_id, lambda team: draft_service.give_souls(team, payload.amount)
        )
    )


@router.delete("/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(draft_id: schemas.Int32, db: DbSession) -> None:
    """Delete a draft with its score. If the week is open, the user starts over."""
    _change(db, draft_id, db.delete)
