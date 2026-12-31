"""Tables behind the automated admin process (see ``services/sync``)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base
from dl_fantasy.models.enums import text_enum
from dl_fantasy.models.player_match_stats import MatchStatColumns
from dl_fantasy.models.tournament import Region

if TYPE_CHECKING:
    from dl_fantasy.models.match import Match
    from dl_fantasy.models.player import Player
    from dl_fantasy.models.team import Team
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
    created_at: Mapped[datetime] = mapped_column(default=_now)

    player: Mapped[Player] = relationship(back_populates="accounts")


class MatchParticipant(MatchStatColumns, Base):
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
    side: Mapped[int] = mapped_column()
    hero_id: Mapped[int | None] = mapped_column()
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
    effective_at: Mapped[datetime] = mapped_column()
    source: Mapped[str] = mapped_column(String(16))


class StandIn(Base):
    """A player missing for a while, someone playing in their place, or both.

    Counts for events that start in the period. Nobody changes teams for it; that is
    a :class:`RosterChange`.
    """

    __tablename__: str = "stand_ins"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(
            "absent_id IS NOT NULL OR player_id IS NOT NULL",
            name="ck_stand_ins_somebody",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # The team that `absent` is on and `player` plays for.
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    absent_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE")
    )
    # Null when nobody replaces them, or it isn't known who.
    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE")
    )
    starts_at: Mapped[datetime] = mapped_column()
    # The first moment it no longer counts. Null is until further notice.
    ends_at: Mapped[datetime | None] = mapped_column()

    team: Mapped[Team] = relationship()
    absent: Mapped[Player | None] = relationship(foreign_keys=[absent_id])
    player: Mapped[Player | None] = relationship(foreign_keys=[player_id])

    def covers(self, when: datetime) -> bool:
        return self.starts_at <= when and (self.ends_at is None or when < self.ends_at)


class TeamDetails(Base):
    """Extra facts about a real team: its region and Deadfrag page."""

    __tablename__: str = "team_details"

    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    region: Mapped[Region | None] = mapped_column(text_enum(Region))
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))


class EventSchedule(Base):
    """The weekly slot of one region's Night Shift, used to create its events."""

    __tablename__: str = "event_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    region: Mapped[Region] = mapped_column(text_enum(Region), unique=True)
    # Wall-clock start ("16:00") in `timezone`, so daylight saving is handled.
    start_time: Mapped[str] = mapped_column(String(5))
    duration_minutes: Mapped[int] = mapped_column()
    timezone: Mapped[str] = mapped_column(String(64))
    # The next event that has not been created yet. Its date sets the weekday.
    next_date: Mapped[date] = mapped_column(Date)
    next_number: Mapped[int] = mapped_column()
    active: Mapped[bool] = mapped_column(default=True)
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))


class TournamentEvent(Base):
    """When a Tournament takes place: only lobbies in this window are considered."""

    __tablename__: str = "tournament_events"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("region", "series_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), unique=True
    )
    region: Mapped[Region] = mapped_column(text_enum(Region))
    # Null for tournaments that aren't one of the weekly Night Shifts.
    series_number: Mapped[int | None] = mapped_column()
    starts_at: Mapped[datetime] = mapped_column()
    ends_at: Mapped[datetime] = mapped_column()
    # Null falls back to the schedule's page.
    deadfrag_url: Mapped[str | None] = mapped_column(String(256))
    last_synced_at: Mapped[datetime | None] = mapped_column()

    tournament: Mapped[Tournament] = relationship(passive_deletes=True)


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
    started_at: Mapped[datetime] = mapped_column(index=True)
    duration_s: Mapped[int] = mapped_column(default=0)
    winning_side: Mapped[int | None] = mapped_column()
    # Trimmed API response, in the shape `import_match_data` accepts.
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    # account id (as text) -> player id, picked for this match only.
    overrides: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[ReviewStatus] = mapped_column(
        text_enum(ReviewStatus), default=ReviewStatus.PENDING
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
    kind: Mapped[ReviewKind] = mapped_column(text_enum(ReviewKind))
    # Identifies the suggestion, so a rejected one does not come back.
    key: Mapped[str] = mapped_column(String(128), unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[ReviewStatus] = mapped_column(
        text_enum(ReviewStatus), default=ReviewStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(default=_now)


class SyncRun(Base):
    """The outcome of one search for matches, used to pace the next one."""

    __tablename__: str = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column()
    ok: Mapped[bool] = mapped_column()
    message: Mapped[str] = mapped_column(Text)
