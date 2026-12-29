"""Shared fixtures: an in-memory database, and clients signed in to test users."""

import os

# Before anything imports the app, which would otherwise use the dev database.
os.environ["DATABASE_URL"] = "sqlite://"

from collections.abc import Callable, Generator
from itertools import count

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from dl_fantasy.app import app
from dl_fantasy.db import enable_sqlite_foreign_keys, get_db
from dl_fantasy.models import Base, User, UserRole
from dl_fantasy.services import avatars, sessions
from dl_fantasy.services.draft_service import offer_store

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
event.listen(engine, "connect", enable_sqlite_foreign_keys)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False)

_steam_ids = count(76561197960265729)

type SignIn = Callable[[Session, UserRole], TestClient]


@pytest.fixture()
def sign_in() -> SignIn:
    """Add a user and their session to a database; return a client with its cookie."""

    def sign_in_as(db: Session, role: UserRole) -> TestClient:
        user = User(steam_id=str(next(_steam_ids)), display_name="Yoshi", role=role)
        db.add(user)
        db.commit()
        return TestClient(app, cookies={sessions.COOKIE: sessions.start(db, user)})

    return sign_in_as


@pytest.fixture()
def database() -> Generator[None]:
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db(database: None) -> Generator[Session]:
    with TestingSessionLocal() as session:
        yield session


@pytest.fixture()
def client(database: None) -> Generator[TestClient]:
    """A signed-out visitor."""

    def override_get_db() -> Generator[Session]:
        with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    offer_store.clear()
    avatars.clear()


@pytest.fixture()
def make_user(client: TestClient, sign_in: SignIn) -> Callable[[UserRole], TestClient]:
    """Add a test user and return a client signed in as them."""

    def make(role: UserRole) -> TestClient:
        with TestingSessionLocal() as session:
            return sign_in(session, role)

    return make


@pytest.fixture()
def user_client(make_user: Callable[[UserRole], TestClient]) -> TestClient:
    return make_user(UserRole.STANDARD)


@pytest.fixture()
def admin_client(make_user: Callable[[UserRole], TestClient]) -> TestClient:
    return make_user(UserRole.ADMIN)
