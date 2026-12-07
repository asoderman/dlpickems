"""Seed the default scoring scheme and base items into the database.

Usage:
    python scripts/seed_scoring.py

Idempotent: a scheme flagged default and the named seed items (with their
effects) are only created if missing (matched by name). Existing admin edits are
never overwritten. The app also calls this automatically on startup.
"""

from __future__ import annotations

import sys

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.services.seed import seed_default_scoring


def main() -> None:
    create_tables()
    with SessionLocal() as session:
        scheme, items = seed_default_scoring(session)
    print(f"Default scheme '{scheme.name}' ready; {len(items)} item(s) seeded.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
