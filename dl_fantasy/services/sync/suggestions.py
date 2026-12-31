"""Account links and roster changes suggested by who plays with whom.

Scrims count as evidence here, which is why every private lobby is kept.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Player,
    PlayerAccount,
    ReviewItem,
    ReviewKind,
    ReviewStatus,
    RosterChange,
    StandIn,
)
from dl_fantasy.services import deadlock_api
from dl_fantasy.services.accounts import account_review_key
from dl_fantasy.services.deadlock_api import majority_team
from dl_fantasy.services.sync.candidates import TEAM_PLAYERS, recent

LOOK_BACK = timedelta(days=60)
ACCOUNT_GAMES = 2
MOVE_DAYS = 2
DROP_DAYS = 3
SIMILAR_NAME = 0.6
# Group games by US evening, so one night isn't split at midnight UTC.
DAY_ZONE = ZoneInfo("America/New_York")


def name_similarity(steam_name: str, player_name: str) -> float:
    """0..1. Looks at each word too, since Steam names often carry a team tag."""
    target = re.sub(r"[^a-z0-9]", "", player_name.lower())
    words = re.findall(r"[a-z0-9]+", steam_name.lower())
    best = 0.0
    for word in {*words, "".join(words)}:
        if not word or not target:
            continue
        if min(len(word), len(target)) >= 3 and (word in target or target in word):
            best = max(best, 1.0 if word == target else 0.9)
        best = max(best, SequenceMatcher(None, word, target).ratio())
    return best


def find(db: Session, now: datetime) -> dict[str, tuple[ReviewKind, dict[str, Any]]]:
    """Everything the recent lobbies suggest, keyed like ``ReviewItem.key``."""
    owner = {
        account_id: player
        for account_id, player in db.execute(
            select(PlayerAccount.account_id, Player).join(
                Player, Player.id == PlayerAccount.player_id
            )
        )
    }
    changed_at: dict[int, datetime] = {}
    for change in db.scalars(select(RosterChange)):
        at = change.effective_at
        if change.player_id not in changed_at or at > changed_at[change.player_id]:
            changed_at[change.player_id] = at

    entries = db.scalars(select(StandIn)).all()

    def standing_in(player_id: int, team_id: int, when: datetime) -> bool:
        return any(
            entry.player_id == player_id
            and entry.team_id == team_id
            and entry.covers(when)
            for entry in entries
        )

    def out(player_id: int, team_id: int, when: datetime) -> bool:
        return any(
            entry.absent_id == player_id
            and entry.team_id == team_id
            and entry.covers(when)
            for entry in entries
        )

    unknown_games: dict[int, Counter[int]] = defaultdict(Counter)
    team_days: dict[int, set[date]] = defaultdict(set)
    first_on_day: dict[tuple[int, date], datetime] = {}
    # player -> (day, match id) of the last lobby with their own team
    last_home: dict[int, tuple[date, int]] = {}
    # player -> other team -> {day: first game that day}
    away: dict[int, dict[int, dict[date, datetime]]] = defaultdict(
        lambda: defaultdict(dict)
    )

    for lobby in recent(db, now - LOOK_BACK):
        started = lobby.started_at
        day = started.astimezone(DAY_ZONE).date()
        sides = deadlock_api.extract_sides(lobby.data)
        for number in (0, 1):
            on_side = [aid for aid, side in sides.items() if side == number]
            known = [owner[aid] for aid in on_side if aid in owner]
            team_id, count = majority_team(player.team_id for player in known)
            if team_id is None or count < TEAM_PLAYERS:
                continue
            team_days[team_id].add(day)
            first_on_day.setdefault((team_id, day), started)
            for aid in on_side:
                if aid not in owner:
                    unknown_games[aid][team_id] += 1
            for player in known:
                if player.team_id == team_id:
                    last_home[player.id] = (day, lobby.valve_match_id)
                elif started >= changed_at.get(player.id, started) and not standing_in(
                    player.id, team_id, started
                ):
                    away[player.id][team_id].setdefault(day, started)

    found: dict[str, tuple[ReviewKind, dict[str, Any]]] = {}
    for account_id, teams in unknown_games.items():
        team_id, games = teams.most_common(1)[0]
        if games >= ACCOUNT_GAMES:
            found[account_review_key(account_id)] = (
                ReviewKind.ACCOUNT,
                {"account_id": account_id, "team_id": team_id, "games": games},
            )

    for player in db.scalars(select(Player)):
        home_day, home_match = last_home.get(player.id, (date.min, 0))
        move = None
        for team_id, days in away[player.id].items():
            since = {day: at for day, at in days.items() if day > home_day}
            if len(since) >= MOVE_DAYS and (move is None or len(since) > move[1]):
                move = (team_id, len(since), min(since.values()))
        if move is not None:
            to_team, seen, effective = move
            reason = f"Played with this team on {seen} days"
        elif player.team_id is not None and home_match:
            joined = changed_at.get(player.id)
            missed = sorted(
                d
                for d in team_days[player.team_id]
                if d > home_day
                and (joined is None or first_on_day[player.team_id, d] > joined)
                and not out(player.id, player.team_id, first_on_day[player.team_id, d])
            )
            if len(missed) < DROP_DAYS:
                continue
            to_team, effective = None, first_on_day[player.team_id, missed[0]]
            reason = (
                f"Team played on {len(missed)} days without them. "
                "They may also be on an account that isn't linked."
            )
        else:
            continue
        key = f"roster:{player.id}:{player.team_id}:{to_team}:{home_match}"
        found[key] = (
            ReviewKind.ROSTER,
            {
                "player_id": player.id,
                "from_team_id": player.team_id,
                "to_team_id": to_team,
                "effective_at": effective.isoformat(),
                "reason": reason,
            },
        )
    return found


def accounts_to_name(
    db: Session, found: dict[str, tuple[ReviewKind, dict[str, Any]]]
) -> set[int]:
    """Suggested accounts whose Steam name we haven't looked up yet."""
    named = {
        item.payload["account_id"]
        for item in db.scalars(
            select(ReviewItem).where(ReviewItem.kind == ReviewKind.ACCOUNT)
        )
        if item.payload.get("steam_name") is not None
    }
    return {
        payload["account_id"]
        for kind, payload in found.values()
        if kind is ReviewKind.ACCOUNT
    } - named


def store(
    db: Session,
    kind: ReviewKind,
    found: dict[str, tuple[ReviewKind, dict[str, Any]]],
    steam_names: dict[int, str],
) -> None:
    """Save one kind of suggestion; drop pending ones no longer supported."""
    existing = {
        item.key: item
        for item in db.scalars(select(ReviewItem).where(ReviewItem.kind == kind))
    }
    for key, (found_kind, payload) in found.items():
        if found_kind is not kind:
            continue
        item = existing.get(key)
        if item is not None and item.status is not ReviewStatus.PENDING:
            if kind is not ReviewKind.ACCOUNT or item.status is ReviewStatus.REJECTED:
                continue
            # Approved, but only unlinked accounts are found: it was unlinked again.
            item.status = ReviewStatus.PENDING
        if kind is ReviewKind.ACCOUNT:
            known = item.payload.get("steam_name") if item is not None else None
            payload["steam_name"] = steam_names.get(payload["account_id"], known)
        if item is None:
            db.add(ReviewItem(kind=kind, key=key, payload=payload))
        else:
            item.payload = payload
    for key, item in existing.items():
        if item.status is ReviewStatus.PENDING and key not in found:
            db.delete(item)
    db.flush()


def similar_player(
    payload: dict[str, Any], players: list[Player]
) -> tuple[Player | None, float]:
    """The team's player whose name is closest to the Steam name."""
    name = payload.get("steam_name")
    scored = [
        (name_similarity(name, player.name), player)
        for player in players
        if name and player.team_id == payload["team_id"]
    ]
    if not scored:
        return None, 0.0
    score, player = max(scored, key=lambda pair: pair[0])
    return (player, round(score, 2)) if score >= SIMILAR_NAME else (None, 0.0)
