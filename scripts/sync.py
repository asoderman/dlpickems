"""Look for new Night Shift matches, Steam accounts and roster moves.

Usage:
    python scripts/sync.py [--force]

Results wait in the admin "Review" tab; nothing is imported by this script. Run
it every 10 minutes from cron or a systemd timer. It exits without any requests
when nothing is due: it searches on every call during an event and for a day
after, and otherwise every six hours.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.services.sync import runner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Sync even if not due.")
    args = parser.parse_args(argv)

    create_tables()
    with SessionLocal() as db:
        runner.prepare(db)
        now = datetime.now(UTC)
        if not args.force and not runner.is_due(db, now):
            print("Nothing due.")
            return 0
        result = runner.run(db, now)
        print(result.message, file=sys.stdout if result.ok else sys.stderr)
        return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
