"""Admin review queue: event matches, suggestions, schedules and sync status."""

from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import (
    EventSchedule,
    Match,
    MatchCandidate,
    Player,
    Region,
    ReviewItem,
    ReviewKind,
    ReviewStatus,
    SyncRun,
    Team,
    TournamentEvent,
    TournamentTeam,
)
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import (
    accounts,
    deadlock_api,
    draft_service,
    heroes,
    rosters,
)
from dl_fantasy.services.rosters import as_utc
from dl_fantasy.services.sync import candidates, runner, schedule, suggestions

router = APIRouter(prefix="/review", tags=["review"], dependencies=[AdminOnly])

DbSession = Annotated[Session, Depends(get_db)]


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _not_found(what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found"
    )


# --- Sync ---


def _to_sync_status(run: SyncRun | None) -> schemas.SyncStatus:
    if run is None:
        return schemas.SyncStatus()
    return schemas.SyncStatus(
        started_at=as_utc(run.started_at), ok=run.ok, message=run.message
    )


@router.get("/sync", response_model=schemas.SyncStatus)
def get_sync_status(db: DbSession) -> schemas.SyncStatus:
    """The last search for matches, by an admin or by scripts/sync.py."""
    return _to_sync_status(
        db.scalar(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))
    )


def _bad_gateway(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=message)


@router.post("/sync/events", response_model=schemas.StepResult)
def sync_events(db: DbSession) -> schemas.StepResult:
    return schemas.StepResult(message=runner.create_events(db))


@router.post("/sync/matches", response_model=schemas.StepResult)
def sync_matches(db: DbSession) -> schemas.StepResult:
    result = runner.find_matches(db)
    if not result.ok:
        raise _bad_gateway(result.message)
    return schemas.StepResult(message=result.message)


@router.post("/sync/accounts", response_model=schemas.StepResult)
def sync_accounts(db: DbSession) -> schemas.StepResult:
    return schemas.StepResult(message=runner.suggest(db, ReviewKind.ACCOUNT))


@router.post("/sync/rosters", response_model=schemas.StepResult)
def sync_rosters(db: DbSession) -> schemas.StepResult:
    return schemas.StepResult(message=runner.suggest(db, ReviewKind.ROSTER))


# --- Schedules ---


@router.get("/schedules", response_model=list[schemas.EventScheduleOut])
def list_schedules(db: DbSession) -> list[EventSchedule]:
    return list(db.scalars(select(EventSchedule).order_by(EventSchedule.region)))


@router.patch("/schedules/{region}", response_model=schemas.EventScheduleOut)
def update_schedule(
    region: Region, payload: schemas.EventSchedulePatch, db: DbSession
) -> EventSchedule:
    """Edit a weekly slot. Upcoming events follow time and duration changes."""
    try:
        row = schedule.get_schedule(db, region)
    except schedule.ScheduleError as exc:
        raise _bad_request(exc) from None
    now = datetime.now(UTC)
    # A copy of the slot, not saved, to recognise events that still follow it.
    old = EventSchedule(
        start_time=row.start_time,
        duration_minutes=row.duration_minutes,
        timezone=row.timezone,
    )
    fields = payload.model_dump(exclude_unset=True)
    zone = ZoneInfo(payload.timezone or row.timezone)
    if (
        payload.next_date is not None
        and payload.next_date < now.astimezone(zone).date()
    ):
        raise _bad_request(
            ValueError("The next event can't be in the past. Use Add an event for that")
        )
    for name, value in fields.items():
        if value is not None or name == "deadfrag_url":
            setattr(row, name, value)
    if fields.keys() & {"start_time", "duration_minutes", "timezone"}:
        schedule.reschedule_upcoming(db, row, now, old)
    db.commit()
    return row


# --- Events ---


def _load_event(db: Session, event_id: int) -> TournamentEvent:
    event = db.get(TournamentEvent, event_id)
    if event is None:
        raise _not_found("Event")
    return event


def _summary_fields(db: Session, event: TournamentEvent) -> dict:
    url = event.deadfrag_url
    if url is None and event.series_number is not None:
        url = db.scalar(
            select(EventSchedule.deadfrag_url).where(
                EventSchedule.region == event.region
            )
        )
    return {
        "id": event.id,
        "tournament_id": event.tournament_id,
        "name": event.tournament.name,
        "region": event.region,
        "series_number": event.series_number,
        "starts_at": as_utc(event.starts_at),
        "ends_at": as_utc(event.ends_at),
        "last_synced_at": (
            None if event.last_synced_at is None else as_utc(event.last_synced_at)
        ),
        "deadfrag_url": url,
    }


def _to_candidate(
    review: candidates.Review, hero_names: dict[int, str]
) -> schemas.Candidate:
    row = review.candidate
    stats = deadlock_api.extract_player_stats(row.data)
    hero_ids = deadlock_api.extract_heroes(row.data)
    manual = candidates.overrides_of(row)

    def participant(account_id: int, side: int) -> schemas.MatchParticipant:
        player = review.players.get(account_id)
        return schemas.MatchParticipant(
            account_id=account_id,
            side=side,
            hero_id=hero_ids.get(account_id),
            hero=hero_names.get(hero_ids.get(account_id, 0)),
            player_id=None if player is None else player.id,
            player_name=None if player is None else player.name,
            manual=account_id in manual,
            kills=stats[account_id]["kills"],
            deaths=stats[account_id]["deaths"],
            assists=stats[account_id]["assists"],
            player_damage=stats[account_id]["player_damage"],
            healing=stats[account_id]["healing"],
            net_worth=stats[account_id]["net_worth"],
        )

    return schemas.Candidate(
        valve_match_id=row.valve_match_id,
        started_at=as_utc(row.started_at),
        duration_s=row.duration_s,
        state=review.state,
        notes=review.notes,
        series=review.series,
        sides=[
            schemas.CandidateSide(
                team_id=None if side.team is None else side.team.id,
                team_name=None if side.team is None else side.team.name,
                deadfrag_url=None
                if side.details is None
                else side.details.deadfrag_url,
                known_players=side.known,
                won=row.winning_side == number,
                participants=[participant(aid, number) for aid in side.accounts],
            )
            for number, side in enumerate(review.sides)
        ],
    )


def _to_detail(db: Session, event: TournamentEvent) -> schemas.EventDetail:
    hero_names = heroes.load_names()
    return schemas.EventDetail(
        **_summary_fields(db, event),
        team_names=list(
            db.scalars(
                select(Team.name)
                .join(TournamentTeam, TournamentTeam.team_id == Team.id)
                .where(TournamentTeam.tournament_id == event.tournament_id)
                .order_by(Team.name)
            )
        ),
        candidates=[
            _to_candidate(review, hero_names)
            for review in candidates.review_event(db, event)
        ],
    )


@router.get("/events", response_model=list[schemas.EventSummary])
def list_events(db: DbSession) -> list[schemas.EventSummary]:
    events = db.scalars(
        select(TournamentEvent)
        .options(selectinload(TournamentEvent.tournament))
        .order_by(TournamentEvent.starts_at.desc())
    )
    return [schemas.EventSummary(**_summary_fields(db, event)) for event in events]


@router.post(
    "/events",
    response_model=schemas.EventSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_event(payload: schemas.EventCreate, db: DbSession) -> schemas.EventSummary:
    """Add an event by hand, such as one from before the schedule starts."""
    try:
        event = schedule.create_event(
            db, payload.region, payload.series_number, payload.day
        )
    except schedule.ScheduleError as exc:
        raise _bad_request(exc) from None
    db.commit()
    return schemas.EventSummary(**_summary_fields(db, event))


@router.get("/events/{event_id}", response_model=schemas.EventDetail)
def get_event(event_id: schemas.Int32, db: DbSession) -> schemas.EventDetail:
    return _to_detail(db, _load_event(db, event_id))


@router.patch("/events/{event_id}", response_model=schemas.EventDetail)
def update_event(
    event_id: schemas.Int32, payload: schemas.EventPatch, db: DbSession
) -> schemas.EventDetail:
    event = _load_event(db, event_id)
    starts_at = as_utc(payload.starts_at or event.starts_at)
    ends_at = as_utc(payload.ends_at or event.ends_at)
    if ends_at <= starts_at:
        raise _bad_request(ValueError("The event must end after it starts"))
    try:
        if payload.series_number is not None:
            schedule.renumber(db, event, payload.series_number, datetime.now(UTC))
    except schedule.ScheduleError as exc:
        raise _bad_request(exc) from None
    if (starts_at, ends_at) != (as_utc(event.starts_at), as_utc(event.ends_at)):
        event.starts_at, event.ends_at = starts_at, ends_at
        event.last_synced_at = None  # the new times have not been searched
    if "deadfrag_url" in payload.model_fields_set:
        event.deadfrag_url = payload.deadfrag_url
    db.commit()
    return _to_detail(db, event)


@router.post("/events/{event_id}/skip", response_model=schemas.EventSummary)
def skip_event_week(event_id: schemas.Int32, db: DbSession) -> schemas.EventSummary:
    """No event that week: this one and all later ones move back a week."""
    event = _load_event(db, event_id)
    try:
        schedule.skip_week(db, event, datetime.now(UTC))
    except schedule.ScheduleError as exc:
        raise _bad_request(exc) from None
    db.commit()
    return schemas.EventSummary(**_summary_fields(db, event))


@router.post("/events/{event_id}/search", response_model=schemas.EventDetail)
def search_event(event_id: schemas.Int32, db: DbSession) -> schemas.EventDetail:
    """Search this event's window again, for example after linking accounts."""
    result = runner.find_matches(db, extra=_load_event(db, event_id))
    if not result.ok:
        raise _bad_gateway(result.message)
    return _to_detail(db, _load_event(db, event_id))


@router.post("/events/{event_id}/approve", response_model=schemas.EventDetail)
def approve_event(
    event_id: schemas.Int32, payload: schemas.EventApprove, db: DbSession
) -> schemas.EventDetail:
    """Import the chosen matches and reject others. All of it, or none of it."""
    event = _load_event(db, event_id)
    try:
        # Reject first: a scrim left in the list can't affect the others.
        candidates.reject(db, event, payload.reject_ids)
        _ = candidates.approve(db, event, payload.match_ids)
    except deadlock_api.MatchImportError as exc:
        db.rollback()
        raise _bad_request(exc) from None
    db.commit()
    db.expire_all()
    return _to_detail(db, _load_event(db, event_id))


def _load_candidate(db: Session, valve_match_id: int) -> MatchCandidate:
    row = db.scalar(
        select(MatchCandidate).where(MatchCandidate.valve_match_id == valve_match_id)
    )
    if row is None:
        raise _not_found("Match")
    return row


@router.post(
    "/events/{event_id}/candidates/{valve_match_id}/restore",
    status_code=status.HTTP_204_NO_CONTENT,
)
def restore_candidate(
    event_id: schemas.Int32, valve_match_id: schemas.ValveMatchId, db: DbSession
) -> None:
    """Undo a rejection."""
    candidates.restore(
        db, _load_event(db, event_id), _load_candidate(db, valve_match_id)
    )
    db.commit()


@router.put(
    "/candidates/{valve_match_id}/accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def assign_candidate_account(
    valve_match_id: schemas.ValveMatchId,
    account_id: schemas.AccountId,
    payload: schemas.ParticipantAssign,
    db: DbSession,
) -> None:
    """Name an account's player before import, for this match or for good."""
    row = _load_candidate(db, valve_match_id)
    if account_id not in deadlock_api.extract_sides(row.data):
        raise _not_found("Account")
    tournament_id = db.scalar(
        select(Match.tournament_id).where(Match.valve_match_id == valve_match_id)
    )
    if row.status is ReviewStatus.APPROVED and tournament_id is not None:
        raise _bad_request(
            ValueError("Already imported. Edit it under Manage Matches instead")
        )
    # JSON columns only notice a new object, not an in-place change.
    overrides = {k: v for k, v in row.overrides.items() if k != str(account_id)}
    if payload.player_id is not None:
        player = db.get(Player, payload.player_id)
        if player is None:
            raise _not_found("Player")
        if payload.link:
            _link(db, player, account_id)
        elif player.id in overrides.values():
            raise _bad_request(
                ValueError(f"{player.name} is already picked for another account")
            )
        else:
            overrides[str(account_id)] = player.id
    row.overrides = overrides
    db.commit()


# --- Suggestions ---


def _link(db: Session, player: Player, account_id: int) -> None:
    try:
        accounts.link_account(db, player, account_id)
    except accounts.AccountTakenError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None


@router.get("/suggestions", response_model=list[schemas.Suggestion])
def list_suggestions(db: DbSession) -> list[schemas.Suggestion]:
    """Pending suggestions, strongest account matches first."""
    players = list(db.scalars(select(Player)))
    player_names = {player.id: player.name for player in players}
    team_names = {team.id: team.name for team in db.scalars(select(Team))}
    result = []
    for item in db.scalars(
        select(ReviewItem).where(ReviewItem.status == ReviewStatus.PENDING)
    ):
        data = item.payload
        if item.kind is ReviewKind.ACCOUNT:
            player, similarity = suggestions.similar_player(data, players)
            result.append(
                schemas.Suggestion(
                    id=item.id,
                    kind="account",
                    team_id=data["team_id"],
                    team_name=team_names.get(data["team_id"]),
                    account_id=data["account_id"],
                    steam_name=data.get("steam_name"),
                    games=data["games"],
                    player_id=None if player is None else player.id,
                    player_name=None if player is None else player.name,
                    similarity=similarity if player is not None else None,
                )
            )
        else:
            result.append(
                schemas.Suggestion(
                    id=item.id,
                    kind="roster",
                    team_id=data["from_team_id"],
                    team_name=team_names.get(data["from_team_id"]),
                    player_id=data["player_id"],
                    player_name=player_names.get(data["player_id"]),
                    to_team_id=data["to_team_id"],
                    to_team_name=team_names.get(data["to_team_id"]),
                    effective_at=data["effective_at"],
                    reason=data["reason"],
                )
            )
    result.sort(key=lambda s: (s.kind, -(s.games or 0), -(s.similarity or 0)))
    return result


def _load_pending(db: Session, item_id: int) -> ReviewItem:
    item = db.get(ReviewItem, item_id)
    if item is None or item.status is not ReviewStatus.PENDING:
        raise _not_found("Suggestion")
    return item


@router.post("/suggestions/{item_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
@retry_if_changed
def approve_suggestion(
    item_id: schemas.Int32, payload: schemas.SuggestionApprove, db: DbSession
) -> None:
    item = _load_pending(db, item_id)
    data = item.payload
    if item.kind is ReviewKind.ACCOUNT:
        if payload.new_player_name is not None:
            team = db.get(Team, data["team_id"])
            player = Player(
                name=payload.new_player_name, team_id=None if team is None else team.id
            )
            db.add(player)
            db.flush()
        else:
            player = db.get(Player, payload.player_id or 0)
            if player is None:
                raise _bad_request(ValueError("Choose a player to link"))
        _link(db, player, data["account_id"])
    else:
        player = db.get(Player, data["player_id"])
        to_team = data["to_team_id"]
        if player is None or (to_team is not None and db.get(Team, to_team) is None):
            raise _bad_request(ValueError("That player or team no longer exists"))
        effective_at = as_utc(datetime.fromisoformat(data["effective_at"]))
        changed_at = rosters.last_change(db, player.id)
        if player.team_id != data["from_team_id"] or (
            changed_at is not None and changed_at >= effective_at
        ):
            db.delete(item)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{player.name}'s team was changed after this was suggested, "
                "so the suggestion was removed",
            )
        rosters.change_team(
            db, player, to_team, effective_at=effective_at, source="suggestion"
        )
        draft_service.drop_absent_players(db, {player.id})
    item.status = ReviewStatus.APPROVED
    db.commit()


@router.post("/suggestions/{item_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_suggestion(item_id: schemas.Int32, db: DbSession) -> None:
    _load_pending(db, item_id).status = ReviewStatus.REJECTED
    db.commit()
