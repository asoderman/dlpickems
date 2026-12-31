from __future__ import annotations

from typing import TYPE_CHECKING, override

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.match import Match
    from dl_fantasy.models.player import Player


class MatchStatColumns:
    """What a player did in one match, as deadlock-api.com reports it.

    ``deadlock_api.FINAL_STATS`` and ``DAMAGE_SOURCES`` have the API's names.
    """

    kills: Mapped[int] = mapped_column(default=0)
    deaths: Mapped[int] = mapped_column(default=0)
    assists: Mapped[int] = mapped_column(default=0)
    player_damage: Mapped[int] = mapped_column(default=0)
    healing: Mapped[int] = mapped_column(default=0)
    net_worth: Mapped[int] = mapped_column(default=0)
    objective_damage: Mapped[int] = mapped_column(default=0, server_default="0")
    jungle_damage: Mapped[int] = mapped_column(default=0, server_default="0")
    denies: Mapped[int] = mapped_column(default=0, server_default="0")
    melee_kills: Mapped[int] = mapped_column(default=0, server_default="0")
    ability_kills: Mapped[int] = mapped_column(default=0, server_default="0")
    healing_prevented: Mapped[int] = mapped_column(default=0, server_default="0")
    barrier: Mapped[int] = mapped_column(default=0, server_default="0")
    damage_mitigated: Mapped[int] = mapped_column(default=0, server_default="0")
    # Parts of player_damage. A little of it is neither.
    gun_damage: Mapped[int] = mapped_column(default=0, server_default="0")
    spirit_damage: Mapped[int] = mapped_column(default=0, server_default="0")
    melee_damage: Mapped[int] = mapped_column(default=0, server_default="0")


class PlayerMatchStats(MatchStatColumns, Base):
    __tablename__: str = "player_match_stats"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("player_id", "match_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stats records are deleted along with their player or match.
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))

    player: Mapped[Player] = relationship(
        back_populates="player_match_stats", passive_deletes=True
    )
    match: Mapped[Match] = relationship(
        back_populates="player_match_stats", passive_deletes=True
    )

    @override
    def __repr__(self) -> str:
        return (
            f"PlayerMatchStats(id={self.id!r}, player_id={self.player_id!r}, "
            f"match_id={self.match_id!r}, kills={self.kills!r}, deaths={self.deaths!r}, "
            f"assists={self.assists!r}, player_damage={self.player_damage!r}, "
            f"healing={self.healing!r}, net_worth={self.net_worth!r})"
        )
