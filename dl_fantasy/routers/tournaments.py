from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import (
    Match,
    Team,
    Tournament,
    TournamentEvent,
    TournamentTeam,
)
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._retry import retry_if_changed
from dl_fantasy.services import draft_service, match_history
from dl_fantasy.services.rosters import as_utc
from dl_fantasy.services.sync import schedule
from dl_fantasy.services.sync.candidates import team_ids_of

router = APIRouter(prefix="/tournaments", tags=["tournaments"])

DbSession = Annotated[Session, Depends(get_db)]


def _load_tournament(db: Session, tournament_id: int) -> Tournament:
    """Query a tournament with its assigned matches and both match teams loaded."""
    tournament = db.scalar(
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(
            selectinload(Tournament.matches).options(*match_history.SUMMARY_OPTIONS)
        )
    )
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )
    return tournament


def _set_start(db: Session, tournament: Tournament, starts_at: datetime) -> None:
    try:
        schedule.set_start(db, tournament, starts_at)
    except schedule.ScheduleError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None


def _change_teams(
    db: Session, tournament: Tournament, add: list[int], remove: list[int]
) -> None:
    """Change the participants, and have the next sync search again for them."""
    wanted = set(add)
    if len(set(db.scalars(select(Team.id).where(Team.id.in_(wanted))))) != len(wanted):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Team not found"
        )
    db.execute(
        delete(TournamentTeam).where(
            TournamentTeam.tournament_id == tournament.id,
            TournamentTeam.team_id.in_(remove),
        )
    )
    present = team_ids_of(db, tournament.id)
    db.add_all(
        TournamentTeam(tournament_id=tournament.id, team_id=team_id)
        for team_id in wanted - present
    )
    event = schedule.event_of(db, tournament)
    if event is not None:
        event.last_synced_at = None
    db.flush()
    if remove:
        draft_service.forget_qualifiers(db, tournament.id)
        draft_service.refund_removed_teams(db, tournament.id, set(remove))
    draft_service.update_known_teams(db, tournament.id)
    draft_service.resolve_qualifiers(db, tournament.id)


def _to_tournament_response(tournament: Tournament) -> schemas.Tournament:
    matches = sorted(
        tournament.matches,
        key=lambda match: (match.date_played, match.id),
        reverse=True,
    )
    return schemas.Tournament(
        id=tournament.id,
        name=tournament.name,
        region=tournament.region,
        matches=[schemas.MatchSummary.from_match(match) for match in matches],
    )


@router.post(
    "",
    response_model=schemas.Tournament,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
def create_tournament(
    payload: schemas.TournamentCreate, db: DbSession
) -> schemas.Tournament:
    if db.scalar(select(Tournament).where(Tournament.name == payload.name)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tournament with this name already exists",
        )
    tournament = Tournament(name=payload.name, region=payload.region)
    db.add(tournament)
    try:
        db.flush()
        if payload.starts_at is not None:
            _set_start(db, tournament, payload.starts_at)
        _change_teams(db, tournament, payload.team_ids, [])
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tournament with this name already exists",
        ) from None
    return _to_tournament_response(_load_tournament(db, tournament.id))


@router.get("", response_model=list[schemas.TournamentSummary])
def list_tournaments(db: DbSession) -> list[schemas.TournamentSummary]:
    events = {row.tournament_id: row for row in db.scalars(select(TournamentEvent))}
    team_ids: dict[int, list[int]] = {}
    for row in db.scalars(select(TournamentTeam).order_by(TournamentTeam.team_id)):
        team_ids.setdefault(row.tournament_id, []).append(row.team_id)

    def event_fields(tournament_id: int) -> dict:
        event = events.get(tournament_id)
        if event is None:
            return {}
        return {
            "event_id": event.id,
            "starts_at": as_utc(event.starts_at),
            "ends_at": as_utc(event.ends_at),
        }

    return [
        schemas.TournamentSummary(
            id=tournament.id,
            name=tournament.name,
            region=tournament.region,
            team_ids=team_ids.get(tournament.id, []),
            **event_fields(tournament.id),
        )
        for tournament in db.scalars(select(Tournament).order_by(Tournament.id))
    ]


@router.get("/{tournament_id}", response_model=schemas.Tournament)
def get_tournament(tournament_id: schemas.Int32, db: DbSession) -> schemas.Tournament:
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.patch(
    "/{tournament_id}", response_model=schemas.Tournament, dependencies=[AdminOnly]
)
@retry_if_changed
def update_tournament(
    tournament_id: schemas.Int32, payload: schemas.TournamentPatch, db: DbSession
) -> schemas.Tournament:
    """Update editable tournament fields: name, region, start and participants.

    Only fields present in the request are applied, so an explicit ``null``
    region clears the value while an omitted field is untouched.
    """
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        if (
            db.scalar(
                select(Tournament.id).where(
                    Tournament.name == payload.name, Tournament.id != tournament_id
                )
            )
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A tournament with this name already exists",
            )
        tournament.name = payload.name
    if "region" in fields:
        event = schedule.event_of(db, tournament)
        if event is not None and event.region is not payload.region:
            if event.series_number is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A Night Shift's region is part of its name and number. "
                    "Add a new tournament for the other region instead.",
                )
            if payload.region is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A tournament with a start time needs a region",
                )
            event.region = payload.region
        tournament.region = payload.region
    if payload.starts_at is not None:
        _set_start(db, tournament, payload.starts_at)
    if payload.add_team_ids or payload.remove_team_ids:
        _change_teams(db, tournament, payload.add_team_ids, payload.remove_team_ids)

    db.commit()
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.post(
    "/{tournament_id}/matches",
    response_model=schemas.Tournament,
    dependencies=[AdminOnly],
)
def add_match_to_tournament(
    tournament_id: schemas.Int32, payload: schemas.TournamentAddMatch, db: DbSession
) -> schemas.Tournament:
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )
    match = db.get(Match, payload.match_id)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Match not found"
        )
    if match.tournament_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Match already belongs to a tournament",
        )
    tournament.matches.append(match)
    db.commit()
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.delete(
    "/{tournament_id}/matches/{match_id}",
    response_model=schemas.Tournament,
    dependencies=[AdminOnly],
)
def remove_match_from_tournament(
    tournament_id: schemas.Int32, match_id: schemas.Int32, db: DbSession
) -> schemas.Tournament:
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )
    match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Match not found"
        )
    if match not in tournament.matches:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match is not in this tournament",
        )
    tournament.matches.remove(match)
    db.commit()
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.delete(
    "/{tournament_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
@retry_if_changed
def delete_tournament(tournament_id: schemas.Int32, db: DbSession) -> None:
    """Delete a tournament and its event. Its matches are kept.

    Users get back what they paid for its qualifying players who aren't known yet.
    """
    tournament = db.get(Tournament, tournament_id)
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )
    draft_service.forget_tournament(db, tournament_id)
    db.delete(tournament)
    db.commit()
