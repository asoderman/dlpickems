"""The scoring engine: convert real match stats into fantasy team scores.

The core math is a set of pure helpers operating on plain data (raw stat dicts
and item modifiers) so the exact same code drives both persisted tournament
scores (:func:`score_tournament`) and the in-memory admin *test* scoring
(:func:`score_test_players`) — nothing test-related is stored.

A player's points for a stat derive from the scheme's base point value scaled by
each item's multiplier, then shifted by the item's additive per-unit points:

    point_value = scheme.points[stat] * product(multipliers) + sum(add_points)
    points      = units(stat, raw) * point_value

Heavy stats (damage/healing/net worth) are divided by ``HEAVY_DIVISOR`` first,
so a scheme value of "1" means "1 point per 1k".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy.models import (
    HEAVY_DIVISOR,
    HEAVY_STATS,
    Item,
    Match,
    PlayerMatchStats,
    ScoringScheme,
    Stat,
    UserScore,
    UserTeam,
    UserTeamPlayer,
)

if TYPE_CHECKING:
    from dl_fantasy.models.player_match_stats import PlayerMatchStats as Pms


def units_for(stat: Stat, raw: int) -> float:
    """Raw stat value in scoring units (dividing heavy stats by 1000)."""
    return raw / HEAVY_DIVISOR if stat in HEAVY_STATS else float(raw)


def resolve_modifiers(items: list[Item]) -> dict[Stat, tuple[float, float]]:
    """Collapse a player's items into ``{stat: (multiplier, add_points)}``.

    Effects on the same stat interact: multipliers combine multiplicatively and
    additive points combine additively (allowing negative death penalties).
    """
    modifiers: dict[Stat, tuple[float, float]] = {}
    for item in items:
        for effect in item.effects:
            mult, add = modifiers.get(effect.stat, (1.0, 0.0))
            modifiers[effect.stat] = (mult * effect.multiplier, add + effect.add_points)
    return modifiers


def effective_point_value(
    scheme: ScoringScheme, stat: Stat, modifiers: dict[Stat, tuple[float, float]]
) -> float:
    """The effective per-unit point value of ``stat`` for a player."""
    mult, add = modifiers.get(stat, (1.0, 0.0))
    return scheme.point_value(stat) * mult + add


# The PlayerMatchStats column that holds each stat's raw value (most match the
# Stat value, but damage is stored as ``player_damage``).
STAT_ATTRIBUTE: dict[Stat, str] = {
    Stat.KILLS: "kills",
    Stat.DEATHS: "deaths",
    Stat.ASSISTS: "assists",
    Stat.DAMAGE: "player_damage",
    Stat.HEALING: "healing",
    Stat.NET_WORTH: "net_worth",
}


def aggregate_stats(stats_rows: list[Pms]) -> dict[str, int]:
    """Sum a player's raw stats across their match records."""
    aggregated: dict[str, int] = {stat.value: 0 for stat in Stat}
    for row in stats_rows:
        for stat in Stat:
            aggregated[stat.value] += getattr(row, STAT_ATTRIBUTE[stat], 0)
    return aggregated


def per_stat_points(
    raw: dict[str, int],
    scheme: ScoringScheme,
    modifiers: dict[Stat, tuple[float, float]],
) -> dict[str, float]:
    """Per-stat points for a player after scheme and item modifiers."""
    points: dict[str, float] = {}
    for stat in Stat:
        units = units_for(stat, raw.get(stat.value, 0))
        points[stat.value] = units * effective_point_value(scheme, stat, modifiers)
    return points


@dataclass
class PlayerScore:
    """A computed per-player score for display/test (not a DB row)."""

    player_id: int
    player_name: str
    items: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    points: dict[str, float] = field(default_factory=dict)
    total: float = 0.0

    def to_dict(self) -> dict:
        return {
            "player_id": self.player_id,
            "player_name": self.player_name,
            "items": self.items,
            "stats": self.stats,
            "points": self.points,
            "total": self.total,
        }


def _score_player(
    player_id: int,
    player_name: str,
    stats_rows: list[Pms],
    scheme: ScoringScheme,
    modifiers: dict[Stat, tuple[float, float]],
) -> PlayerScore:
    raw = aggregate_stats(stats_rows)
    points = per_stat_points(raw, scheme, modifiers)
    return PlayerScore(
        player_id=player_id,
        player_name=player_name,
        stats=raw,
        points={stat: round(value, 2) for stat, value in points.items()},
        total=round(sum(points.values()), 2),
    )


def load_stats_for_matches(
    db: Session, match_ids: list[int]
) -> tuple[dict[int, list[Pms]], dict[int, str]]:
    """Load all stats for the given matches, grouped by player.

    Returns ``(player_id -> [PlayerMatchStats], player_id -> name)``.
    """
    rows = db.scalars(
        select(PlayerMatchStats)
        .where(PlayerMatchStats.match_id.in_(match_ids))
        .options(selectinload(PlayerMatchStats.player))
    )
    stats_by_player: dict[int, list[Pms]] = {}
    names: dict[int, str] = {}
    for row in rows:
        stats_by_player.setdefault(row.player_id, []).append(row)
        names[row.player_id] = row.player.name
    return stats_by_player, names


def outdated_schemes(db: Session) -> dict[int, list[int]]:
    """Tournament id -> schemes whose saved scores no longer match the stats.

    Each score keeps a snapshot of the stats it used, so changes from linking an
    account or adding a match show up here. Scores are never recomputed on their
    own, because that would use today's lineups for a finished tournament.
    """
    current: dict[int, dict[int, list[Pms]]] = {}
    outdated: dict[int, set[int]] = {}
    for score in db.scalars(select(UserScore)):
        tournament_id = score.tournament_id
        if tournament_id not in current:
            match_ids = db.scalars(
                select(Match.id).where(Match.tournament_id == tournament_id)
            )
            current[tournament_id], _ = load_stats_for_matches(db, list(match_ids))
        if any(
            aggregate_stats(current[tournament_id].get(entry["player_id"], []))
            != entry["stats"]
            for entry in score.breakdown.get("players", [])
        ):
            outdated.setdefault(tournament_id, set()).add(score.scoring_scheme_id)
    return {tid: sorted(schemes) for tid, schemes in outdated.items()}


def _score_with_items(
    player_id: int,
    items: list[Item],
    stats_by_player: dict[int, list[Pms]],
    names: dict[int, str],
    scheme: ScoringScheme,
) -> PlayerScore:
    """Score one player's aggregated stats with ``items`` applied."""
    modifiers = resolve_modifiers(items)
    rows = stats_by_player.get(player_id, [])
    score = _score_player(player_id, names.get(player_id, "?"), rows, scheme, modifiers)
    score.items = [item.name for item in items]
    return score


def score_test_players(
    db: Session,
    scheme: ScoringScheme,
    players: list[tuple[int, list[Item]]],
    match_ids: list[int],
) -> list[PlayerScore]:
    """Compute ephemeral scores for an admin test lineup, storing nothing.

    ``players`` is a list of ``(player_id, items)``. Uses only the selected
    ``match_ids`` so admins can test against a few matches or a tournament.
    """
    stats_by_player, names = load_stats_for_matches(db, match_ids)
    return [
        _score_with_items(player_id, items, stats_by_player, names, scheme)
        for player_id, items in players
    ]


def score_tournament(
    db: Session, tournament_id: int, scheme: ScoringScheme
) -> list[UserScore]:
    """Score every user team for a tournament and persist their UserScores.

    Idempotent: an existing UserScore for the same (team, tournament, scheme)
    is updated in place. Bulk-loads matches, stats and rosters to avoid N+1.
    """
    match_ids = list(
        db.scalars(select(Match.id).where(Match.tournament_id == tournament_id))
    )
    stats_by_player, names = load_stats_for_matches(db, match_ids)

    teams = list(
        db.scalars(
            select(UserTeam).options(
                selectinload(UserTeam.roster)
                .selectinload(UserTeamPlayer.items)
                .selectinload(Item.effects)
            )
        )
    )

    results: list[UserScore] = []
    for team in teams:
        player_scores: list[dict] = []
        team_total = 0.0
        for roster in team.roster:
            score = _score_with_items(
                roster.player_id, roster.items, stats_by_player, names, scheme
            )
            team_total += score.total
            player_scores.append(score.to_dict())

        breakdown = {"players": player_scores}
        total = round(team_total, 2)
        user_score = db.scalar(
            select(UserScore).where(
                UserScore.user_team_id == team.id,
                UserScore.tournament_id == tournament_id,
                UserScore.scoring_scheme_id == scheme.id,
            )
        )
        if user_score is None:
            user_score = UserScore(
                user_team_id=team.id,
                tournament_id=tournament_id,
                scoring_scheme_id=scheme.id,
            )
            db.add(user_score)
        user_score.total = total
        user_score.breakdown = breakdown
        results.append(user_score)

    return results
