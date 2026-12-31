"""Reading user teams. They only change through the draft."""

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from dl_fantasy import schemas
from dl_fantasy.models import UserTeam, UserTeamPlayer
from dl_fantasy.routers._auth import CurrentUser, OptionalUser
from dl_fantasy.routers._db import DbSession, not_found
from dl_fantasy.services import results
from dl_fantasy.services.draft import responses

router = APIRouter(prefix="/user-teams", tags=["user-teams"])


# Before the route below, which would take "mine" for an id.
@router.get("/mine", response_model=list[schemas.UserResult])
def list_my_results(db: DbSession, user: CurrentUser) -> list[schemas.UserResult]:
    """The signed-in user's scored teams, newest week first."""
    return results.of_user(db, user)


@router.get("/{user_team_id}", response_model=schemas.UserTeam)
def get_user_team(
    user_team_id: schemas.Int32, db: DbSession, user: OptionalUser
) -> schemas.UserTeam:
    roster = selectinload(UserTeam.roster)
    user_team = db.scalar(
        select(UserTeam)
        .where(UserTeam.id == user_team_id)
        .options(
            roster.selectinload(UserTeamPlayer.player),
            roster.selectinload(UserTeamPlayer.items),
        )
    )
    if user_team is None:
        raise not_found("User team")
    (shown,) = responses.visible_teams(db, [user_team], user)
    return shown
