"""Matches as the public pages list them: with results, per player or team."""

from __future__ import annotations

from sqlalchemy import Nullable, Select, or_, select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.models import (
    Match,
    MatchCandidate,
    MatchParticipant,
    PlayerMatchStats,
)
from dl_fantasy.services import stand_ins

# What ``Match.winner`` and ``Match.duration_s`` read. Candidates also hold a large
# API response, which must not be loaded for every match in a list.
RESULT_OPTION = selectinload(Match.candidate).load_only(
    MatchCandidate.valve_match_id,
    MatchCandidate.winning_side,
    MatchCandidate.duration_s,
)

# Everything ``schemas.MatchSummary.from_match`` reads.
SUMMARY_OPTIONS = (
    selectinload(Match.team1),
    selectinload(Match.team2),
    selectinload(Match.tournament),
    selectinload(Match.participants),
    RESULT_OPTION,
)


def stats_with_participants(
    player_id: int,
) -> Select[PlayerMatchStats, Match, MatchParticipant | None]:
    """A player's stats, newest match first, with the match and participant.

    Stats don't record the hero or side; the participant they came from does.
    """
    return (
        select(PlayerMatchStats, Match, Nullable(MatchParticipant))
        .join(Match, Match.id == PlayerMatchStats.match_id)
        .outerjoin(
            MatchParticipant,
            (MatchParticipant.match_id == PlayerMatchStats.match_id)
            & (MatchParticipant.player_id == PlayerMatchStats.player_id),
        )
        .where(PlayerMatchStats.player_id == player_id)
        .order_by(Match.date_played.desc(), Match.id.desc())
    )


def team_matches(db: Session, team_id: int) -> list[schemas.MatchSummary]:
    """Every match a team played, newest first."""
    matches = db.scalars(
        select(Match)
        .where(or_(Match.team1_id == team_id, Match.team2_id == team_id))
        .options(*SUMMARY_OPTIONS)
        .order_by(Match.date_played.desc(), Match.id.desc())
    )
    return [schemas.MatchSummary.from_match(match) for match in matches]


def player_matches(
    db: Session,
    player_id: int,
    hero_names: dict[int, str],
    tournament_ids: list[int] | None = None,
) -> list[schemas.PlayerMatch]:
    """Every match a player has stats for, newest first.

    With ``tournament_ids``, only those of these tournaments.
    """
    query = stats_with_participants(player_id).options(
        selectinload(Match.team1),
        selectinload(Match.team2),
        selectinload(Match.tournament),
        RESULT_OPTION,
    )
    if tournament_ids is not None:
        query = query.where(Match.tournament_id.in_(tournament_ids))
    rows = db.execute(query)
    return [
        _to_player_match(stats, match, participant, hero_names)
        for stats, match, participant in rows
    ]


def counted_matches(
    db: Session, player_id: int, hero_names: dict[int, str], tournament_ids: list[int]
) -> list[schemas.PlayerMatch]:
    """The matches a player's score is made of: also those of their stand-ins."""
    match_ids = db.scalars(
        select(Match.id).where(Match.tournament_id.in_(tournament_ids))
    ).all()
    matches = player_matches(db, player_id, hero_names, tournament_ids)
    found = stand_ins.substitutions(db, match_ids, player_id)
    for stand_in in {row.stand_in.id: row.stand_in for row in found}.values():
        missed = {row.match_id for row in found if row.stand_in.id == stand_in.id}
        for match in player_matches(db, stand_in.id, hero_names, tournament_ids):
            if match.match_id in missed:
                match.stand_in = schemas.PlayerSummary.model_validate(stand_in)
                matches.append(match)
    return sorted(matches, key=lambda m: (m.date_played, m.match_id), reverse=True)


def _to_player_match(
    stats: PlayerMatchStats,
    match: Match,
    participant: MatchParticipant | None,
    hero_names: dict[int, str],
) -> schemas.PlayerMatch:
    # The side they played on, not their current team: players change teams.
    team = opponent = won = None
    if participant is not None:
        sides = (match.team1, match.team2)
        team, opponent = sides[participant.side], sides[1 - participant.side]
        won = None if match.winner is None else match.winner == participant.side + 1
    hero_id = None if participant is None else participant.hero_id
    return schemas.PlayerMatch(
        match_id=match.id,
        date_played=match.date_played,
        hero_id=hero_id,
        hero=hero_names.get(hero_id or 0),
        kills=stats.kills,
        deaths=stats.deaths,
        assists=stats.assists,
        player_damage=stats.player_damage,
        healing=stats.healing,
        net_worth=stats.net_worth,
        team=None if team is None else schemas.TeamSummary.model_validate(team),
        opponent=None
        if opponent is None
        else schemas.TeamSummary.model_validate(opponent),
        won=won,
        tournament_name=None if match.tournament is None else match.tournament.name,
    )
