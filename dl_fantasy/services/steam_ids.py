"""Steam profile URL to account id conversion.

deadlock-api.com ``account_id`` values are the Steam "account id" (a.k.a. id3,
the numeric part without the ``[U:1:...]`` wrapper), which is the 64-bit Steam
id (id64) minus a fixed universe offset.

Numeric profile URLs (``steamcommunity.com/profiles/<id64>/``) convert
offline. Vanity URLs (``steamcommunity.com/id/<name>/``) are resolved keylessly
through Steam's public ``?xml=1`` profile endpoint, which reports the id64 for
existing public/friends-only profiles; this needs no API key.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Final
from urllib.parse import quote

import httpx2

STEAM_ID_OFFSET: Final[int] = 76561197960265728
_UINT32_MAX: Final[int] = 2**32 - 1

_PROFILES_RE = re.compile(r"/profiles/(\d{17})(?:/|$)")
_ID_RE = re.compile(r"/id/([^/?#]+)")


class SteamUrlError(ValueError):
    """A Steam id or profile URL could not be turned into an account."""


def check_steam_id(id64: int) -> int:
    """Return ``id64`` if it is a personal account's 64-bit Steam id."""
    _ = _account_id_from_id64(id64)
    return id64


def _account_id_from_id64(id64: int) -> int:
    account_id = id64 - STEAM_ID_OFFSET
    if not 0 <= account_id <= _UINT32_MAX:
        raise SteamUrlError(f"{id64} is not a valid Steam account id64")
    return account_id


def account_id_from_profile_url(url: str) -> int:
    """Extract the account id from a numeric ``/profiles/<id64>/`` URL."""
    match = _PROFILES_RE.search(url)
    if match is None:
        raise SteamUrlError(
            "Not a numeric Steam profile URL: expected steamcommunity.com/profiles/<id64>/"
        )
    return _account_id_from_id64(int(match.group(1)))


def _steam_id64_from_xml(body: str) -> int:
    """Parse the id64 out of Steam's ``?xml=1`` profile response."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise SteamUrlError("Unexpected response from Steam") from exc
    id64_text = root.findtext("steamID64")
    if id64_text is None:
        raise SteamUrlError("Steam reported no profile for this vanity URL")
    return int(id64_text)


def _resolve_vanity_to_id64(vanity: str) -> int:
    """Return the id64 for a vanity name via Steam's keyless XML endpoint."""
    url = f"https://steamcommunity.com/id/{quote(vanity)}/?xml=1"
    try:
        with httpx2.Client(
            timeout=15.0, headers={"User-Agent": "dl-fantasy/0.1"}
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            body = response.text
    except httpx2.HTTPError as exc:
        raise SteamUrlError(
            f"Could not reach Steam to resolve vanity URL: {exc}"
        ) from exc
    return _steam_id64_from_xml(body)


def resolve_steam_profile_url(url: str) -> int:
    """Return the account id for a numeric or vanity Steam profile URL."""
    url = url.strip()
    if "/profiles/" in url:
        return account_id_from_profile_url(url)

    match = _ID_RE.search(url)
    if match is None:
        raise SteamUrlError("Unrecognized Steam profile URL")
    id64 = _resolve_vanity_to_id64(match.group(1))
    return _account_id_from_id64(id64)


def parse_steam_id(text: str) -> int:
    """Return the 64-bit Steam id for a full Steam id or a profile URL.

    Short account ids are refused: a Steam id that was cut off would look like
    one, and belong to someone else.
    """
    text = text.strip()
    if re.fullmatch(r"[0-9]{17}", text):
        return check_steam_id(int(text))
    if re.fullmatch(r"[0-9]+", text):
        raise SteamUrlError("Enter the full 17-digit Steam ID, or a profile URL")
    return resolve_steam_profile_url(text) + STEAM_ID_OFFSET


def fetch_display_name(id64: int) -> str | None:
    """The account's current Steam name, or None if Steam doesn't tell."""
    url = f"https://steamcommunity.com/profiles/{id64}/?xml=1"
    try:
        with httpx2.Client(
            timeout=5.0, headers={"User-Agent": "dl-fantasy/0.1"}
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            root = ET.fromstring(response.text)
    except httpx2.HTTPError, ET.ParseError:
        return None
    return (root.findtext("steamID") or "").strip() or None
