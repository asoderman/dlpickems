"""What nearly every route needs: a database session, and the row its URL names."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from dl_fantasy.base import Base
from dl_fantasy.db import get_db

DbSession = Annotated[Session, Depends(get_db)]


def not_found(what: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found"
    )


def get_or_404[T: Base](db: Session, model: type[T], row_id: int, what: str) -> T:
    row = db.get(model, row_id)
    if row is None:
        raise not_found(what)
    return row
