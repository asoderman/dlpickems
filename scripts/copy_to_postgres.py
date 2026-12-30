"""Copy a SQLite database into the empty PostgreSQL one that DATABASE_URL names.

    DATABASE_URL=postgresql+psycopg://... \\
        uv run python scripts/copy_to_postgres.py dl_fantasy.db

Everything keeps its id. Users keep their account and role, but have to sign in
again, and drafted teams stay behind: those in the dev database are only tests.
The SQLite file is opened read-only. Either everything is copied or nothing is.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic.migration import MigrationContext
from sqlalchemy import Connection, Table, create_engine, func, insert, select, text

from dl_fantasy.db import DATABASE_URL, upgrade
from dl_fantasy.models import Base

LEFT_BEHIND = {
    "sessions",
    "user_teams",
    "user_team_players",
    "user_team_player_items",
    "user_scores",
}


class CopyError(Exception):
    """Nothing was copied."""


def _count(connection: Connection, table: Table) -> int:
    return connection.scalar(select(func.count()).select_from(table)) or 0


def _revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def copy(source: Connection, target: Connection) -> dict[str, int]:
    """Copy the rows and return how many there are of each. Doesn't commit."""
    if _revision(source) != _revision(target):
        raise CopyError(
            "The SQLite database is from another version. Update it first, with: "
            "uv run alembic upgrade head"
        )
    tables = Base.metadata.sorted_tables
    for name in ("teams", "users"):
        if _count(target, Base.metadata.tables[name]):
            raise CopyError(f"The PostgreSQL database already has {name}.")
    # Without teams or users there is only what the app adds when it first starts,
    # such as the default items. The copy has its own.
    for table in reversed(tables):
        target.execute(table.delete())

    counts: dict[str, int] = {}
    for table in tables:
        if table.name in LEFT_BEHIND:
            continue
        rows = [dict(row) for row in source.execute(select(table)).mappings()]
        if rows:
            target.execute(insert(table), rows)
        counts[table.name] = _count(target, table)
        if counts[table.name] != len(rows):
            raise CopyError(f"{table.name}: {len(rows)} rows, {counts[table.name]} new")
        # Rows with a given id don't move the counter that new ids come from.
        if rows and "id" in table.columns:
            target.execute(
                text("SELECT setval(pg_get_serial_sequence(:name, 'id'), :last)"),
                {"name": table.name, "last": max(row["id"] for row in rows)},
            )
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Copy a SQLite database to PostgreSQL."
    )
    parser.add_argument("sqlite_file", type=Path)
    path = parser.parse_args().sqlite_file.resolve()
    if not path.is_file():
        sys.exit(f"File not found: {path}")
    if not DATABASE_URL.startswith("postgresql"):
        sys.exit("Set DATABASE_URL to the PostgreSQL database to copy to.")

    upgrade()
    old = create_engine(f"sqlite:///file:{path}?mode=ro&uri=true")
    new = create_engine(DATABASE_URL)
    try:
        with old.connect() as source, new.begin() as target:
            counts = copy(source, target)
    except CopyError as exc:
        sys.exit(f"{exc} Nothing was copied.")
    for name, count in counts.items():
        print(f"{count:6} {name}")
    print("Copied. Drafted teams and sign-ins were left behind.")


if __name__ == "__main__":
    main()
