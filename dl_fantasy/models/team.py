from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player import Player


class Team(Base):
    __tablename__: str = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)

    players: Mapped[list[Player]] = relationship(
        back_populates="team", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return f"Team(id={self.id!r}, name={self.name!r})"
