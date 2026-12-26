from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Match, Tournament
from dl_fantasy.services import scoring

router = APIRouter(prefix="/tournaments", tags=["tournaments"])

DbSession = Annotated[Session, Depends(get_db)]


def _load_tournament(db: Session, tournament_id: int) -> Tournament:
    """Query a tournament with its assigned matches and both match teams loaded."""
    tournament = db.scalar(
        select(Tournament)
        .where(Tournament.id == tournament_id)
        .options(
            selectinload(Tournament.matches).selectinload(Match.team1),
            selectinload(Tournament.matches).selectinload(Match.team2),
            selectinload(Tournament.matches).selectinload(Match.participants),
        )
    )
    if tournament is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Tournament not found"
        )
    return tournament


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


@router.post("", response_model=schemas.Tournament, status_code=status.HTTP_201_CREATED)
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
    outdated = scoring.outdated_schemes(db)
    return [
        schemas.TournamentSummary(
            id=tournament.id,
            name=tournament.name,
            region=tournament.region,
            outdated_schemes=outdated.get(tournament.id, []),
        )
        for tournament in db.scalars(select(Tournament).order_by(Tournament.id))
    ]


@router.get("/{tournament_id}", response_model=schemas.Tournament)
def get_tournament(tournament_id: int, db: DbSession) -> schemas.Tournament:
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.patch("/{tournament_id}", response_model=schemas.Tournament)
def update_tournament(
    tournament_id: int, payload: schemas.TournamentPatch, db: DbSession
) -> schemas.Tournament:
    """Update editable tournament fields: name and region.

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
        tournament.region = payload.region

    db.commit()
    return _to_tournament_response(_load_tournament(db, tournament_id))


@router.post("/{tournament_id}/matches", response_model=schemas.Tournament)
def add_match_to_tournament(
    tournament_id: int, payload: schemas.TournamentAddMatch, db: DbSession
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


@router.delete("/{tournament_id}/matches/{match_id}", response_model=schemas.Tournament)
def remove_match_from_tournament(
    tournament_id: int, match_id: int, db: DbSession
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
