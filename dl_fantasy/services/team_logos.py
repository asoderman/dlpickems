"""Team logos, as admins upload them."""

from __future__ import annotations

import hashlib

from dl_fantasy.models import Team, TeamLogo

# Lists show dozens of logos at once, so keep them small.
MAX_BYTES = 1024 * 1024


class LogoError(ValueError):
    """The upload can't be used as a logo."""


def _image_type(data: bytes) -> str | None:
    """Read from the image itself: the browser's claim could be anything.

    SVG is left out on purpose: it can hold scripts, which would run on our site.
    """
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def set_logo(team: Team, data: bytes) -> None:
    content_type = _image_type(data)
    if content_type is None:
        raise LogoError("The logo must be a PNG, JPEG or WebP image")
    if team.logo is None:
        team.logo = TeamLogo()
    team.logo.data = data
    team.logo.content_type = content_type
    team.logo.version = hashlib.sha256(data).hexdigest()[:16]
