"""What each API route requires. A route that is missing here fails the test."""

import re

import pytest
from fastapi.testclient import TestClient

from dl_fantasy.app import app

PUBLIC = {
    "GET /api/auth/callback",
    "GET /api/auth/login",
    "GET /api/auth/me",
    "POST /api/auth/logout",
    "GET /api/health",
    "GET /api/items",
    "GET /api/matches",
    "GET /api/matches/{match_id}",
    "GET /api/players",
    "GET /api/players/{player_id}",
    "GET /api/players/{player_id}/avatar",
    "GET /api/players/{player_id}/history",
    "GET /api/players/{player_id}/matches",
    "GET /api/players/{player_id}/weeks/{starts_on}",
    "GET /api/draft/info",
    "GET /api/leaderboards",
    "POST /api/demo/fill",
    "POST /api/demo/offer",
    "POST /api/demo/score",
    "GET /api/scoring-schemes",
    "GET /api/teams",
    "GET /api/teams/details",
    "GET /api/teams/{team_id}",
    "GET /api/stand-ins",
    "GET /api/teams/{team_id}/details",
    "GET /api/teams/{team_id}/history",
    "GET /api/teams/{team_id}/logo",
    "GET /api/teams/{team_id}/matches",
    "GET /api/tournaments",
    "GET /api/user-teams/{user_team_id}",
}
SIGNED_IN = {
    "GET /api/user-teams/mine",
    "GET /api/draft",
    "POST /api/draft/accept",
    "POST /api/draft/fill",
    "POST /api/draft/reroll",
    "POST /api/draft/sell",
}
ADMIN = {
    "POST /api/stand-ins",
    "PATCH /api/stand-ins/{entry_id}",
    "DELETE /api/stand-ins/{entry_id}",
    "GET /api/stand-ins/unknown-accounts",
    "GET /api/stand-ins/unrecorded",
    "GET /api/roster-moves",
    "DELETE /api/roster-moves/{move_id}",
    "GET /api/admins",
    "POST /api/admins",
    "DELETE /api/admins/{user_id}",
    "GET /api/draft/settings",
    "PATCH /api/draft/settings",
    "GET /api/weeks",
    "POST /api/weeks/{starts_on}/score",
    "POST /api/items",
    "GET /api/item-sets",
    "POST /api/item-sets",
    "PATCH /api/item-sets/{set_id}",
    "DELETE /api/item-sets/{set_id}",
    "GET /api/item-sets/{set_id}/items",
    "POST /api/item-sets/{set_id}/activate",
    "PATCH /api/items/{item_id}",
    "DELETE /api/items/{item_id}",
    "POST /api/matches/import",
    "POST /api/matches/reimport",
    "PUT /api/matches/{match_id}/participants/{account_id}",
    "PUT /api/matches/{match_id}/tournament",
    "DELETE /api/matches/{match_id}",
    "POST /api/players",
    "PATCH /api/players/{player_id}",
    "DELETE /api/players/{player_id}",
    "GET /api/players/{player_id}/accounts",
    "POST /api/players/{player_id}/accounts",
    "DELETE /api/players/{player_id}/accounts/{account_id}",
    "GET /api/drafts",
    "DELETE /api/drafts/{draft_id}",
    "POST /api/drafts/{draft_id}/souls",
    "DELETE /api/drafts/{draft_id}/players/{slot_id}",
    "POST /api/scores/test",
    "GET /api/scores/balance",
    "POST /api/scoring-schemes",
    "PATCH /api/scoring-schemes/{scheme_id}",
    "DELETE /api/scoring-schemes/{scheme_id}",
    "POST /api/teams",
    "PATCH /api/teams/{team_id}",
    "PATCH /api/teams/{team_id}/details",
    "DELETE /api/teams/{team_id}",
    "PUT /api/teams/{team_id}/logo",
    "DELETE /api/teams/{team_id}/logo",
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
