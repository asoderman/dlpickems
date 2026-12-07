"""Fetch match stats from the deadlock-api.com REST API.

This is the match-stats source for now (demo download/parsing is on hold).
A single match is fetched from the single-match endpoint
``/v1/matches/{id}/metadata`` (the bulk ``/v1/matches/metadata`` endpoint 404s
for matches it doesn't index), cache-first with ``disable_steam=true`` and a
one-shot live-Steam fallback when the cached copy is empty. Responses are
cached to ``seed_data/matches/{match_id}.json`` so imports can be replayed
offline and we don't re-issue API requests for the same match.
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


def _fetch_match(client: Any, match_id: int, disable_steam: bool) -> dict[str, Any]:
    """GET one match from the single-match endpoint, raising on failure."""
    try:
        response = client.get(
            f"{DEADLOCK_API_BASE}/v1/matches/{match_id}/metadata",
            params={"disable_steam": "true" if disable_steam else "false"},
        )
        response.raise_for_status()
        data = response.json()
    except (httpx2.HTTPError, ValueError, KeyError) as exc:
        raise DeadlockApiError(
            f"deadlock-api request failed for match {match_id}: {exc}"
        ) from exc

    if not isinstance(data, dict) or "match_info" not in data:
        raise DeadlockApiError(
            f"Unexpected deadlock-api response for match {match_id}: {data!r}"
        )
    return data


def fetch_match_metadata(match_id: int) -> dict[str, Any]:
    """Fetch a match from deadlock-api, cache-first with a live-Steam fallback.

    Uses the single-match endpoint (``/v1/matches/{id}/metadata``); the bulk
    ``/v1/matches/metadata`` endpoint 404s for matches it doesn't index. Requests
    cached data first with ``disable_steam=true`` to avoid Steam rate limits; if
    the cached copy has no players, retries once with ``disable_steam=false`` so
    a brand-new match can be pulled live from Steam.
    """
    with httpx2.Client(headers=_headers(), timeout=60.0) as client:
        data = _fetch_match(client, match_id, disable_steam=True)
        if not _players(data):
            data = _fetch_match(client, match_id, disable_steam=False)
        return data


def _players(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The per-player records from either the single or bulk response shape.

    The single endpoint nests players under ``match_info``; the bulk endpoint
    (still used for cached seed files) puts them at the top level.
    """
    players = data.get("players")
    if players is None:
        match_info = data.get("match_info") or {}
        players = match_info.get("players")
    return players or []


def _start_time(data: dict[str, Any]) -> Any:
    """The match start time from either the single or bulk response shape."""
    if data.get("start_time") is not None:
        return data["start_time"]
    return (data.get("match_info") or {}).get("start_time")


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


def _final_stat(player: dict[str, Any], key: str) -> int:
    """Best-effort final value for a heavy stat from either response shape.

    The bulk endpoint provides ``final_stats``; the single endpoint gives a
    per-time-bucket ``stats`` array whose last snapshot holds the final total.
    """
    final = player.get("final_stats") or {}
    if key in final:
        return int(final[key])
    snapshots = player.get("stats")
    if isinstance(snapshots, list) and snapshots:
        last = snapshots[-1]
        if isinstance(last, dict):
            return int(last.get(key, 0))
    return 0


def _net_worth(player: dict[str, Any]) -> int:
    """Net worth, which sits in ``final_stats`` (bulk) or top-level (single)."""
    final = player.get("final_stats") or {}
    if "net_worth" in final:
        return int(final["net_worth"])
    return int(player.get("net_worth") or 0)


def extract_player_stats(
    match_data: dict[str, Any],
) -> dict[int, dict[str, int]]:
    """Map account_id -> {kills, deaths, assists, player_damage, healing, net_worth}."""
    stats: dict[int, dict[str, int]] = {}
    for player in _players(match_data):
        account_id = player.get("account_id")
        if account_id is None:
            continue
        stats[int(account_id)] = {
            "kills": int(player.get("kills", 0)),
            "deaths": int(player.get("deaths", 0)),
            "assists": int(player.get("assists", 0)),
            "player_damage": _final_stat(player, "player_damage"),
            "healing": _final_stat(player, "player_healing"),
            "net_worth": _net_worth(player),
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
    players_in_match = _players(data)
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

    start_time = _start_time(data)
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
        row.net_worth = stats["net_worth"]

    db.flush()
    return match
