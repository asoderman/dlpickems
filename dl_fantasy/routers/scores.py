"""Trying out lineups, and the numbers for balancing prices and items.

Weeks are scored in ``weeks``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Item, Match, Player, ScoringScheme, Stat
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.services import draft_service, scoring, seed, weeks

router = APIRouter(prefix="/scores", tags=["scores"])

DbSession = Annotated[Session, Depends(get_db)]


def _resolve_scheme(db: Session, scheme_id: int | None) -> ScoringScheme:
    if scheme_id is not None:
        scheme = db.get(ScoringScheme, scheme_id)
        if scheme is None:
            raise HTTPException(status_code=404, detail="Scoring scheme not found")
        return scheme
    # Fall back to (or create) the default scheme so scoring always has values.
    return seed.ensure_default_scheme(db)


def _match_ids_for(
    db: Session, tournament_id: int | None, match_ids: list[int]
) -> list[int]:
    """Resolve the set of matches to score against."""
    if tournament_id is not None:
        ids = list(
            db.scalars(select(Match.id).where(Match.tournament_id == tournament_id))
        )
        if not ids:
            raise HTTPException(
                status_code=404, detail="Tournament not found or has no matches"
            )
        return ids
    ids = list(dict.fromkeys(match_ids))
    if not ids:
        raise HTTPException(
            status_code=422, detail="Provide match_ids or a tournament_id"
        )
    return ids


@router.post("/test", response_model=schemas.TestScoreResult, dependencies=[AdminOnly])
def test_score(
    payload: schemas.TestScoreRequest, db: DbSession
) -> schemas.TestScoreResult:
    """Compute ephemeral scores for an admin lineup. Nothing is stored."""
    scheme = _resolve_scheme(db, payload.scheme_id)
    match_ids = _match_ids_for(db, payload.tournament_id, payload.match_ids)

    players: list[tuple[int, list[Item]]] = []
    for spec in payload.players:
        item_ids = list(dict.fromkeys(spec.item_ids))
        items = (
            list(db.scalars(select(Item).where(Item.id.in_(item_ids))))
            if item_ids
            else []
        )
        players.append((spec.player_id, items))

    return scoring.score_lineup(db, scheme, players, match_ids)


@router.get("/balance", response_model=schemas.Balance, dependencies=[AdminOnly])
def get_balance(db: DbSession) -> schemas.Balance:
    """Averages over every match, to judge what a player or an item is worth."""
    scheme = seed.ensure_default_scheme(db)
    games, average = scoring.average_stats(db)
    plan = weeks.latest_with_results(db, weeks.now())
    last_games = {} if plan is None else weeks.games_played(db, plan)
    players: list[schemas.PlayerValue] = []
    for player in db.scalars(
        select(Player)
        .options(selectinload(Player.player_match_stats))
        .order_by(Player.name)
    ):
        rows = player.player_match_stats
        if not rows:
            continue
        points = scoring.per_stat_points(scoring.aggregate_stats(rows), scheme, {})
        played = last_games.get(player.id, 0)
        players.append(
            schemas.PlayerValue(
                id=player.id,
                name=player.name,
                team_id=player.team_id,
                games=len(rows),
                points_per_game=round(sum(points.values()) / len(rows), 2),
                last_games=played,
                price=max(
                    draft_service.MIN_PRICE, draft_service.PRICE_PER_GAME * played
                ),
            )
        )
    return schemas.Balance(
        games=games,
        average_stats={Stat(stat): value for stat, value in average.items()},
        points={stat: scheme.points.get(stat.value, 0) for stat in Stat},
        players=players,
    )
