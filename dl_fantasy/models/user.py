from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, override

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import enum_values

if TYPE_CHECKING:
    from dl_fantasy.models.user_team import UserTeam


class UserRole(StrEnum):
    ADMIN = "admin"
    STANDARD = "standard"


class User(Base):
    __tablename__: str = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The 64-bit id, as text: it is an identifier, and too big for JavaScript.
    steam_id: Mapped[str] = mapped_column(String(32), unique=True)
    # Their Steam name when they last signed in. Not unique; unknown at first for
    # admins added before they sign in.
    display_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, values_callable=enum_values),
        default=UserRole.STANDARD,
    )

    user_teams: Mapped[list[UserTeam]] = relationship(
        back_populates="user", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return f"User(id={self.id!r}, steam_id={self.steam_id!r}, role={self.role!r})"
