from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.routers._auth import CurrentUser
from dl_fantasy.services import draft_service

router = APIRouter(prefix="/draft", tags=["draft"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("/offer", response_model=schemas.DraftOffer)
def get_draft_offer(db: DbSession, user: CurrentUser) -> schemas.DraftOffer:
    offer = draft_service.get_active_offer(db, user.id)
    return draft_service.offer_to_schema(db, offer)


@router.post("/accept", response_model=schemas.DraftOffer)
def accept_draft_offer(
    payload: schemas.DraftAccept, db: DbSession, user: CurrentUser
) -> schemas.DraftOffer:
    try:
        next_offer = draft_service.accept_offer(
            db, user_id=user.id, offer_id=payload.offer_id, player_id=payload.player_id
        )
    except draft_service.DraftOfferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return draft_service.offer_to_schema(db, next_offer)


@router.get("/team", response_model=schemas.UserTeam)
def get_draft_team(db: DbSession, user: CurrentUser) -> schemas.UserTeam:
    team = draft_service.get_or_create_default_team(db, user)
    return draft_service.user_team_to_schema(team)
