from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import UserTeam, UserTeamPlayer
from dl_fantasy.services import draft_service

router = APIRouter(prefix="/draft", tags=["draft"])

DbSession = Annotated[Session, Depends(get_db)]


def _ensure_default_user(db: DbSession) -> int:
    """Get-or-create the single default drafter and return their user id."""
    user = draft_service.get_or_create_default_user(db)
    draft_service.get_or_create_default_team(db, user)
    return user.id


@router.get("/offer", response_model=schemas.DraftOffer)
def get_draft_offer(db: DbSession) -> schemas.DraftOffer:
    user_id = _ensure_default_user(db)
    offer = draft_service.get_active_offer(db, user_id)
    return draft_service.offer_to_schema(db, offer)


@router.post("/accept", response_model=schemas.DraftOffer)
def accept_draft_offer(
    payload: schemas.DraftAccept, db: DbSession
) -> schemas.DraftOffer:
    user_id = _ensure_default_user(db)
    try:
        next_offer = draft_service.accept_offer(
            db, user_id=user_id, offer_id=payload.offer_id, player_id=payload.player_id
        )
    except draft_service.DraftOfferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return draft_service.offer_to_schema(db, next_offer)


@router.get("/team", response_model=schemas.UserTeam)
def get_draft_team(db: DbSession) -> UserTeam:
    user = draft_service.get_or_create_default_user(db)
    team = draft_service.get_or_create_default_team(db, user)
    return (
        db.scalar(
            select(UserTeam)
            .where(UserTeam.id == team.id)
            .options(selectinload(UserTeam.roster).selectinload(UserTeamPlayer.player))
        )
        or team
    )
