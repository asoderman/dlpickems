from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Literal, override

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from dl_fantasy.base import Base

if TYPE_CHECKING:
    from dl_fantasy.models.player_match_stats import PlayerMatchStats
    from dl_fantasy.models.team import Team
    from dl_fantasy.models.tournament import Tournament
    from dl_fantasy.models.tracking import MatchCandidate, MatchParticipant


class Match(Base):
    __tablename__: str = "matches"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("team1_id != team2_id", name="ck_matches_team1_ne_team2"),
    )

    # We keep a surrogate integer PK (`id`) and the upstream Valve id
    # (`valve_match_id`) as separate columns. `valve_match_id` is the external
    # Deadlock API match id, but it is optional: synthetic/placeholder matches
    # (e.g. test or tournament records) have no real Valve id, so it must be
    # nullable. The unique constraint still guarantees real matches are never
    # entered twice; SQLite and PostgreSQL both allow multiple NULLs in a
    # unique column, so synthetic matches coexist without colliding.
    id: Mapped[int] = mapped_column(primary_key=True)
    valve_match_id: Mapped[int | None] = mapped_column(
        BigInteger, unique=True, nullable=True
    )
    date_played: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # A team that has played matches is protected from deletion (RESTRICT).
    team1_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    team2_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    team1: Mapped[Team] = relationship(foreign_keys=[team1_id], passive_deletes=True)
    team2: Mapped[Team] = relationship(foreign_keys=[team2_id], passive_deletes=True)

    # A match belongs to at most one tournament. Deleting a tournament keeps the
    # imported match around and merely unassigns it (SET NULL).
    tournament_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournaments.id", ondelete="SET NULL"), nullable=True
    )
    tournament: Mapped[Tournament | None] = relationship(
        back_populates="matches", passive_deletes=True
    )

    player_match_stats: Mapped[list[PlayerMatchStats]] = relationship(
        back_populates="match", passive_deletes=True
    )

    # Every account that played, including ones we can't name yet.
    participants: Mapped[list[MatchParticipant]] = relationship(
        back_populates="match", passive_deletes=True
    )

    # The lobby the match was imported from, which knows the result. Missing for
    # matches imported by id that the sync never saw.
    candidate: Mapped[MatchCandidate | None] = relationship(
        primaryjoin="foreign(MatchCandidate.valve_match_id) == Match.valve_match_id",
        uselist=False,
        viewonly=True,
    )

    @property
    def winner(self) -> Literal[1, 2] | None:
        """Which of ``team1`` and ``team2`` won; None when unknown."""
        side = None if self.candidate is None else self.candidate.winning_side
        # Imports store side 0 as team1 and side 1 as team2.
        return None if side is None else (1 if side == 0 else 2)

    @property
    def duration_s(self) -> int | None:
        return None if self.candidate is None else self.candidate.duration_s or None

    @property
    def unmatched_accounts(self) -> int:
        """How many accounts have no player; their stats are not scored yet."""
        return sum(1 for row in self.participants if row.player_id is None)

    @override
    def __repr__(self) -> str:
        return f"Match(id={self.id!r}, valve_match_id={self.valve_match_id!r})"
