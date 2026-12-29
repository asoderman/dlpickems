import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Self
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from dl_fantasy.db import add_missing_columns
from dl_fantasy.db import engine as app_engine
from dl_fantasy.models import Base, User, UserRole, UserSession, UserTeam
from dl_fantasy.services import draft_service, sessions, steam_auth, steam_ids

STEAM_ID = 76561198000000001
OPENID = "http://specs.openid.net/auth/2.0"


class FakeSteam:
    """Stands in for ``httpx2.Client``; records what Steam was asked."""

    def __init__(self) -> None:
        self.body = f"ns:{OPENID}\nis_valid:true\n"
        self.down = False
        self.asked: list[dict[str, str]] = []

    def __call__(self, **_kwargs: object) -> FakeSteam:
        return self

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        pass

    def post(self, url: str, data: dict[str, str]) -> httpx2.Response:
        request = httpx2.Request("POST", url)
        if self.down:
            raise httpx2.ConnectError("down", request=request)
        self.asked.append(data)
        return httpx2.Response(200, text=self.body, request=request)


@pytest.fixture(autouse=True)
def steam(monkeypatch: pytest.MonkeyPatch) -> FakeSteam:
    fake = FakeSteam()
    monkeypatch.setattr(steam_auth.httpx2, "Client", fake)
    monkeypatch.setattr(steam_ids, "fetch_display_name", lambda _id: "Gaben")
    steam_auth._used_nonces.clear()
    return fake


def _steam_response(client: TestClient) -> dict[str, str]:
    """Start signing in, and return the parameters Steam would send back."""
    login = client.get("/api/auth/login?here=true", follow_redirects=False)
    url = urlsplit(login.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == steam_auth.STEAM_OPENID_URL
    return_to = parse_qs(url.query)["openid.return_to"][0]
    claimed_id = f"https://steamcommunity.com/openid/id/{STEAM_ID}"
    return dict(parse_qsl(urlsplit(return_to).query)) | {
        "openid.ns": OPENID,
        "openid.mode": "id_res",
        "openid.op_endpoint": steam_auth.STEAM_OPENID_URL,
        "openid.claimed_id": claimed_id,
        "openid.identity": claimed_id,
        "openid.return_to": return_to,
        "openid.response_nonce": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}abc",
        "openid.assoc_handle": "1234567890",
        "openid.signed": "signed,op_endpoint,claimed_id,identity,return_to,"
        "response_nonce,assoc_handle",
        "openid.sig": "c2ln",
    }


def _finish(client: TestClient, params: dict[str, str]) -> str:
    response = client.get("/api/auth/callback", params=params, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"]


def test_sign_in_and_out(client: TestClient, db: Session, steam: FakeSteam):
    assert client.get("/api/auth/me").json() is None

    assert _finish(client, _steam_response(client)) == "/"

    assert steam.asked[0]["openid.mode"] == "check_authentication"
    me = client.get("/api/auth/me").json()
    assert me == {"id": 1, "display_name": "Gaben", "is_admin": False}
    assert db.scalars(select(User.steam_id)).all() == [str(STEAM_ID)]
    token = client.cookies[sessions.COOKIE]
    assert token not in db.scalars(select(UserSession.token_hash)).all()

    assert client.post("/api/auth/logout").status_code == 204
    # The session is gone, not just the cookie.
    client.cookies.set(sessions.COOKIE, token)
    assert client.get("/api/auth/me").json() is None


def test_sign_in_starts_on_the_address_steam_returns_to(client: TestClient):
    response = client.get(
        "http://127.0.0.1:8000/api/auth/login", follow_redirects=False
    )
    assert response.headers["location"] == (
        f"{steam_auth.PUBLIC_URL}/api/auth/login?here=true"
    )
    assert "set-cookie" not in response.headers


def test_signing_in_again_uses_the_same_account(client: TestClient, db: Session):
    for nonce in ("a", "b"):
        params = _steam_response(client)
        params["openid.response_nonce"] += nonce
        assert _finish(client, params) == "/"
    assert len(db.scalars(select(User)).all()) == 1
    assert len(db.scalars(select(UserSession)).all()) == 1


def test_session_cookie_is_protected(client: TestClient):
    response = client.get(
        "/api/auth/callback", params=_steam_response(client), follow_redirects=False
    )
    cookie = next(
        c
        for c in response.headers.get_list("set-cookie")
        if c.startswith(sessions.COOKIE)
    ).lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


@pytest.mark.parametrize(
    "changes",
    [
        {"openid.mode": "cancel"},
        {"openid.ns": "http://openid.net/signon/1.1"},
        {"openid.op_endpoint": "https://evil.example/openid/login"},
        {"openid.return_to": "https://evil.example/api/auth/callback"},
        {"openid.signed": "signed,op_endpoint,return_to,response_nonce,assoc_handle"},
        {"openid.claimed_id": "https://steamcommunity.com/openid/id/76561198000000002"},
        {
            "openid.claimed_id": f"https://evil.example/openid/id/{STEAM_ID}",
            "openid.identity": f"https://evil.example/openid/id/{STEAM_ID}",
        },
        {"openid.response_nonce": "2020-01-01T00:00:00Zabc"},
        {"openid.response_nonce": "nonsense"},
        {"state": "someone-elses"},
    ],
)
def test_forged_responses_are_rejected(
    client: TestClient, db: Session, changes: dict[str, str]
):
    assert _finish(client, _steam_response(client) | changes) == "/?sign-in=failed"
    assert client.get("/api/auth/me").json() is None
    assert db.scalars(select(User)).all() == []


def test_steam_has_to_confirm(client: TestClient, steam: FakeSteam):
    steam.body = f"ns:{OPENID}\nis_valid:false\n"
    assert _finish(client, _steam_response(client)) == "/?sign-in=failed"
    assert client.get("/api/auth/me").json() is None


def test_steam_being_down(client: TestClient, steam: FakeSteam):
    steam.down = True
    assert _finish(client, _steam_response(client)) == "/?sign-in=unavailable"
    assert client.get("/api/auth/me").json() is None


def test_response_works_once(client: TestClient):
    params = _steam_response(client)
    cookie = f"dl_fantasy_sign_in_{params['state'][:16]}"
    state = client.cookies[cookie]
    assert _finish(client, params) == "/"
    client.cookies.clear()
    # Even with the state cookie put back.
    client.cookies.set(cookie, state)
    assert _finish(client, params) == "/?sign-in=failed"


def test_signing_in_from_two_tabs(client: TestClient):
    first, second = _steam_response(client), _steam_response(client)
    second["openid.response_nonce"] += "2"
    assert _finish(client, first) == "/"
    assert _finish(client, second) == "/"


def test_failed_attempt_leaves_the_others_alone(client: TestClient):
    first, second = _steam_response(client), _steam_response(client)
    assert _finish(client, first | {"openid.mode": "cancel"}) == "/?sign-in=failed"
    assert _finish(client, second) == "/"


def test_state_must_match_in_full(client: TestClient):
    params = _steam_response(client)
    # Finds the cookie, which is named after the first characters only.
    forged = params | {"state": params["state"][:16] + "0" * 48}
    assert _finish(client, forged) == "/?sign-in=failed"


def test_response_needs_the_browser_that_asked(client: TestClient):
    params = _steam_response(client)
    client.cookies.clear()
    assert _finish(client, params) == "/?sign-in=failed"


def test_expired_session(client: TestClient, db: Session):
    _finish(client, _steam_response(client))
    session = db.scalars(select(UserSession)).one()
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/auth/me").json() is None


# --- Admins ---


def test_admin_added_before_signing_in(client: TestClient, admin_client: TestClient):
    url = f"https://steamcommunity.com/profiles/{STEAM_ID}/"
    added = admin_client.post("/api/admins", json={"steam": url})
    assert added.status_code == 200
    assert added.json()["steam_id"] == str(STEAM_ID)
    assert added.json()["role"] == "admin"

    _finish(client, _steam_response(client))
    assert client.get("/api/auth/me").json()["is_admin"]
    assert len(client.get("/api/admins").json()) == 2


def test_removing_an_admin_applies_at_once(
    make_user: Callable[[UserRole], TestClient], db: Session
):
    first, second = make_user(UserRole.ADMIN), make_user(UserRole.ADMIN)
    ids = [admin["id"] for admin in first.get("/api/admins").json()]

    assert first.delete(f"/api/admins/{ids[1]}").status_code == 204
    assert second.get("/api/admins").status_code == 403
    # They are still signed in, with their account.
    assert second.get("/api/auth/me").json()["id"] == ids[1]

    last = first.delete(f"/api/admins/{ids[0]}")
    assert last.status_code == 409
    assert first.delete(f"/api/admins/{ids[1]}").status_code == 404
    assert db.get_one(User, ids[0]).role == UserRole.ADMIN


def test_full_steam_id_is_accepted():
    assert steam_ids.parse_steam_id(f" {STEAM_ID} ") == STEAM_ID


@pytest.mark.parametrize(
    "entry", ["0", "765611980", "39734273", "draft_user", "1" * 17, " "]
)
def test_bad_steam_ids(admin_client: TestClient, entry: str):
    assert admin_client.post("/api/admins", json={"steam": entry}).status_code == 422


# --- Database ---


def test_tests_do_not_use_the_dev_database():
    assert app_engine.url.database in (None, "", ":memory:")


def test_older_database_is_upgraded_in_place(tmp_path: Path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.executescript("""
            CREATE TABLE users (
                id INTEGER NOT NULL, username VARCHAR(32) NOT NULL,
                role VARCHAR(8) NOT NULL, PRIMARY KEY (id), UNIQUE (username)
            );
            CREATE TABLE user_teams (
                id INTEGER NOT NULL, name VARCHAR(32) NOT NULL,
                user_id INTEGER NOT NULL, PRIMARY KEY (id), UNIQUE (user_id, name),
                FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
            );
            INSERT INTO users VALUES (1, 'draft_user', 'standard');
            INSERT INTO user_teams VALUES (1, 'My Team', 1);
        """)
    old.close()
    engine = create_engine(f"sqlite:///{path}")
    for _ in range(2):
        Base.metadata.create_all(engine)
        add_missing_columns(engine)

    with engine.connect() as connection:
        users = connection.execute(
            text("SELECT id, steam_id, role, display_name FROM users")
        )
        assert users.all() == [(1, "draft_user", "standard", None)]
        teams = connection.execute(text("SELECT * FROM user_teams"))
        assert teams.all() == [(1, "My Team", 1)]
    with Session(engine) as db:
        db.add(User(steam_id=str(STEAM_ID)))
        db.commit()
    engine.dispose()


def test_first_requests_can_race_to_create_the_team(
    db: Session, monkeypatch: pytest.MonkeyPatch
):
    user = User(steam_id=str(STEAM_ID))
    db.add(user)
    db.flush()
    db.add(UserTeam(name="My Team", user_id=user.id))
    db.commit()
    find = draft_service._default_team
    answers = iter([lambda *_args: None, find])
    monkeypatch.setattr(
        draft_service, "_default_team", lambda *args: next(answers)(*args)
    )

    assert draft_service.get_or_create_default_team(db, user).name == "My Team"
    assert len(db.scalars(select(UserTeam)).all()) == 1
