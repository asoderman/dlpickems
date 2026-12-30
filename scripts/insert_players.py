"""Insert parsed Liquipedia team rosters from a JSON file into the database.

Usage:
    python scripts/insert_players.py [json-file]

Reads the JSON produced by fetch_liquipedia.py (an array of team records):

    [
      {"team": "Buff Enjoyers", "players": [
          {"name": "cosmetical", "account_id": null},
          {"name": "Hoot", "account_id": 60791262}
      ]},
      {"team": "Cloud9", "players": [...]}
    ]

Each player may be a plain name string (no account id) or an object with an
optional ``account_id`` (a Steam id3 used to attribute match stats). For each
record it upserts the team (get-or-create by unique name) and upserts each
player linked to it, linking the account id when provided. Re-runs are
idempotent and leave players who have since changed teams where they are.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select

from dl_fantasy.db import SessionLocal, upgrade
from dl_fantasy.models import Player, RosterChange, Team
from dl_fantasy.services import accounts

DEFAULT_JSON = (
    Path(__file__).resolve().parent.parent / "seed_data" / "liquipedia_teams.json"
)


def _player_fields(entry: str | dict[str, Any]) -> tuple[str, int | None]:
    """Normalize a player entry: either a name string or a {name, account_id}."""
    if isinstance(entry, str):
        return entry, None
    name = str(entry["name"])
    account_id = entry.get("account_id")
    return name, None if account_id is None else int(account_id)


def upsert_team(session, name: str) -> Team:
    """Return the team with `name`, creating it if it does not exist."""
    team = session.scalar(select(Team).where(Team.name == name))
    if team is None:
        team = Team(name=name)
        session.add(team)
        session.flush()
    return team


def upsert_player(session, name: str, team: Team, account_id: int | None) -> Player:
    """Return the player this entry is about, creating them on `team` if new.

    Someone who has moved since the file was made keeps their current team.
    """
    if account_id is not None:
        player = accounts.owners(session, [account_id]).get(account_id)
        if player is not None:
            return player
    player = session.scalar(
        select(Player).where(Player.name == name, Player.team_id == team.id)
    ) or session.scalar(
        select(Player)
        .join(RosterChange, RosterChange.player_id == Player.id)
        .where(Player.name == name, RosterChange.from_team_id == team.id)
    )
    if player is None:
        player = Player(name=name, team_id=team.id)
        session.add(player)
        session.flush()
    if account_id is not None:
        accounts.link_account(session, player, account_id, primary=True)
    return player


def insert_records(json_path: Path) -> tuple[int, int]:
    """Insert teams and players from the JSON file. Returns (teams, players)."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise SystemExit("Expected a JSON array of team records.")

    team_count = 0
    player_count = 0
    with SessionLocal() as session:
        for record in data:
            team = upsert_team(session, str(record["team"]))
            team_count += 1
            for player_entry in record.get("players", []):
                name, account_id = _player_fields(player_entry)
                upsert_player(session, name, team, account_id)
                player_count += 1
        session.commit()
    return team_count, player_count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "json_file",
        nargs="?",
        default=str(DEFAULT_JSON),
        help=f"Path to the JSON file (default: {DEFAULT_JSON}).",
    )
    args = parser.parse_args(argv)

    json_path = Path(args.json_file)
    if not json_path.is_file():
        raise SystemExit(f"JSON file not found: {json_path}")

    upgrade()
    teams, players = insert_records(json_path)
    print(f"Upserted {teams} team(s) and {players} player(s) from {json_path}.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
