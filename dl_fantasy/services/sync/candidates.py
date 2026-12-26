"""Private lobbies: which could belong to an event, and importing approved ones."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    CandidateRejection,
    Match,
    MatchCandidate,
    Player,
    Region,
    ReviewStatus,
    Team,
    TeamDetails,
    TournamentEvent,
)
from dl_fantasy.services import accounts, deadlock_api
from dl_fantasy.services.deadlock_api import MatchImportError, majority_team
from dl_fantasy.services.rosters import TeamHistory, as_utc

logger = logging.getLogger(__name__)

# Known players a side needs before a game is ticked for import by default.
READY_PLAYERS = 4
# Known teammates needed to trust that a side is a given team.
TEAM_PLAYERS = 3


def _trim(match: dict[str, Any]) -> dict[str, Any]:
    """Keep only what importing and reviewing need."""
    heroes = deadlock_api.extract_heroes(match)
    sides = deadlock_api.extract_sides(match)
    return {
        "match_id": int(match["match_id"]),
        "start_time": match["start_time"],
        "duration_s": match.get("duration_s") or 0,
        "winning_team": match.get("winning_team"),
        "players": [
            {
                "account_id": account_id,
                "team": sides[account_id],
                "hero_id": heroes.get(account_id),
                "kills": stats["kills"],
                "deaths": stats["deaths"],
                "assists": stats["assists"],
                "final_stats": {
                    "player_damage": stats["player_damage"],
                    "player_healing": stats["healing"],
                    "net_worth": stats["net_worth"],
                },
            }
            for account_id, stats in deadlock_api.extract_player_stats(match).items()
        ],
    }


class Stored(NamedTuple):
    new: int
    # Lobbies that could not be read and were left out.
    skipped: int
    hero_ids: set[int]


def store_lobbies(db: Session, matches: list[dict[str, Any]]) -> Stored:
    """Save fetched lobbies, leaving imported ones as they are."""
    new = skipped = 0
    hero_ids: set[int] = set()
    for match in matches:
        try:
            match_id = int(match["match_id"])
            data = _trim(match)
            started_at = deadlock_api.parse_start_time(match["start_time"])
            winner = data["winning_team"]
            winning_side = None if winner is None else deadlock_api.parse_side(winner)
            if not {row["team"] for row in data["players"]} <= {0, 1}:
                raise MatchImportError(f"Match {match_id} has an unknown side")
        except (
            MatchImportError,
            ArithmeticError,
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            logger.warning("Skipped a lobby that could not be read: %r", exc)
            skipped += 1
            continue
        hero_ids.update(deadlock_api.extract_heroes(data).values())
        row = db.scalar(
            select(MatchCandidate).where(MatchCandidate.valve_match_id == match_id)
        )
        if row is None:
            row = MatchCandidate(valve_match_id=match_id, overrides={})
            db.add(row)
            new += 1
        elif row.status is not ReviewStatus.PENDING:
            continue
        row.data = data
        row.started_at = started_at
        row.duration_s = int(data["duration_s"])
        row.winning_side = winning_side
        db.flush()
    return Stored(new, skipped, hero_ids)


@dataclass
class Side:
    team: Team | None = None
    details: TeamDetails | None = None
    known: int = 0
    accounts: list[int] = field(default_factory=list)


@dataclass
class Review:
    """A candidate as an admin sees it for one event."""

    candidate: MatchCandidate
    sides: list[Side]
    players: dict[int, Player]
    imported: bool
    rejected: bool = False
    series: int = 0
    # Why it isn't ticked by default. `needs_linking` when players are missing.
    notes: list[str] = field(default_factory=list)
    needs_linking: bool = False

    @property
    def state(self) -> str:
        if self.imported:
            return "imported"
        if self.rejected:
            return "rejected"
        # Imported here once, then taken out of the tournament by an admin.
        if self.candidate.status is ReviewStatus.APPROVED:
            return "removed"
        if self.needs_linking:
            return "needs_linking"
        return "check" if self.notes else "ready"

    @property
    def pair(self) -> frozenset[int] | None:
        teams = {side.team.id for side in self.sides if side.team is not None}
        return frozenset(teams) if len(teams) == 2 else None


def overrides_of(candidate: MatchCandidate) -> dict[int, int]:
    return {int(aid): pid for aid, pid in (candidate.overrides or {}).items()}


def review_event(db: Session, event: TournamentEvent) -> list[Review]:
    """Every lobby that started in the event's window and could be part of it."""
    candidates = db.scalars(
        select(MatchCandidate)
        .where(
            or_(
                MatchCandidate.event_id == event.id,
                (MatchCandidate.event_id.is_(None))
                & (MatchCandidate.started_at >= event.starts_at)
                & (MatchCandidate.started_at <= event.ends_at),
            )
        )
        .order_by(MatchCandidate.started_at, MatchCandidate.id)
    ).all()
    imported = {
        valve_id: tournament_id
        for valve_id, tournament_id in db.execute(
            select(Match.valve_match_id, Match.tournament_id).where(
                Match.valve_match_id.in_([c.valve_match_id for c in candidates])
            )
        )
    }
    rejected = set(
        db.scalars(
            select(CandidateRejection.candidate_id).where(
                CandidateRejection.event_id == event.id
            )
        )
    )
    history = TeamHistory(db)
    teams = {team.id: team for team in db.scalars(select(Team))}
    details = {row.team_id: row for row in db.scalars(select(TeamDetails))}

    reviews: list[Review] = []
    for candidate in candidates:
        account_sides = deadlock_api.extract_sides(candidate.data)
        players = accounts.players_for(db, account_sides, overrides_of(candidate))
        sides = []
        for number in (0, 1):
            on_side = [aid for aid, side in account_sides.items() if side == number]
            team_id, known = majority_team(
                history(players[aid], candidate.started_at)
                for aid in on_side
                if aid in players
            )
            sides.append(
                Side(
                    team=teams.get(team_id) if team_id else None,
                    details=details.get(team_id) if team_id else None,
                    known=known,
                    accounts=on_side,
                )
            )
        review = Review(
            candidate=candidate,
            sides=sides,
            players=players,
            imported=imported.get(candidate.valve_match_id) == event.tournament_id,
            rejected=candidate.id in rejected,
        )
        if review.imported or not _other_region(sides, event.region):
            if imported.get(candidate.valve_match_id) not in (
                None,
                event.tournament_id,
            ):
                review.notes.append("Already imported into another tournament")
            if not review.imported:
                _note_missing(review, event.region)
            reviews.append(review)
    _group_and_flag(reviews)
    return reviews


def _other_region(sides: list[Side], region: Region) -> bool:
    return any(
        side.known >= TEAM_PLAYERS
        and side.details is not None
        and side.details.region not in (None, region)
        for side in sides
    )


def _note_missing(review: Review, region: Region) -> None:
    for number, side in enumerate(review.sides, start=1):
        if side.team is None:
            review.needs_linking = True
            review.notes.append(f"Side {number}: team unknown, link its players")
            continue
        if side.known < READY_PLAYERS:
            review.needs_linking = True
            review.notes.append(
                f"{side.team.name}: only {side.known} known players, "
                f"{READY_PLAYERS} needed"
            )
        if side.details is None or side.details.region is None:
            review.notes.append(f"{side.team.name} has no region set")
        elif side.details.region is not region:
            review.notes.append(
                f"{side.team.name} is a {side.details.region.value} team"
            )
    first, second = (side.team for side in review.sides)
    if first is not None and first is second:
        review.notes.append("Both sides look like the same team")


def _group_and_flag(reviews: list[Review]) -> None:
    """Number the series, and flag games that don't fit a single bracket."""
    series: dict[frozenset[int], int] = {}
    # losses[team][opponent]: games lost minus games won between them so far.
    losses: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    live = [r for r in reviews if r.state not in ("rejected", "removed")]
    count = 0
    for review in live:
        if review.pair is None:
            count += 1
            review.series = count
        else:
            if review.pair not in series:
                count += 1
                series[review.pair] = count
            review.series = series[review.pair]
            teams = [side.team for side in review.sides if side.team is not None]
            names = {team.id: team for team in teams}
            for team, opponent in (teams, reversed(teams)):
                if any(
                    behind > 0
                    for other, behind in losses[team.id].items()
                    if other != opponent.id
                ):
                    review.notes.append(
                        f"{names[team.id].name} had already lost a series"
                    )
            winner = review.candidate.winning_side
            if winner in (0, 1):
                won, lost = teams[winner].id, teams[1 - winner].id
                losses[lost][won] += 1
                losses[won][lost] -= 1

        start = as_utc(review.candidate.started_at)
        for other in live:
            if other is review or not set(_who(review)) & set(_who(other)):
                continue
            other_start = as_utc(other.candidate.started_at)
            other_end = other_start + timedelta(seconds=other.candidate.duration_s)
            end = start + timedelta(seconds=review.candidate.duration_s)
            if start < other_end and other_start < end:
                review.notes.append(
                    f"Overlaps match {other.candidate.valve_match_id}, "
                    "which shares a team"
                )


def _who(review: Review) -> list[tuple[str, int]]:
    return [
        ("team", side.team.id) for side in review.sides if side.team is not None
    ] + [("account", aid) for side in review.sides for aid in side.accounts]


def approve(db: Session, event: TournamentEvent, match_ids: list[int]) -> list[Match]:
    """Import lobbies into the event's tournament. The caller commits."""
    allowed = {r.candidate.valve_match_id: r for r in review_event(db, event)}
    matches = []
    for match_id in match_ids:
        review = allowed.get(match_id)
        if review is None:
            raise MatchImportError(f"Match {match_id} is not in this event's window")
        candidate = review.candidate
        match = deadlock_api.import_match_data(
            db, match_id, candidate.data, overrides_of(candidate)
        )
        if match.tournament_id not in (None, event.tournament_id):
            raise MatchImportError(f"Match {match_id} belongs to another tournament")
        match.tournament_id = event.tournament_id
        candidate.status = ReviewStatus.APPROVED
        candidate.event_id = event.id
        restore(db, event, candidate)
        matches.append(match)
    db.flush()
    return matches


def reject(db: Session, event: TournamentEvent, match_ids: list[int]) -> None:
    for review in review_event(db, event):
        if (
            review.candidate.valve_match_id in match_ids
            and not review.imported
            and not review.rejected
        ):
            db.add(
                CandidateRejection(candidate_id=review.candidate.id, event_id=event.id)
            )
    db.flush()


def restore(db: Session, event: TournamentEvent, candidate: MatchCandidate) -> None:
    """Undo a rejection."""
    db.execute(
        delete(CandidateRejection).where(
            CandidateRejection.candidate_id == candidate.id,
            CandidateRejection.event_id == event.id,
        )
    )


def recent(db: Session, since: datetime) -> list[MatchCandidate]:
    return list(
        db.scalars(
            select(MatchCandidate)
            .where(MatchCandidate.started_at >= since.astimezone(UTC))
            .order_by(MatchCandidate.started_at, MatchCandidate.id)
        )
    )
