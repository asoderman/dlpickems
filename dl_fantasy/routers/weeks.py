"""Scoring the weeks people drafted for."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import UserTeam, Week
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import draft_service, scoring, seed, weeks
from dl_fantasy.services.weeks import WeekPlan, WeekStatus

router = APIRouter(prefix="/weeks", tags=["weeks"], dependencies=[AdminOnly])

DbSession = Annotated[Session, Depends(get_db)]


def _summary(db: Session, week: Week | None, plan: WeekPlan) -> schemas.WeekSummary:
    teams = (
        0
        if week is None
        else db.scalar(
            select(func.count(UserTeam.id)).where(
                UserTeam.week_id == week.id, UserTeam.roster.any()
            )
        )
    )
    return schemas.WeekSummary(
        id=None if week is None else week.id,
        starts_on=plan.starts_on,
        name=plan.name,
        status=weeks.status(db, plan, weeks.now()),
        ends_at=plan.ends_at,
        budget=weeks.settings(db).budget if week is None else week.budget,
        teams=teams or 0,
        matches=len(scoring.match_ids(db, plan.tournament_ids)),
        missing=weeks.missing_results(db, plan),
        scored_at=None if week is None else week.scored_at,
        outdated=week is not None and scoring.is_outdated(db, week, plan),
        closed=week is not None and week.closed,
    )


@router.get("", response_model=list[schemas.WeekSummary])
def list_weeks(db: DbSession) -> list[schemas.WeekSummary]:
    """The weeks people drafted for and the latest one that locked, newest first."""
    at = weeks.now()
    plans = weeks.plans(db)
    rows = {week.starts_on: week for week in db.scalars(select(Week))}
    locked = [plan.starts_on for plan in plans if plan.locks_at <= at][-1:]
    return [
        _summary(db, rows.get(plan.starts_on), plan)
        for plan in reversed(plans)
        if plan.starts_on in rows or plan.starts_on in locked
    ]


@router.post("/{starts_on}/score", response_model=schemas.WeekSummary)
@retry_if_changed
def score_week(
    starts_on: date, db: DbSession, close: bool = False
) -> schemas.WeekSummary:
    """Score, or score again, every team of a week under the default scheme.

    Once every region's results are in, this also closes the week, which opens the
    next draft. ``close`` does so without them, for a week that was cancelled.
    """
    plan = next((p for p in weeks.plans(db) if p.starts_on == starts_on), None)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Week not found"
        )
    at = weeks.now()
    if weeks.status(db, plan, at) is not WeekStatus.LOCKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Teams can still change; score the week after it locks",
        )
    if close and at < plan.ends_at:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This week's last event isn't over yet",
        )
    if not close and not scoring.match_ids(db, plan.tournament_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Import this week's matches first",
        )
    week = weeks.get_or_create(db, plan)
    # In case players were added to the qualifying team since.
    for tournament_id in plan.tournament_ids:
        draft_service.resolve_qualifiers(db, tournament_id)
    scoring.score_week(db, week, plan, seed.ensure_default_scheme(db), at)
    if close or not weeks.missing_results(db, plan):
        week.closed = True
        weeks.enter_finalists(db, plan)
    db.commit()
    return _summary(db, week, plan)
