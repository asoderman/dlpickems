"""Linking Steam accounts to players, and matching match stats through them."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Match,
    MatchParticipant,
    Player,
    PlayerAccount,
    PlayerMatchStats,
    ReviewItem,
    ReviewStatus,
)

STAT_FIELDS = (
    "kills",
    "deaths",
    "assists",
    "player_damage",
    "healing",
    "net_worth",
    "objective_damage",
    "jungle_damage",
    "denies",
    "melee_kills",
    "ability_kills",
    "healing_prevented",
    "barrier",
    "damage_mitigated",
    "gun_damage",
    "spirit_damage",
    "melee_damage",
)


class AccountTakenError(ValueError):
    """The Steam account already belongs to another player."""


def account_review_key(account_id: int) -> str:
    return f"account:{account_id}"


def owners(db: Session, account_ids: Iterable[int]) -> dict[int, Player]:
    """Map each linked account id to its player."""
    rows = db.execute(
        select(PlayerAccount.account_id, Player)
        .join(Player, Player.id == PlayerAccount.player_id)
        .where(PlayerAccount.account_id.in_(list(account_ids)))
    )
    return {account_id: player for account_id, player in rows}


def players_for(
    db: Session, account_ids: Iterable[int], manual: dict[int, int]
) -> dict[int, Player]:
    """Who played on each account in one match, at most one account per player.

    A hand-picked player (``manual``) wins; if one is picked twice, the first pick
    counts. If a player's two accounts are both in the match, their main one
    counts and the other is left unmatched.
    """
    account_ids = list(account_ids)
    result: dict[int, Player] = {}
    used: set[int] = set()
    for account_id, player_id in manual.items():
        player = db.get(Player, player_id)
        if account_id in account_ids and player is not None and player.id not in used:
            result[account_id] = player
            used.add(player.id)
    linked = owners(db, [aid for aid in account_ids if aid not in result])
    for account_id, player in sorted(
        linked.items(), key=lambda pair: (pair[1].account_id != pair[0], pair[0])
    ):
        if player.id not in used:
            result[account_id] = player
            used.add(player.id)
    return result


def apply_participants(db: Session, match: Match) -> None:
    """Match the accounts in a match to players and rewrite their stats.

    Saved scores are left alone: ``scoring.is_outdated`` tells when to score again.
    """
    participants = match.participants
    manual = {
        row.account_id: row.player_id
        for row in participants
        if row.manual and row.player_id is not None
    }
    players = players_for(db, [row.account_id for row in participants], manual)
    stats = {
        row.player_id: row
        for row in db.scalars(
            select(PlayerMatchStats).where(PlayerMatchStats.match_id == match.id)
        )
    }
    for row in participants:
        player = players.get(row.account_id)
        row.player_id = None if player is None else player.id
        row.manual = player is not None and manual.get(row.account_id) == player.id
        if player is None:
            continue
        target = stats.pop(player.id, None)
        if target is None:
            target = PlayerMatchStats(player_id=player.id, match_id=match.id)
            db.add(target)
        for field in STAT_FIELDS:
            setattr(target, field, getattr(row, field))
    # Whoever is left was matched to one of these accounts by mistake.
    for stale in stats.values():
        db.delete(stale)
    db.flush()
    db.expire(match, ["player_match_stats"])


def _reapply_matches_with(db: Session, account_id: int) -> None:
    matches = db.scalars(
        select(Match)
        .join(MatchParticipant, MatchParticipant.match_id == Match.id)
        .where(MatchParticipant.account_id == account_id)
    ).all()
    for match in matches:
        apply_participants(db, match)


def link_account(
    db: Session, player: Player, account_id: int, *, primary: bool = False
) -> None:
    """Give a player another Steam account and fill in matches it already played."""
    owner = db.scalar(
        select(PlayerAccount.player_id).where(PlayerAccount.account_id == account_id)
    )
    if owner is not None and owner != player.id:
        raise AccountTakenError("Account id is already assigned to another player")
    if owner is None:
        db.add(PlayerAccount(player_id=player.id, account_id=account_id))
    if primary or player.account_id is None:
        player.account_id = account_id
    db.flush()
    db.expire(player, ["accounts"])

    item = db.scalar(
        select(ReviewItem).where(ReviewItem.key == account_review_key(account_id))
    )
    if item is not None:
        item.status = ReviewStatus.APPROVED
    _reapply_matches_with(db, account_id)


def unlink_account(db: Session, player: Player, account_id: int) -> None:
    """Remove an account from a player, along with the stats it brought."""
    row = db.scalar(
        select(PlayerAccount).where(
            PlayerAccount.account_id == account_id,
            PlayerAccount.player_id == player.id,
        )
    )
    if row is not None:
        db.delete(row)
        db.flush()
    if player.account_id == account_id:
        player.account_id = db.scalar(
            select(PlayerAccount.account_id)
            .where(PlayerAccount.player_id == player.id)
            .order_by(PlayerAccount.id)
        )
    db.flush()
    db.expire(player, ["accounts"])
    _reapply_matches_with(db, account_id)


def assign_participant(
    db: Session, match: Match, account_id: int, player: Player | None
) -> None:
    """Say who used an account in this match only (None undoes it)."""
    row = next((r for r in match.participants if r.account_id == account_id), None)
    if row is None:
        raise LookupError("That account did not play in this match")
    if player is not None:
        for other in match.participants:
            if other is not row and other.manual and other.player_id == player.id:
                other.manual = False
    row.manual = player is not None
    row.player_id = None if player is None else player.id
    db.flush()
    apply_participants(db, match)
