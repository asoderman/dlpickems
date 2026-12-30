"""Accounts, which are identified by their 64-bit Steam id."""

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from dl_fantasy.models import User, UserRole


class LastAdminError(Exception):
    """Removing this admin would leave nobody who can add another."""


def _find(db: Session, steam_id: int) -> User | None:
    return db.scalar(select(User).where(User.steam_id == str(steam_id)))


def save_user(
    db: Session, steam_id: int, name: str | None, role: UserRole | None = None
) -> User:
    """Get or create the account. ``None`` leaves its name or role as it is."""
    user = _find(db, steam_id)
    if user is None:
        user = User(steam_id=str(steam_id))
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            # Another request created it first.
            db.rollback()
            user = _find(db, steam_id)
            if user is None:
                raise
    if name:
        user.display_name = name[:64]
    if role is not None:
        user.role = role
    db.commit()
    return user


def remove_admin(db: Session, user: User) -> None:
    """Make an admin a standard user again; they keep their account and teams."""
    other = aliased(User)
    # Two admins removing each other can't both succeed: the second waits here until
    # the first is done. SQLite ignores this, but only ever has one writer.
    db.execute(
        select(User.id)
        .where(User.role == UserRole.ADMIN)
        .order_by(User.id)
        .with_for_update()
    )
    removed = db.scalar(
        update(User)
        .where(
            User.id == user.id,
            exists().where(other.role == UserRole.ADMIN, other.id != user.id),
        )
        .values(role=UserRole.STANDARD)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if removed is None:
        raise LastAdminError("The last admin can't be removed")
