"""Shared fixtures: an empty database, and clients signed in to test users.

The databases are SQLite, or PostgreSQL when TEST_DATABASE_URL names a server (see the
README).
"""

import os

# Before anything imports the app, which would otherwise use the dev database.
os.environ["DATABASE_URL"] = "sqlite://"

from collections.abc import Callable, Generator
from contextlib import contextmanager
from itertools import count
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from dl_fantasy.app import app
from dl_fantasy.db import enable_sqlite_foreign_keys, get_db
from dl_fantasy.models import Base, User, UserRole
from dl_fantasy.routers import demo
from dl_fantasy.services import avatars, sessions

# Tests make their own databases on this server and drop them again.
SERVER = os.getenv("TEST_DATABASE_URL")


def _admin(statement: str) -> None:
    assert SERVER is not None
    engine = create_engine(SERVER, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(statement))
    engine.dispose()


@contextmanager
def new_database(folder: Path) -> Generator[URL]:
    """An empty database that several connections can use at once."""
    name = f"test_{uuid4().hex}"
    if SERVER is None:
        yield make_url(f"sqlite:///{folder / name}.db")
        return
    _admin(f"CREATE DATABASE {name}")
    try:
        yield make_url(SERVER).set(database=name)
    finally:
        _admin(f"DROP DATABASE {name} WITH (FORCE)")


@contextmanager
def shared_engine(folder: Path) -> Generator[Engine]:
    """For tests that take turns: in memory on SQLite, which is faster."""
    if SERVER is None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        event.listen(engine, "connect", enable_sqlite_foreign_keys)
        yield engine
        engine.dispose()
        return
    with new_database(folder) as url:
        engine = create_engine(url)
        yield engine
        engine.dispose()


# The `engine` fixture says which database it is for.
TestingSessionLocal = sessionmaker(autoflush=False)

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


@pytest.fixture(scope="session")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Generator[Engine]:
    with shared_engine(tmp_path_factory.mktemp("database")) as engine:
        TestingSessionLocal.configure(bind=engine)
        yield engine


@pytest.fixture()
def empty_database(tmp_path: Path) -> Generator[URL]:
    """Without any tables."""
    with new_database(tmp_path) as url:
        yield url


@pytest.fixture()
def own_engine(empty_database: URL) -> Generator[Engine]:
    """Its own database, where each session has its own connection as in the real app."""
    engine = create_engine(empty_database)
    event.listen(engine, "connect", enable_sqlite_foreign_keys)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def database(engine: Engine) -> Generator[None]:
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
    avatars.clear()
    demo.rate_limit.reset()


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
