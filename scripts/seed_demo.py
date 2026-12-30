"""Fill an empty database with real teams and results, to try the app with.

    uv run python scripts/seed_demo.py

Loads ``seed_data/night_shifts.json``: the rosters and matches of December 2026's
Night Shifts, as deadlock-api.com reported them. Those weeks can be drafted in the
demo. The next week's events are planned from today on, so its draft is open.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from dl_fantasy.db import SessionLocal, upgrade
from dl_fantasy.models import (
    EventSchedule,
    Player,
    Region,
    Team,
    TeamDetails,
    TournamentTeam,
)
from dl_fantasy.services import accounts, weeks
from dl_fantasy.services.seed import seed_default_scoring
from dl_fantasy.services.sync import candidates, schedule

DATA_FILE = Path(__file__).resolve().parent.parent / "seed_data" / "night_shifts.json"


def _add_teams(db: Session, records: list[dict[str, Any]]) -> dict[str, int]:
    """Create the teams and their players. Returns the teams' ids by name."""
    ids: dict[str, int] = {}
    for record in records:
        team = Team(name=record["name"])
        db.add(team)
        db.flush()
        ids[team.name] = team.id
        db.add(TeamDetails(team_id=team.id, region=Region(record["region"])))
        for entry in record["players"]:
            player = Player(name=entry["name"], team_id=team.id)
            db.add(player)
            db.flush()
            for account_id in entry["account_ids"]:
                accounts.link_account(db, player, account_id)
    return ids


def _add_events(
    db: Session, records: list[dict[str, Any]], team_ids: dict[str, int]
) -> None:
    """Create past events and import their matches, as an admin would."""
    for record in records:
        event = schedule.create_event(
            db,
            Region(record["region"]),
            record["number"],
            date.fromisoformat(record["day"]),
        )
        db.add_all(
            TournamentTeam(tournament_id=event.tournament_id, team_id=team_ids[name])
            for name in record["teams"]
        )
        candidates.store_lobbies(db, record["matches"])
        candidates.approve(db, event, [row["match_id"] for row in record["matches"]])


def _plan_next_week(db: Session, now: datetime) -> None:
    """Continue every region's schedule from next week, with its last finalists."""
    this_week = weeks.monday(now)
    for row in db.scalars(select(EventSchedule)):
        while weeks.monday(schedule.window(row, row.next_date)[0]) <= this_week:
            row.next_date += schedule.WEEK
            row.next_number += 1
    schedule.ensure_upcoming(db, now)
    for plan in weeks.plans(db):
        weeks.enter_finalists(db, plan)


def seed_demo(db: Session, now: datetime) -> None:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    seed_default_scoring(db)
    schedule.ensure_schedules(db)
    team_ids = _add_teams(db, data["teams"])
    _add_events(db, data["events"], team_ids)
    _plan_next_week(db, now)
    db.commit()


def main() -> None:
    upgrade()
    with SessionLocal() as db:
        if db.scalar(select(Team.id).limit(1)) is not None:
            sys.exit("This database already has teams, so nothing was added.")
        seed_demo(db, datetime.now(UTC))
    print("Added the demo teams and results. Start the app with: uv run dev")


if __name__ == "__main__":
    main()
