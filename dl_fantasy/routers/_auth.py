"""Who is making the request, and what they may do.

Reading is public unless a route says otherwise. Every write needs one of the
dependencies below; ``tests/backend/test_access.py`` lists what each route needs.
"""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from dl_fantasy.db import get_db
from dl_fantasy.models import User, UserRole
from dl_fantasy.services import sessions


def get_optional_user(
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Cookie(alias=sessions.COOKIE)] = None,
) -> User | None:
    return None if token is None else sessions.find_user(db, token)


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def require_user(user: OptionalUser) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in first"
        )
    return user


CurrentUser = Annotated[User, Depends(require_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can do this"
        )
    return user


AdminOnly = Depends(require_admin)
