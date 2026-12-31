"""Players who miss events, who plays for them, and whose stats count then."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy.models import (
    Match,
    MatchParticipant,
    Player,
    PlayerMatchStats,
    StandIn,
    Team,
    TeamDetails,
    Tournament,
    TournamentEvent,
)
from dl_fantasy.services import weeks
from dl_fantasy.services.rosters import Lineup, TeamHistory
from dl_fantasy.services.weeks import WeekPlan

ENTRY_OPTIONS = (
    selectinload(StandIn.team),
    selectinload(StandIn.absent),
    selectinload(StandIn.player),
)


class StandInError(ValueError):
    """These can't be the details of an entry."""


def check(db: Session, entry: StandIn, *, roster: bool = True) -> None:
    """Refuse an entry that contradicts itself, the rosters or another entry.

    Without ``roster``, whoever is out may have left the team since.
    """
    if entry.absent_id is None and entry.player_id is None:
        raise StandInError("Choose who is out, who stands in, or both")
    if entry.absent_id == entry.player_id:
        raise StandInError("A player can't stand in for themselves")
    if entry.ends_at is not None and entry.ends_at <= entry.starts_at:
        raise StandInError("The end has to be after the start")
    if roster and entry.absent_id is not None:
        absent = db.get_one(Player, entry.absent_id)
        if TeamHistory(db)(absent, entry.starts_at) != entry.team_id:
            raise StandInError(f"{absent.name} isn't on this team at the start")
    query = select(StandIn).where(
        or_(StandIn.ends_at.is_(None), StandIn.ends_at > entry.starts_at)
    )
    if entry.ends_at is not None:
        query = query.where(StandIn.starts_at < entry.ends_at)
    if entry.id is not None:
        query = query.where(StandIn.id != entry.id)
    for other in db.scalars(query):
        same_team = other.team_id == entry.team_id
        # Missing from one team while standing in for another is fine.
        clash = (
            {entry.absent_id} & {other.absent_id}
            | {entry.player_id} & {other.player_id}
            | ({entry.absent_id} & {other.player_id} if same_team else set())
            | ({entry.player_id} & {other.absent_id} if same_team else set())
        ) - {None}
        if clash:
            name = db.get_one(Player, clash.pop()).name
            raise StandInError(f"{name} already has an entry in this period")


def forget_player(db: Session, player_id: int) -> None:
    """Before a player is deleted: keep what an entry says about someone else."""
    for entry in db.scalars(
        select(StandIn).where(
            or_(StandIn.absent_id == player_id, StandIn.player_id == player_id)
        )
    ).all():
        if entry.absent_id == player_id and entry.player_id is not None:
            entry.absent_id = None
        elif entry.player_id == player_id and entry.absent_id is not None:
            entry.player_id = None
        else:
            db.delete(entry)
    db.flush()


def teams_in(db: Session, plan: WeekPlan) -> dict[int, int]:
    """Everyone standing in during a week, and the team they play for."""
    lineup = Lineup(db)
    known = weeks.team_ids(db, plan)
    result: dict[int, int] = {}
    for event in plan.events:
        result |= lineup.stand_in_teams(event.starts_at, known[event.tournament_id])
    return result


@dataclass(frozen=True)
class Substitution:
    """A match someone missed, in which their stand-in played for their team."""

    match_id: int
    absent_id: int
    stand_in: Player


def substitutions(
    db: Session, match_ids: Collection[int], absent_id: int | None = None
) -> list[Substitution]:
    """Whose stats count for a player who was out, per match.

    Matches the player did play themselves are left out, so none counts twice. Someone
    who stood in for another team in these matches only gets what they did there.
    """
    every = db.scalars(
        select(StandIn).options(*ENTRY_OPTIONS).order_by(StandIn.id)
    ).all()
    entries = [
        entry
        for entry in every
        if entry.absent is not None
        and entry.player is not None
        and absent_id in (None, entry.absent_id)
    ]
    if not entries or not match_ids:
        return []
    involved = {e.absent_id for e in entries} | {e.player_id for e in entries}
    played = {
        (match_id, player_id)
        for match_id, player_id in db.execute(
            select(PlayerMatchStats.match_id, PlayerMatchStats.player_id).where(
                PlayerMatchStats.match_id.in_(match_ids),
                PlayerMatchStats.player_id.in_(involved),
            )
        )
    }
    sides = {
        (match_id, player_id): side
        for match_id, player_id, side in db.execute(
            select(
                MatchParticipant.match_id,
                MatchParticipant.player_id,
                MatchParticipant.side,
            ).where(
                MatchParticipant.match_id.in_(match_ids),
                MatchParticipant.player_id.in_(involved),
            )
        )
    }
    roster = TeamHistory(db)
    found: list[Substitution] = []
    elsewhere: set[int] = set()
    # An entry counts for whole events, so what matters is when the event started.
    for match_id, date_played, team1_id, team2_id, starts_at in db.execute(
        select(
            Match.id,
            Match.date_played,
            Match.team1_id,
            Match.team2_id,
            TournamentEvent.starts_at,
        )
        .outerjoin(
            TournamentEvent, TournamentEvent.tournament_id == Match.tournament_id
        )
        .where(Match.id.in_(match_ids))
        .order_by(Match.id)
    ):
        when = starts_at or date_played
        elsewhere |= {
            entry.player_id
            for entry in every
            if entry.player_id is not None
            and (match_id, entry.player_id) in played
            and entry.team_id in (team1_id, team2_id)
            and entry.covers(when)
        }
        for entry in entries:
            absent, player = entry.absent, entry.player
            if absent is None or player is None or not entry.covers(when):
                continue
            side = sides.get((match_id, player.id))
            # Matches entered by hand don't say who was on which side.
            teams = (team1_id, team2_id)
            played_for = teams if side is None else (teams[side],)
            if (
                (match_id, absent.id) not in played
                and (match_id, player.id) in played
                and entry.team_id in played_for
                and roster(absent, when) == entry.team_id
            ):
                found.append(Substitution(match_id, absent.id, player))
    return [row for row in found if row.absent_id not in elsewhere]


def follow_events(
    db: Session, moved: Iterable[tuple[TournamentEvent, datetime, datetime]]
) -> None:
    """After events moved: entries with the dates of one move along.

    ``moved`` has each event with its old start and end. All that move together are
    needed at once, as one can take the old place of another.
    """
    moved = [
        (event, start, end)
        for event, start, end in moved
        if (event.starts_at, event.ends_at) != (start, end)
    ]
    if not moved:
        return
    regions = {
        team_id: region
        for team_id, region in db.execute(
            select(TeamDetails.team_id, TeamDetails.region)
        )
    }
    for entry in db.scalars(select(StandIn)).all():
        # Regions can play at the same time.
        near = [
            row for row in moved if regions.get(entry.team_id) in (None, row[0].region)
        ]
        starts_at = next(
            (e.starts_at for e, start, _ in near if start == entry.starts_at),
            entry.starts_at,
        )
        ends_at = next(
            (e.ends_at for e, _, end in near if end == entry.ends_at), entry.ends_at
        )
        if ends_at is None or starts_at < ends_at:
            entry.starts_at, entry.ends_at = starts_at, ends_at
    db.flush()


@dataclass
class Absence:
    """Who of a team didn't play an event, and who did without being on the team."""

    tournament: Tournament
    event: TournamentEvent
    team: Team
    missing: list[Player]
    extra: list[Player] = field(default_factory=list)
    # Accounts nobody is linked to -> the matches they played.
    unknown: dict[int, list[int]] = field(default_factory=dict)


@dataclass
class Played:
    """Who played for a team in an event."""

    players: set[int] = field(default_factory=set)
    # Accounts nobody is linked to -> the matches they played.
    unknown: dict[int, list[int]] = field(default_factory=dict)


def _who_played(db: Session) -> dict[tuple[int, int], Played]:
    """By tournament and team, from every imported match."""
    found: dict[tuple[int, int], Played] = defaultdict(Played)
    for (
        tournament_id,
        match_id,
        team1_id,
        team2_id,
        side,
        player_id,
        account_id,
    ) in db.execute(
        select(
            Match.tournament_id,
            Match.id,
            Match.team1_id,
            Match.team2_id,
            MatchParticipant.side,
            MatchParticipant.player_id,
            MatchParticipant.account_id,
        )
        .join(MatchParticipant, MatchParticipant.match_id == Match.id)
        .where(Match.tournament_id.is_not(None))
        .order_by(Match.id, MatchParticipant.id)
    ):
        played = found[tournament_id, (team1_id, team2_id)[side]]
        if player_id is None:
            played.unknown.setdefault(account_id, []).append(match_id)
        else:
            played.players.add(player_id)
    return dict(found)


def unknown_accounts(db: Session) -> list[tuple[int, TournamentEvent, Played]]:
    """The teams that had someone unknown playing for them, and in which event."""
    events = {row.tournament_id: row for row in db.scalars(select(TournamentEvent))}
    return [
        (team_id, events[tournament_id], played)
        for (tournament_id, team_id), played in sorted(
            _who_played(db).items(), key=lambda pair: pair[0]
        )
        if played.unknown and tournament_id in events
    ]


def unrecorded(db: Session) -> list[Absence]:
    """Absences in imported matches that no entry explains, latest event first."""
    seen = _who_played(db)
    lineup = Lineup(db)
    players = list(db.scalars(select(Player).order_by(Player.name, Player.id)))
    result: list[Absence] = []
    for event in db.scalars(
        select(TournamentEvent)
        .options(selectinload(TournamentEvent.tournament))
        .order_by(TournamentEvent.starts_at.desc(), TournamentEvent.id.desc())
    ):
        keys = sorted(key for key in seen if key[0] == event.tournament_id)
        teams = {team_id for _, team_id in keys}
        playing = {p.id: lineup(p, event.starts_at, teams) for p in players}
        for key in keys:
            _, team_id = key
            missing = [
                p
                for p in players
                if playing[p.id] == team_id
                and p.id not in seen[key].players
                # A stand-in may be the unknown one, so not missing.
                and not (
                    seen[key].unknown and lineup.roster(p, event.starts_at) != team_id
                )
            ]
            if not missing:
                continue
            result.append(
                Absence(
                    tournament=event.tournament,
                    event=event,
                    team=db.get_one(Team, team_id),
                    missing=missing,
                    extra=[
                        p
                        for p in players
                        if p.id in seen[key].players and playing[p.id] != team_id
                    ],
                    unknown=seen[key].unknown,
                )
            )
    return result
