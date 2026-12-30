"""Import all cached match responses from seed_data/matches into the database.

Usage:
    python scripts/import_matches.py [seed-matches-dir]

Reads every ``seed_data/matches/<match_id>.json`` file (the raw deadlock-api
responses saved by the admin import endpoint) and imports each match plus its
per-player stats. Re-runs are idempotent and never hit the network.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.services import deadlock_api
from dl_fantasy.services.sync import candidates

DEFAULT_SEED_DIR = Path(__file__).resolve().parent.parent / "seed_data" / "matches"


def import_seed_matches(session: Session, seed_dir: Path) -> int:
    """Import every cached match in `seed_dir`. Returns the match count."""
    if not seed_dir.is_dir():
        raise SystemExit(f"Seed match directory not found: {seed_dir}")

    match_count = 0
    for path in sorted(seed_dir.glob("*.json")):
        match_id = int(path.stem)
        data = json.loads(path.read_text(encoding="utf-8"))
        try:
            candidates.import_by_id(session, match_id, data)
            session.commit()
            match_count += 1
            print(f"Imported match {match_id}.")
        except deadlock_api.MatchImportError as exc:
            session.rollback()
            print(f"Skipped match {match_id}: {exc}", file=sys.stderr)
    return match_count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "seed_dir",
        nargs="?",
        default=str(DEFAULT_SEED_DIR),
        help=f"Directory of cached match JSON files (default: {DEFAULT_SEED_DIR}).",
    )
    args = parser.parse_args(argv)

    create_tables()
    with SessionLocal() as session:
        count = import_seed_matches(session, Path(args.seed_dir))
    print(f"Imported {count} match(es)." if count else "No matches imported.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
