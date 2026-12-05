from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import Column, ForeignKey, Integer, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player import Player
    from dl_fantasy.models.user import User


user_team_players = Table(
    "user_team_players",
    Base.metadata,
    Column(
        "user_team_id",
        Integer,
        # Roster links die with their fantasy team.
        ForeignKey("user_teams.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "player_id",
        Integer,
        # Deleting a player also removes them from any fantasy roster that
        # drafted them.
        ForeignKey("players.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class UserTeam(Base):
    """A fantasy/draft collection of Players created by a User.

    NOTE: this is unrelated to Team -- UserTeams are the user's fantasy
    drafts and do not correspond to the teams players actually play for.
    """

    __tablename__: str = "user_teams"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("user_id", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[int] = mapped_column(
        # A user's fantasy teams are deleted along with the user.
        ForeignKey("users.id", ondelete="CASCADE")
    )

    user: Mapped[User] = relationship(back_populates="user_teams", passive_deletes=True)
    players: Mapped[list[Player]] = relationship(
        secondary="user_team_players",
        back_populates="user_teams",
        passive_deletes=True,
    )

    @override
    def __repr__(self) -> str:
        return f"UserTeam(id={self.id!r}, name={self.name!r})"
