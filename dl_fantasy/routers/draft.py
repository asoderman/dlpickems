"""Drafting a team for the current week. The rules are in ``draft_service``."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.routers._auth import AdminOnly, CurrentUser
from dl_fantasy.services import draft_service, weeks

router = APIRouter(prefix="/draft", tags=["draft"])

DbSession = Annotated[Session, Depends(get_db)]


def _attempt(work: Callable[[], schemas.Draft]) -> schemas.Draft:
    try:
        return work()
    except draft_service.DraftError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/info", response_model=schemas.DraftInfo)
def get_draft_info(db: DbSession) -> schemas.DraftInfo:
    at = weeks.now()
    plan = weeks.current(db, at)
    settings = weeks.settings(db)
    # A week keeps the budget it opened with.
    week = None if plan is None else weeks.find(db, plan)
    return schemas.DraftInfo(
        week=None
        if plan is None
        else schemas.WeekInfo(
            name=plan.name,
            starts_at=plan.starts_at,
            locks_at=plan.locks_at,
            status=weeks.status(db, plan, at),
        ),
        budget=settings.budget if week is None else week.budget,
        lock_minutes=settings.lock_minutes,
        reroll_cost=draft_service.REROLL_COST,
        price_per_game=draft_service.PRICE_PER_GAME,
        twitch_channel=settings.twitch_channel,
        demo_weeks=[
            schemas.DemoWeek(starts_on=past.starts_on, name=past.name)
            for past in weeks.with_results(db, at)
        ],
    )


@router.get("", response_model=schemas.Draft)
def get_draft(db: DbSession, user: CurrentUser) -> schemas.Draft:
    return draft_service.get_draft(db, user.id)


@router.post("/accept", response_model=schemas.Draft)
def accept(
    payload: schemas.DraftAccept, db: DbSession, user: CurrentUser
) -> schemas.Draft:
    return _attempt(
        lambda: draft_service.accept(db, user.id, payload.offer_id, payload.choice)
    )


@router.post("/reroll", response_model=schemas.Draft)
def reroll(
    payload: schemas.DraftReroll, db: DbSession, user: CurrentUser
) -> schemas.Draft:
    return _attempt(lambda: draft_service.reroll(db, user.id, payload.offer_id))


@router.post("/sell", response_model=schemas.Draft)
def sell(payload: schemas.DraftSell, db: DbSession, user: CurrentUser) -> schemas.Draft:
    return _attempt(lambda: draft_service.sell(db, user.id, payload.slot_id))


@router.post("/fill", response_model=schemas.Draft)
def fill(db: DbSession, user: CurrentUser) -> schemas.Draft:
    return _attempt(lambda: draft_service.fill(db, user.id))


@router.get("/settings", response_model=schemas.DraftSettings, dependencies=[AdminOnly])
def get_settings(db: DbSession) -> schemas.DraftSettings:
    return schemas.DraftSettings.model_validate(weeks.settings(db))


@router.patch(
    "/settings", response_model=schemas.DraftSettings, dependencies=[AdminOnly]
)
def update_settings(
    payload: schemas.DraftSettingsPatch, db: DbSession
) -> schemas.DraftSettings:
    settings = weeks.settings(db)
    for name, value in payload.model_dump(exclude_none=True).items():
        setattr(settings, name, value)
    db.add(settings)
    db.commit()
    return schemas.DraftSettings.model_validate(settings)
