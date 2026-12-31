"""Admin routes for importing and inspecting matches and their per-player stats."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.models import (
    Match,
    MatchParticipant,
    Player,
    PlayerMatchStats,
    Tournament,
)
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._db import DbSession, get_or_404, not_found
from dl_fantasy.services import accounts, deadlock_api, heroes, match_history
from dl_fantasy.services.sync import candidates

router = APIRouter(prefix="/matches", tags=["matches"])


def _load_match(db: Session, match_id: int) -> Match:
    match = db.scalar(
        select(Match)
        .where(Match.id == match_id)
        .options(
            selectinload(Match.team1),
            selectinload(Match.team2),
            selectinload(Match.tournament),
            match_history.RESULT_OPTION,
            selectinload(Match.player_match_stats).selectinload(
                PlayerMatchStats.player
            ),
            selectinload(Match.participants).selectinload(MatchParticipant.player),
        )
    )
    if match is None:
        raise not_found("Match")
    return match


def _to_match_response(match: Match) -> schemas.Match:
    player_stats = [
        schemas.PlayerMatchStats(
            id=stats.id,
            player_id=stats.player_id,
            player_name=stats.player.name,
            **{name: getattr(stats, name) for name in accounts.STAT_FIELDS},
        )
        for stats in sorted(match.player_match_stats, key=lambda s: s.player_id)
    ]
    hero_names = heroes.load_names()
    participants = [
        schemas.MatchParticipant(
            account_id=row.account_id,
            side=row.side,
            hero_id=row.hero_id,
            hero=hero_names.get(row.hero_id or 0),
            player_id=row.player_id,
            player_name=None if row.player is None else row.player.name,
            manual=row.manual,
            **{name: getattr(row, name) for name in accounts.STAT_FIELDS},
        )
        for row in sorted(match.participants, key=lambda r: (r.side, r.id))
    ]
    return schemas.Match(
        id=match.id,
        valve_match_id=match.valve_match_id,
        date_played=match.date_played,
        team1_id=match.team1_id,
        team2_id=match.team2_id,
        team1_name=match.team1.name,
        team2_name=match.team2.name,
        team1_logo_url=match.team1.logo_url,
        team2_logo_url=match.team2.logo_url,
        tournament_id=match.tournament_id,
        tournament_name=None if match.tournament is None else match.tournament.name,
        winner=match.winner,
        duration_s=match.duration_s,
        player_stats=player_stats,
        participants=participants,
    )


@router.post("/import", response_model=schemas.Match, dependencies=[AdminOnly])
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
        match = candidates.import_by_id(db, payload.match_id, data)
    except deadlock_api.MatchImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None

    db.commit()
    return _to_match_response(_load_match(db, match.id))


@router.post(
    "/reimport", response_model=schemas.MatchReimport, dependencies=[AdminOnly]
)
def reimport_matches(db: DbSession) -> schemas.MatchReimport:
    """Fetch every imported match again, for stats that weren't tracked back then."""
    try:
        result = candidates.reimport_all(db)
    except deadlock_api.DeadlockApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from None
    db.commit()
    return schemas.MatchReimport(updated=result.updated, failed=result.failed)


@router.get("", response_model=list[schemas.MatchSummary])
def list_matches(db: DbSession) -> list[schemas.MatchSummary]:
    matches = db.scalars(
        select(Match)
        .options(*match_history.SUMMARY_OPTIONS)
        .order_by(Match.date_played.desc(), Match.id.desc())
    )
    return [schemas.MatchSummary.from_match(match) for match in matches]


@router.get("/{match_id}", response_model=schemas.Match)
def get_match(match_id: schemas.Int32, db: DbSession) -> schemas.Match:
    return _to_match_response(_load_match(db, match_id))


@router.put(
    "/{match_id}/participants/{account_id}",
    response_model=schemas.Match,
    dependencies=[AdminOnly],
)
def assign_participant(
    match_id: schemas.Int32,
    account_id: schemas.AccountId,
    payload: schemas.ParticipantAssign,
    db: DbSession,
) -> schemas.Match:
    """Say who used an account, in this match only or (``link``) from now on."""
    match = _load_match(db, match_id)
    player = None if payload.player_id is None else db.get(Player, payload.player_id)
    if player is None and payload.player_id is not None:
        raise not_found("Player")
    try:
        if payload.link and player is not None:
            accounts.link_account(db, player, account_id)
        else:
            accounts.assign_participant(db, match, account_id, player)
    except accounts.AccountTakenError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from None
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from None
    db.commit()
    db.expire_all()
    return _to_match_response(_load_match(db, match_id))


@router.put(
    "/{match_id}/tournament", response_model=schemas.Match, dependencies=[AdminOnly]
)
def set_match_tournament(
    match_id: schemas.Int32, payload: schemas.MatchTournament, db: DbSession
) -> schemas.Match:
    """Move a match to another tournament, or out of any, in one step."""
    match = _load_match(db, match_id)
    if (
        payload.tournament_id is not None
        and db.get(Tournament, payload.tournament_id) is None
    ):
        raise not_found("Tournament")
    match.tournament_id = payload.tournament_id
    db.commit()
    return _to_match_response(_load_match(db, match_id))


@router.delete(
    "/{match_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
def delete_match(match_id: schemas.Int32, db: DbSession) -> None:
    """Delete an imported match and its stats. It can be imported again."""
    match = get_or_404(db, Match, match_id, "Match")
    db.delete(match)
    db.commit()
