"""The migrations, on temporary databases."""

import json
from collections.abc import Generator
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from dl_fantasy.db import PYPROJECT, upgrade
from dl_fantasy.models import Base

# One row in every table that is rebuilt, and in the ones that refer to them.
OLD_ROWS = """
    INSERT INTO teams VALUES (1, 'Cloud9'), (2, 'YFP');
    INSERT INTO players VALUES (1, 'Zeno', 1, NULL);
    INSERT INTO tournaments VALUES (1, 'Night Shift', 'NA'), (2, 'Cup', 'EU');
    INSERT INTO tournament_teams VALUES (1, 1);
    INSERT INTO tournament_events VALUES
        (1, 1, 'NA', 67, '2026-12-03', '2026-12-04', NULL, NULL),
        (2, 2, 'EU', -2, '2026-12-05', '2026-12-06', NULL, NULL);
    INSERT INTO matches VALUES (1, 100, '2026-12-03', 1, 2, 1);
    INSERT INTO match_participants VALUES (1, 1, 5, 0, 1, 9, 2, 3, 4, 5, 6, 1, FALSE);
    INSERT INTO player_match_stats VALUES (1, 1, 1, 9, 2, 3, 4, 5, 6);
    INSERT INTO items VALUES (1, 'Glass', '', NULL, 800);
    INSERT INTO item_effects VALUES (1, 1, 'damage', 1.25, 0);
"""


@pytest.fixture()
def database(empty_database: URL) -> Generator[Engine]:
    engine = create_engine(empty_database)
    yield engine
    engine.dispose()


def _upgrade(engine: Engine, revision: str = "head") -> None:
    upgrade(engine.url.render_as_string(hide_password=False), revision)


def _columns(engine: Engine) -> dict[str, list[str]]:
    """Every table's columns, in a form that can be compared."""
    inspector = inspect(engine)
    return {
        table: [str(column) for column in inspector.get_columns(table)]
        for table in inspector.get_table_names()
    }


def _run(engine: Engine, script: str) -> None:
    with engine.begin() as connection:
        for statement in filter(str.strip, script.split(";")):
            connection.execute(text(statement))


def _rows(engine: Engine, query: str) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(query))]


def test_migrations_create_what_the_models_describe(database: Engine):
    """Fails when a model changed without a migration: ``alembic revision`` adds one."""
    _upgrade(database)
    _upgrade(database)  # nothing left to do

    with database.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_upgrading_keeps_every_row(database: Engine):
    """Rebuilding a table must not delete the rows that refer to it."""
    _upgrade(database, "0001")
    _run(database, OLD_ROWS)

    _upgrade(database)

    for table in ("tournament_teams", "match_participants", "player_match_stats"):
        assert _rows(database, f"SELECT count(*) FROM {table}") == [(1,)]
    assert _rows(database, "SELECT id, tournament_id FROM matches") == [(1, 1)]
    assert _rows(database, "SELECT net_worth, gun_damage FROM player_match_stats") == [
        (6, 0)
    ]
    # The items there were are the active set now.
    assert _rows(
        database,
        "SELECT items.id, items.name, item_sets.name, is_active FROM items "
        "JOIN item_sets ON item_sets.id = item_set_id",
    ) == [(1, "Glass", "Default", True)]
    assert _rows(database, "SELECT count(*) FROM item_effects") == [(1,)]
    # Only Night Shifts keep their number.
    numbers = "SELECT id, series_number FROM tournament_events ORDER BY id"
    assert _rows(database, numbers) == [(1, 67), (2, None)]


def test_going_back_drops_stats_the_old_version_does_not_know(database: Engine):
    _upgrade(database)
    _run(
        database,
        """INSERT INTO scoring_schemes (id, name, points, is_default)
        VALUES (1, 'Mine', '{"kills": 3, "denies": 0, "gun_damage": 0}', TRUE)""",
    )
    config = Config(toml_file=PYPROJECT)
    config.attributes["database_url"] = database.url.render_as_string(
        hide_password=False
    )
    command.downgrade(config, "0002")
    ((points,),) = _rows(database, "SELECT CAST(points AS TEXT) FROM scoring_schemes")
    assert json.loads(points) == {"kills": 3}


def test_a_new_database_gets_no_empty_set(database: Engine):
    """Otherwise the app would not add its items when it starts."""
    _upgrade(database)
    assert _rows(database, "SELECT count(*) FROM item_sets") == [(0,)]


def test_a_failed_migration_changes_nothing(database: Engine):
    _upgrade(database, "0001")
    _run(database, OLD_ROWS)
    _run(database, "UPDATE player_match_stats SET net_worth = NULL")
    before = _columns(database)

    with pytest.raises(IntegrityError):
        _upgrade(database)

    assert _columns(database) == before
    assert _rows(database, "SELECT version_num FROM alembic_version") == [("0001",)]
