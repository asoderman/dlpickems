from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import Column, ForeignKey, Integer, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player import Player
    from dl_fantasy.models.scoring import Item
    from dl_fantasy.models.user import User


# Items attached to a specific drafted player (a UserTeamPlayer row). Deleting
# the roster link or the item removes the assignment.
user_team_player_items = Table(
    "user_team_player_items",
    Base.metadata,
    Column(
        "user_team_player_id",
        Integer,
        ForeignKey("user_team_players.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "item_id",
        Integer,
        ForeignKey("items.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class UserTeamPlayer(Base):
    """The association between a UserTeam and a Player on its roster.

    Replaces the old bare many-to-many join so that each drafted player can
    carry its own persisted set of :class:`Item` modifiers (e.g. a drafted
    player keeps the "Glass Cannon" they were offered). A Player can appear in
    several user teams, each with its own item loadout.
    """

    __tablename__: str = "user_team_players"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("user_team_id", "player_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_team_id: Mapped[int] = mapped_column(
        # Roster links die with their fantasy team.
        ForeignKey("user_teams.id", ondelete="CASCADE")
    )
    player_id: Mapped[int] = mapped_column(
        # Deleting a player also removes them from any fantasy roster that
        # drafted them.
        ForeignKey("players.id", ondelete="CASCADE")
    )
    # What the player cost when drafted; unknown if added some other way.
    price: Mapped[int | None] = mapped_column(nullable=True)

    user_team: Mapped[UserTeam] = relationship(
        back_populates="roster",
        passive_deletes=True,
    )
    player: Mapped[Player] = relationship(back_populates="user_team_players")
    items: Mapped[list[Item]] = relationship(
        secondary="user_team_player_items", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return (
            f"UserTeamPlayer(id={self.id!r}, user_team_id={self.user_team_id!r}, "
            f"player_id={self.player_id!r})"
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
    # The association objects backing each drafted player, loaded with their
    # items. This is the single canonical relationship over
    # ``user_team_players``; ``players`` below is a read-only view of it.
    roster: Mapped[list[UserTeamPlayer]] = relationship(
        back_populates="user_team",
        cascade="all, delete-orphan",
        # In the order they were drafted.
        order_by="UserTeamPlayer.id",
        passive_deletes=True,
    )

    @property
    def players(self) -> list[Player]:
        """Read-only view of this team's players (the API shape).

        ``roster`` is the single canonical relationship over
        ``user_team_players``; this property keeps the old ``players`` name for
        serialization and the frontend without a second relationship over the
        same join table. Mutations go through ``roster``.
        """
        return [row.player for row in self.roster]

    @override
    def __repr__(self) -> str:
        return f"UserTeam(id={self.id!r}, name={self.name!r})"
