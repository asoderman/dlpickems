import os
from collections.abc import Generator
from sqlite3 import Connection as SQLiteConnection

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry

from dl_fantasy.models import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dl_fantasy.db")

# `check_same_thread` is SQLite-only; pass it only for SQLite drivers so that
# pointing DATABASE_URL at PostgreSQL doesn't break connection setup.
url = make_url(DATABASE_URL)
connect_args = (
    {"check_same_thread": False} if url.drivername.startswith("sqlite") else {}
)
engine = create_engine(DATABASE_URL, connect_args=connect_args)


def enable_sqlite_foreign_keys(
    dbapi_connection: object, _connection_record: ConnectionPoolEntry | None
) -> None:
    """Enable SQLite foreign key enforcement for a new connection.

    SQLite ignores ON DELETE / ON UPDATE clauses unless `PRAGMA foreign_keys`
    is turned on for the connection. PostgreSQL enforces FKs natively, so this
    is a no-op on any non-SQLite connection.
    """
    if not isinstance(dbapi_connection, SQLiteConnection):
        return
    cursor = dbapi_connection.cursor()
    _ = cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


event.listen(engine, "connect", enable_sqlite_foreign_keys)

SessionLocal = sessionmaker(bind=engine, autoflush=False)


# TODO: Don't create tables on every app run. Replace `create_all` with real
# migrations (e.g. Alembic); we're planning to move to PostgreSQL.
def create_tables() -> None:
    Base.metadata.create_all(bind=engine)
    add_missing_columns(engine)


def add_missing_columns(bind: Engine) -> None:
    """Bring older tables up to date; ``create_all`` only adds whole tables."""
    inspector = inspect(bind)
    changes: list[str] = []
    if inspector.has_table("user_team_players"):
        columns = {c["name"] for c in inspector.get_columns("user_team_players")}
        if "price" not in columns:
            changes.append("ALTER TABLE user_team_players ADD COLUMN price INTEGER")
    if inspector.has_table("users"):
        columns = {c["name"] for c in inspector.get_columns("users")}
        if "steam_id" not in columns:
            changes.append("ALTER TABLE users RENAME COLUMN username TO steam_id")
        if "display_name" not in columns:
            changes.append("ALTER TABLE users ADD COLUMN display_name VARCHAR(64)")
    if changes:
        with bind.begin() as connection:
            for change in changes:
                connection.execute(text(change))


def get_db() -> Generator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
