from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, override

from sqlalchemy import JSON, Enum, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import enum_values

if TYPE_CHECKING:
    from dl_fantasy.models.user_team import UserTeam

# ``Item`` is declared below ``ItemEffect``; future-style annotations keep the
# ``ItemEffect.item`` relationship to it as a string so the order is fine.


class Stat(StrEnum):
    """The stats a fantasy player scores points for in a match.

    ``DAMAGE``, ``HEALING`` and ``NET_WORTH`` are "heavy" stats whose values are
    large, so schemes and item effects express their point values *per 1000* and
    the engine divides the raw stat by :data:`HEAVY_DIVISOR` before scoring.
    """

    KILLS = "kills"
    DEATHS = "deaths"
    ASSISTS = "assists"
    DAMAGE = "damage"
    HEALING = "healing"
    NET_WORTH = "net_worth"


# Stats whose point values are expressed per 1000 units (e.g. "1 point per 1k
# damage"). Kills/deaths/assists are scored per 1 unit.
HEAVY_STATS = frozenset({Stat.DAMAGE, Stat.HEALING, Stat.NET_WORTH})
HEAVY_DIVISOR = 1000

# The seed/default point values, keyed by :class:`Stat` value.
DEFAULT_SCHEME_POINTS: dict[str, int] = {
    Stat.KILLS.value: 3,
    Stat.DEATHS.value: 0,
    Stat.ASSISTS.value: 1,
    Stat.DAMAGE.value: 1,  # per 1k
    Stat.HEALING.value: 1,  # per 1k
    Stat.NET_WORTH.value: 0,  # per 1k
}


class ScoringScheme(Base):
    """An admin-defined set of point values for each :class:`Stat`.

    Values are stored in a JSON map keyed by stat value. Heavy stats use
    points-per-1k; the rest use points-per-unit. One scheme is marked default.
    """

    __tablename__: str = "scoring_schemes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    points: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(default=False)

    def point_value(self, stat: Stat) -> float:
        """The scheme's point value for ``stat`` (per unit or per 1k)."""
        return float(self.points.get(stat.value, 0))

    @override
    def __repr__(self) -> str:
        return f"ScoringScheme(id={self.id!r}, name={self.name!r})"


class ItemEffect(Base):
    """One tunable effect an :class:`Item` has on a single :class:`Stat`.

    ``multiplier`` scales the scheme's base point value for the stat (e.g. 1.25
    boosts damage earnings). ``add_points`` is a per-unit (or per-1k for heavy
    stats) flat adjustment that can be negative — used for penalties such as
    subtracting points per death.
    """

    __tablename__: str = "item_effects"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("item_id", "stat"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    stat: Mapped[Stat] = mapped_column(Enum(Stat, values_callable=enum_values))
    multiplier: Mapped[float] = mapped_column(Float, default=1.0)
    add_points: Mapped[float] = mapped_column(Float, default=0.0)

    item: Mapped[Item] = relationship(back_populates="effects", passive_deletes=True)

    @override
    def __repr__(self) -> str:
        return (
            f"ItemEffect(id={self.id!r}, item_id={self.item_id!r}, "
            f"stat={self.stat!r}, multiplier={self.multiplier!r}, "
            f"add_points={self.add_points!r})"
        )


class Item(Base):
    """A modifier an admin attaches to a drafted player to tweak how they score.

    Effects are a generic list of :class:`ItemEffect` rows (a stat plus a
    multiplier and/or additive points) so admins can tune them without code.
    Seed items ship with default effects.
    """

    __tablename__: str = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    # Key of an extracted in-game item icon (frontend/src/assets/items/<key>.webp).
    # Not validated here: the frontend owns the icon set and falls back to a
    # placeholder for unknown keys.
    icon: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)

    effects: Mapped[list[ItemEffect]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @override
    def __repr__(self) -> str:
        return f"Item(id={self.id!r}, name={self.name!r})"


class UserScore(Base):
    """A user team's computed score for a tournament under a scoring scheme.

    ``total`` plus an immutable ``breakdown`` JSON snapshot of how every player
    scored (raw stats, item effects and per-stat points). Scores are computed
    once and not updated in place; admin *test* scores are never stored here.
    """

    __tablename__: str = "user_scores"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("user_team_id", "tournament_id", "scoring_scheme_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_team_id: Mapped[int] = mapped_column(
        ForeignKey("user_teams.id", ondelete="CASCADE")
    )
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE")
    )
    scoring_scheme_id: Mapped[int] = mapped_column(
        ForeignKey("scoring_schemes.id", ondelete="RESTRICT")
    )
    total: Mapped[float] = mapped_column(Float, default=0.0)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)

    user_team: Mapped[UserTeam] = relationship(passive_deletes=True)

    @override
    def __repr__(self) -> str:
        return (
            f"UserScore(id={self.id!r}, user_team_id={self.user_team_id!r}, "
            f"tournament_id={self.tournament_id!r}, total={self.total!r})"
        )
