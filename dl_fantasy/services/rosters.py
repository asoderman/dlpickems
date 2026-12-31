"""Real-team membership over time."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from dl_fantasy.models import Player, RosterChange, StandIn

# ``RosterChange.source`` when ``from_team_id`` is null because that team was deleted,
# rather than because the player was only just added.
DELETED_TEAM = "deleted_team"


def change_team(
    db: Session,
    player: Player,
    team_id: int | None,
    *,
    effective_at: datetime | None = None,
    source: str = "manual",
) -> None:
    """Put a player on a team (or none) from ``effective_at``, by default now.

    A date in the past replaces every change recorded since then, so it also
    corrects a wrong team for matches that were already played.
    """
    before = player.team_id
    after_deleted_team = False
    if effective_at is None:
        if before == team_id:
            return
    else:
        before = TeamHistory(db)(player, effective_at)
        for change in db.scalars(
            select(RosterChange).where(RosterChange.player_id == player.id)
        ).all():
            if change.effective_at >= effective_at:
                after_deleted_team |= change.source == DELETED_TEAM
                db.delete(change)
    if before != team_id:
        db.add(
            RosterChange(
                player_id=player.id,
                from_team_id=before,
                to_team_id=team_id,
                effective_at=effective_at or datetime.now(UTC),
                source=(
                    DELETED_TEAM if after_deleted_team and before is None else source
                ),
            )
        )
    player.team_id = team_id
    db.flush()


def forget_team(db: Session, team_id: int) -> None:
    """Before a team is deleted, record that its players were on *some* team.

    Without this, games they played for it would count for their next team.
    """
    for player in db.scalars(select(Player).where(Player.team_id == team_id)).all():
        change_team(db, player, None)
    db.execute(
        update(RosterChange)
        .where(RosterChange.from_team_id == team_id)
        .values(from_team_id=None, source=DELETED_TEAM)
    )


def last_change(db: Session, player_id: int) -> datetime | None:
    """When the player's most recent team change took effect."""
    return db.scalar(
        select(func.max(RosterChange.effective_at)).where(
            RosterChange.player_id == player_id
        )
    )


class UndoError(ValueError):
    """This move can't be undone."""


def can_undo(change: RosterChange, *, latest: bool) -> bool:
    """Later moves build on it, and only this one still says a team was deleted."""
    return latest and change.source != DELETED_TEAM


def undo_change(db: Session, player: Player, change: RosterChange) -> None:
    """Put a player back on the team they were on before their latest move."""
    latest = db.scalar(
        select(RosterChange.id)
        .where(RosterChange.player_id == player.id)
        .order_by(RosterChange.effective_at.desc(), RosterChange.id.desc())
        .limit(1)
    )
    if latest != change.id:
        raise UndoError(f"{player.name} moved again since; undo that first")
    if not can_undo(change, latest=True):
        raise UndoError("The team they came from was deleted, so this can't be undone")
    player.team_id = change.from_team_id
    db.delete(change)
    db.flush()


@dataclass(frozen=True)
class Spell:
    """A time a player was on a team. Unknown or open ends are None."""

    team_id: int
    since: datetime | None
    until: datetime | None


class TeamHistory:
    """Look up which team a player was on at a given time."""

    def __init__(self, db: Session) -> None:
        self._changes: dict[int, list[RosterChange]] = {}
        for change in db.scalars(
            select(RosterChange).order_by(RosterChange.effective_at, RosterChange.id)
        ):
            self._changes.setdefault(change.player_id, []).append(change)

    def __call__(self, player: Player, when: datetime) -> int | None:
        changes = self._changes.get(player.id)
        if not changes:
            return player.team_id
        past = [c for c in changes if c.effective_at <= when]
        if past:
            return past[-1].to_team_id
        # Before the first change. Joining from no team usually means the player
        # was only just added here, so assume they were already on that team.
        first = changes[0]
        if first.source == DELETED_TEAM:
            return None
        return first.from_team_id if first.from_team_id else first.to_team_id

    def spells(self, player: Player) -> list[Spell]:
        """Every team the player was on, oldest first. Deleted ones are left out."""
        changes = self._changes.get(player.id, [])
        if not changes:
            return [] if player.team_id is None else [Spell(player.team_id, None, None)]
        spells: list[Spell] = []
        first = changes[0]
        if first.from_team_id is not None:
            spells.append(Spell(first.from_team_id, None, first.effective_at))
        for index, change in enumerate(changes):
            if change.to_team_id is None:
                continue
            # As above: they were probably on their first team all along.
            always = (
                index == 0
                and first.from_team_id is None
                and first.source != DELETED_TEAM
            )
            later = changes[index + 1 :]
            spells.append(
                Spell(
                    change.to_team_id,
                    None if always else change.effective_at,
                    later[0].effective_at if later else None,
                )
            )
        return spells


class Lineup:
    """Look up which team a player plays for at a given time, stand-ins included.

    ``playing`` is the teams of the event that is about. An entry only counts for
    those: someone who also helps out another team still plays for their own.
    """

    def __init__(self, db: Session) -> None:
        self.roster: TeamHistory = TeamHistory(db)
        self._stand_ins: list[StandIn] = list(
            db.scalars(
                select(StandIn)
                .options(selectinload(StandIn.absent))
                .order_by(StandIn.id)
            )
        )

    def _entries(self, when: datetime, playing: Collection[int]) -> list[StandIn]:
        return [
            entry
            for entry in self._stand_ins
            if entry.covers(when) and entry.team_id in playing
        ]

    def __call__(
        self, player: Player, when: datetime, playing: Collection[int]
    ) -> int | None:
        entries = self._entries(when, playing)
        for entry in entries:
            if entry.player_id == player.id:
                return entry.team_id
        team_id = self.roster(player, when)
        # Of a team they have left, they are not missing any more.
        if any(e.absent_id == player.id and e.team_id == team_id for e in entries):
            return None
        return team_id

    def _missing(
        self, when: datetime, playing: Collection[int]
    ) -> list[tuple[StandIn, Player]]:
        """Entries of players who are still on the team, and don't play for another."""
        return [
            (entry, entry.absent)
            for entry in self._entries(when, playing)
            if entry.absent is not None
            and self.roster(entry.absent, when) == entry.team_id
            and self(entry.absent, when, playing) is None
        ]

    def absent_ids(self, when: datetime, playing: Collection[int]) -> set[int]:
        """Everyone who is missing."""
        return {absent.id for _, absent in self._missing(when, playing)}

    def replaced(self, when: datetime, playing: Collection[int]) -> dict[int, set[int]]:
        """Each stand-in, and whom they play for."""
        result: dict[int, set[int]] = defaultdict(set)
        for entry, absent in self._missing(when, playing):
            if entry.player_id is not None:
                result[entry.player_id].add(absent.id)
        return dict(result)

    def stand_in_teams(
        self, when: datetime, playing: Collection[int]
    ) -> dict[int, int]:
        """Each stand-in, and the team they play for."""
        return {
            entry.player_id: entry.team_id
            for entry in self._entries(when, playing)
            if entry.player_id is not None
        }
