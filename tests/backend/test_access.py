"""What each API route requires. A route that is missing here fails the test."""

import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from dl_fantasy.app import app
from dl_fantasy.models import Base, Player, User, UserRole, UserTeam, UserTeamPlayer
from dl_fantasy.services import draft_service

PUBLIC = {
    "GET /api/auth/callback",
    "GET /api/auth/login",
    "GET /api/auth/me",
    "POST /api/auth/logout",
    "GET /api/items",
    "GET /api/items/{item_id}",
    "GET /api/matches",
    "GET /api/matches/{match_id}",
    "GET /api/players",
    "GET /api/players/{player_id}",
    "GET /api/players/{player_id}/avatar",
    "GET /api/players/{player_id}/matches",
    "GET /api/scores/tournament/{tournament_id}",
    "GET /api/scoring-schemes",
    "GET /api/scoring-schemes/{scheme_id}",
    "GET /api/teams",
    "GET /api/teams/details",
    "GET /api/teams/{team_id}",
    "GET /api/teams/{team_id}/details",
    "GET /api/teams/{team_id}/matches",
    "GET /api/tournaments",
    "GET /api/tournaments/{tournament_id}",
    "GET /api/user-teams",
    "GET /api/user-teams/{user_team_id}",
    "GET /api/users/{user_id}",
}
SIGNED_IN = {
    "GET /api/draft/offer",
    "GET /api/draft/team",
    "POST /api/draft/accept",
    "POST /api/user-teams",
}
ADMIN = {
    "GET /api/admins",
    "POST /api/admins",
    "DELETE /api/admins/{user_id}",
    "GET /api/users",
    "POST /api/user-teams/{user_team_id}/players",
    "DELETE /api/user-teams/{user_team_id}/players/{player_id}",
    "POST /api/items",
    "PATCH /api/items/{item_id}",
    "DELETE /api/items/{item_id}",
    "POST /api/matches/import",
    "PUT /api/matches/{match_id}/participants/{account_id}",
    "PUT /api/matches/{match_id}/tournament",
    "DELETE /api/matches/{match_id}",
    "POST /api/players",
    "PATCH /api/players/{player_id}",
    "DELETE /api/players/{player_id}",
    "GET /api/players/{player_id}/accounts",
    "POST /api/players/{player_id}/accounts",
    "DELETE /api/players/{player_id}/accounts/{account_id}",
    "POST /api/scores/test",
    "POST /api/scores/tournament/{tournament_id}",
    "POST /api/scoring-schemes",
    "PATCH /api/scoring-schemes/{scheme_id}",
    "DELETE /api/scoring-schemes/{scheme_id}",
    "POST /api/teams",
    "PATCH /api/teams/{team_id}",
    "PATCH /api/teams/{team_id}/details",
    "DELETE /api/teams/{team_id}",
    "POST /api/tournaments",
    "PATCH /api/tournaments/{tournament_id}",
    "DELETE /api/tournaments/{tournament_id}",
    "POST /api/tournaments/{tournament_id}/matches",
    "DELETE /api/tournaments/{tournament_id}/matches/{match_id}",
    "GET /api/review/sync",
    "POST /api/review/sync/events",
    "POST /api/review/sync/matches",
    "POST /api/review/sync/accounts",
    "POST /api/review/sync/rosters",
    "GET /api/review/schedules",
    "PATCH /api/review/schedules/{region}",
    "GET /api/review/events",
    "POST /api/review/events",
    "GET /api/review/events/{event_id}",
    "PATCH /api/review/events/{event_id}",
    "POST /api/review/events/{event_id}/approve",
    "POST /api/review/events/{event_id}/search",
    "POST /api/review/events/{event_id}/skip",
    "POST /api/review/events/{event_id}/candidates/{valve_match_id}/restore",
    "PUT /api/review/candidates/{valve_match_id}/accounts/{account_id}",
    "GET /api/review/suggestions",
    "POST /api/review/suggestions/{item_id}/approve",
    "POST /api/review/suggestions/{item_id}/reject",
}


def _status(client: TestClient, route: str) -> int:
    method, path = route.split(" ")
    path = path.replace("{region}", "NA")
    path = re.sub(r"\{\w+\}", "1", path)
    return client.request(method, path, follow_redirects=False).status_code


def test_every_route_has_a_rule():
    routes = {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    assert routes == PUBLIC | SIGNED_IN | ADMIN


@pytest.mark.parametrize("route", sorted(PUBLIC))
def test_public_routes(client: TestClient, route: str):
    assert _status(client, route) not in (401, 403)


@pytest.mark.parametrize("route", sorted(SIGNED_IN))
def test_signed_in_routes(client: TestClient, user_client: TestClient, route: str):
    assert _status(client, route) == 401
    assert _status(user_client, route) not in (401, 403)


@pytest.mark.parametrize("route", sorted(ADMIN))
def test_admin_routes(client: TestClient, user_client: TestClient, route: str):
    assert _status(client, route) == 401
    assert _status(user_client, route) == 403


def test_user_teams_belong_to_whoever_creates_them(
    user_client: TestClient, admin_client: TestClient
):
    me = user_client.get("/api/auth/me").json()["id"]
    other = admin_client.get("/api/auth/me").json()["id"]

    created = user_client.post("/api/user-teams", json={"name": "A", "user_id": other})

    assert created.status_code == 201
    assert created.json()["user_id"] == me


def test_each_user_has_their_own_draft(make_user: Callable[[UserRole], TestClient]):
    admin = make_user(UserRole.ADMIN)
    for name in ["Zergyy", "Birdring", "Lomein", "Yoshi"]:
        admin.post("/api/players", json={"name": name})
    first, second = make_user(UserRole.STANDARD), make_user(UserRole.STANDARD)
    offer = first.get("/api/draft/offer").json()
    pick = {"offer_id": offer["id"], "player_id": offer["players"][0]["id"]}

    assert second.post("/api/draft/accept", json=pick).status_code == 400
    assert first.post("/api/draft/accept", json=pick).status_code == 200
    assert len(first.get("/api/draft/team").json()["players"]) == 1
    assert second.get("/api/draft/team").json()["players"] == []


def test_public_profile_hides_steam_id_and_role(
    client: TestClient, admin_client: TestClient
):
    me = admin_client.get("/api/auth/me").json()["id"]
    assert client.get(f"/api/users/{me}").json() == {
        "id": me,
        "display_name": "Yoshi",
        "user_teams": [],
    }


def test_simultaneous_accepts_take_one_player(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # A file, so that each thread has its own connection as in the real app.
    engine = create_engine(f"sqlite:///{tmp_path / 'draft.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(steam_id="drafter")
        db.add_all([user, *(Player(name=f"P{i}") for i in range(6))])
        db.commit()
        user_id = user.id
        draft_service.get_or_create_default_team(db, user)
        offer = draft_service.create_offer(db, user_id)

    find_team = draft_service.get_or_create_default_team

    def slowly(db: Session, user: User) -> UserTeam:
        # Between checking the offer and using it up.
        time.sleep(0.2)
        return find_team(db, user)

    monkeypatch.setattr(draft_service, "get_or_create_default_team", slowly)
    start = threading.Barrier(2)

    def accept(player_id: int) -> bool:
        with Session(engine) as db:
            start.wait()
            try:
                draft_service.accept_offer(db, user_id, offer.id, player_id)
            except draft_service.DraftOfferError:
                return False
            return True

    try:
        with ThreadPoolExecutor(2) as pool:
            picks = [player.player_id for player in offer.players[:2]]
            assert sorted(pool.map(accept, picks)) == [False, True]
        with Session(engine) as db:
            assert len(db.scalars(select(UserTeamPlayer)).all()) == 1
    finally:
        draft_service.offer_store.clear()
        engine.dispose()
