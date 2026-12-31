"""Sets of items, one of which is active."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from dl_fantasy.models import (
    Item,
    ItemSet,
    MatchParticipant,
    PlayerMatchStats,
    ScoringScheme,
    Stat,
)
from dl_fantasy.services import item_sets, scoring

URL = "/api/item-sets"


def _item(name: str, price: int = 800, points: float = 1.0) -> dict[str, Any]:
    return {
        "name": name,
        "description": "",
        "icon": None,
        "price": price,
        "effects": [{"stat": "denies", "multiplier": 1.0, "add_points": points}],
    }


def _names(client: TestClient, url: str = "/api/items") -> list[str]:
    return [item["name"] for item in client.get(url).json()]


@pytest.fixture()
def first(admin_client: TestClient) -> int:
    """The active set, with one item."""
    assert admin_client.post("/api/items", json=_item("Glass")).status_code == 201
    (row,) = admin_client.get(URL).json()
    assert (row["name"], row["is_active"], row["size"]) == ("Default", True, 1)
    return row["id"]


def test_switching_between_sets(admin_client: TestClient, first: int):
    # Another set can have an item with the same name.
    items = [_item("Glass", price=1600), _item("New")]
    created = admin_client.post(URL, json={"name": "Second", "items": items})
    assert created.status_code == 201
    second = created.json()["id"]
    assert not created.json()["is_active"]
    assert _names(admin_client) == ["Glass"]
    assert _names(admin_client, f"{URL}/{second}/items") == ["Glass", "New"]

    assert admin_client.post(f"{URL}/{second}/activate").json()["is_active"]

    assert _names(admin_client) == ["Glass", "New"]
    active = {row["id"]: row["is_active"] for row in admin_client.get(URL).json()}
    assert active == {first: False, second: True}

    assert admin_client.delete(f"{URL}/{second}").status_code == 409
    assert admin_client.delete(f"{URL}/{first}").status_code == 204
    assert [row["id"] for row in admin_client.get(URL).json()] == [second]


def test_items_can_be_added_to_a_set_that_is_not_active(
    admin_client: TestClient, first: int
):
    second = admin_client.post(URL, json={"name": "Second"}).json()["id"]
    # Nobody would be offered any items.
    assert admin_client.post(f"{URL}/{second}/activate").status_code == 409

    item = _item("Glass") | {"item_set_id": second}
    assert admin_client.post("/api/items", json=item).status_code == 201
    assert admin_client.post("/api/items", json=item).status_code == 409
    other = admin_client.post("/api/items", json=item | {"name": "Other"}).json()["id"]
    renamed = admin_client.patch(f"/api/items/{other}", json={"name": "Glass"})
    assert renamed.status_code == 409
    assert admin_client.post(f"{URL}/{second}/activate").status_code == 200


def test_set_names_are_unique(admin_client: TestClient, first: int):
    assert admin_client.post(URL, json={"name": "Default"}).status_code == 409
    second = admin_client.post(URL, json={"name": "Second"}).json()["id"]
    url = f"{URL}/{second}"
    assert admin_client.patch(url, json={"name": "Default"}).status_code == 409
    assert admin_client.patch(url, json={"name": "Fun"}).json()["name"] == "Fun"


@pytest.mark.parametrize(
    "items",
    [
        [_item("New"), _item("New")],
        [_item("New"), _item("Bad price", price=5)],
        [{"name": "No effects or price"}],
    ],
)
def test_bad_sets_are_refused(
    admin_client: TestClient, first: int, items: list[dict[str, Any]]
):
    response = admin_client.post(URL, json={"name": "Second", "items": items})
    assert response.status_code == 422
    assert len(admin_client.get(URL).json()) == 1


def test_items_can_score_every_stat(admin_client: TestClient, db: Session):
    """Also those that are worth nothing in the scheme."""
    effects = [{"stat": s, "multiplier": 1, "add_points": 1} for s in Stat]
    response = admin_client.post(
        URL, json={"name": "Set", "items": [_item("All") | {"effects": effects}]}
    )
    assert response.status_code == 201
    item = db.query(Item).one()
    raw = {stat.value: 1000 if stat in scoring.HEAVY_STATS else 1 for stat in Stat}
    points = scoring.per_stat_points(
        raw, ScoringScheme(name="Empty", points={}), scoring.resolve_modifiers([item])
    )
    assert points == {stat.value: 1.0 for stat in Stat}


def test_every_stat_has_columns():
    for model in (PlayerMatchStats, MatchParticipant):
        for attribute in scoring.STAT_ATTRIBUTE.values():
            assert attribute in model.__table__.columns


def test_deleting_a_set_checks_what_is_active_after_waiting(
    admin_client: TestClient,
    db: Session,
    first: int,
    monkeypatch: pytest.MonkeyPatch,
):
    """Someone else can make it active while this request waits for the lock."""
    other = admin_client.post("/api/item-sets", json={"name": "Two"}).json()["id"]
    lock = item_sets.lock

    def lock_after_someone_else(session: Session) -> None:
        item_sets.activate(session, session.get_one(ItemSet, other))
        session.commit()
        lock(session)

    monkeypatch.setattr(item_sets, "lock", lock_after_someone_else)

    assert admin_client.delete(f"/api/item-sets/{other}").status_code == 409
    assert db.scalars(select(ItemSet.id).where(ItemSet.is_active)).all() == [other]


def test_a_set_is_activated_when_none_is(db: Session, first: int):
    db.execute(update(ItemSet).values(is_active=False))
    db.commit()
    assert item_sets.ensure_active(db).id == first
