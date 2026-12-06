from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player_match_stats import PlayerMatchStats
    from dl_fantasy.models.team import Team
    from dl_fantasy.models.user_team import UserTeam


class Player(Base):
    __tablename__: str = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    team_id: Mapped[int | None] = mapped_column(
        # Deleting a team leaves its players teamless rather than deleting them.
        ForeignKey("teams.id", ondelete="SET NULL"),
        nullable=True,
    )
    # The Steam account id (deadlock-api.com `account_id`, a u32 Steam id3) used
    # to attribute match stats to this player. Unique when assigned so two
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
    user_teams: Mapped[list[UserTeam]] = relationship(
        secondary="user_team_players",
        back_populates="players",
        passive_deletes=True,
    )

    @override
    def __repr__(self) -> str:
        return (
            f"Player(id={self.id!r}, name={self.name!r}, team_id={self.team_id!r}, "
            f"account_id={self.account_id!r})"
        )
