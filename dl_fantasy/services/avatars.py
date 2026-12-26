"""Players' Steam avatars, looked up through deadlock-api and kept in memory.

Only the image URLs are kept; browsers load the images from Steam's CDN. One
request covers every player, so a page full of avatars costs a single lookup.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterable

from dl_fantasy.services import deadlock_api

logger = logging.getLogger(__name__)

# Avatars change now and then, and a changed one's old URL may stop working.
MAX_AGE_SECONDS = 24 * 60 * 60
# After a failed lookup, don't make every image request wait for another.
RETRY_SECONDS = 5 * 60

_urls: dict[int, str] = {}
# When to look each account up again, by time.monotonic().
_refresh_at: dict[int, float] = {}
# The lookup under way, shared by every request that needs it.
_lookup: asyncio.Task[None] | None = None


def clear() -> None:
    _urls.clear()
    _refresh_at.clear()


def _is_stale(account_id: int) -> bool:
    return time.monotonic() >= _refresh_at.get(account_id, float("-inf"))


async def avatar_url(account_id: int, all_account_ids: Iterable[int]) -> str | None:
    """The account's avatar, or None when there is none.

    A stale entry starts a lookup of every stale account in ``all_account_ids``.
    Waiting for it holds no server thread, so a slow lookup can't hold up the
    rest of the API. An account with an old avatar returns that at once.
    """
    global _lookup
    if _is_stale(account_id):
        if _lookup is None or _lookup.done():
            stale = {aid for aid in (account_id, *all_account_ids) if _is_stale(aid)}
            _lookup = asyncio.create_task(asyncio.to_thread(_refresh, stale))
        if account_id not in _urls:
            # Shielded: others still need it if this visitor leaves.
            await asyncio.shield(_lookup)
    return _urls.get(account_id)


def _refresh(account_ids: set[int]) -> None:
    try:
        found = deadlock_api.fetch_steam_avatars(account_ids)
    except deadlock_api.DeadlockApiError as exc:
        # Avatars are decoration: keep any old ones and try again later.
        logger.warning("Could not fetch Steam avatars: %s", exc)
        wait = RETRY_SECONDS
    else:
        _urls.update(found)
        for account_id in account_ids - found.keys():
            _urls.pop(account_id, None)
        wait = MAX_AGE_SECONDS
    refresh_at = time.monotonic() + wait
    _refresh_at.update(dict.fromkeys(account_ids, refresh_at))
