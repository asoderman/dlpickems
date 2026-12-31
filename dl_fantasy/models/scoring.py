from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any, override

from sqlalchemy import JSON, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import text_enum

if TYPE_CHECKING:
    from dl_fantasy.models.user_team import UserTeam

# ``Item`` is declared below ``ItemEffect``; future-style annotations keep the
# ``ItemEffect.item`` relationship to it as a string so the order is fine.


class Stat(StrEnum):
    """The stats a fantasy player scores points for in a match.

    Those in :data:`HEAVY_STATS` have large values, so schemes and item effects express their point values *per 1000* and
    the engine divides the raw stat by :data:`HEAVY_DIVISOR` before scoring.
    """

    KILLS = "kills"
    DEATHS = "deaths"
    ASSISTS = "assists"
    DAMAGE = "damage"
    HEALING = "healing"
    NET_WORTH = "net_worth"
    OBJECTIVE_DAMAGE = "objective_damage"
    JUNGLE_DAMAGE = "jungle_damage"
    DENIES = "denies"
    MELEE_KILLS = "melee_kills"
    ABILITY_KILLS = "ability_kills"
    HEALING_PREVENTED = "healing_prevented"
    BARRIER = "barrier"
    DAMAGE_MITIGATED = "damage_mitigated"
    GUN_DAMAGE = "gun_damage"
    SPIRIT_DAMAGE = "spirit_damage"
    MELEE_DAMAGE = "melee_damage"


# Stats whose point values are expressed per 1000 units (e.g. "1 point per 1k
# damage"). The others are scored per 1 unit.
HEAVY_STATS = frozenset(
    {
        Stat.DAMAGE,
        Stat.HEALING,
        Stat.NET_WORTH,
        Stat.OBJECTIVE_DAMAGE,
        Stat.JUNGLE_DAMAGE,
        Stat.HEALING_PREVENTED,
        Stat.BARRIER,
        Stat.DAMAGE_MITIGATED,
        Stat.GUN_DAMAGE,
        Stat.SPIRIT_DAMAGE,
        Stat.MELEE_DAMAGE,
    }
)
HEAVY_DIVISOR = 1000

# What items cost in the game's shop, by tier.
ITEM_PRICES = (800, 1600, 3200, 6400)

# The seed/default point values, keyed by :class:`Stat` value. Stats that are left out
# are worth nothing by themselves, but items can still give points for them.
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
    stat: Mapped[Stat] = mapped_column(text_enum(Stat))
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


class ItemSet(Base):
    """A named list of items. The draft offers items from the active one only.

    Players keep the items they were drafted with when another set becomes active.
    """

    __tablename__: str = "item_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    is_active: Mapped[bool] = mapped_column(default=False)

    @override
    def __repr__(self) -> str:
        return f"ItemSet(id={self.id!r}, name={self.name!r})"


class Item(Base):
    """A modifier an admin attaches to a drafted player to tweak how they score.

    Effects are a generic list of :class:`ItemEffect` rows (a stat plus a
    multiplier and/or additive points) so admins can tune them without code.
    Seed items ship with default effects.
    """

    __tablename__: str = "items"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("item_set_id", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_set_id: Mapped[int] = mapped_column(
        ForeignKey("item_sets.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(255), default="")
    # Key of an extracted in-game item icon (frontend/src/assets/items/<key>.webp).
    # Not validated here: the frontend owns the icon set and falls back to a
    # placeholder for unknown keys.
    icon: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)

    # Added to a player's price, in souls: one of the in-game tiers, ITEM_PRICES.
    price: Mapped[int] = mapped_column(default=800)

    effects: Mapped[list[ItemEffect]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ItemEffect.id",
    )

    @override
    def __repr__(self) -> str:
        return f"Item(id={self.id!r}, name={self.name!r})"


class UserScore(Base):
    """What a user team scored in its week, over all regions.

    ``total`` plus a ``breakdown`` JSON snapshot of how every player scored (raw
    stats, item effects and per-stat points). Scoring the week again replaces it;
    admin *test* scores are never stored here.
    """

    __tablename__: str = "user_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_team_id: Mapped[int] = mapped_column(
        ForeignKey("user_teams.id", ondelete="CASCADE"), unique=True
    )
    scoring_scheme_id: Mapped[int] = mapped_column(
        ForeignKey("scoring_schemes.id", ondelete="RESTRICT")
    )
    total: Mapped[float] = mapped_column(Float, default=0.0)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    user_team: Mapped[UserTeam] = relationship(back_populates="score")

    @override
    def __repr__(self) -> str:
        return (
            f"UserScore(id={self.id!r}, user_team_id={self.user_team_id!r}, "
            f"total={self.total!r})"
        )
