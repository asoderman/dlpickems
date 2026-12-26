from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, override

from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import enum_values

if TYPE_CHECKING:
    from dl_fantasy.models.match import Match


class Region(StrEnum):
    NA = "NA"
    EU = "EU"
    APAC = "APAC"


class Tournament(Base):
    """A competitive tournament a set of Matches belong to.

    A Tournament only groups Matches under a name and a region; it has no
    standings of its own. "No region" is stored as SQL NULL -- only the real
    regions (NA, EU, APAC) are enum values.
    """

    __tablename__: str = "tournaments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    region: Mapped[Region | None] = mapped_column(
        Enum(Region, values_callable=enum_values), nullable=True
    )

    matches: Mapped[list[Match]] = relationship(
        back_populates="tournament", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return f"Tournament(id={self.id!r}, name={self.name!r}, region={self.region!r})"
