"""Signing in through Steam and out again."""

import logging
import secrets
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from dl_fantasy import schemas
from dl_fantasy.db import get_db
from dl_fantasy.models import UserRole
from dl_fantasy.routers._auth import OptionalUser
from dl_fantasy.services import sessions, steam_auth, steam_ids, users

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

DbSession = Annotated[Session, Depends(get_db)]
SessionToken = Annotated[str | None, Cookie(alias=sessions.COOKIE)]

STATE_PATH = "/api/auth"
STATE_MAX_AGE = 15 * 60


def _state_cookie(state: str) -> str:
    """One cookie per attempt, so signing in from two tabs works in both."""
    return f"dl_fantasy_sign_in_{state[:16]}"


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        sessions.COOKIE,
        token,
        max_age=int(sessions.MAX_AGE.total_seconds()),
        httponly=True,
        # Other sites can link here, but can't send writes as the user.
        samesite="lax",
        secure=steam_auth.PUBLIC_URL.startswith("https://"),
    )


@router.get("/login", response_class=RedirectResponse)
def login(here: bool = False) -> RedirectResponse:
    """Send the visitor to Steam, by way of this site's own address.

    Steam returns to ``PUBLIC_URL``, and the cookie below only comes back on the
    host that set it. Without the first redirect, signing in from another address
    of the same site (127.0.0.1 rather than localhost) would always fail. The
    ``Host`` header can't tell: a proxy such as Vite's may have replaced it.
    """
    if not here:
        return RedirectResponse(
            f"{steam_auth.PUBLIC_URL}/api/auth/login?here=true",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    # Ties the response to this browser, so nobody can be tricked into opening
    # a link that signs them in to someone else's account.
    state = secrets.token_hex(32)
    response = RedirectResponse(
        steam_auth.login_url(state), status_code=status.HTTP_303_SEE_OTHER
    )
    response.set_cookie(
        _state_cookie(state),
        state,
        max_age=STATE_MAX_AGE,
        path=STATE_PATH,
        httponly=True,
        samesite="lax",
        secure=steam_auth.PUBLIC_URL.startswith("https://"),
    )
    return response


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/callback", response_class=RedirectResponse)
def callback(
    request: Request,
    db: DbSession,
    state: str = "",
    old_token: SessionToken = None,
) -> RedirectResponse:
    """Where Steam sends the browser back to."""
    cookie = _state_cookie(state)
    expected_state = request.cookies.get(cookie)
    if not expected_state:
        logger.warning("Rejected a Steam sign-in: its cookie is missing or expired")
        return _redirect("/?sign-in=failed")
    response = _finish_sign_in(request, db, state, expected_state, old_token)
    # This attempt is over. Others may still be under way in other tabs.
    response.delete_cookie(cookie, path=STATE_PATH)
    return response


def _finish_sign_in(
    request: Request,
    db: Session,
    state: str,
    expected_state: str,
    old_token: str | None,
) -> RedirectResponse:
    try:
        if not secrets.compare_digest(state.encode(), expected_state.encode()):
            raise steam_auth.SteamAuthError("Not the browser that started signing in")
        steam_id = steam_auth.verify(request.query_params, expected_state)
    except steam_auth.SteamAuthError as exc:
        logger.warning("Rejected a Steam sign-in: %s", exc)
        return _redirect("/?sign-in=failed")
    except steam_auth.SteamUnavailableError as exc:
        logger.warning("%s", exc)
        return _redirect("/?sign-in=unavailable")

    user = users.save_user(db, steam_id, steam_ids.fetch_display_name(steam_id))
    if old_token is not None:
        sessions.end(db, old_token)
    response = _redirect("/")
    set_session_cookie(response, sessions.start(db, user))
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: DbSession, token: SessionToken = None) -> None:
    if token is not None:
        sessions.end(db, token)
    response.delete_cookie(sessions.COOKIE)


@router.get("/me", response_model=schemas.SignedInUser | None)
def me(user: OptionalUser, response: Response) -> schemas.SignedInUser | None:
    """The signed-in user, or null."""
    response.headers["Cache-Control"] = "no-store"
    if user is None:
        return None
    return schemas.SignedInUser(
        id=user.id,
        display_name=user.display_name,
        is_admin=user.role == UserRole.ADMIN,
    )
