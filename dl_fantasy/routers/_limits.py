"""Keeps one visitor from taking up the server with routes that need no account."""

import time
from collections import Counter

from fastapi import HTTPException, Request, status

WINDOW_SECONDS = 60


class RateLimit:
    """Allows each address ``limit`` requests a minute. A route depends on it.

    Counts are in memory, so each server process has its own. Behind a proxy, the
    address is the visitor's only if uvicorn trusts the proxy (see the README).
    """

    def __init__(self, limit: int) -> None:
        self.limit: int = limit
        self._window: int = 0
        self._counts: Counter[str] = Counter()

    def reset(self) -> None:
        self._counts.clear()

    # Async, so it runs on the event loop and two requests can't count at once.
    async def __call__(self, request: Request) -> None:
        now = time.monotonic()
        window = int(now // WINDOW_SECONDS)
        if window != self._window:
            self._window = window
            self._counts.clear()
        address = "" if request.client is None else request.client.host
        self._counts[address] += 1
        if self._counts[address] > self.limit:
            wait = WINDOW_SECONDS - int(now % WINDOW_SECONDS)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Try again in a minute.",
                headers={"Retry-After": str(wait)},
            )
