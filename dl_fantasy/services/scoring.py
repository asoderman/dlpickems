"""The scoring engine: convert real match stats into fantasy team scores.

The core math is a set of pure helpers operating on plain data (raw stat dicts
and item modifiers) so the exact same code drives both persisted week
scores (:func:`score_week`) and the in-memory admin *test* scoring
(:func:`score_test_players`) — nothing test-related is stored.

A player's points for a stat derive from the scheme's base point value scaled by
each item's multiplier, then shifted by the item's additive per-unit points:

    point_value = scheme.points[stat] * product(multipliers) + sum(add_points)
    points      = units(stat, raw) * point_value

Heavy stats (``HEAVY_STATS``, such as damage) are divided by ``HEAVY_DIVISOR`` first,
so a scheme value of "1" means "1 point per 1k".
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from math import comb
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.models import (
    HEAVY_DIVISOR,
    HEAVY_STATS,
    Item,
    Match,
    Player,
    PlayerMatchStats,
    ScoringScheme,
    Stat,
    UserScore,
    UserTeam,
    UserTeamPlayer,
    Week,
)
from dl_fantasy.services import stand_ins
from dl_fantasy.services.weeks import WeekPlan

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
STAT_ATTRIBUTE: dict[Stat, str] = {stat: stat.value for stat in Stat} | {
    Stat.DAMAGE: "player_damage"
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


def _multiplier_shares(multipliers: list[float]) -> list[float]:
    """What each multiplier adds to a value of 1 when all of them apply.

    Multipliers build on each other, so what one adds depends on the order they are
    applied in. Each gets its average over every order, which makes the shares add up
    to what the multipliers do together.
    """
    count = len(multipliers)
    shares: list[float] = []
    for index, multiplier in enumerate(multipliers):
        # Products of the others that can come before it, summed by how many there are.
        sums = [1.0]
        for other in multipliers[:index] + multipliers[index + 1 :]:
            sums = [
                left + right * other
                for left, right in zip([*sums, 0.0], [0.0, *sums], strict=True)
            ]
        average = sum(
            products / (count * comb(count - 1, size))
            for size, products in enumerate(sums)
        )
        shares.append((multiplier - 1) * average)
    return shares


def item_contributions(
    raw: dict[str, int], scheme: ScoringScheme, items: list[Item]
) -> list[float]:
    """The points each item added, or cost. With the base points they make the total."""
    points = [0.0] * len(items)
    for stat in Stat:
        units = units_for(stat, raw.get(stat.value, 0))
        base = units * scheme.point_value(stat)
        by_item = [resolve_modifiers([item]).get(stat, (1.0, 0.0)) for item in items]
        shares = _multiplier_shares([multiplier for multiplier, _ in by_item])
        for index, (share, (_, add)) in enumerate(zip(shares, by_item, strict=True)):
            points[index] += base * share + units * add
    return points


@dataclass
class PlayerScore:
    """A computed per-player score for display/test (not a DB row)."""

    player_id: int
    player_name: str
    items: list[str] = field(default_factory=list)
    # How many matches ``stats`` adds up.
    games: int = 0
    stats: dict[str, int] = field(default_factory=dict)
    points: dict[str, float] = field(default_factory=dict)
    total: float = 0.0
    # What ``total`` would be without items, and what each item added to it.
    base_total: float = 0.0
    item_points: list[dict[str, Any]] = field(default_factory=list)
    # Who played some of these matches for them.
    stand_ins: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "player_name": self.player_name,
            "items": self.items,
            "games": self.games,
            "stats": self.stats,
            "points": self.points,
            "total": self.total,
            "base_total": self.base_total,
            "item_points": self.item_points,
            "stand_ins": self.stand_ins,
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
        games=len(stats_rows),
        stats=raw,
        points={stat: round(value, 2) for stat, value in points.items()},
        total=round(sum(points.values()), 2),
    )


@dataclass
class LoadedStats:
    """The stats that count for each player in some matches."""

    # What they did themselves.
    by_player: dict[int, list[Pms]] = field(default_factory=dict)
    names: dict[int, str] = field(default_factory=dict)
    # Player id -> what their stand-ins did in the matches they missed.
    by_stand_ins: dict[int, list[Pms]] = field(default_factory=dict)

    def stand_in_rows(self, player_id: int, drafted: Collection[int]) -> list[Pms]:
        """Without those of a stand-in on the same team, whose games count already."""
        return [
            row
            for row in self.by_stand_ins.get(player_id, [])
            if row.player_id not in drafted
        ]

    def rows(self, player_id: int, drafted: Collection[int]) -> list[Pms]:
        """All that counts for a player on a team with the ``drafted`` players."""
        return [
            *self.by_player.get(player_id, []),
            *self.stand_in_rows(player_id, drafted),
        ]

    def stand_ins(
        self, player_id: int, drafted: Collection[int]
    ) -> list[dict[str, Any]]:
        """Who played for them, and in how many of the matches."""
        games = Counter(row.player_id for row in self.stand_in_rows(player_id, drafted))
        return [
            {"id": id_, "name": self.names[id_], "games": count}
            for id_, count in games.items()
        ]


def load_stats_for_matches(db: Session, match_ids: list[int]) -> LoadedStats:
    """Load what each player did, and their stand-ins in the matches they missed."""
    rows = db.scalars(
        select(PlayerMatchStats)
        .where(PlayerMatchStats.match_id.in_(match_ids))
        .options(selectinload(PlayerMatchStats.player))
    )
    loaded = LoadedStats()
    by_match: dict[tuple[int, int], Pms] = {}
    for row in rows:
        by_match[row.match_id, row.player_id] = row
        loaded.by_player.setdefault(row.player_id, []).append(row)
        loaded.names[row.player_id] = row.player.name
    for found in stand_ins.substitutions(db, match_ids):
        row = by_match[found.match_id, found.stand_in.id]
        loaded.by_stand_ins.setdefault(found.absent_id, []).append(row)
    return loaded


def match_ids(db: Session, tournament_ids: list[int]) -> list[int]:
    return list(
        db.scalars(select(Match.id).where(Match.tournament_id.in_(tournament_ids)))
    )


def is_outdated(db: Session, week: Week, plan: WeekPlan) -> bool:
    """Whether scoring the week again could change its saved scores.

    Each score keeps a snapshot of the stats it used, so changes from linking an
    account or adding a match show up here, as do players an admin removed. Admins
    decide when to score again.
    """
    loaded = load_stats_for_matches(db, match_ids(db, plan.tournament_ids))
    scores = db.scalars(
        select(UserScore)
        .join(UserTeam)
        .where(UserTeam.week_id == week.id)
        .options(selectinload(UserScore.user_team).selectinload(UserTeam.roster))
    ).all()
    # A player was taken off a team, or a qualifying player became known.
    if any(
        {
            (entry["slot_id"], entry["player_id"])
            for entry in score.breakdown.get("players", [])
        }
        != {(row.id, row.player_id) for row in score.user_team.roster}
        for score in scores
    ):
        return True
    # Stats that weren't tracked yet when the week was scored don't count.
    for score in scores:
        entries = score.breakdown.get("players", [])
        drafted = {entry["player_id"] for entry in entries}
        for entry in entries:
            current = aggregate_stats(loaded.rows(entry["player_id"], drafted))
            if entry["stats"].items() - current.items():
                return True
    return False


def _score_with_items(
    player_id: int,
    items: list[Item],
    drafted: Collection[int],
    loaded: LoadedStats,
    scheme: ScoringScheme,
) -> PlayerScore:
    """Score one player's aggregated stats with ``items`` applied.

    ``drafted`` is everyone on their team.
    """
    modifiers = resolve_modifiers(items)
    rows = loaded.rows(player_id, drafted)
    name = loaded.names.get(player_id, "?")
    score = _score_player(player_id, name, rows, scheme, modifiers)
    score.stand_ins = loaded.stand_ins(player_id, drafted)
    score.items = [item.name for item in items]
    score.base_total = round(sum(per_stat_points(score.stats, scheme, {}).values()), 2)
    score.item_points = [
        {"item_id": item.id, "name": item.name, "icon": item.icon, "points": points}
        for item, points in zip(
            items,
            (round(p, 2) for p in item_contributions(score.stats, scheme, items)),
            strict=True,
        )
    ]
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
    loaded = load_stats_for_matches(db, match_ids)
    # Also of those who didn't play.
    ids = [player_id for player_id, _ in players]
    loaded.names |= {
        p.id: p.name for p in db.scalars(select(Player).where(Player.id.in_(ids)))
    }
    return [
        _score_with_items(player_id, items, ids, loaded, scheme)
        for player_id, items in players
    ]


def score_lineup(
    db: Session,
    scheme: ScoringScheme,
    players: list[tuple[int, list[Item]]],
    match_ids: list[int],
) -> schemas.TestScoreResult:
    """:func:`score_test_players` with the total, as the API returns it."""
    scores = score_test_players(db, scheme, players, match_ids)
    return schemas.TestScoreResult(
        scheme_name=scheme.name,
        total=round(sum(score.total for score in scores), 2),
        players=[schemas.TestPlayerScore(**score.to_dict()) for score in scores],
    )


def lineup_totals(
    db: Session,
    scheme: ScoringScheme,
    lineups: list[list[tuple[int, list[Item]]]],
    match_ids: list[int],
) -> list[float]:
    """Only the totals :func:`score_lineup` would give, for many lineups at once."""
    loaded = load_stats_for_matches(db, match_ids)
    raw = {player: aggregate_stats(rows) for player, rows in loaded.by_player.items()}

    def total(player_id: int, items: list[Item], drafted: set[int]) -> float:
        if player_id in loaded.by_stand_ins:
            stats = aggregate_stats(loaded.rows(player_id, drafted))
        elif player_id in raw:
            stats = raw[player_id]
        else:
            return 0.0
        modifiers = resolve_modifiers(items)
        return round(sum(per_stat_points(stats, scheme, modifiers).values()), 2)

    totals: list[float] = []
    for lineup in lineups:
        drafted = {player_id for player_id, _ in lineup}
        totals.append(round(sum(total(*pick, drafted) for pick in lineup), 2))
    return totals


def score_week(
    db: Session, week: Week, plan: WeekPlan, scheme: ScoringScheme, at: datetime
) -> list[UserScore]:
    """Score the teams drafted for a week on its matches in every region.

    Can be repeated: a team's earlier score is replaced. Teams without players are
    left out. The caller commits.
    """
    loaded = load_stats_for_matches(db, match_ids(db, plan.tournament_ids))
    teams = db.scalars(
        select(UserTeam)
        .where(UserTeam.week_id == week.id, UserTeam.roster.any())
        .options(
            selectinload(UserTeam.score),
            selectinload(UserTeam.roster).selectinload(UserTeamPlayer.player),
            selectinload(UserTeam.roster)
            .selectinload(UserTeamPlayer.items)
            .selectinload(Item.effects),
        )
    )
    results: list[UserScore] = []
    for team in teams:
        players: list[dict[str, Any]] = []
        drafted = {row.player_id for row in team.roster if row.player_id is not None}
        for row in team.roster:
            # A qualifying player who is still unknown scores nothing.
            score = _score_with_items(
                row.player_id or 0, row.items, drafted, loaded, scheme
            )
            if row.player is not None:
                score.player_name = row.player.name
            players.append(
                {**score.to_dict(), "player_id": row.player_id, "slot_id": row.id}
            )
        if team.score is None:
            team.score = UserScore()
        team.score.scoring_scheme_id = scheme.id
        team.score.total = round(sum(player["total"] for player in players), 2)
        team.score.breakdown = {"players": players}
        results.append(team.score)
    week.scored_at = at
    db.flush()
    return results


def average_stats(db: Session) -> tuple[int, dict[str, float]]:
    """How many player games there are, and each stat's average over them."""
    rows = list(db.scalars(select(PlayerMatchStats)))
    totals = aggregate_stats(rows)
    return len(rows), {
        stat: total / len(rows) if rows else 0.0 for stat, total in totals.items()
    }
