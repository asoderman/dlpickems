from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import ForeignKey, LargeBinary, String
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
    # Joined, as every list of teams shows logos. The image itself is deferred.
    logo: Mapped[TeamLogo | None] = relationship(
        lazy="joined", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def logo_url(self) -> str | None:
        """Changes with the image, so browsers can keep each one for good."""
        if self.logo is None:
            return None
        return f"/api/teams/{self.id}/logo?v={self.logo.version}"

    @override
    def __repr__(self) -> str:
        return f"Team(id={self.id!r}, name={self.name!r})"


class TeamLogo(Base):
    """A team's uploaded logo. Its own table, so that ``create_all`` adds it."""

    __tablename__: str = "team_logos"

    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    content_type: Mapped[str] = mapped_column(String(32))
    # A hash of the image.
    version: Mapped[str] = mapped_column(String(16))
