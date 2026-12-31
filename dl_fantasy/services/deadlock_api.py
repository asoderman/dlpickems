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
import logging
import os
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.models import Match, MatchParticipant
from dl_fantasy.services import accounts, rosters

logger = logging.getLogger(__name__)

DEADLOCK_API_BASE = "https://api.deadlock-api.com"
# Optional; a key only raises the API rate limits.
DEADLOCK_API_KEY = os.getenv("DEADLOCK_API_KEY")

# Keeps request URLs and responses to a reasonable size.
ACCOUNTS_PER_REQUEST = 100
# With their damage matrix, 50 matches are about 15 MB.
MATCHES_PER_REQUEST = 50
LOBBIES_PER_REQUEST = 50

# Our name for a stat -> the API's, for those it lists among a player's final stats.
FINAL_STATS = {
    "player_damage": "player_damage",
    "healing": "player_healing",
    "objective_damage": "boss_damage",
    "jungle_damage": "neutral_damage",
    "denies": "denies",
    "melee_kills": "melee_kills",
    "ability_kills": "ability_kills",
    "healing_prevented": "heal_prevented",
    "barrier": "player_barriering",
    "damage_mitigated": "damage_mitigated",
}

# Our name for a kind of damage -> what the API's damage matrix calls it.
DAMAGE_SOURCES = {
    "gun_damage": "Bullet",
    "spirit_damage": "Ability",
    "melee_damage": "Melee",
}
# The damage matrix also has healing and more; in the single endpoint by number.
DAMAGE_STAT_TYPES = ("damage", 0)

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
        raise DeadlockApiError(f"Unexpected deadlock-api response for match {match_id}")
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


def _get(client: Any, path: str, params: dict[str, Any]) -> Any:
    try:
        response = client.get(f"{DEADLOCK_API_BASE}{path}", params=params)
        # A search without results is a 404 rather than an empty list.
        if response.status_code == 404 and "No matches found" in response.text:
            return []
        response.raise_for_status()
        return response.json()
    except (httpx2.HTTPError, ValueError) as exc:
        raise DeadlockApiError(f"deadlock-api request failed: {exc}") from exc


def _sum_damage(match: dict[str, Any]) -> dict[str, Any]:
    """Replace the damage matrices of the bulk endpoint, which are large, with totals.

    They are added to the players' final stats, under our names. Players whose matrix
    can't be read go without; see ``has_final_stats``.
    """
    players = match.get("players")
    for player in players if isinstance(players, list) else []:
        if not isinstance(player, dict):
            continue
        matrix = player.pop("damage_matrix", None)
        final = player.get("final_stats")
        if not matrix or not final:
            continue
        try:
            totals = {
                name: sum(
                    int(row["value"])
                    for row in matrix
                    if row["stat_type"] in DAMAGE_STAT_TYPES
                    and row["source"] == source
                    # It also has the damage others dealt to this player.
                    and row["dealer_slot"] == player["player_slot"]
                    and row["target_slot"] != 0  # not a hero
                )
                for name, source in DAMAGE_SOURCES.items()
            }
            final.update(totals)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Could not read a damage matrix: %r", exc)
    return match


def _damage_by_slot(match_data: dict[str, Any]) -> dict[int, dict[str, int]]:
    """The same totals by player slot, from the matrix of the single endpoint.

    Empty if there is none, or it can't be read.
    """
    matrix = (match_data.get("match_info") or match_data).get("damage_matrix")
    if not matrix:
        return {}
    try:
        return _read_matrix(matrix)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        logger.warning("Could not read a damage matrix: %r", exc)
        return {}


def _read_matrix(matrix: dict[str, Any]) -> dict[int, dict[str, int]]:
    details = matrix["source_details"]
    names = {source: name for name, source in DAMAGE_SOURCES.items()}
    # Index of a source -> our name, for those that count.
    counted = {
        index: names[source]
        for index, (kind, source) in enumerate(
            zip(details["stat_type"], details["source_name"], strict=True)
        )
        if kind in DAMAGE_STAT_TYPES and source in names
    }
    result: dict[int, dict[str, int]] = {}
    for dealer in matrix["damage_dealers"]:
        totals = dict.fromkeys(DAMAGE_SOURCES, 0)
        for source in dealer.get("damage_sources") or []:
            name = counted.get(source.get("source_details_index"))
            if name is None:
                continue
            for target in source.get("damage_to_players") or []:
                # Running totals over the match, so the last one is the result.
                if target.get("target_player_slot") and target.get("damage"):
                    totals[name] += int(target["damage"][-1])
        result[dealer.get("dealer_player_slot") or 0] = totals
    return result


def fetch_private_lobbies(
    account_ids: Iterable[int], start: datetime, end: datetime
) -> list[dict[str, Any]]:
    """Every private lobby in a time range that any of the accounts played in."""
    ids = sorted(account_ids)
    found: dict[int, dict[str, Any]] = {}
    with httpx2.Client(headers=_headers(), timeout=60.0) as client:
        for offset in range(0, len(ids), ACCOUNTS_PER_REQUEST):
            params = {
                "account_ids": ",".join(
                    map(str, ids[offset : offset + ACCOUNTS_PER_REQUEST])
                ),
                "match_mode": "private_lobby",
                "game_mode": "normal",
                "min_unix_timestamp": int(start.timestamp()),
                "max_unix_timestamp": int(end.timestamp()),
                "include_info": "true",
                "include_player_info": "true",
                "include_player_kda": "true",
                "include_player_final_stats": "true",
                "include_player_damage_matrix": "true",
                "order_by": "match_id",
                "order_direction": "asc",
                "limit": LOBBIES_PER_REQUEST,
            }
            while True:
                page = _get(client, "/v1/matches/metadata", params)
                if not isinstance(page, list):
                    raise DeadlockApiError(f"Unexpected match list: {page!r:.200}")
                try:
                    found.update({int(m["match_id"]): _sum_damage(m) for m in page})
                except KeyError, TypeError, ValueError:
                    raise DeadlockApiError("A match in the list has no id") from None
                if len(page) < LOBBIES_PER_REQUEST:
                    break
                params["min_match_id"] = int(page[-1]["match_id"]) + 1
    return list(found.values())


def fetch_matches(match_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """Full stats of many matches by id. Those the API can't find are left out."""
    ids = sorted(match_ids)
    found: dict[int, dict[str, Any]] = {}
    with httpx2.Client(headers=_headers(), timeout=60.0) as client:
        for offset in range(0, len(ids), MATCHES_PER_REQUEST):
            batch = ids[offset : offset + MATCHES_PER_REQUEST]
            params = {
                "match_ids": ",".join(map(str, batch)),
                # Private lobbies are left out by default.
                "match_mode": "private_lobby,ranked,unranked",
                "include_info": "true",
                "include_player_info": "true",
                "include_player_kda": "true",
                "include_player_final_stats": "true",
                "include_player_damage_matrix": "true",
                "limit": len(batch),
            }
            page = _get(client, "/v1/matches/metadata", params)
            if not isinstance(page, list):
                raise DeadlockApiError(f"Unexpected match list: {page!r:.200}")
            try:
                found.update({int(m["match_id"]): _sum_damage(m) for m in page})
            except KeyError, TypeError, ValueError:
                raise DeadlockApiError("A match in the list has no id") from None
    return found


def _fetch_steam_profiles(
    account_ids: Iterable[int], timeout: float = 60.0
) -> list[dict[str, Any]]:
    """Steam profiles; accounts without one are left out."""
    ids = sorted(account_ids)
    profiles: list[dict[str, Any]] = []
    with httpx2.Client(headers=_headers(), timeout=timeout) as client:
        for offset in range(0, len(ids), ACCOUNTS_PER_REQUEST):
            batch = ",".join(map(str, ids[offset : offset + ACCOUNTS_PER_REQUEST]))
            page = _get(client, "/v1/players/steam", {"account_ids": batch})
            if not isinstance(page, list):
                raise DeadlockApiError(f"Unexpected profile list: {page!r:.200}")
            profiles.extend(
                row
                for row in page
                # Skip a broken row rather than lose the others.
                if isinstance(row, dict) and isinstance(row.get("account_id"), int)
            )
    return profiles


def fetch_steam_names(account_ids: Iterable[int]) -> dict[int, str]:
    """Current Steam display names; accounts without a profile are left out."""
    return {
        int(row["account_id"]): row.get("personaname") or ""
        for row in _fetch_steam_profiles(account_ids)
    }


def fetch_steam_avatars(account_ids: Iterable[int]) -> dict[int, str]:
    """URLs of the 184px avatars; accounts without one are left out."""
    # A page is waiting for these, so give up sooner than the sync does.
    return {
        int(row["account_id"]): row["avatarfull"]
        for row in _fetch_steam_profiles(account_ids, timeout=10.0)
        if row.get("avatarfull")
    }


def fetch_hero_names() -> dict[int, str]:
    with httpx2.Client(headers=_headers(), timeout=60.0) as client:
        page = _get(client, "/v1/assets/heroes", {})
    if not isinstance(page, list):
        raise DeadlockApiError(f"Unexpected hero list: {page!r:.200}")
    return {int(hero["id"]): str(hero["name"]) for hero in page}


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
        return int(final[key] or 0)
    snapshots = player.get("stats")
    if isinstance(snapshots, list) and snapshots:
        last = snapshots[-1]
        if isinstance(last, dict):
            return int(last.get(key) or 0)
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
    """Map account_id -> its value for each of ``accounts.STAT_FIELDS``."""
    stats: dict[int, dict[str, int]] = {}
    damage = _damage_by_slot(match_data)
    for player in _players(match_data):
        account_id = player.get("account_id")
        if account_id is None:
            continue
        stats[int(account_id)] = {
            "kills": int(player.get("kills", 0)),
            "deaths": int(player.get("deaths", 0)),
            "assists": int(player.get("assists", 0)),
            "net_worth": _net_worth(player),
            **{name: _final_stat(player, key) for name, key in FINAL_STATS.items()},
            **(
                damage.get(player.get("player_slot") or 0)
                or {name: _final_stat(player, name) for name in DAMAGE_SOURCES}
            ),
        }
    return stats


def has_final_stats(match_data: dict[str, Any]) -> bool:
    """Whether the response has every stat we track, for everyone."""
    players = _players(match_data)
    if _damage_by_slot(match_data):
        return bool(players) and all(player.get("stats") for player in players)
    return bool(players) and all(
        DAMAGE_SOURCES.keys() <= (player.get("final_stats") or {}).keys()
        for player in players
    )


def parse_side(team: Any) -> int:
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


def parse_start_time(value: Any) -> datetime:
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


def extract_heroes(match_data: dict[str, Any]) -> dict[int, int]:
    """Map account_id -> hero_id for the players whose hero is known."""
    return {
        int(player["account_id"]): int(player["hero_id"])
        for player in _players(match_data)
        if player.get("account_id") is not None and player.get("hero_id")
    }


def extract_sides(match_data: dict[str, Any]) -> dict[int, int]:
    """Map account_id -> in-game side (0 or 1)."""
    return {
        int(player["account_id"]): parse_side(player.get("team"))
        for player in _players(match_data)
        if player.get("account_id") is not None
    }


def majority_team(team_ids: Iterable[int | None]) -> tuple[int | None, int]:
    """The most common team and its player count; no team when it's a tie."""
    counts = Counter(team_id for team_id in team_ids if team_id is not None)
    top = counts.most_common(2)
    if not top:
        return None, 0
    if len(top) == 2 and top[0][1] == top[1][1]:
        return None, top[0][1]
    return top[0]


def import_match_data(
    db: Session,
    match_id: int,
    data: dict[str, Any],
    overrides: dict[int, int] | None = None,
) -> Match:
    """Create or update a match plus per-player stats from deadlock-api data.

    Each side's team is the one most of its known players were on when the match
    was played, so a stand-in doesn't matter. ``overrides`` (account_id ->
    player_id) names players for this match only. Every account is recorded,
    known or not, so it can be matched to a player later. Raises
    ``MatchImportError`` when a side can't be resolved. Does not commit; the
    caller decides when to commit.
    """
    account_sides = extract_sides(data)
    if not account_sides:
        raise MatchImportError(f"Match {match_id} has no players in the response")

    match = db.scalar(select(Match).where(Match.valve_match_id == match_id))
    try:
        date_played = parse_start_time(_start_time(data))
    except MatchImportError:
        date_played = datetime.now(UTC)

    manual = dict(overrides or {})
    if match is not None:
        for row in match.participants:
            if (
                row.manual
                and row.player_id is not None
                and row.player_id not in manual.values()
            ):
                manual.setdefault(row.account_id, row.player_id)
    players = accounts.players_for(db, account_sides, manual)
    team_at = rosters.TeamHistory(db)

    team_by_side: dict[int, int | None] = {}
    for side in (0, 1):
        team_by_side[side], known = majority_team(
            team_at(player, date_played)
            for account_id, player in players.items()
            if account_sides[account_id] == side
        )
        if team_by_side[side] is None and known:
            raise MatchImportError(
                f"Match {match_id}: players from multiple league teams on side {side}"
            )

    team1_id, team2_id = team_by_side[0], team_by_side[1]
    if team1_id is None or team2_id is None:
        missing_sides = {side for side, team in team_by_side.items() if team is None}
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

    if match is None:
        match = Match(
            valve_match_id=match_id,
            date_played=date_played,
            team1_id=team1_id,
            team2_id=team2_id,
        )
        db.add(match)
    else:
        match.date_played = date_played
        match.team1_id = team1_id
        match.team2_id = team2_id
    db.flush()

    record_participants(db, match, data, overrides)
    return match


def record_participants(
    db: Session,
    match: Match,
    data: dict[str, Any],
    overrides: dict[int, int] | None = None,
) -> None:
    """Store every account in the match, then derive the players' stats."""
    heroes = extract_heroes(data)
    existing = {row.account_id: row for row in match.participants}
    stats_by_account = extract_player_stats(data)
    # Older responses don't have these; zeros must not replace what we know.
    unknown = set() if has_final_stats(data) else DAMAGE_SOURCES.keys()
    for account_id, side in extract_sides(data).items():
        row = existing.get(account_id)
        if row is None:
            row = MatchParticipant(match_id=match.id, account_id=account_id)
            db.add(row)
        row.side = side
        row.hero_id = heroes.get(account_id, row.hero_id)
        for stat, value in stats_by_account[account_id].items():
            if account_id not in existing or stat not in unknown:
                setattr(row, stat, value)
        if overrides and account_id in overrides:
            row.player_id = overrides[account_id]
            row.manual = True
        elif overrides and row.manual and row.player_id in overrides.values():
            row.manual = False  # they were now picked for another account
    db.flush()
    db.expire(match, ["participants"])
    accounts.apply_participants(db, match)
