"""Real-team membership over time."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from dl_fantasy.models import Player, RosterChange

# ``RosterChange.source`` when ``from_team_id`` is null because that team was deleted,
# rather than because the player was only just added.
DELETED_TEAM = "deleted_team"


def as_utc(value: datetime) -> datetime:
    """SQLite drops the timezone of the UTC datetimes we store; put it back."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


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
            if as_utc(change.effective_at) >= as_utc(effective_at):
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
    value = db.scalar(
        select(func.max(RosterChange.effective_at)).where(
            RosterChange.player_id == player_id
        )
    )
    return None if value is None else as_utc(value)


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
        when = as_utc(when)
        past = [c for c in changes if as_utc(c.effective_at) <= when]
        if past:
            return past[-1].to_team_id
        # Before the first change. Joining from no team usually means the player
        # was only just added here, so assume they were already on that team.
        first = changes[0]
        if first.source == DELETED_TEAM:
            return None
        return first.from_team_id if first.from_team_id else first.to_team_id
