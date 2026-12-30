"""Bring four columns in line with the models.

They could not be changed while tables were only ever created, never altered:

- Tournament names were limited to 32 characters and regions to 3, too few for APAC.
- Every match has a net worth for each player.
- Only weekly Night Shifts have a number. Other events stored ``-tournament_id``.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Written out because Alembic can't read the foreign key to tournaments in databases
# where that column was added later. Rebuilding the table from this repairs it.
matches = sa.Table(
    "matches",
    sa.MetaData(),
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("valve_match_id", sa.BigInteger(), unique=True),
    sa.Column("date_played", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "team1_id",
        sa.Integer(),
        sa.ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    sa.Column(
        "team2_id",
        sa.Integer(),
        sa.ForeignKey("teams.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    sa.Column(
        "tournament_id",
        sa.Integer(),
        sa.ForeignKey("tournaments.id", ondelete="SET NULL"),
    ),
    sa.CheckConstraint("team1_id != team2_id", name="ck_matches_team1_ne_team2"),
)


def upgrade() -> None:
    with op.batch_alter_table("tournaments") as table:
        table.alter_column("name", type_=sa.String(128), existing_nullable=False)
        table.alter_column("region", type_=sa.String(4), existing_nullable=True)
    # Other databases never had that problem, and can't replace a table in use.
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("matches", copy_from=matches, recreate="always"):
            pass
    with op.batch_alter_table("player_match_stats") as table:
        table.alter_column("net_worth", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("tournament_events") as table:
        table.alter_column("series_number", existing_type=sa.Integer(), nullable=True)
    op.execute(
        "UPDATE tournament_events SET series_number = NULL WHERE series_number < 0"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE tournament_events SET series_number = -tournament_id "
        "WHERE series_number IS NULL"
    )
    with op.batch_alter_table("tournament_events") as table:
        table.alter_column("series_number", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("player_match_stats") as table:
        table.alter_column("net_worth", existing_type=sa.Integer(), nullable=True)
    with op.batch_alter_table("tournaments") as table:
        table.alter_column("region", type_=sa.String(3), existing_nullable=True)
        table.alter_column("name", type_=sa.String(32), existing_nullable=False)
