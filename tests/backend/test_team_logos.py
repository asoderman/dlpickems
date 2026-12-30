"""Uploading, showing and removing team logos."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dl_fantasy.models import Match, Team, TeamLogo
from dl_fantasy.services import team_logos

PNG = b"\x89PNG\r\n\x1a\n" + b"logo"
JPEG = b"\xff\xd8\xff" + b"logo"
WEBP = b"RIFF\x04\x00\x00\x00WEBP" + b"logo"


@pytest.fixture()
def team_id(db: Session) -> int:
    team = Team(name="Buff Enjoyers")
    db.add(team)
    db.commit()
    return team.id


@pytest.mark.parametrize(
    ("data", "content_type"),
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp")],
)
def test_uploaded_logo_is_served(
    admin_client: TestClient,
    client: TestClient,
    team_id: int,
    data: bytes,
    content_type: str,
):
    url = admin_client.put(f"/api/teams/{team_id}/logo", content=data).json()[
        "logo_url"
    ]

    assert client.get("/api/teams").json()[0]["logo_url"] == url
    assert client.get(f"/api/teams/{team_id}").json()["logo_url"] == url
    response = client.get(url)
    assert response.content == data
    assert response.headers["content-type"] == content_type
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in response.headers["cache-control"]


def test_replaced_logo_gets_another_url(admin_client: TestClient, team_id: int):
    path = f"/api/teams/{team_id}/logo"
    first = admin_client.put(path, content=PNG).json()["logo_url"]
    second = admin_client.put(path, content=JPEG).json()["logo_url"]

    assert first != second
    # The old URL must not be cached with the new image.
    old = admin_client.get(first)
    assert old.content == JPEG
    assert old.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("data", [b"", b"<svg xmlns='x'/>", b"GIF89a", b"hello"])
def test_other_files_are_refused(admin_client: TestClient, team_id: int, data: bytes):
    path = f"/api/teams/{team_id}/logo"
    _ = admin_client.put(path, content=PNG)

    assert admin_client.put(path, content=data).status_code == 400
    assert admin_client.get(path).content == PNG


def test_size_limit(admin_client: TestClient, team_id: int):
    path = f"/api/teams/{team_id}/logo"
    largest = PNG.ljust(team_logos.MAX_BYTES, b"x")

    assert admin_client.put(path, content=largest).status_code == 200
    assert admin_client.put(path, content=largest + b"x").status_code == 413


def test_remove_logo(admin_client: TestClient, team_id: int):
    path = f"/api/teams/{team_id}/logo"
    _ = admin_client.put(path, content=PNG)

    assert admin_client.delete(path).status_code == 204
    assert admin_client.get(path).status_code == 404
    assert admin_client.get(f"/api/teams/{team_id}").json()["logo_url"] is None


def test_deleting_a_team_deletes_its_logo(
    admin_client: TestClient, db: Session, team_id: int
):
    _ = admin_client.put(f"/api/teams/{team_id}/logo", content=PNG)

    assert admin_client.delete(f"/api/teams/{team_id}").status_code == 204
    assert db.scalar(select(func.count()).select_from(TeamLogo)) == 0


def test_matches_have_both_logos(admin_client: TestClient, db: Session, team_id: int):
    other = Team(name="AUSKR")
    match = Match(date_played=datetime.now(UTC), team1_id=team_id, team2=other)
    db.add_all([other, match])
    db.commit()
    url = admin_client.put(f"/api/teams/{team_id}/logo", content=PNG).json()["logo_url"]

    for row in (
        admin_client.get("/api/matches").json()[0],
        admin_client.get(f"/api/matches/{match.id}").json(),
        admin_client.get(f"/api/teams/{team_id}/matches").json()[0],
    ):
        assert (row["team1_logo_url"], row["team2_logo_url"]) == (url, None)


def test_missing_team(admin_client: TestClient):
    path = "/api/teams/999/logo"
    assert admin_client.put(path, content=PNG).status_code == 404
    assert admin_client.get(path).status_code == 404
    assert admin_client.delete(path).status_code == 404
