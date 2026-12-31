"""Track more of what players do in a match, for items to score.

Matches imported before this have zeros until an admin imports them again.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("match_participants", "player_match_stats")
STATS = (
    "objective_damage",
    "jungle_damage",
    "denies",
    "melee_kills",
    "ability_kills",
    "healing_prevented",
    "barrier",
    "damage_mitigated",
)


def upgrade() -> None:
    for name in TABLES:
        with op.batch_alter_table(name) as table:
            for stat in STATS:
                table.add_column(
                    sa.Column(stat, sa.Integer(), nullable=False, server_default="0")
                )
    with op.batch_alter_table("item_effects") as table:
        table.alter_column(
            "stat",
            existing_type=sa.String(9),
            type_=sa.String(17),
            existing_nullable=False,
        )


def downgrade() -> None:
    effects = sa.table("item_effects", sa.column("stat", sa.String))
    op.execute(effects.delete().where(effects.c.stat.in_(STATS)))
    # The version before this can't read schemes with stats it doesn't know.
    schemes = sa.table(
        "scoring_schemes", sa.column("id", sa.Integer), sa.column("points", sa.JSON)
    )
    connection = op.get_bind()
    for id_, points in connection.execute(sa.select(schemes)).all():
        kept = {stat: value for stat, value in points.items() if stat not in STATS}
        connection.execute(
            schemes.update().where(schemes.c.id == id_).values(points=kept)
        )
    with op.batch_alter_table("item_effects") as table:
        table.alter_column(
            "stat",
            existing_type=sa.String(17),
            type_=sa.String(9),
            existing_nullable=False,
        )
    for name in TABLES:
        with op.batch_alter_table(name) as table:
            for stat in STATS:
                table.drop_column(stat)
