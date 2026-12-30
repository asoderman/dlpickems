"""Runs the migrations, for ``alembic`` and for ``dl_fantasy.db.upgrade``."""

from alembic import context
from sqlalchemy import Connection, create_engine, event

from dl_fantasy.db import DATABASE_URL
from dl_fantasy.models import Base

if context.is_offline_mode():
    raise SystemExit("Writing migrations as SQL (--sql) is not supported")

# Its own engine, because the app's turns foreign keys on.
engine = create_engine(context.config.attributes.get("database_url", DATABASE_URL))
is_sqlite = engine.dialect.name == "sqlite"

if is_sqlite:

    @event.listens_for(engine, "connect")
    def keep_rows(dbapi_connection, _connection_record) -> None:
        """Let tables be rebuilt without losing the rows that refer to them.

        SQLite can't alter a column, so Alembic copies the table and drops the old
        one. With foreign keys on, that also deletes every row referring to it.
        """
        # Otherwise Python commits before every change to a table, and a migration
        # that fails halfway stays half applied.
        dbapi_connection.isolation_level = None
        dbapi_connection.execute("PRAGMA foreign_keys=OFF")

    @event.listens_for(engine, "begin")
    def begin(connection: Connection) -> None:
        connection.exec_driver_sql("BEGIN")


with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        transactional_ddl=True,
    )
    with context.begin_transaction():
        context.run_migrations()
        if is_sqlite:
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
            if broken:
                raise RuntimeError(f"Rows refer to something missing: {broken[:5]}")
engine.dispose()
