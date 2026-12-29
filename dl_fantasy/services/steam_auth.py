"""Sign in through Steam, which uses OpenID 2.0.

The browser goes to Steam and comes back with a signed statement of who it is.
That statement passes through the browser, so it counts for nothing until Steam
has confirmed it and it is known to be meant for this site and this sign-in.
"""

import os
import re
import threading
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx2

from dl_fantasy.services import steam_ids

STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"
OPENID_NS = "http://specs.openid.net/auth/2.0"
IDENTIFIER_SELECT = f"{OPENID_NS}/identifier_select"
# Where browsers reach this site; Steam sends them back here.
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000").rstrip("/")

MAX_RESPONSE_AGE = timedelta(minutes=5)
_CLAIMED_ID_RE = re.compile(r"https://steamcommunity\.com/openid/id/([0-9]{17})")
_REQUIRED_SIGNED = {
    "op_endpoint",
    "claimed_id",
    "identity",
    "return_to",
    "response_nonce",
    "assoc_handle",
}

# Responses already used, until they would be too old anyway. In memory, like
# the draft offers: Steam also refuses to confirm a response twice.
_used_nonces: dict[str, datetime] = {}
_nonce_lock = threading.Lock()


class SteamAuthError(Exception):
    """The response doesn't prove who the visitor is."""


class SteamUnavailableError(Exception):
    """Steam could not be asked to confirm the response."""


def return_url(state: str) -> str:
    return f"{PUBLIC_URL}/api/auth/callback?{urlencode({'state': state})}"


def login_url(state: str) -> str:
    """The Steam page to send the visitor to."""
    params = {
        "openid.ns": OPENID_NS,
        "openid.mode": "checkid_setup",
        "openid.return_to": return_url(state),
        "openid.realm": PUBLIC_URL,
        "openid.identity": IDENTIFIER_SELECT,
        "openid.claimed_id": IDENTIFIER_SELECT,
    }
    return f"{STEAM_OPENID_URL}?{urlencode(params)}"


def _use_nonce(nonce: str) -> None:
    """Reject a response that is old or was used before."""
    now = datetime.now(UTC)
    try:
        issued = datetime.strptime(nonce[:20], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise SteamAuthError("Malformed nonce") from None
    if abs(now - issued) > MAX_RESPONSE_AGE:
        raise SteamAuthError("The response is too old")
    with _nonce_lock:
        for used, used_issued in list(_used_nonces.items()):
            if now - used_issued > MAX_RESPONSE_AGE:
                del _used_nonces[used]
        if nonce in _used_nonces:
            raise SteamAuthError("The response was already used")
        _used_nonces[nonce] = issued


def _confirm_with_steam(params: Mapping[str, str]) -> None:
    data = {k: v for k, v in params.items() if k.startswith("openid.")}
    data["openid.mode"] = "check_authentication"
    try:
        with httpx2.Client(timeout=15.0) as client:
            response = client.post(STEAM_OPENID_URL, data=data)
            response.raise_for_status()
            body = response.text
    except httpx2.HTTPError as exc:
        raise SteamUnavailableError(f"Could not reach Steam: {exc}") from exc
    if "is_valid:true" not in body.splitlines():
        raise SteamAuthError("Steam did not confirm the response")


def verify(params: Mapping[str, str], state: str) -> int:
    """Return the 64-bit Steam id proven by the callback's query parameters."""
    if params.get("openid.mode") != "id_res":
        raise SteamAuthError("Sign-in was cancelled")
    if params.get("openid.ns") != OPENID_NS:
        raise SteamAuthError("Not an OpenID 2.0 response")
    if params.get("openid.op_endpoint") != STEAM_OPENID_URL:
        raise SteamAuthError("The response is not from Steam")
    if params.get("openid.return_to") != return_url(state):
        raise SteamAuthError("The response is for another site or sign-in")
    # Anything Steam didn't sign could have been changed on the way.
    if not _REQUIRED_SIGNED <= set(params.get("openid.signed", "").split(",")):
        raise SteamAuthError("The response is not fully signed")
    claimed_id = params.get("openid.claimed_id", "")
    match = _CLAIMED_ID_RE.fullmatch(claimed_id)
    if match is None or params.get("openid.identity") != claimed_id:
        raise SteamAuthError("The response names no Steam account")
    try:
        steam_id = steam_ids.check_steam_id(int(match.group(1)))
    except steam_ids.SteamUrlError as exc:
        raise SteamAuthError(str(exc)) from None

    _confirm_with_steam(params)
    _use_nonce(params.get("openid.response_nonce", ""))
    return steam_id
