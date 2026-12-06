"""Admin routes for importing and inspecting matches and their per-player stats."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Match, PlayerMatchStats
from dl_fantasy.services import deadlock_api

router = APIRouter(prefix="/matches", tags=["matches"])

DbSession = Annotated[Session, Depends(get_db)]


def _load_match(db: Session, match_id: int) -> Match:
    match = db.scalar(
        select(Match)
        .where(Match.id == match_id)
        .options(
            selectinload(Match.team1),
            selectinload(Match.team2),
            selectinload(Match.player_match_stats).selectinload(
                PlayerMatchStats.player
            ),
        )
    )
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Match not found"
        )
    return match


def _to_match_response(match: Match) -> schemas.Match:
    player_stats = [
        schemas.PlayerMatchStats(
            id=stats.id,
            player_id=stats.player_id,
            player_name=stats.player.name,
            kills=stats.kills,
            deaths=stats.deaths,
            assists=stats.assists,
            player_damage=stats.player_damage,
            healing=stats.healing,
        )
        for stats in sorted(match.player_match_stats, key=lambda s: s.player_id)
    ]
    return schemas.Match(
        id=match.id,
        valve_match_id=match.valve_match_id,
        date_played=match.date_played,
        team1_id=match.team1_id,
        team2_id=match.team2_id,
        team1_name=match.team1.name,
        team2_name=match.team2.name,
        player_stats=player_stats,
    )


@router.post("/import", response_model=schemas.Match)
def import_match(payload: schemas.MatchImport, db: DbSession) -> schemas.Match:
    """Import a match by its Valve id, caching the response as seed data.

    Uses a cached response when one exists unless ``refresh`` is set. The
    response is persisted to seed_data/matches/ so imports can be replayed
    offline later.
    """
    data = None if payload.refresh else deadlock_api.load_match_cache(payload.match_id)
    if data is None:
        try:
            data = deadlock_api.fetch_match_metadata(payload.match_id)
        except deadlock_api.DeadlockApiError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
            ) from None
        deadlock_api.save_match_cache(payload.match_id, data)

    try:
        match = deadlock_api.import_match_data(db, payload.match_id, data)
    except deadlock_api.MatchImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None

    db.commit()
    return _to_match_response(_load_match(db, match.id))


@router.get("", response_model=list[schemas.MatchSummary])
def list_matches(db: DbSession) -> list[schemas.MatchSummary]:
    matches = db.scalars(
        select(Match)
        .options(selectinload(Match.team1), selectinload(Match.team2))
        .order_by(Match.date_played.desc(), Match.id.desc())
    )
    return [
        schemas.MatchSummary(
            id=match.id,
            valve_match_id=match.valve_match_id,
            date_played=match.date_played,
            team1_name=match.team1.name,
            team2_name=match.team2.name,
        )
        for match in matches
    ]


@router.get("/{match_id}", response_model=schemas.Match)
def get_match(match_id: int, db: DbSession) -> schemas.Match:
    return _to_match_response(_load_match(db, match_id))
