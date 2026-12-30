"""How a draft did compared with others."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import User, UserScore, UserTeam, Week
from dl_fantasy.services import weeks


def percentile(total: float, others: Collection[float]) -> float | None:
    """The share of ``others`` it beat, from 0 to 100. Ties count half.

    None without anyone to compare with.
    """
    if not others:
        return None
    beaten = sum(other < total for other in others)
    tied = sum(other == total for other in others)
    return round(100 * (beaten + tied / 2) / len(others), 2)


def _totals(db: Session, week_ids: Collection[int]) -> dict[int, dict[int, float]]:
    """Week id -> what each of its scored teams got, by the team's id."""
    by_week: dict[int, dict[int, float]] = {}
    for week_id, team_id, total in db.execute(
        select(UserTeam.week_id, UserTeam.id, UserScore.total)
        .join(UserScore, UserScore.user_team_id == UserTeam.id)
        .where(UserTeam.week_id.in_(week_ids))
    ):
        by_week.setdefault(week_id, {})[team_id] = round(total, 2)
    return by_week


def other_scores(db: Session, team: UserTeam) -> list[float]:
    """What the other teams of the same week got, lowest first."""
    if team.week_id is None:
        return []
    totals = _totals(db, {team.week_id}).get(team.week_id, {})
    return sorted(total for key, total in totals.items() if key != team.id)


def standings(db: Session, week_ids: Collection[int]) -> dict[int, schemas.Standing]:
    """Where every scored team of these weeks ended up, by the team's id."""
    result: dict[int, schemas.Standing] = {}
    for totals in _totals(db, week_ids).values():
        for team_id, total in totals.items():
            others = [other for key, other in totals.items() if key != team_id]
            result[team_id] = schemas.Standing(
                # Equal points share a rank, as on the leaderboard.
                rank=1 + sum(other > total for other in others),
                drafts=len(totals),
                percentile=percentile(total, others),
            )
    return result


def of_user(db: Session, user: User) -> list[schemas.UserResult]:
    """The user's scored teams, newest week first."""
    names = {plan.starts_on: plan.name for plan in weeks.plans(db)}
    rows = db.execute(
        select(UserTeam.id, UserScore.total, Week)
        .join(UserScore, UserScore.user_team_id == UserTeam.id)
        .join(Week, Week.id == UserTeam.week_id)
        .where(UserTeam.user_id == user.id)
        .order_by(Week.starts_on.desc())
    ).all()
    places = standings(db, {week.id for _, _, week in rows})
    return [
        schemas.UserResult(
            user_team_id=team_id,
            week_name=names[week.starts_on],
            points=total,
            standing=places[team_id],
            final=week.closed,
        )
        for team_id, total, week in rows
        if week.starts_on in names
    ]
