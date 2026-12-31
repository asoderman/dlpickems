"""Deleting players and teams, including references no foreign key covers.

SQLite gives a freed id to the next new row, so an id left behind in JSON could
later point at the wrong player or team.
"""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Match,
    MatchCandidate,
    MatchParticipant,
    Player,
    ReviewItem,
    ReviewKind,
    ReviewStatus,
    StandIn,
    Team,
)
from dl_fantasy.services import accounts, rosters, stand_ins
from dl_fantasy.services.draft import changes


class TeamInUseError(ValueError):
    """The team has played matches, which can't exist without it."""


def delete_player(db: Session, player: Player) -> None:
    """Delete a player, their stats, accounts and fantasy roster spots.

    Matches they played stay. Their own accounts are unknown there again.
    """
    for candidate in db.scalars(select(MatchCandidate)):
        kept = {
            account_id: player_id
            for account_id, player_id in (candidate.overrides or {}).items()
            if player_id != player.id
        }
        if kept != (candidate.overrides or {}):
            candidate.overrides = kept
    matches = []
    for row in db.scalars(
        select(MatchParticipant).where(MatchParticipant.player_id == player.id)
    ).all():
        row.player_id = None
        row.manual = False
        matches.append(row.match)
    _forget_suggestions(db, ("player_id",), player.id)
    changes.forget_player(db, player.id)
    stand_ins.forget_player(db, player.id)
    db.delete(player)
    db.flush()
    # If they were picked by hand, the account goes back to whoever owns it.
    for match in matches:
        accounts.apply_participants(db, match)


def delete_team(db: Session, team: Team) -> None:
    """Delete a team that has no matches; its players are left without a team."""
    if db.scalar(
        select(Match.id)
        .where(or_(Match.team1_id == team.id, Match.team2_id == team.id))
        .limit(1)
    ):
        raise TeamInUseError(
            f"{team.name} has played matches. Delete those matches first."
        )
    _forget_suggestions(db, ("team_id", "from_team_id", "to_team_id"), team.id)
    player_ids = set(db.scalars(select(Player.id).where(Player.team_id == team.id)))
    # Its entries go with it.
    player_ids |= set(
        db.scalars(
            select(StandIn.player_id).where(
                StandIn.team_id == team.id, StandIn.player_id.is_not(None)
            )
        )
    )
    rosters.forget_team(db, team.id)
    db.delete(team)
    db.flush()
    changes.drop_absent_players(db, player_ids)


def _forget_suggestions(db: Session, fields: tuple[str, ...], deleted_id: int) -> None:
    for item in db.scalars(select(ReviewItem)).all():
        # A rejected account is keyed by its Steam id, so it must stay rejected.
        if item.kind is ReviewKind.ACCOUNT and item.status is not ReviewStatus.PENDING:
            continue
        if any(item.payload.get(field) == deleted_id for field in fields):
            db.delete(item)
