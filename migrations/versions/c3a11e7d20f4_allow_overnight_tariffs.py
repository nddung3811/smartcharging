"""Allow electricity tariff windows to cross midnight.

Revision ID: c3a11e7d20f4
Revises: b91d6f8a2c10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c3a11e7d20f4"
down_revision: str | Sequence[str] | None = "b91d6f8a2c10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_electricity_tariffs_valid_tariff_window"),
        "electricity_tariffs",
        type_="check",
    )


def downgrade() -> None:
    op.create_check_constraint(
        op.f("ck_electricity_tariffs_valid_tariff_window"),
        "electricity_tariffs",
        "end_time > start_time",
    )
