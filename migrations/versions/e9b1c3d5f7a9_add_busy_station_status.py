"""Add the operator-controlled busy station status.

Revision ID: e9b1c3d5f7a9
Revises: d7f9a1c3e5b6
"""

from alembic import op

revision: str = "e9b1c3d5f7a9"
down_revision: str | None = "d7f9a1c3e5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL does not allow a newly added enum value to be used until the
    # transaction that added it commits. Later migrations reference `busy`, so
    # this DDL must leave Alembic's outer migration transaction explicitly.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE station_status ADD VALUE IF NOT EXISTS 'busy'")


def downgrade() -> None:
    # PostgreSQL enum values cannot be removed safely while rows may use them.
    op.execute("UPDATE charging_stations SET status = 'inactive' WHERE status = 'busy'")
