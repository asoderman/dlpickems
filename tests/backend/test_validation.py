"""Input that no form sends, but anyone can: it is refused, not a server error."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from dl_fantasy.app import app
from dl_fantasy.middleware import MAX_BODY_BYTES
from dl_fantasy.routers import demo

HUGE = 10**25


def _integers(
    schema: dict[str, Any], where: str
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every integer in a JSON schema, with its path."""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = app.openapi()["components"]["schemas"][name]
    if schema.get("type") == "integer":
        yield where, schema
    for option in schema.get("anyOf", []):
        yield from _integers(option, where)
    for name, field in schema.get("properties", {}).items():
        yield from _integers(field, f"{where}.{name}")
    for key in ("items", "additionalProperties"):
        if isinstance(schema.get(key), dict):
            yield from _integers(schema[key], f"{where}[]")


def _inputs() -> Iterator[tuple[str, dict[str, Any]]]:
    """The schema of every parameter and request body."""
    for path, methods in app.openapi()["paths"].items():
        for method, route in methods.items():
            where = f"{method.upper()} {path}"
            for parameter in route.get("parameters", []):
                yield f"{where} {parameter['name']}", parameter["schema"]
            for content in route.get("requestBody", {}).get("content", {}).values():
                yield f"{where} body", content["schema"]


def test_every_integer_that_can_be_sent_has_a_limit():
    """The database raises an error for a number that doesn't fit in its column."""
    found = [pair for where, schema in _inputs() for pair in _integers(schema, where)]
    assert len(found) > 50
    assert [where for where, schema in found if "maximum" not in schema] == []


@pytest.mark.parametrize("path", ["players", "teams", "user-teams", "matches"])
def test_huge_ids_are_refused(client: TestClient, path: str):
    assert client.get(f"/api/{path}/{HUGE}").status_code == 422


def test_huge_ids_in_the_demo_are_refused(client: TestClient):
    for action in ("offer", "fill"):
        response = client.post(f"/api/demo/{action}", json={"player_ids": [HUGE]})
        assert response.status_code == 422


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e300"])
def test_item_effects_are_ordinary_numbers(admin_client: TestClient, value: str):
    effect = f'{{"stat": "kills", "multiplier": {value}, "add_points": 0}}'
    response = admin_client.post(
        "/api/items",
        content=f'{{"name": "Glass Cannon", "effects": [{effect}]}}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert admin_client.get("/api/items").json() == []


def test_items_have_one_effect_per_stat(admin_client: TestClient):
    effect = {"stat": "kills", "multiplier": 1.1, "add_points": 0}
    item = {"name": "Glass Cannon", "effects": [effect, effect]}
    response = admin_client.post("/api/items", json=item)
    assert response.status_code == 422
    assert "one effect per stat" in response.json()["detail"][0]["msg"]


def test_item_descriptions_fit_their_column(admin_client: TestClient):
    item = {"name": "Glass Cannon", "description": "x" * 256}
    assert admin_client.post("/api/items", json=item).status_code == 422


def test_errors_do_not_repeat_the_input(client: TestClient):
    response = client.post("/api/demo/score", json={"players": "x" * 100_000})
    assert response.status_code == 422
    assert len(response.content) < 500
    assert response.json()["detail"][0]["loc"] == ["body", "players"]


def test_a_year_that_cannot_change_time_zone_is_refused(admin_client: TestClient):
    created = admin_client.post("/api/players", json={"name": "Zeno"}).json()
    response = admin_client.patch(
        f"/api/players/{created['id']}", json={"team_since": "0001-01-01T00:00+14:00"}
    )
    assert response.status_code == 422


def test_a_body_that_is_too_large_is_refused(client: TestClient):
    response = client.post("/api/demo/offer", content=b" " * (MAX_BODY_BYTES + 1))
    assert response.status_code == 413
    assert response.json() == {"detail": "The request is too large"}


def test_a_large_body_is_refused_before_it_has_all_arrived(client: TestClient):
    sent = 0

    def body() -> Iterator[bytes]:
        nonlocal sent
        while sent < 100:
            sent += 1
            yield b" " * 1024 * 1024

    # Without a length, so only counting what arrives can stop it.
    assert client.post("/api/demo/offer", content=body()).status_code == 413


def test_the_demo_limits_how_often_a_visitor_can_ask(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    clock = 0.0
    monkeypatch.setattr("dl_fantasy.routers._limits.time.monotonic", lambda: clock)
    monkeypatch.setattr(demo.rate_limit, "limit", 2)

    def ask() -> Response:
        return client.post("/api/demo/offer", json={})

    assert [ask().status_code for _ in range(2)] == [404, 404]  # nothing to try yet
    clock = 45.0
    refused = ask()
    assert (refused.status_code, refused.headers["retry-after"]) == (429, "15")
    # Only the demo is limited, and only until the minute is over.
    assert client.get("/api/players").status_code == 200
    clock = 60.0
    assert ask().status_code == 404
