"""Weekly Night Shift events and the time windows their matches start in."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import EventSchedule, Region, Tournament, TournamentEvent
from dl_fantasy.services import weeks
from dl_fantasy.services.draft import changes

CREATE_AHEAD = timedelta(days=21)
# How far behind a schedule may be before its date is taken for a mistake.
CATCH_UP = timedelta(days=28)
WEEK = timedelta(days=7)

REGION_NAMES = {
    Region.NA: "North America",
    Region.EU: "Europe",
    Region.APAC: "Asia-Pacific",
}

# Region -> (start, minutes, next date, next number). Windows run past the
# second round so they include the finals.
_DEFAULTS = {
    Region.APAC: ("04:00", 300, date(2027, 1, 8), 8),
    Region.EU: ("16:00", 300, date(2027, 1, 6), 70),
    Region.NA: ("19:00", 300, date(2027, 1, 6), 70),
}


class ScheduleError(ValueError):
    """The requested change to an event or schedule is not possible."""


def ensure_schedules(db: Session) -> None:
    """Create any region's missing schedule. Never overwrites admin edits."""
    existing = set(db.scalars(select(EventSchedule.region)))
    for region, (start, minutes, next_date, number) in _DEFAULTS.items():
        if region not in existing:
            db.add(
                EventSchedule(
                    region=region,
                    start_time=start,
                    duration_minutes=minutes,
                    timezone="America/New_York",
                    next_date=next_date,
                    next_number=number,
                    deadfrag_url=(
                        "https://www.deadfrag.com/events/"
                        f"deadlock-night-shift-{region.value.lower()}"
                    ),
                )
            )
    db.commit()


def get_schedule(db: Session, region: Region) -> EventSchedule:
    schedule = db.scalar(select(EventSchedule).where(EventSchedule.region == region))
    if schedule is None:
        raise ScheduleError(f"No schedule for {region.value}")
    return schedule


def event_name(region: Region, number: int) -> str:
    return f"Deadlock Night Shift #{number} - {REGION_NAMES[region]}"


def _number_in_name(name: str, region: Region) -> int | None:
    """The number in a Night Shift's name, for tournaments added by hand."""
    found = re.search(r"#([1-9]\d{0,5})\b", name)
    if found is None or name != event_name(region, int(found[1])):
        return None
    return int(found[1])


def window(schedule: EventSchedule, day: date) -> tuple[datetime, datetime]:
    """The UTC start and end of an event held on a local date."""
    start = datetime.combine(
        day, time.fromisoformat(schedule.start_time), ZoneInfo(schedule.timezone)
    ).astimezone(UTC)
    return start, start + timedelta(minutes=schedule.duration_minutes)


def local_date(schedule: EventSchedule, event: TournamentEvent) -> date:
    return event.starts_at.astimezone(ZoneInfo(schedule.timezone)).date()


def create_event(
    db: Session, region: Region, number: int, day: date
) -> TournamentEvent:
    """Add an event, reusing a tournament that already has its name."""
    schedule = get_schedule(db, region)
    if db.scalar(
        select(TournamentEvent.id).where(
            TournamentEvent.region == region, TournamentEvent.series_number == number
        )
    ):
        raise ScheduleError(f"{event_name(region, number)} already exists")
    name = event_name(region, number)
    tournament = db.scalar(select(Tournament).where(Tournament.name == name))
    if tournament is None:
        tournament = Tournament(name=name, region=region)
        db.add(tournament)
        db.flush()
    starts_at, ends_at = window(schedule, day)
    event = event_of(db, tournament)
    if event is not None and event.series_number is None:
        # Its time was set by hand before it got this name; keep that time.
        event.region, event.series_number = region, number
        db.flush()
        return event
    event = TournamentEvent(
        tournament_id=tournament.id,
        region=region,
        series_number=number,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(event)
    db.flush()
    return event


def event_of(db: Session, tournament: Tournament) -> TournamentEvent | None:
    return db.scalar(
        select(TournamentEvent).where(TournamentEvent.tournament_id == tournament.id)
    )


def set_start(db: Session, tournament: Tournament, starts_at: datetime) -> None:
    """Move a tournament to a new time, or give it one so matches can be found.

    A new one lasts as long as its region's Night Shift.
    """
    event = event_of(db, tournament)
    if event is not None:
        old_week = weeks.monday(event.starts_at)
        moved = [(event, event.starts_at, event.ends_at)]
        event.ends_at = starts_at + (event.ends_at - event.starts_at)
        event.starts_at = starts_at
        event.last_synced_at = None  # the new time has not been searched
        db.flush()
        weeks.follow_moved(db, old_week, weeks.monday(starts_at))
        changes.events_moved(db, moved)
        return
    region = tournament.region
    if region is None:
        raise ScheduleError("Set the tournament's region before its start time")
    number = _number_in_name(tournament.name, region)
    if number is not None and db.scalar(
        select(TournamentEvent.id).where(
            TournamentEvent.region == region, TournamentEvent.series_number == number
        )
    ):
        number = None
    minutes = get_schedule(db, region).duration_minutes
    db.add(
        TournamentEvent(
            tournament_id=tournament.id,
            region=region,
            series_number=number,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(minutes=minutes),
        )
    )
    db.flush()


@dataclass(frozen=True)
class MissingWeek:
    """A Night Shift that was not added, in the week before one that was."""

    number: int
    name: str
    starts_at: datetime


def missing_weeks_before(
    db: Session, tournaments: Iterable[Tournament], events: Iterable[TournamentEvent]
) -> dict[int, MissingWeek]:
    """The missing week before each Night Shift, by tournament id.

    ``tournaments`` and ``events`` are all there are.
    """
    events = list(events)
    names = {tournament.name for tournament in tournaments}
    numbers = {(event.region, event.series_number) for event in events}
    timezones = {row.region: row.timezone for row in db.scalars(select(EventSchedule))}
    missing: dict[int, MissingWeek] = {}
    for event in events:
        if event.series_number is None or event.region not in timezones:
            continue
        number = event.series_number - 1
        name = event_name(event.region, number)
        if number < 1 or (event.region, number) in numbers or name in names:
            continue
        missing[event.tournament_id] = MissingWeek(
            number=number,
            name=name,
            starts_at=_shift_week(event.starts_at, timezones[event.region], -WEEK),
        )
    return missing


def outdated_regions(db: Session, now: datetime) -> list[Region]:
    """Regions whose next date is so old that no events are created for them."""
    return [
        schedule.region
        for schedule in db.scalars(select(EventSchedule).where(EventSchedule.active))
        if window(schedule, schedule.next_date)[0] < now - CATCH_UP
    ]


def ensure_upcoming(db: Session, now: datetime) -> int:
    """Create events due to start soon. Returns how many were added."""
    created = 0
    outdated = outdated_regions(db, now)
    for schedule in db.scalars(select(EventSchedule).where(EventSchedule.active)).all():
        if schedule.region in outdated:
            continue
        while window(schedule, schedule.next_date)[0] <= now + CREATE_AHEAD:
            exists = db.scalar(
                select(TournamentEvent.id).where(
                    TournamentEvent.region == schedule.region,
                    TournamentEvent.series_number == schedule.next_number,
                )
            )
            if exists is None:
                create_event(
                    db, schedule.region, schedule.next_number, schedule.next_date
                )
                created += 1
            schedule.next_number += 1
            schedule.next_date += WEEK
    db.flush()
    return created


def _upcoming(db: Session, region: Region, after: datetime) -> list[TournamentEvent]:
    """Night Shifts from a time on. Other tournaments don't follow the schedule."""
    return list(
        db.scalars(
            select(TournamentEvent)
            .where(
                TournamentEvent.region == region,
                TournamentEvent.starts_at >= after,
                TournamentEvent.series_number.is_not(None),
            )
            .order_by(TournamentEvent.starts_at)
        )
    )


def _with_later(
    db: Session, schedule: EventSchedule, event: TournamentEvent
) -> tuple[list[TournamentEvent], bool]:
    """The event and the weekly ones after it, and whether it is a weekly one.

    Events on or after ``next_date`` were added by hand, ahead of the schedule, so
    they neither move with it nor move it.
    """
    if local_date(schedule, event) >= schedule.next_date:
        return [event], False
    return [
        later
        for later in _upcoming(db, event.region, event.starts_at)
        if local_date(schedule, later) < schedule.next_date
    ], True


def skip_week(db: Session, event: TournamentEvent, now: datetime) -> None:
    """No event that week: move it and every later one back by a week."""
    if event.series_number is None:
        raise ScheduleError("Only Night Shift events follow the weekly schedule")
    if event.starts_at <= now:
        raise ScheduleError("That event has already started")
    schedule = get_schedule(db, event.region)
    old_week = weeks.monday(event.starts_at)
    events, weekly = _with_later(db, schedule, event)
    moved = [(later, later.starts_at, later.ends_at) for later in events]
    for later in events:
        later.starts_at, later.ends_at = (
            _shift_week(value, schedule.timezone)
            for value in (later.starts_at, later.ends_at)
        )
    if weekly:
        schedule.next_date += WEEK
    db.flush()
    weeks.follow_moved(db, old_week, old_week + WEEK)
    changes.events_moved(db, moved)


def _shift_week(value: datetime, timezone: str, by: timedelta = WEEK) -> datetime:
    """Move by a week in local time, so the clock time survives daylight saving."""
    local = value.astimezone(ZoneInfo(timezone))
    return (local + by).astimezone(UTC)


def renumber(db: Session, event: TournamentEvent, number: int, now: datetime) -> None:
    """Change an event's number; for an upcoming one, later events follow."""
    if event.series_number is None:
        raise ScheduleError("Only Night Shift events have a number")
    delta = number - event.series_number
    if delta == 0:
        return
    events = [event]
    if event.starts_at > now:
        schedule = get_schedule(db, event.region)
        events, weekly = _with_later(db, schedule, event)
        if weekly:
            schedule.next_number += delta
    # Event id -> its new number.
    targets = {
        row.id: row.series_number + delta
        for row in events
        if row.series_number is not None
    }
    names = {event_name(event.region, target) for target in targets.values()}
    taken = db.scalar(
        select(TournamentEvent.id).where(
            TournamentEvent.region == event.region,
            TournamentEvent.series_number.in_(targets.values()),
            TournamentEvent.id.not_in(targets),
        )
    ) or db.scalar(
        select(Tournament.id).where(
            Tournament.name.in_(names),
            Tournament.id.not_in([row.tournament_id for row in events]),
        )
    )
    if taken:
        raise ScheduleError("Another event already has that number")
    # Furthest first, so no two rows share a number along the way.
    for row in sorted(events, key=lambda e: targets[e.id], reverse=delta > 0):
        target = targets[row.id]
        old_name = event_name(row.region, target - delta)
        row.series_number = target
        if row.tournament.name == old_name:
            row.tournament.name = event_name(row.region, target)
        db.flush()


def reschedule_upcoming(
    db: Session, schedule: EventSchedule, now: datetime, old: EventSchedule
) -> None:
    """Apply an edited slot to upcoming events, except ones with their own times."""
    events = _upcoming(db, schedule.region, now)
    moved = [(event, event.starts_at, event.ends_at) for event in events]
    for event in events:
        day = local_date(old, event)
        if (event.starts_at, event.ends_at) == window(old, day):
            event.starts_at, event.ends_at = window(schedule, day)
    db.flush()
    changes.events_moved(db, moved)
