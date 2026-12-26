"""Hero names, cached in ``seed_data/heroes.json`` so pages load offline."""

from __future__ import annotations

import json
from collections.abc import Iterable

from dl_fantasy.services import deadlock_api

HEROES_FILE = deadlock_api.SEED_MATCHES_DIR.parent / "heroes.json"


def load_names() -> dict[int, str]:
    if not HEROES_FILE.is_file():
        return {}
    data = json.loads(HEROES_FILE.read_text(encoding="utf-8"))
    return {int(hero_id): name for hero_id, name in data.items()}


def refresh_if_unknown(hero_ids: Iterable[int]) -> None:
    """Fetch the names again when a match has a hero we have not seen."""
    if set(hero_ids) <= load_names().keys():
        return
    names = deadlock_api.fetch_hero_names()
    HEROES_FILE.write_text(
        json.dumps(dict(sorted(names.items())), indent=2) + "\n", encoding="utf-8"
    )
