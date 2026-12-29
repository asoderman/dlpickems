"""Scoring: compute and persist tournament scores, plus in-memory admin tests."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import Item, Match, ScoringScheme, UserScore, UserTeam
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.services import scoring, seed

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


def _to_score_out(score: UserScore, team_name: str) -> schemas.UserScoreOut:
    return schemas.UserScoreOut(
        id=score.id,
        user_team_id=score.user_team_id,
        user_team_name=team_name,
        total=score.total,
        breakdown=score.breakdown,
    )


def _serialize_scores(
    db: Session, user_scores: list[UserScore]
) -> list[schemas.UserScoreOut]:
    team_names = {
        team.id: team.name
        for team in db.scalars(
            select(UserTeam).where(
                UserTeam.id.in_([score.user_team_id for score in user_scores])
            )
        )
    }
    return [
        _to_score_out(score, team_names.get(score.user_team_id, "?"))
        for score in user_scores
    ]


@router.post(
    "/tournament/{tournament_id}",
    response_model=list[schemas.UserScoreOut],
    dependencies=[AdminOnly],
)
def score_tournament(
    payload: schemas.TournamentScoreRequest, tournament_id: int, db: DbSession
) -> list[schemas.UserScoreOut]:
    scheme = _resolve_scheme(db, payload.scheme_id)
    user_scores = scoring.score_tournament(db, tournament_id, scheme)
    db.commit()
    return _serialize_scores(db, user_scores)


@router.get("/tournament/{tournament_id}", response_model=list[schemas.UserScoreOut])
def list_tournament_scores(
    tournament_id: int, db: DbSession
) -> list[schemas.UserScoreOut]:
    rows = db.scalars(
        select(UserScore)
        .where(UserScore.tournament_id == tournament_id)
        .options(selectinload(UserScore.user_team))
        .order_by(UserScore.total.desc(), UserScore.id)
    )
    return [_to_score_out(row, row.user_team.name) for row in rows]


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

    scores = scoring.score_test_players(db, scheme, players, match_ids)
    return schemas.TestScoreResult(
        scheme_name=scheme.name,
        total=round(sum(score.total for score in scores), 2),
        players=[
            schemas.TestPlayerScore(
                player_id=score.player_id,
                player_name=score.player_name,
                items=score.items,
                stats=score.stats,
                points=score.points,
                total=score.total,
            )
            for score in scores
        ],
    )
