from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player_match_stats import PlayerMatchStats
    from dl_fantasy.models.team import Team
    from dl_fantasy.models.tracking import PlayerAccount
    from dl_fantasy.models.user_team import UserTeam, UserTeamPlayer


class Player(Base):
    __tablename__: str = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    team_id: Mapped[int | None] = mapped_column(
        # Deleting a team leaves its players teamless rather than deleting them.
        ForeignKey("teams.id", ondelete="SET NULL"),
        nullable=True,
    )
    # The player's main Steam account id (deadlock-api.com `account_id`, a u32
    # Steam id3). Stats are matched through `accounts`, which holds this one and
    # any others; change both with `services.accounts`. Unique when assigned so two
    # players can't claim the same account; nullable rows never collide because
    # SQLite and PostgreSQL both allow multiple NULLs in a unique column.
    account_id: Mapped[int | None] = mapped_column(
        BigInteger, unique=True, nullable=True
    )

    team: Mapped[Team | None] = relationship(
        back_populates="players", passive_deletes=True
    )
    player_match_stats: Mapped[list[PlayerMatchStats]] = relationship(
        back_populates="player", passive_deletes=True
    )
    # The roster association objects (with their item loadouts) for this player.
    user_team_players: Mapped[list[UserTeamPlayer]] = relationship(
        back_populates="player",
        passive_deletes=True,
    )

    accounts: Mapped[list[PlayerAccount]] = relationship(
        back_populates="player", passive_deletes=True, order_by="PlayerAccount.id"
    )

    @property
    def user_teams(self) -> list[UserTeam]:
        """Read-only view of the teams this player was drafted into.

        ``user_team_players`` is the single canonical relationship over
        ``user_team_players``; this property keeps the old ``user_teams`` name
        without a second relationship over the same join table.
        """
        return [row.user_team for row in self.user_team_players]

    @override
    def __repr__(self) -> str:
        return (
            f"Player(id={self.id!r}, name={self.name!r}, team_id={self.team_id!r}, "
            f"account_id={self.account_id!r})"
        )
