import os
from collections.abc import Generator
from pathlib import Path
from sqlite3 import Connection as SQLiteConnection

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dl_fantasy.db")

# `check_same_thread` is SQLite-only; pass it only for SQLite drivers so that
# pointing DATABASE_URL at PostgreSQL doesn't break connection setup.
url = make_url(DATABASE_URL)
connect_args = (
    {"check_same_thread": False} if url.drivername.startswith("sqlite") else {}
)
# The check replaces connections that broke because the database was restarted.
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)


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


def upgrade(database_url: str = DATABASE_URL, revision: str = "head") -> None:
    """Create the tables, or bring an older database up to date (see migrations/)."""
    config = Config(toml_file=PYPROJECT)
    config.attributes["database_url"] = database_url
    command.upgrade(config, revision)


def get_db() -> Generator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
