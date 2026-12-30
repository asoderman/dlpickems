from fastapi import APIRouter
from sqlalchemy import func, select

from dl_fantasy import schemas
from dl_fantasy.models import User, UserScore, UserTeam, Week
from dl_fantasy.routers._auth import OptionalUser
from dl_fantasy.routers._db import DbSession, not_found
from dl_fantasy.services import weeks

router = APIRouter(prefix="/leaderboards", tags=["leaderboards"])


MAX_ROWS = 100


@router.get("", response_model=schemas.Leaderboard)
def get_leaderboard(
    db: DbSession, user: OptionalUser, week_id: schemas.Int32 | None = None
) -> schemas.Leaderboard:
    """The standings of one week, or of every week added up."""
    names = {plan.starts_on: plan.name for plan in weeks.plans(db)}
    scored = [
        schemas.LeaderboardWeek(id=week.id, name=names[week.starts_on])
        for week in db.scalars(
            select(Week)
            .where(
                Week.scored_at.is_not(None),
                # Not when nobody drafted for it.
                Week.id.in_(select(UserTeam.week_id).join(UserScore)),
            )
            .order_by(Week.starts_on.desc())
        )
        if week.starts_on in names
    ]
    query = (
        select(
            User.id,
            User.display_name,
            func.max(UserTeam.id),
            func.sum(UserScore.total).label("points"),
        )
        .join(UserTeam, UserTeam.user_id == User.id)
        .join(UserScore, UserScore.user_team_id == UserTeam.id)
        .group_by(User.id)
        .order_by(func.sum(UserScore.total).desc(), User.id)
    )
    if week_id is not None:
        if week_id not in {week.id for week in scored}:
            raise not_found("Week")
        query = query.where(UserTeam.week_id == week_id)

    rows: list[schemas.LeaderboardRow] = []
    for place, (user_id, name, team_id, total) in enumerate(db.execute(query), start=1):
        points = round(total, 2)
        # Equal points share a rank.
        tied = bool(rows) and rows[-1].points == points
        rows.append(
            schemas.LeaderboardRow(
                rank=rows[-1].rank if tied else place,
                user_id=user_id,
                user_name=name,
                user_team_id=None if week_id is None else team_id,
                points=points,
            )
        )
    return schemas.Leaderboard(
        weeks=scored,
        total=len(rows),
        rows=rows[:MAX_ROWS],
        mine=next(
            (row for row in rows if user is not None and row.user_id == user.id), None
        ),
    )
