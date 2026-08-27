"""Require every new schedule insert to name its status and decision engine.

Revision ID: f03600000004
Revises: f03600000003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f03600000004"
down_revision: str | None = "f03600000003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Historical heuristic schedules keep their truthful provenance, while all
    # future writers must explicitly select a status and engine. The repository
    # boundary accepts only confirmed + verified_m3 with exact offer evidence.
    op.alter_column(
        "charging_schedules",
        "optimization_method",
        server_default=None,
    )
    op.alter_column(
        "charging_schedules",
        "status",
        server_default=None,
    )


def downgrade() -> None:
    op.alter_column(
        "charging_schedules",
        "status",
        server_default="proposed",
    )
    op.alter_column(
        "charging_schedules",
        "optimization_method",
        server_default="heuristic",
    )
