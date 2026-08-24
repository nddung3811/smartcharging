"""persist one-time notification popup delivery

Revision ID: f03600000002
Revises: f03600000001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f03600000002"
down_revision: str | Sequence[str] | None = "f03600000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("popup_shown_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Existing notifications may already have appeared under the former
    # browser-session mechanism. Do not replay the entire backlog after deploy.
    op.execute(
        sa.text(
            "UPDATE notifications SET popup_shown_at = created_at "
            "WHERE popup_shown_at IS NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("notifications", "popup_shown_at")
