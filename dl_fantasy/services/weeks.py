"""Weeks of Night Shifts: which events they have, and when their draft is open.

People draft once a week, from the players of every region. A week's events are the
numbered Night Shifts that start in it, so weeks follow the schedule on their own.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    DraftSettings,
    Match,
    MatchCandidate,
    PlayerMatchStats,
    Region,
    TournamentEvent,
    TournamentTeam,
    UserTeam,
    UserTeamPlayer,
    Week,
)

# How many teams play each Night Shift. The last one comes from a qualifier.
TEAMS_PER_EVENT = 3
# A grand final is a best of three.
FINAL_WINS = 2


class WeekStatus(StrEnum):
    # An event has too few teams to draft from.
    WAITING = "waiting"
    OPEN = "open"
    LOCKED = "locked"


@dataclass(frozen=True)
class WeekPlan:
    """A week's events, whether or not anyone has drafted for it."""

    starts_on: date
    # In the order they start.
    events: list[TournamentEvent]
    lock_minutes: int

    @property
    def name(self) -> str:
        first = self.events[0].starts_at
        return f"Week of {first:%B} {first.day}, {first.year}"

    @property
    def starts_at(self) -> datetime:
        """When the first region plays, normally Europe."""
        return self.events[0].starts_at

    @property
    def locks_at(self) -> datetime:
        return self.starts_at + timedelta(minutes=self.lock_minutes)

    @property
    def ends_at(self) -> datetime:
        return max(event.ends_at for event in self.events)

    @property
    def tournament_ids(self) -> list[int]:
        return [event.tournament_id for event in self.events]


def now() -> datetime:
    return datetime.now(UTC)


def budget(db: Session, at: datetime) -> int:
    """What a draft starts with. A week keeps the budget it opened with."""
    plan = current(db, at)
    week = None if plan is None else find(db, plan)
    return settings(db).budget if week is None else week.budget


def monday(when: datetime) -> date:
    day = when.date()
    return day - timedelta(days=day.weekday())


def settings(db: Session) -> DraftSettings:
    """The saved settings, or the defaults, which are not added to the session."""
    return db.get(DraftSettings, 1) or DraftSettings(
        id=1, budget=24_000, lock_minutes=30, twitch_channel="deadlocknightshift"
    )


def plans(db: Session) -> list[WeekPlan]:
    """Every week with a Night Shift, oldest first."""
    lock_minutes = settings(db).lock_minutes
    weeks: dict[date, list[TournamentEvent]] = {}
    for event in db.scalars(
        select(TournamentEvent)
        .where(TournamentEvent.series_number.is_not(None))
        .order_by(TournamentEvent.starts_at, TournamentEvent.id)
    ):
        weeks.setdefault(monday(event.starts_at), []).append(event)
    return [
        WeekPlan(starts_on, events, lock_minutes)
        for starts_on, events in sorted(weeks.items())
    ]


def event_of(
    db: Session, tournament_id: int
) -> tuple[WeekPlan, TournamentEvent] | None:
    """A Night Shift and its week. None for other tournaments: nobody drafts those."""
    for plan in plans(db):
        for event in plan.events:
            if event.tournament_id == tournament_id:
                return plan, event
    return None


def find(db: Session, plan: WeekPlan) -> Week | None:
    return db.scalar(select(Week).where(Week.starts_on == plan.starts_on))


def get_or_create(db: Session, plan: WeekPlan) -> Week:
    week = find(db, plan)
    if week is None:
        week = Week(starts_on=plan.starts_on, budget=settings(db).budget)
        db.add(week)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            week = find(db, plan)
            if week is None:
                raise
    return week


def finalists(db: Session, tournament_id: int) -> set[int] | None:
    """The two teams of a Night Shift's grand final, or None until it is decided.

    The final is played last, and whoever wins two games of it wins.
    """
    rows = db.execute(
        select(Match.team1_id, Match.team2_id, MatchCandidate.winning_side)
        .outerjoin(
            MatchCandidate, MatchCandidate.valve_match_id == Match.valve_match_id
        )
        .where(Match.tournament_id == tournament_id)
        .order_by(Match.date_played, Match.id)
    ).all()
    if not rows:
        return None
    teams = {rows[-1][0], rows[-1][1]}
    wins = Counter(
        (team1, team2)[side]
        for team1, team2, side in rows
        if {team1, team2} == teams and side is not None
    )
    return teams if max(wins.values(), default=0) >= FINAL_WINS else None


def missing_results(db: Session, plan: WeekPlan) -> list[Region]:
    """The regions whose matches are not all imported."""
    known = team_ids(db, plan)
    missing: list[Region] = []
    for event in plan.events:
        played = {
            team
            for pair in db.execute(
                select(Match.team1_id, Match.team2_id).where(
                    Match.tournament_id == event.tournament_id
                )
            )
            for team in pair
        }
        # The match before the final has the third team, entered or not.
        if (
            finalists(db, event.tournament_id) is None
            or len(played) < TEAMS_PER_EVENT
            or not known[event.tournament_id] <= played
        ):
            missing.append(event.region)
    return missing


def enter_finalists(db: Session, plan: WeekPlan) -> None:
    """Both finalists also play their region's next Night Shift.

    Teams that an admin already entered there are left alone.
    """
    for event in plan.events:
        teams = finalists(db, event.tournament_id)
        following = db.scalar(
            select(TournamentEvent)
            .where(
                TournamentEvent.region == event.region,
                TournamentEvent.series_number.is_not(None),
                TournamentEvent.starts_at > event.starts_at,
            )
            .order_by(TournamentEvent.starts_at)
            .limit(1)
        )
        if teams is None or following is None:
            continue
        entered = select(TournamentTeam.team_id).where(
            TournamentTeam.tournament_id == following.tournament_id
        )
        if db.scalar(entered.limit(1)) is None:
            db.add_all(
                TournamentTeam(tournament_id=following.tournament_id, team_id=team_id)
                for team_id in sorted(teams)
            )
    db.flush()


def _has_teams(db: Session, week: Week | None) -> bool:
    return (
        week is not None
        and db.scalar(
            select(UserTeamPlayer.id)
            .join(UserTeam)
            .where(UserTeam.week_id == week.id)
            .limit(1)
        )
        is not None
    )


def _is_over(db: Session, plan: WeekPlan, following: WeekPlan) -> bool:
    """Whether the draft can move on from a locked week to the one after it."""
    week = find(db, plan)
    if week is not None and week.closed:
        return True
    if _has_teams(db, week):
        return False
    # Nobody waits for scores, only for the results that set the next prices. Once
    # people drafted on them, a later correction doesn't take that away.
    return _has_teams(db, find(db, following)) or not missing_results(db, plan)


def current(db: Session, at: datetime) -> WeekPlan | None:
    """The week to show on the draft page.

    A locked week stays until all its results are in, and scored if anyone drafted
    for it: the next week's prices and teams depend on them.
    """
    every = plans(db)
    locked = [plan for plan in every if plan.locks_at <= at]
    upcoming = [plan for plan in every if plan.locks_at > at]
    if not upcoming:
        return locked[-1] if locked else None
    if locked and not _is_over(db, locked[-1], upcoming[0]):
        return locked[-1]
    return upcoming[0]


def team_ids(db: Session, plan: WeekPlan) -> dict[int, set[int]]:
    """Tournament id -> the teams known to take part."""
    teams: dict[int, set[int]] = {tid: set() for tid in plan.tournament_ids}
    for row in db.scalars(
        select(TournamentTeam).where(
            TournamentTeam.tournament_id.in_(plan.tournament_ids)
        )
    ):
        teams[row.tournament_id].add(row.team_id)
    return teams


def status(db: Session, plan: WeekPlan, at: datetime) -> WeekStatus:
    if plan.locks_at <= at:
        return WeekStatus.LOCKED
    # Opening with a region missing would leave its players out of early drafts.
    if any(len(t) < TEAMS_PER_EVENT - 1 for t in team_ids(db, plan).values()):
        return WeekStatus.WAITING
    return WeekStatus.OPEN


def games_played(db: Session, plan: WeekPlan) -> dict[int, int]:
    """Player id -> how many games they played that week."""
    return {
        player_id: games
        for player_id, games in db.execute(
            select(PlayerMatchStats.player_id, func.count())
            .join(Match, Match.id == PlayerMatchStats.match_id)
            .where(Match.tournament_id.in_(plan.tournament_ids))
            .group_by(PlayerMatchStats.player_id)
        )
    }


def games_before(db: Session, plan: WeekPlan) -> dict[int, int]:
    """Games in the latest earlier week with results: weeks can be skipped."""
    for earlier in reversed(plans(db)):
        if earlier.starts_on < plan.starts_on and (games := games_played(db, earlier)):
            return games
    return {}


def with_results(db: Session, at: datetime) -> list[WeekPlan]:
    """The weeks that are over and have results, newest first."""
    return [
        plan
        for plan in reversed(plans(db))
        if plan.ends_at <= at and games_played(db, plan)
    ]


def latest_with_results(db: Session, at: datetime) -> WeekPlan | None:
    return next(iter(with_results(db, at)), None)


def follow_moved(db: Session, old: date, new: date) -> None:
    """After an event moved: if it was the last of its week, the drafts move along."""
    week = db.scalar(select(Week).where(Week.starts_on == old))
    if week is None or any(plan.starts_on == old for plan in plans(db)):
        return
    if db.scalar(select(Week.id).where(Week.starts_on == new)) is None:
        week.starts_on = new
        db.flush()
