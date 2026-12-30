"""Small shared validation helpers for the admin routers."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Item, ScoringScheme, Team, Tournament


def ensure_unique_name(
    db: Session,
    model: type[Item | ScoringScheme | Team | Tournament],
    name: str,
    *,
    label: str,
    exclude_id: int | None = None,
) -> None:
    """Raise 409 if another row of ``model`` already has the name ``name``.

    Called before insert/rename. Should two admins pick the same name at the very
    same time, the database refuses the second (see ``app.report_conflict``). ``label`` is the human word for the resource (e.g.
    "scoring scheme", "item") used in the 409 detail.
    """
    query = select(model.id).where(model.name == name)
    if exclude_id is not None:
        query = query.where(model.id != exclude_id)
    if db.scalar(query) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {label} with this name already exists",
        )
