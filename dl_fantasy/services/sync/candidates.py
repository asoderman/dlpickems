"""Private lobbies: which could belong to an event, and importing approved ones."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, NamedTuple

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
    TournamentTeam,
)
from dl_fantasy.services import accounts, deadlock_api
from dl_fantasy.services.deadlock_api import MatchImportError, majority_team
from dl_fantasy.services.rosters import TeamHistory

logger = logging.getLogger(__name__)

# Known players a side needs before a game is ticked for import by default.
READY_PLAYERS = 4
# Known teammates needed to trust that a side is a given team.
TEAM_PLAYERS = 3
# How far outside its times an event with known participants is searched.
MARGIN = timedelta(hours=2)


def _trim(match: dict[str, Any]) -> dict[str, Any]:
    """Keep only what importing and reviewing need."""
    heroes = deadlock_api.extract_heroes(match)
    sides = deadlock_api.extract_sides(match)
    # Left out if unknown, so that ``has_final_stats`` can still tell.
    damage = deadlock_api.DAMAGE_SOURCES if deadlock_api.has_final_stats(match) else ()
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
                    "net_worth": stats["net_worth"],
                    **{
                        key: stats[name]
                        for name, key in deadlock_api.FINAL_STATS.items()
                    },
                    **{name: stats[name] for name in damage},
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


def import_by_id(db: Session, match_id: int, data: dict[str, Any]) -> Match:
    """Import a match someone looked up themselves.

    Its lobby is saved too, as if the sync had found it, because that is where the
    winner is kept. Raises ``MatchImportError``. The caller commits.
    """
    match = deadlock_api.import_match_data(db, match_id, data)
    store_lobbies(db, [data.get("match_info") or data])
    return match


class Reimported(NamedTuple):
    updated: int
    # Valve ids of matches whose stats could not be fetched; they are unchanged.
    failed: list[int]


def _fetch_again(match_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Fresh, trimmed data of these matches. Leaves out those without every stat."""
    found = deadlock_api.fetch_matches(match_ids)
    result: dict[int, dict[str, Any]] = {}
    for match_id in match_ids:
        try:
            fetched = found.get(match_id)
            if fetched is None or not deadlock_api.has_final_stats(fetched):
                fetched = deadlock_api.fetch_match_metadata(match_id)
            # Otherwise the stats we have would become zeros.
            if not deadlock_api.has_final_stats(fetched):
                raise MatchImportError(f"Match {match_id} came without stats")
            result[match_id] = _trim(fetched.get("match_info") or fetched)
        except (
            deadlock_api.DeadlockApiError,
            MatchImportError,
            ArithmeticError,
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            logger.warning("Could not import match %s again: %r", match_id, exc)
    return result


def reimport_all(db: Session) -> Reimported:
    """Fetch every imported match again and replace its stats.

    For stats that weren't tracked yet when it was imported. Its teams, tournament and
    the players picked by hand stay as they are. Lobbies that were saved without those
    stats get them too, for when they are approved. Raises ``DeadlockApiError``. Commits
    before the requests; the caller commits the result.
    """
    match_ids = [
        id_
        for id_ in db.scalars(select(Match.valve_match_id).order_by(Match.id))
        if id_ is not None
    ]
    lobby_ids = [
        row.valve_match_id
        for row in db.scalars(select(MatchCandidate).order_by(MatchCandidate.id))
        if row.valve_match_id not in match_ids
        and not deadlock_api.has_final_stats(row.data)
    ]
    # Don't hold a transaction open during the requests.
    db.commit()
    found = _fetch_again(match_ids + lobby_ids)
    updated = 0
    for match in db.scalars(
        select(Match).where(Match.valve_match_id.in_(match_ids))
    ).all():
        data = found.get(match.valve_match_id or 0)
        if data is not None:
            deadlock_api.record_participants(db, match, data)
            updated += 1
    for row in db.scalars(
        select(MatchCandidate).where(MatchCandidate.valve_match_id.in_(found))
    ):
        # So that importing it from the review page later has these stats too.
        row.data = found[row.valve_match_id]
    db.flush()
    return Reimported(
        updated, [id_ for id_ in match_ids + lobby_ids if id_ not in found]
    )


type ReviewState = Literal[
    "ready", "check", "needs_linking", "imported", "removed", "rejected"
]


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
    # Started before or after the event itself, so it says nothing about the bracket.
    outside: bool = False

    @property
    def state(self) -> ReviewState:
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


def team_ids_of(db: Session, tournament_id: int) -> set[int]:
    """The teams an admin listed as taking part in a tournament."""
    return set(
        db.scalars(
            select(TournamentTeam.team_id).where(
                TournamentTeam.tournament_id == tournament_id
            )
        )
    )


def search_window(
    event: TournamentEvent, participants: set[int]
) -> tuple[datetime, datetime]:
    """When an event's matches may start.

    Knowing who plays makes it safe to look a little earlier and later too.
    """
    margin = MARGIN if participants else timedelta()
    return event.starts_at - margin, event.ends_at + margin


def review_event(db: Session, event: TournamentEvent) -> list[Review]:
    """Every lobby that started in the event's window and could be part of it.

    With participants listed, that means matches between those teams. Without, it
    means matches that aren't between another region's teams.
    """
    participants = team_ids_of(db, event.tournament_id)
    earliest, latest = search_window(event, participants)
    candidates = db.scalars(
        select(MatchCandidate)
        .where(
            or_(
                MatchCandidate.event_id == event.id,
                (MatchCandidate.event_id.is_(None))
                & (MatchCandidate.started_at >= earliest)
                & (MatchCandidate.started_at <= latest),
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
        if participants:
            offered = _between(sides, participants)
        else:
            offered = not _other_region(sides, event.region)
        if review.imported or offered:
            if imported.get(candidate.valve_match_id) not in (
                None,
                event.tournament_id,
            ):
                review.notes.append("Already imported into another tournament")
            if not review.imported:
                _note_doubts(review, event, participants)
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


def _between(sides: list[Side], participants: set[int]) -> bool:
    """A participant plays, and the other side isn't known to be someone else."""
    ids = [None if side.team is None else side.team.id for side in sides]
    return any(team_id in participants for team_id in ids) and not any(
        team_id is not None
        and team_id not in participants
        and side.known >= TEAM_PLAYERS
        for team_id, side in zip(ids, sides, strict=True)
    )


def _note_doubts(
    review: Review, event: TournamentEvent, participants: set[int]
) -> None:
    started = review.candidate.started_at
    if not event.starts_at <= started <= event.ends_at:
        review.outside = True
        review.notes.append("Started outside the event's times, so it may be a scrim")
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
        if participants:
            if side.team.id not in participants:
                review.notes.append(f"{side.team.name} is not a participant")
        elif side.details is None or side.details.region is None:
            review.notes.append(f"{side.team.name} has no region set")
        elif side.details.region is not event.region:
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
    live = [
        r for r in reviews if r.state not in ("rejected", "removed") and not r.outside
    ]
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

        start = review.candidate.started_at
        for other in live:
            if other is review or not set(_who(review)) & set(_who(other)):
                continue
            other_start = other.candidate.started_at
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
