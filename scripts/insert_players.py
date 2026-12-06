"""Insert parsed Liquipedia team rosters from a JSON file into the database.

Usage:
    python scripts/insert_players.py [json-file]

Reads the JSON produced by fetch_liquipedia.py (an array of team records):

    [
      {"team": "Buff Enjoyers", "players": ["cosmetical", "Hoot", ...]},
      {"team": "Cloud9", "players": ["...", "..."]}
    ]

For each record it upserts the team (get-or-create by unique name) and upserts
each player linked to it. Re-runs are idempotent.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.models import Player, Team

DEFAULT_JSON = (
    Path(__file__).resolve().parent.parent / "seed_data" / "liquipedia_teams.json"
)


def upsert_team(session, name: str) -> Team:
    """Return the team with `name`, creating it if it does not exist."""
    team = session.scalar(select(Team).where(Team.name == name))
    if team is None:
        team = Team(name=name)
        session.add(team)
        session.flush()
    return team


def upsert_player(session, name: str, team: Team) -> Player:
    """Return the player with `name` on `team`, creating it if it does not exist."""
    player = session.scalar(
        select(Player).where(Player.name == name, Player.team_id == team.id)
    )
    if player is None:
        player = Player(name=name, team_id=team.id)
        session.add(player)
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
            for player_name in record.get("players", []):
                upsert_player(session, str(player_name), team)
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

    create_tables()
    teams, players = insert_records(json_path)
    print(f"Upserted {teams} team(s) and {players} player(s) from {json_path}.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
