"""Applies to every request, before it reaches a route."""

from fastapi import HTTPException, status
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Team logos are the largest thing anyone sends, and have a lower limit of their own.
MAX_BODY_BYTES = 2 * 1024 * 1024

HEADERS = {
    # Never treat a response as another kind of file than it says it is.
    "X-Content-Type-Options": "nosniff",
    # Other sites can't show ours in a frame, to trick people into clicking on it.
    "X-Frame-Options": "DENY",
}


class LimitBody:
    """Refuses a body that is too large while it comes in, before it is all in memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        received = 0

        async def limited() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="The request is too large",
                )
            return message

        await self.app(scope, limited, send)


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(HEADERS)
            await send(message)

        await self.app(scope, receive, with_headers)
