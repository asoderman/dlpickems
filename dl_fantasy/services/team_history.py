"""Past players and stand-ins, as the pages of teams and players show them."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.models import Player, RosterChange, StandIn, Team
from dl_fantasy.services import weeks
from dl_fantasy.services.rosters import DELETED_TEAM, TeamHistory, can_undo
from dl_fantasy.services.stand_ins import ENTRY_OPTIONS


def _player(player: Player | None) -> schemas.PlayerSummary | None:
    return None if player is None else schemas.PlayerSummary.model_validate(player)


def _status(entry: StandIn, at: datetime) -> schemas.StandInStatus:
    if entry.starts_at > at:
        return schemas.StandInStatus.UPCOMING
    if entry.covers(at):
        return schemas.StandInStatus.CURRENT
    return schemas.StandInStatus.PAST


def entry_to_schema(entry: StandIn, at: datetime) -> schemas.StandIn:
    return schemas.StandIn(
        id=entry.id,
        team=schemas.TeamSummary.model_validate(entry.team),
        absent=_player(entry.absent),
        player=_player(entry.player),
        starts_at=entry.starts_at,
        ends_at=entry.ends_at,
        status=_status(entry, at),
    )


def entries(db: Session, team_id: int | None = None) -> list[schemas.StandIn]:
    """Everyone who was or will be out or standing in, latest first."""
    at = weeks.now()
    query = (
        select(StandIn)
        .options(*ENTRY_OPTIONS)
        .order_by(StandIn.starts_at.desc(), StandIn.id.desc())
    )
    if team_id is not None:
        query = query.where(StandIn.team_id == team_id)
    return [entry_to_schema(entry, at) for entry in db.scalars(query)]


def of_team(db: Session, team: Team) -> schemas.TeamHistory:
    history = TeamHistory(db)
    past = [
        schemas.PastPlayer(
            player=schemas.PlayerSummary.model_validate(player),
            since=spell.since,
            until=spell.until,
        )
        for player in db.scalars(select(Player).order_by(Player.name, Player.id))
        # Anyone who came back is on the roster.
        if player.team_id != team.id
        for spell in history.spells(player)
        if spell.team_id == team.id and spell.until is not None
    ]
    past.sort(key=lambda row: row.until, reverse=True)
    return schemas.TeamHistory(past_players=past, stand_ins=entries(db, team.id))


def of_player(db: Session, player: Player) -> list[schemas.PlayerSpell]:
    spells = [
        schemas.PlayerSpell(
            team=schemas.TeamSummary.model_validate(db.get_one(Team, spell.team_id)),
            since=spell.since,
            until=spell.until,
            stand_in=False,
        )
        for spell in TeamHistory(db).spells(player)
    ]
    for entry in db.scalars(
        select(StandIn).where(StandIn.player_id == player.id).options(*ENTRY_OPTIONS)
    ):
        spells.append(
            schemas.PlayerSpell(
                team=schemas.TeamSummary.model_validate(entry.team),
                since=entry.starts_at,
                until=entry.ends_at,
                stand_in=True,
                replaced=_player(entry.absent),
            )
        )
    # Latest first, and an unknown start before every known one.
    known = [spell for spell in spells if spell.since is not None]
    known.sort(key=lambda spell: spell.since or datetime.min, reverse=True)
    return known + [spell for spell in spells if spell.since is None]


def moves(db: Session) -> list[schemas.RosterMove]:
    """Every recorded change of team, latest first."""
    players = {player.id: player for player in db.scalars(select(Player))}
    teams = {
        team.id: schemas.TeamSummary.model_validate(team)
        for team in db.scalars(select(Team))
    }
    result: list[schemas.RosterMove] = []
    seen: set[int] = set()
    for change in db.scalars(
        select(RosterChange).order_by(
            RosterChange.effective_at.desc(), RosterChange.id.desc()
        )
    ):
        result.append(
            schemas.RosterMove(
                id=change.id,
                player=schemas.PlayerSummary.model_validate(players[change.player_id]),
                from_team=teams.get(change.from_team_id or 0),
                to_team=teams.get(change.to_team_id or 0),
                from_deleted_team=change.source == DELETED_TEAM,
                effective_at=change.effective_at,
                can_undo=can_undo(change, latest=change.player_id not in seen),
            )
        )
        seen.add(change.player_id)
    return result
