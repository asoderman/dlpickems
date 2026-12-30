"""Drafting for a week that was already played, without an account.

The visitor's browser keeps their team and souls; nothing is stored here. That is
also why it is not checked whether they could afford it.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Item
from dl_fantasy.services import draft_service, scoring, seed, weeks

router = APIRouter(prefix="/demo", tags=["demo"])

DbSession = Annotated[Session, Depends(get_db)]


def _plan(db: Session, starts_on: date | None) -> weeks.WeekPlan:
    """The week the visitor chose, or else the latest one."""
    for plan in weeks.with_results(db, weeks.now()):
        if starts_on is None or plan.starts_on == starts_on:
            return plan
    raise HTTPException(status_code=404, detail="There are no results to try yet")


def _known_players(pool: draft_service.Pool) -> draft_service.Pool:
    """The week is over, so nobody is still to qualify."""
    return draft_service.Pool(prices=pool.prices, qualifiers={}, items=pool.items)


@router.post("/offer", response_model=list[schemas.DraftPlayer])
def demo_offer(
    payload: schemas.DemoOfferRequest, db: DbSession
) -> list[schemas.DraftPlayer]:
    pool = _known_players(draft_service.build_pool(db, _plan(db, payload.week)))
    offer = draft_service.make_offer(pool, set(payload.player_ids), payload.reach)
    return draft_service.offer_to_schema(db, offer)


@router.post("/fill", response_model=list[schemas.DraftPlayer])
def demo_fill(payload: schemas.DemoTeam, db: DbSession) -> list[schemas.DraftPlayer]:
    """Free players for the rest of the team."""
    pool = _known_players(draft_service.build_pool(db, _plan(db, payload.week)))
    missing = draft_service.MAX_TEAM_SIZE - len(payload.player_ids)
    entries = draft_service.random_fill(pool, set(payload.player_ids), missing)
    return draft_service.offer_to_schema(db, entries)


@router.post("/score", response_model=schemas.TestScoreResult)
def demo_score(payload: schemas.DemoLineup, db: DbSession) -> schemas.TestScoreResult:
    plan = _plan(db, payload.week)
    lineup: list[tuple[int, list[Item]]] = [
        (
            pick.player_id,
            list(db.scalars(select(Item).where(Item.id.in_(pick.item_ids)))),
        )
        for pick in payload.players
    ]
    scheme = seed.ensure_default_scheme(db)
    return scoring.score_lineup(
        db, scheme, lineup, scoring.match_ids(db, plan.tournament_ids)
    )
