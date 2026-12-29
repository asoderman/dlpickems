"""Make a Steam account an admin, e.g. the first one.

    uv run python scripts/add_admin.py <17-digit steam id or profile URL>

They don't need to have signed in before. Admins can add others in the admin
page's Admins tab.
"""

import sys

from dl_fantasy.db import SessionLocal, create_tables
from dl_fantasy.models import UserRole
from dl_fantasy.services import steam_ids, users


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        steam_id = steam_ids.parse_steam_id(sys.argv[1])
    except steam_ids.SteamUrlError as exc:
        sys.exit(str(exc))
    create_tables()
    with SessionLocal() as db:
        name = steam_ids.fetch_display_name(steam_id)
        user = users.save_user(db, steam_id, name, UserRole.ADMIN)
        print(f"{user.display_name or 'Unknown name'} ({user.steam_id}) is an admin")


if __name__ == "__main__":
    main()
