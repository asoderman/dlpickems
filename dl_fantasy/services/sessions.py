"""Browser sessions: a random token in a cookie, and its hash in the database."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from dl_fantasy.models import User, UserSession

COOKIE = "dl_fantasy_session"
MAX_AGE = timedelta(days=30)


def _hash(token: str) -> str:
    # The token is long and random, so it needs no salt or slow hash.
    return hashlib.sha256(token.encode()).hexdigest()


def start(db: Session, user: User) -> str:
    """Sign the user in and return the token for their cookie."""
    now = datetime.now(UTC)
    db.execute(delete(UserSession).where(UserSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(token_hash=_hash(token), user_id=user.id, expires_at=now + MAX_AGE)
    )
    db.commit()
    return token


def find_user(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == _hash(token),
            UserSession.expires_at > datetime.now(UTC),
        )
    )


def end(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == _hash(token)))
    db.commit()
