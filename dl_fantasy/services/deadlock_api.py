"""Fetch match stats from the deadlock-api.com REST API.

This is the match-stats source for now (demo download/parsing is on hold).
Responses are cached to ``seed_data/matches/{match_id}.json`` so imports can be
replayed offline and we don't re-issue API requests for the same match.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Match, Player, PlayerMatchStats

DEADLOCK_API_BASE = "https://api.deadlock-api.com"
# Optional; a key only raises the API rate limits.
DEADLOCK_API_KEY = os.getenv("DEADLOCK_API_KEY")

SEED_MATCHES_DIR = (
    Path(__file__).resolve().parent.parent.parent / "seed_data" / "matches"
)


class DeadlockApiError(RuntimeError):
    """The deadlock-api.com request failed or returned an unexpected shape."""


class MatchImportError(RuntimeError):
    """Match data could not be linked to teams/players in our database."""


def _headers() -> dict[str, str]:
    headers = {}
    if DEADLOCK_API_KEY:
        headers["X-Api-Key"] = DEADLOCK_API_KEY
    return headers


def fetch_match_metadata(match_id: int) -> dict[str, Any]:
    """Fetch the lean per-player metadata for a match from deadlock-api.com."""
    with httpx2.Client(headers=_headers(), timeout=30.0) as client:
        try:
            response = client.get(
                f"{DEADLOCK_API_BASE}/v1/matches/metadata",
                params={
                    "match_ids": str(match_id),
                    "include_player_kda": "true",
                    "include_player_final_stats": "true",
                    "limit": "1",
                },
            )
            response.raise_for_status()
            matches = response.json()
        except (httpx2.HTTPError, ValueError, KeyError) as exc:
            raise DeadlockApiError(
                f"deadlock-api request failed for match {match_id}: {exc}"
            ) from exc

    if not isinstance(matches, list) or len(matches) != 1:
        raise DeadlockApiError(
            f"Unexpected deadlock-api response for match {match_id}: {matches!r}"
        )
    return matches[0]


def cache_path(match_id: int) -> Path:
    return SEED_MATCHES_DIR / f"{match_id}.json"


def save_match_cache(match_id: int, data: dict[str, Any]) -> Path:
    """Persist the raw metadata response as seed data for offline re-imports."""
    SEED_MATCHES_DIR.mkdir(parents=True, exist_ok=True)
    path = cache_path(match_id)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def load_match_cache(match_id: int) -> dict[str, Any] | None:
    """Return a previously cached response, or None when there is none."""
    path = cache_path(match_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def extract_player_stats(
    match_data: dict[str, Any],
) -> dict[int, dict[str, int]]:
    """Map account_id -> {kills, deaths, assists, player_damage, healing}."""
    stats: dict[int, dict[str, int]] = {}
    for player in match_data.get("players", []):
        account_id = player.get("account_id")
        if account_id is None:
            continue
        final = player.get("final_stats") or {}
        stats[int(account_id)] = {
            "kills": int(player.get("kills", 0)),
            "deaths": int(player.get("deaths", 0)),
            "assists": int(player.get("assists", 0)),
            "player_damage": int(final.get("player_damage", 0)),
            "healing": int(final.get("player_healing", 0)),
        }
    return stats


def _side(team: Any) -> int:
    """Normalize the API's team field (``0``/``1`` or ``"Team0"``/``"Team1"``)."""
    if isinstance(team, bool):
        raise MatchImportError(f"Could not parse team side {team!r}")
    if isinstance(team, int):
        return team
    if isinstance(team, str) and team.startswith("Team"):
        try:
            return int(team[4:])
        except ValueError:
            pass
    raise MatchImportError(f"Could not parse team side {team!r}")


def _parse_start_time(value: Any) -> datetime:
    """Parse the API's start_time, a unix timestamp or an ISO-like datetime string."""
    if isinstance(value, bool):
        raise MatchImportError(f"Unrecognized start_time {value!r}")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=UTC)
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return datetime.fromtimestamp(int(text), tz=UTC)
        parsed = datetime.fromisoformat(text)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    raise MatchImportError(f"Unrecognized start_time {value!r}")


def import_match_data(db: Session, match_id: int, data: dict[str, Any]) -> Match:
    """Create or update a match plus per-player stats from deadlock-api data.

    Teams are derived from the rosters: each response account_id is looked up
    on our players and contributes its player's team to one of the two in-game
    sides. Raises ``MatchImportError`` when a side can't be resolved (missing
    or unassigned account ids). Does not commit; the caller decides when to
    commit.
    """
    players_in_match = data.get("players") or []
    if not players_in_match:
        raise MatchImportError(f"Match {match_id} has no players in the response")

    account_sides: dict[int, int] = {}
    for player in players_in_match:
        account_id = player.get("account_id")
        if account_id is None:
            continue
        account_sides[int(account_id)] = _side(player.get("team"))

    players_by_account = {
        player.account_id: player
        for player in db.scalars(
            select(Player).where(Player.account_id.in_(account_sides.keys()))
        )
        if player.account_id is not None
    }

    # Resolve one team per in-game side from our players' teams.
    team_by_side: dict[int, int] = {}
    for account_id, side in account_sides.items():
        player = players_by_account.get(account_id)
        if player is None or player.team_id is None:
            continue
        previous = team_by_side.get(side)
        if previous is not None and previous != player.team_id:
            raise MatchImportError(
                f"Match {match_id}: players from multiple league teams on side {side}"
            )
        team_by_side[side] = player.team_id

    team1_id = team_by_side.get(0)
    team2_id = team_by_side.get(1)
    missing_sides = {side for side in (0, 1) if side not in team_by_side}
    if missing_sides:
        unresolved = [
            aid for aid, side in account_sides.items() if side in missing_sides
        ]
        raise MatchImportError(
            f"Match {match_id}: could not determine team(s) {sorted(missing_sides)}. "
            f"Assign account ids (players.account_id) for these Steam ids: {unresolved}"
        )
    if team1_id == team2_id:
        raise MatchImportError(
            f"Match {match_id}: both sides resolved to the same team"
        )

    start_time = data.get("start_time")
    try:
        date_played = _parse_start_time(start_time)
    except MatchImportError:
        date_played = datetime.now(UTC)

    match = db.scalar(select(Match).where(Match.valve_match_id == match_id))
    if match is None:
        match = Match(
            valve_match_id=match_id,
            date_played=date_played,
            team1_id=team1_id,
            team2_id=team2_id,
        )
        db.add(match)
        db.flush()
    else:
        match.date_played = date_played
        match.team1_id = team1_id
        match.team2_id = team2_id

    stats_by_account = extract_player_stats(data)
    for account_id, stats in stats_by_account.items():
        player = players_by_account.get(account_id)
        if player is None:
            continue
        row = db.scalar(
            select(PlayerMatchStats).where(
                PlayerMatchStats.player_id == player.id,
                PlayerMatchStats.match_id == match.id,
            )
        )
        if row is None:
            row = PlayerMatchStats(player_id=player.id, match_id=match.id)
            db.add(row)
        row.kills = stats["kills"]
        row.deaths = stats["deaths"]
        row.assists = stats["assists"]
        row.player_damage = stats["player_damage"]
        row.healing = stats["healing"]

    db.flush()
    return match
