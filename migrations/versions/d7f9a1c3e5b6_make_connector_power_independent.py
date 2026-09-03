"""make charger power independent per connector

Revision ID: d7f9a1c3e5b6
Revises: c5e7a9b1d3f4
Create Date: 2026-08-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7f9a1c3e5b6"
down_revision: str | None = "c5e7a9b1d3f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


INDEPENDENT_POLICY = (
    '{"strategy":"independent_per_connector",'
    '"aggregate_limit_is_sum_of_connectors":true}'
)
SHARED_POLICY = (
    '{"strategy":"dynamic_shared",'
    '"aggregate_limit_is_rated_power":true}'
)


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE charger_types
            SET power_sharing_policy = CAST(:policy AS jsonb)
            """
        ).bindparams(policy=INDEPENDENT_POLICY)
    )
    op.execute(
        """
        UPDATE chargers AS charger
        SET max_power_kw = totals.max_power_kw,
            current_power_kw = LEAST(totals.current_power_kw, totals.max_power_kw)
        FROM (
            SELECT charger_id,
                   SUM(max_power_kw) AS max_power_kw,
                   SUM(current_power_kw) AS current_power_kw
            FROM charger_connectors
            GROUP BY charger_id
        ) AS totals
        WHERE totals.charger_id = charger.id
        """
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE charger_types
            SET power_sharing_policy = CAST(:policy AS jsonb)
            """
        ).bindparams(policy=SHARED_POLICY)
    )
    op.execute(
        """
        UPDATE chargers AS charger
        SET max_power_kw = GREATEST(charger_type.rated_power_kw, charger.current_power_kw)
        FROM charger_types AS charger_type
        WHERE charger_type.id = charger.charger_type_id
        """
    )
