"""The sync's steps, which admins run one at a time and ``scripts/sync.py`` together.

Only finding matches is recorded as a ``SyncRun``, because the next search starts
from the last successful one. The other steps work from saved data.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from dl_fantasy.models import (
    Match,
    MatchCandidate,
    MatchParticipant,
    Player,
    PlayerAccount,
    ReviewItem,
    ReviewKind,
    ReviewStatus,
    SyncRun,
    TournamentEvent,
    TournamentTeam,
)
from dl_fantasy.services import accounts, deadlock_api, heroes
from dl_fantasy.services.rosters import as_utc
from dl_fantasy.services.sync import candidates, schedule, suggestions

logger = logging.getLogger(__name__)

# Matches can reach deadlock-api late, so keep looking for a day.
LATE_DATA = timedelta(hours=24)
# How far back to look on the first run, or after new accounts are linked.
HISTORY = timedelta(days=30)
# Between events, scrims are only needed for suggestions.
IDLE_INTERVAL = timedelta(hours=6)


def prepare(db: Session) -> None:
    """One-off, repeatable set-up for databases from before these tables."""
    # APAC used to be called OCE. SQLite stores regions as text, so this is enough.
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("UPDATE tournaments SET region = 'APAC' WHERE region = 'OCE'"))
    schedule.ensure_schedules(db)
    linked = select(PlayerAccount.account_id)
    for player in db.scalars(
        select(Player).where(
            Player.account_id.is_not(None), Player.account_id.not_in(linked)
        )
    ).all():
        db.add(PlayerAccount(player_id=player.id, account_id=player.account_id))
    db.flush()
    for match in db.scalars(
        select(Match).where(
            Match.valve_match_id.is_not(None),
            Match.id.not_in(select(MatchParticipant.match_id)),
        )
    ).all():
        data = deadlock_api.load_match_cache(match.valve_match_id or 0)
        if data is not None:
            picks = _picks_from_stats(db, match, data)
            if picks is not None:
                deadlock_api.record_participants(db, match, data, picks)
    db.commit()


def _picks_from_stats(
    db: Session, match: Match, data: dict[str, Any]
) -> dict[int, int] | None:
    """Accounts to pick by hand so that every saved stat keeps its player.

    A player may have been imported through an account that is no longer theirs.
    Returns None when a saved stat matches no account in the response, because
    the match can't be converted without losing it.
    """
    by_account = deadlock_api.extract_player_stats(data)
    linked = accounts.players_for(db, by_account, {})
    account_of = {player.id: account_id for account_id, player in linked.items()}
    picks: dict[int, int] = {}
    for row in match.player_match_stats:
        saved = {name: getattr(row, name) for name in accounts.STAT_FIELDS}
        account_id = account_of.get(row.player_id)
        if account_id is not None and by_account[account_id] == saved:
            continue
        same = [
            aid
            for aid, stats in by_account.items()
            if stats == saved and aid not in picks and aid not in linked
        ]
        if not same:
            return None
        picks[same[0]] = row.player_id
    return picks


def _last_success(db: Session) -> datetime | None:
    value = db.scalar(select(func.max(SyncRun.started_at)).where(SyncRun.ok))
    return None if value is None else as_utc(value)


def _open_events(db: Session, now: datetime) -> list[TournamentEvent]:
    """Events running now, still collecting late data, or never fully fetched.

    An event is also fetched again when a participant's account was linked since,
    because the last search could not have found that account's matches.
    """
    newest_account = {
        tournament_id: as_utc(created_at)
        for tournament_id, created_at in db.execute(
            select(TournamentTeam.tournament_id, func.max(PlayerAccount.created_at))
            .join(Player, Player.team_id == TournamentTeam.team_id)
            .join(PlayerAccount, PlayerAccount.player_id == Player.id)
            .group_by(TournamentTeam.tournament_id)
        )
    }
    events = db.scalars(select(TournamentEvent).where(TournamentEvent.starts_at <= now))
    return [
        event
        for event in events
        if now <= as_utc(event.ends_at) + LATE_DATA
        or event.last_synced_at is None
        or as_utc(event.last_synced_at) < as_utc(event.ends_at)
        or (
            event.tournament_id in newest_account
            and as_utc(event.last_synced_at) < newest_account[event.tournament_id]
        )
    ]


def is_due(db: Session, now: datetime) -> bool:
    last = _last_success(db)
    return last is None or now - last >= IDLE_INTERVAL or bool(_open_events(db, now))


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def run(db: Session, now: datetime | None = None) -> SyncRun:
    """Every step in order, recorded as one run."""
    now = now or datetime.now(UTC)
    return _record(
        db,
        now,
        lambda: " ".join(
            [
                create_events(db, now),
                _find_matches(db, now, None),
                suggest(db, ReviewKind.ACCOUNT, now),
                suggest(db, ReviewKind.ROSTER, now),
            ]
        ),
    )


def find_matches(
    db: Session, now: datetime | None = None, extra: TournamentEvent | None = None
) -> SyncRun:
    """Fetch new private lobbies. ``extra`` is an event to search again."""
    now = now or datetime.now(UTC)
    extra_id = None if extra is None else extra.id
    return _record(db, now, lambda: _find_matches(db, now, extra_id))


def _record(db: Session, now: datetime, work: Callable[[], str]) -> SyncRun:
    """Do the work and save how it went, including a failure."""
    try:
        message, ok = work(), True
    except deadlock_api.DeadlockApiError as exc:
        db.rollback()
        message, ok = str(exc), False
    result = SyncRun(started_at=now, ok=ok, message=message)
    db.add(result)
    db.commit()
    return result


def create_events(db: Session, now: datetime | None = None) -> str:
    """Create events due to start soon. Makes no requests."""
    at = now or datetime.now(UTC)
    created = _save(db, lambda: schedule.ensure_upcoming(db, at))
    message = (
        f"Created {_count(created, 'event')}."
        if created
        else "No new events to create."
    )
    if outdated := schedule.outdated_regions(db, at):
        message += (
            f" Skipped {', '.join(outdated)}: the next event date in the schedule "
            "is too old."
        )
    return message


def _save[T](db: Session, work: Callable[[], T]) -> T:
    """Run and commit ``work``, once more if another sync saved the same rows."""
    try:
        result = work()
        db.commit()
    except IntegrityError, StaleDataError:
        db.rollback()
        result = work()
        db.commit()
    return result


def _find_matches(db: Session, now: datetime, extra_id: int | None) -> str:
    account_ids = list(db.scalars(select(PlayerAccount.account_id)))
    if not account_ids:
        return "No Steam accounts are linked yet, so there is nothing to search for."

    events = _open_events(db, now)
    extra = None if extra_id is None else db.get(TournamentEvent, extra_id)
    if extra is not None and extra not in events:
        events.append(extra)
    windows: dict[int, tuple[datetime, datetime]] = {}
    for event in events:
        start, end = candidates.search_window(
            event, candidates.team_ids_of(db, event.tournament_id)
        )
        windows[event.id] = (start, min(now, end))

    since = now - HISTORY
    last = _last_success(db)
    newest = db.scalar(select(func.max(PlayerAccount.created_at)))
    if last is not None and newest is not None and as_utc(newest) <= last:
        since = max(since, last - LATE_DATA)
    ranges = [(since, now)] + [w for w in windows.values() if w[0] < since]
    db.commit()  # don't hold a transaction open during the requests

    lobbies = [
        lobby
        for start, end in ranges
        if start < end
        for lobby in deadlock_api.fetch_private_lobbies(account_ids, start, end)
    ]

    def store() -> candidates.Stored:
        stored = candidates.store_lobbies(db, lobbies)
        for event_id in windows:
            event = db.get(TournamentEvent, event_id)
            if event is not None:
                event.last_synced_at = now
        return stored

    stored = _save(db, store)
    try:
        heroes.refresh_if_unknown(stored.hero_ids)
    except (deadlock_api.DeadlockApiError, OSError, ValueError) as exc:
        # Only names are missing, and the next search tries again.
        logger.warning("Could not refresh hero names: %s", exc)
    message = f"New private matches found: {stored.new}."
    if stored.skipped:
        message += f" Skipped {stored.skipped} that could not be read."
    return message


def suggest(db: Session, kind: ReviewKind, now: datetime | None = None) -> str:
    """Refresh one kind of suggestion from the lobbies already saved.

    Only account suggestions make a request, to look up new Steam names.
    """
    if db.scalar(select(MatchCandidate.id).limit(1)) is None:
        return "No private matches saved yet, so there is nothing to suggest from."
    found = {
        key: item
        for key, item in suggestions.find(db, now or datetime.now(UTC)).items()
        if item[0] is kind
    }
    unnamed = suggestions.accounts_to_name(db, found)
    db.commit()  # don't hold a transaction open during the request
    names: dict[int, str] = {}
    note = ""
    try:
        names = deadlock_api.fetch_steam_names(unnamed) if unnamed else {}
    except deadlock_api.DeadlockApiError as exc:
        # Still useful without; the next run asks for the missing names again.
        logger.warning("Could not fetch Steam names: %s", exc)
        note = " Their Steam names could not be loaded."
    _save(db, lambda: suggestions.store(db, kind, found, names))
    waiting = db.scalar(
        select(func.count(ReviewItem.id)).where(
            ReviewItem.kind == kind, ReviewItem.status == ReviewStatus.PENDING
        )
    )
    noun = "Steam account" if kind is ReviewKind.ACCOUNT else "roster change"
    return f"{_count(waiting or 0, noun)} to review.{note}"
