"""Track gun, spirit and melee damage, for items to score.

Matches imported before this have zeros until an admin imports them again.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = ("match_participants", "player_match_stats")
STATS = ("gun_damage", "spirit_damage", "melee_damage")


def upgrade() -> None:
    for name in TABLES:
        with op.batch_alter_table(name) as table:
            for stat in STATS:
                table.add_column(
                    sa.Column(stat, sa.Integer(), nullable=False, server_default="0")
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
    for name in TABLES:
        with op.batch_alter_table(name) as table:
            for stat in STATS:
                table.drop_column(stat)
