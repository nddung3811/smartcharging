"""Deactivate connectorless legacy station bootstrap.

Revision ID: f03600000005
Revises: f03600000004
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f03600000005"
down_revision: str | None = "f03600000004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE charging_stations AS station
        SET status = 'inactive',
            updated_at = now()
        WHERE station.code = 'LEGACY-SITE'
          AND station.status IN ('active', 'busy')
          AND station.deleted_at IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM chargers AS charger
              JOIN charger_connectors AS connector
                ON connector.charger_id = charger.id
              WHERE charger.station_id = station.id
          )
        """
    )


def downgrade() -> None:
    # The previous operational status cannot be reconstructed safely. Leaving
    # a connectorless station inactive is truthful and does not block an older
    # application revision from explicitly provisioning real equipment.
    pass
