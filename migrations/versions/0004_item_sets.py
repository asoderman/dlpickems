"""Group items into sets, one of which is active.

The items there are now become the first set.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# SQLite may not have a name for the constraint on item names. This gives it one, which
# is needed to drop it.
NAMES = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _old_unique_name() -> str:
    (constraint,) = sa.inspect(op.get_bind()).get_unique_constraints("items")
    return constraint["name"] or "uq_items_name"


def upgrade() -> None:
    op.create_table(
        "item_sets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    # A new database has no items yet; the app adds a set of them when it starts.
    op.execute(
        "INSERT INTO item_sets (name, is_active) "
        "SELECT 'Default', TRUE WHERE EXISTS (SELECT 1 FROM items)"
    )
    with op.batch_alter_table("items") as table:
        table.add_column(sa.Column("item_set_id", sa.Integer(), nullable=True))
    op.execute("UPDATE items SET item_set_id = (SELECT id FROM item_sets)")
    with op.batch_alter_table("items", naming_convention=NAMES) as table:
        table.alter_column("item_set_id", existing_type=sa.Integer(), nullable=False)
        table.drop_constraint(_old_unique_name(), type_="unique")
        table.create_unique_constraint(
            "uq_items_item_set_id_name", ["item_set_id", "name"]
        )
        table.create_foreign_key(
            "fk_items_item_set_id",
            "item_sets",
            ["item_set_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    # Names have to be unique again, so only the active set can stay.
    for table, column in (
        ("item_effects", "item_id"),
        ("user_team_player_items", "item_id"),
    ):
        op.execute(
            f"DELETE FROM {table} WHERE {column} IN (SELECT items.id FROM items "
            "JOIN item_sets ON item_sets.id = items.item_set_id "
            "WHERE NOT item_sets.is_active)"
        )
    op.execute(
        "DELETE FROM items WHERE item_set_id IN "
        "(SELECT id FROM item_sets WHERE NOT is_active)"
    )
    with op.batch_alter_table("items") as table:
        table.drop_constraint("fk_items_item_set_id", type_="foreignkey")
        table.drop_constraint("uq_items_item_set_id_name", type_="unique")
        table.drop_column("item_set_id")
        table.create_unique_constraint("items_name_key", ["name"])
    op.drop_table("item_sets")
