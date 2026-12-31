"""Random qualifying players, who become real ones once their team is known."""

import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Player, UserTeam, UserTeamPlayer
from dl_fantasy.services import weeks
from dl_fantasy.services.draft.user_teams import drafted_ids, take_back
from dl_fantasy.services.rosters import Lineup
from dl_fantasy.services.sync.candidates import team_ids_of
from dl_fantasy.services.weeks import TEAMS_PER_EVENT


def resolve(db: Session, tournament_id: int, *, team_id: int | None = None) -> None:
    """Give "random qualifying players" a real one, once their team is known.

    ``team_id`` limits this to one user team.
    """
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    query = select(UserTeamPlayer).where(
        UserTeamPlayer.qualifier_id == tournament_id,
        UserTeamPlayer.player_id.is_(None),
    )
    if team_id is not None:
        query = query.where(UserTeamPlayer.user_team_id == team_id)
    rows = db.scalars(query.order_by(UserTeamPlayer.id)).all()
    if not rows:
        return
    teams = team_ids_of(db, tournament_id)
    if len(teams) < TEAMS_PER_EVENT:
        return
    lineup = Lineup(db)
    when = event.starts_at
    team_of = {p.id: lineup(p, when, teams) for p in db.scalars(select(Player))}
    replaced = lineup.replaced(when, teams)
    for row in rows:
        qualified = teams - set(row.known_team_ids)
        taken = drafted_ids(row.user_team)
        choices = [
            player_id
            for player_id, team in team_of.items()
            if team in qualified
            and player_id not in taken
            # They get the points of whom they have already.
            and not replaced.get(player_id, set()) & taken
        ]
        if choices:
            row.player_id = random.choice(choices)
            if any(e["player_id"] == row.player_id for e in row.user_team.offer):
                row.user_team.offer = []
            db.flush()


def forget(db: Session, tournament_id: int) -> None:
    """After a team was removed: its qualifying players are unknown again.

    They may have changed teams since, so this looks for anyone who isn't on a team
    that could be the qualifier.
    """
    found = weeks.event_of(db, tournament_id)
    if found is None:
        return
    _, event = found
    rows = db.scalars(
        select(UserTeamPlayer).where(
            UserTeamPlayer.qualifier_id == tournament_id,
            UserTeamPlayer.player_id.is_not(None),
        )
    ).all()
    teams = team_ids_of(db, tournament_id)
    lineup = Lineup(db)
    when = event.starts_at
    for row in rows:
        if row.player is None:
            continue
        # Someone who is missing now still counts, through their stand-in.
        on = {lineup(row.player, when, teams), lineup.roster(row.player, when)}
        if not on & (teams - set(row.known_team_ids)):
            row.player_id = None
    db.flush()


def update_known_teams(db: Session, tournament_id: int) -> None:
    """After the teams changed, and the qualifier is still to come.

    Whoever is added next is the qualifier, so a team that replaced a wrong one must
    count as known.
    """
    teams = sorted(team_ids_of(db, tournament_id))
    if len(teams) >= TEAMS_PER_EVENT:
        return
    for row in db.scalars(
        select(UserTeamPlayer).where(
            UserTeamPlayer.qualifier_id == tournament_id,
            UserTeamPlayer.player_id.is_(None),
        )
    ):
        row.known_team_ids = teams
    for team in db.scalars(select(UserTeam)):
        if any(entry["qualifier_id"] == tournament_id for entry in team.offer):
            team.offer = [
                {**entry, "known_team_ids": teams}
                if entry["qualifier_id"] == tournament_id
                else entry
                for entry in team.offer
            ]
    db.flush()


def forget_tournament(db: Session, tournament_id: int) -> None:
    """Before a tournament is deleted: nobody will qualify from it any more.

    Qualifying players who are still unknown are taken off and paid back. Known ones
    stay, like anyone else who was drafted.
    """
    for row in db.scalars(
        select(UserTeamPlayer).where(UserTeamPlayer.qualifier_id == tournament_id)
    ).all():
        if row.player_id is None:
            take_back(db, row.user_team, row.id, reimburse=True)
        else:
            row.qualifier = None
    for team in db.scalars(select(UserTeam)):
        if any(entry["qualifier_id"] == tournament_id for entry in team.offer):
            team.offer = []
    db.flush()
