"""Tables behind the automated admin process (see ``services/sync``).

Everything here lives in its own table on purpose: tables are still created with
``create_all``, which adds missing tables but never alters existing ones.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import enum_values
from dl_fantasy.models.tournament import Region

if TYPE_CHECKING:
    from dl_fantasy.models.match import Match
    from dl_fantasy.models.player import Player
    from dl_fantasy.models.tournament import Tournament


def _now() -> datetime:
    return datetime.now(UTC)


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReviewKind(StrEnum):
    ACCOUNT = "account"
    ROSTER = "roster"


class PlayerAccount(Base):
    """A Steam account a player uses. Players can have several.

    ``Player.account_id`` is only the account shown first; matching stats to
    players always goes through this table.
    """

    __tablename__: str = "player_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    account_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    player: Mapped[Player] = relationship(back_populates="accounts")


class MatchParticipant(Base):
    """One account's appearance in an imported match, known player or not.

    ``PlayerMatchStats`` (what scoring reads) is derived from these rows, so an
    account that is identified later still gets its stats.
    """

    __tablename__: str = "match_participants"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("match_id", "account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    account_id: Mapped[int] = mapped_column(BigInteger)
    side: Mapped[int]
    hero_id: Mapped[int | None]
    kills: Mapped[int] = mapped_column(default=0)
    deaths: Mapped[int] = mapped_column(default=0)
    assists: Mapped[int] = mapped_column(default=0)
    player_damage: Mapped[int] = mapped_column(default=0)
    healing: Mapped[int] = mapped_column(default=0)
    net_worth: Mapped[int] = mapped_column(default=0)
    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", ondelete="SET NULL")
    )
    # Set by an admin for this match only (a stand-in or borrowed account), so
    # it wins over whoever the account is linked to.
    manual: Mapped[bool] = mapped_column(default=False)

    match: Mapped[Match] = relationship(back_populates="participants")
    player: Mapped[Player | None] = relationship()


class RosterChange(Base):
    """A player moving between real teams, dated so old matches keep their teams."""

    __tablename__: str = "roster_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    from_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL")
    )
    to_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL")
    )
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16))


class TeamDetails(Base):
    """Extra facts about a real team: its region and Deadfrag page."""

    __tablename__: str = "team_details"

    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    region: Mapped[Region | None] = mapped_column(
        Enum(Region, values_callable=enum_values)
    )
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))


class EventSchedule(Base):
    """The weekly slot of one region's Night Shift, used to create its events."""

    __tablename__: str = "event_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[Region] = mapped_column(
        Enum(Region, values_callable=enum_values), unique=True
    )
    # Wall-clock start ("16:00") in `timezone`, so daylight saving is handled.
    start_time: Mapped[str] = mapped_column(String(5))
    duration_minutes: Mapped[int]
    timezone: Mapped[str] = mapped_column(String(64))
    # The next event that has not been created yet. Its date sets the weekday.
    next_date: Mapped[date] = mapped_column(Date)
    next_number: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))


class TournamentEvent(Base):
    """When a Tournament takes place: only lobbies in this window are considered.

    Weekly Night Shifts are numbered. Other tournaments aren't, but the column can't
    become nullable without migrations, so they store ``-tournament_id``, which is
    unique as well. Read ``number`` rather than ``series_number`` to tell.
    """

    __tablename__: str = "tournament_events"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("region", "series_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), unique=True
    )
    region: Mapped[Region] = mapped_column(Enum(Region, values_callable=enum_values))
    series_number: Mapped[int]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Null falls back to the schedule's page.
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tournament: Mapped[Tournament] = relationship(passive_deletes=True)

    @property
    def number(self) -> int | None:
        return self.series_number if self.series_number > 0 else None


class TournamentTeam(Base):
    """A real team taking part in a tournament."""

    __tablename__: str = "tournament_teams"

    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), primary_key=True
    )
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )


class MatchCandidate(Base):
    """A private lobby seen on deadlock-api that involves a known account.

    Most are scrims. They are kept as evidence for account and roster
    suggestions, and become a Match only when an admin approves them for an
    event. Rejections are per event, because two regions' windows can overlap.
    """

    __tablename__: str = "match_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    valve_match_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_s: Mapped[int] = mapped_column(default=0)
    winning_side: Mapped[int | None]
    # Trimmed API response, in the shape `import_match_data` accepts.
    data: Mapped[dict] = mapped_column(JSON)
    # account id (as text) -> player id, picked for this match only.
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, values_callable=enum_values), default=ReviewStatus.PENDING
    )
    # The event it was imported for; null while pending.
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_events.id", ondelete="SET NULL")
    )


class CandidateRejection(Base):
    """An admin said a lobby is not part of one event. Others may still offer it."""

    __tablename__: str = "candidate_rejections"

    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("match_candidates.id", ondelete="CASCADE"), primary_key=True
    )
    event_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_events.id", ondelete="CASCADE"), primary_key=True
    )


class ReviewItem(Base):
    """A suggested account link or roster change waiting for an admin."""

    __tablename__: str = "review_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ReviewKind] = mapped_column(
        Enum(ReviewKind, values_callable=enum_values)
    )
    # Identifies the suggestion, so a rejected one does not come back.
    key: Mapped[str] = mapped_column(String(128), unique=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[ReviewStatus] = mapped_column(
        Enum(ReviewStatus, values_callable=enum_values), default=ReviewStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SyncRun(Base):
    """The outcome of one search for matches, used to pace the next one."""

    __tablename__: str = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    message: Mapped[str] = mapped_column(Text)
