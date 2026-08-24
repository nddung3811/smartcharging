"""add AC 11 kW, DC 30 kW and DC 300 kW charger types

Revision ID: b3d5f7a9c1e2
Revises: f1a3c5e7b9d2
Create Date: 2026-08-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3d5f7a9c1e2"
down_revision: str | None = "f1a3c5e7b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


CHARGER_TYPES = (
    (
        "00000000-0000-4000-8000-000000000204",
        "VF_AC_11_2",
        "Sạc chậm AC 11 kW",
        "ac",
        11,
        2,
        "type_2",
    ),
    (
        "00000000-0000-4000-8000-000000000205",
        "VF_DC_30_2",
        "Sạc nhanh DC 30 kW",
        "dc",
        30,
        2,
        "ccs2",
    ),
    (
        "00000000-0000-4000-8000-000000000206",
        "VF_DC_300_1",
        "Sạc Supercharger 300 kW",
        "dc",
        300,
        1,
        "ccs2",
    ),
)


def upgrade() -> None:
    statement = sa.text(
        """
        INSERT INTO charger_types
          (id, code, display_name, charging_mode, rated_power_kw,
           connector_count, connector_type, connector_max_power_kw,
           power_sharing_policy, source, specification_version, status)
        VALUES
          (CAST(:id AS uuid), :code, :display_name,
           CAST(:charging_mode AS charging_mode),
           CAST(:power AS numeric), :connector_count,
           CAST(:connector_type AS connector_type),
           CAST(:power AS numeric), CAST(:policy AS jsonb), :source, 1, 'published')
        ON CONFLICT (code, specification_version) DO NOTHING
        """
    )
    for type_id, code, name, mode, power, count, connector_type in CHARGER_TYPES:
        op.execute(
            statement.bindparams(
                id=type_id,
                code=code,
                display_name=name,
                charging_mode=mode,
                power=power,
                connector_count=count,
                connector_type=connector_type,
                policy=(
                    '{"strategy":"independent_per_connector",'
                    '"aggregate_limit_is_sum_of_connectors":true}'
                ),
                source="20-8 update.md",
            )
        )


def downgrade() -> None:
    codes = [item[1] for item in CHARGER_TYPES]
    op.execute(
        sa.text(
            "DELETE FROM charger_types "
            "WHERE code IN (:ac_code, :dc_code, :super_code) "
            "AND specification_version = 1"
        ).bindparams(
            ac_code=codes[0],
            dc_code=codes[1],
            super_code=codes[2],
        )
    )
