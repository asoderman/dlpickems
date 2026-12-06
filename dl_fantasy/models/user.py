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
    username: Mapped[str] = mapped_column(String(32), unique=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, values_callable=enum_values),
        default=UserRole.STANDARD,
    )

    user_teams: Mapped[list[UserTeam]] = relationship(
        back_populates="user", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return f"User(id={self.id!r}, username={self.username!r}, role={self.role!r})"
