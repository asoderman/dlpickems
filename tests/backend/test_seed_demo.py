"""The data a new clone starts with."""

import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dl_fantasy.services import weeks

SCRIPT = Path(__file__).parents[2] / "scripts" / "seed_demo.py"


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 30, 12, tzinfo=UTC),
        # Between two regions' events, and long after the seeded results.
        datetime(2027, 1, 7, 12, tzinfo=UTC),
        datetime(2027, 6, 1, 12, tzinfo=UTC),
    ],
)
def test_demo_data_can_be_played(
    client: TestClient,
    user_client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
):
    monkeypatch.setattr(weeks, "now", lambda: now)
    runpy.run_path(str(SCRIPT))["seed_demo"](db, now)

    info = client.get("/api/draft/info").json()
    assert len(info["demo_weeks"]) == 3
    assert info["week"]["status"] == "open"

    # The demo, scored from the real matches of the latest week.
    offer = client.post("/api/demo/offer", json={}).json()
    picks = [{"player_id": player["id"]} for player in offer]
    score = client.post("/api/demo/score", json={"players": picks}).json()
    assert len(score["players"]) == 3 and score["total"] > 0

    # A real draft for the coming week.
    assert len(user_client.get("/api/draft").json()["offer"]) == 3
