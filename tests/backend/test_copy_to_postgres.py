"""Moving a SQLite database to PostgreSQL. Needs TEST_DATABASE_URL (see the README)."""

import importlib.util
from collections.abc import Generator
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from dl_fantasy.db import upgrade
from dl_fantasy.models import (
    Item,
    ItemSet,
    Player,
    StandIn,
    Team,
    TeamLogo,
    User,
    UserRole,
    UserSession,
    UserTeam,
    Week,
)
from dl_fantasy.services import seed

NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)


@pytest.fixture()
def script() -> ModuleType:
    path = Path(__file__).parents[2] / "scripts" / "copy_to_postgres.py"
    spec = importlib.util.spec_from_file_location("copy_to_postgres", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def source(tmp_path: Path) -> Generator[Engine]:
    url = f"sqlite:///{tmp_path / 'dev.db'}"
    upgrade(url)
    engine = create_engine(url)
    with Session(engine) as db:
        logo = TeamLogo(data=b"\x89PNG\0", content_type="image/png", version="1")
        db.add(Team(id=7, name="Cloud9", logo=logo))
        db.add(ItemSet(id=4, name="Mine", is_active=True))
        db.add(Player(id=9, name="Zeno", team_id=7))
        db.flush()
        db.add(StandIn(id=6, team_id=7, absent_id=9, starts_at=NOW))
        db.add(Item(id=3, item_set_id=4, name="Edited", description="", price=1600))
        user = User(id=5, steam_id="1", role=UserRole.ADMIN)
        week = Week(id=2, starts_on=date(2026, 12, 7), budget=1, scored_at=NOW)
        db.add_all([user, week])
        db.flush()
        db.add(UserTeam(name="Test", user_id=5, week_id=2, souls=0))
        db.add(UserSession(token_hash="x", user_id=5, expires_at=NOW))
        db.commit()
    yield engine
    engine.dispose()


@pytest.fixture()
def target(empty_database: URL) -> Generator[Engine]:
    if empty_database.get_backend_name() != "postgresql":
        pytest.skip("Set TEST_DATABASE_URL to run this")
    upgrade(empty_database.render_as_string(hide_password=False))
    engine = create_engine(empty_database)
    yield engine
    engine.dispose()


def test_copy(script: ModuleType, source: Engine, target: Engine):
    with Session(target) as db:
        seed.seed_default_scoring(db)  # as if the app had started already

    with source.connect() as old, target.begin() as new:
        script.copy(old, new)

    with Session(target) as db:
        logo = db.get_one(Team, 7).logo
        assert logo is not None and logo.data == b"\x89PNG\0"
        assert [item.name for item in db.scalars(select(Item))] == ["Edited"]
        assert db.get_one(User, 5).role is UserRole.ADMIN
        assert db.get_one(Week, 2).scored_at == NOW
        entry = db.get_one(StandIn, 6)
        assert (entry.absent_id, entry.starts_at, entry.ends_at) == (9, NOW, None)
        for left in (UserTeam, UserSession):
            assert db.scalar(select(func.count()).select_from(left)) == 0
        # New rows don't get an id that is taken.
        db.add(team := Team(name="YFP"))
        db.commit()
        assert team.id == 8


def test_a_database_in_use_is_left_alone(
    script: ModuleType, source: Engine, target: Engine
):
    with Session(target) as db:
        db.add(User(steam_id="2"))
        db.commit()
    with (
        source.connect() as old,
        target.connect() as new,
        pytest.raises(script.CopyError),
    ):
        script.copy(old, new)
    with Session(target) as db:
        assert db.scalars(select(User.steam_id)).all() == ["2"]
