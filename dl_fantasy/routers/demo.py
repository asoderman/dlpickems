"""Drafting for a week that was already played, without an account.

The visitor's browser keeps their team and souls; nothing is stored here. That is
also why it is not checked whether they could afford it.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Item
from dl_fantasy.routers._db import DbSession
from dl_fantasy.routers._limits import RateLimit
from dl_fantasy.services import results, scoring, seed, weeks
from dl_fantasy.services.draft import offers, responses, simulate, user_teams

# Building an offer takes several queries. People click far slower than this.
rate_limit = RateLimit(120)

router = APIRouter(prefix="/demo", tags=["demo"], dependencies=[Depends(rate_limit)])


def _plan(db: Session, starts_on: date | None) -> weeks.WeekPlan:
    """The week the visitor chose, or else the latest one."""
    for plan in weeks.with_results(db, weeks.now()):
        if starts_on is None or plan.starts_on == starts_on:
            return plan
    raise HTTPException(status_code=404, detail="There are no results to try yet")


def _known_players(pool: offers.Pool) -> offers.Pool:
    """The week is over, so nobody is still to qualify."""
    return offers.Pool(prices=pool.prices, qualifiers={}, items=pool.items)


@router.post("/offer", response_model=list[schemas.DraftPlayer])
def demo_offer(
    payload: schemas.DemoOfferRequest, db: DbSession
) -> list[schemas.DraftPlayer]:
    pool = _known_players(offers.build_pool(db, _plan(db, payload.week)))
    offer = offers.make_offer(pool, set(payload.player_ids), payload.reach)
    return responses.offer_to_schema(db, offer)


@router.post("/fill", response_model=list[schemas.DraftPlayer])
def demo_fill(payload: schemas.DemoTeam, db: DbSession) -> list[schemas.DraftPlayer]:
    """Free players for the rest of the team."""
    pool = _known_players(offers.build_pool(db, _plan(db, payload.week)))
    missing = user_teams.MAX_TEAM_SIZE - len(payload.player_ids)
    entries = offers.random_fill(pool, set(payload.player_ids), missing)
    return responses.offer_to_schema(db, entries)


@router.post("/score", response_model=schemas.DemoResult)
def demo_score(payload: schemas.DemoLineup, db: DbSession) -> schemas.DemoResult:
    """The team's score, compared with simulated drafts of the same week."""
    plan = _plan(db, payload.week)
    lineup: list[tuple[int, list[Item]]] = [
        (
            pick.player_id,
            list(
                db.scalars(
                    select(Item).where(Item.id.in_(pick.item_ids)).order_by(Item.id)
                )
            ),
        )
        for pick in payload.players
    ]
    scheme = seed.ensure_default_scheme(db)
    match_ids = scoring.match_ids(db, plan.tournament_ids)
    result = scoring.score_lineup(db, scheme, lineup, match_ids)
    pool = _known_players(offers.build_pool(db, plan))
    # Seeded by the week, so the same team always gets the same percentile.
    sample = simulate.sample(
        pool, weeks.budget(db, weeks.now()), seed=plan.starts_on.toordinal()
    )
    totals = scoring.lineup_totals(db, scheme, sample, match_ids)
    return schemas.DemoResult(
        **result.model_dump(),
        percentile=results.percentile(result.total, totals),
        sample_size=len(totals),
        other_scores=sorted(totals),
    )
