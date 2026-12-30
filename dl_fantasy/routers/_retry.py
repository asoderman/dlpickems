"""Admin actions that change users' drafts, while users may be changing them too."""

from collections.abc import Callable
from functools import wraps

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from dl_fantasy.services.draft.user_teams import DraftError

ATTEMPTS = 3


def retry_if_changed[**P, R](route: Callable[P, R]) -> Callable[P, R]:
    """Run a route again if a draft it read was changed before it could save.

    Nothing was saved then, so starting over is safe. The route needs a ``db``
    argument and has to commit once, at its end.
    """

    @wraps(route)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        db = kwargs["db"]
        assert isinstance(db, Session)
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return route(*args, **kwargs)
            except StaleDataError, DraftError:
                # Changed before it was saved, or while it was still being read.
                db.rollback()
            except IntegrityError:
                # For example, the user just drafted the player who was picked at
                # random. Anything else fails again and is a real error.
                db.rollback()
                if attempt == ATTEMPTS:
                    raise
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Users keep changing their drafts at the same time; try again",
        )

    return wrapper
