"""Admin CRUD for scoring schemes (how much each stat is worth)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import DEFAULT_SCHEME_POINTS, ScoringScheme, Stat
from dl_fantasy.routers._auth import AdminOnly
from dl_fantasy.routers._checks import ensure_unique_name

router = APIRouter(prefix="/scoring-schemes", tags=["scoring-schemes"])

DbSession = Annotated[Session, Depends(get_db)]


def _points_from_model(scheme: ScoringScheme) -> dict[Stat, int]:
    """Convert the model's string-keyed points JSON back to Stat keys."""
    return {Stat(key): value for key, value in scheme.points.items()}


def _points_to_json(points: dict[Stat, int]) -> dict[str, int]:
    return {stat.value: value for stat, value in points.items()}


def _to_scheme_response(scheme: ScoringScheme) -> schemas.ScoringSchemeSummary:
    return schemas.ScoringSchemeSummary(
        id=scheme.id,
        name=scheme.name,
        points=_points_from_model(scheme),
        is_default=scheme.is_default,
    )


def _unset_default(db: Session, keep_id: int | None = None) -> None:
    """Make every scheme non-default except optionally ``keep_id``."""
    stmt = update(ScoringScheme).values(is_default=False)
    stmt = stmt.where(ScoringScheme.is_default.is_(True))
    if keep_id is not None:
        stmt = stmt.where(ScoringScheme.id != keep_id)
    db.execute(stmt)


@router.post(
    "",
    response_model=schemas.ScoringSchemeSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminOnly],
)
def create_scheme(
    payload: schemas.ScoringSchemeCreate, db: DbSession
) -> schemas.ScoringSchemeSummary:
    ensure_unique_name(db, ScoringScheme, payload.name, label="scheme")
    scheme = ScoringScheme(
        name=payload.name,
        # A supplied points map is used as-is; otherwise start from the defaults.
        points=_points_to_json(payload.points)
        if payload.points
        else dict(DEFAULT_SCHEME_POINTS),
        is_default=payload.is_default,
    )
    db.add(scheme)
    db.flush()
    if payload.is_default:
        _unset_default(db, keep_id=scheme.id)
    db.commit()
    db.refresh(scheme)
    return _to_scheme_response(scheme)


@router.get("", response_model=list[schemas.ScoringSchemeSummary])
def list_schemes(db: DbSession) -> list[schemas.ScoringSchemeSummary]:
    return [
        _to_scheme_response(s)
        for s in db.scalars(select(ScoringScheme).order_by(ScoringScheme.id))
    ]


@router.get("/{scheme_id}", response_model=schemas.ScoringSchemeSummary)
def get_scheme(scheme_id: schemas.Int32, db: DbSession) -> schemas.ScoringSchemeSummary:
    scheme = db.get(ScoringScheme, scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="Scoring scheme not found")
    return _to_scheme_response(scheme)


@router.patch(
    "/{scheme_id}",
    response_model=schemas.ScoringSchemeSummary,
    dependencies=[AdminOnly],
)
def update_scheme(
    scheme_id: schemas.Int32, payload: schemas.ScoringSchemePatch, db: DbSession
) -> schemas.ScoringSchemeSummary:
    scheme = db.get(ScoringScheme, scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="Scoring scheme not found")

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        ensure_unique_name(
            db, ScoringScheme, payload.name, label="scheme", exclude_id=scheme.id
        )
        scheme.name = payload.name
    if "points" in fields and payload.points is not None:
        # Stats left out keep their value.
        scheme.points = {**scheme.points, **_points_to_json(payload.points)}
    if payload.is_default:
        scheme.is_default = True
        _unset_default(db, keep_id=scheme.id)
    elif payload.is_default is False and scheme.is_default:
        # Without a default, the next week would be scored under some other scheme.
        raise HTTPException(
            status_code=409, detail="Make another scheme the default instead"
        )

    try:
        db.commit()
    except IntegrityError:
        # Re-raise unexpected constraint failures (name uniqueness is checked
        # above); make-default logic is enforced in code.
        db.rollback()
        raise
    db.refresh(scheme)
    return _to_scheme_response(scheme)


@router.delete(
    "/{scheme_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[AdminOnly]
)
def delete_scheme(scheme_id: schemas.Int32, db: DbSession) -> None:
    scheme = db.get(ScoringScheme, scheme_id)
    if scheme is None:
        raise HTTPException(status_code=404, detail="Scoring scheme not found")
    if scheme.is_default:
        raise HTTPException(
            status_code=409,
            detail="Make another scheme the default before deleting this one",
        )
    try:
        db.delete(scheme)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Scheme is in use by saved scores and cannot be deleted",
        ) from None
