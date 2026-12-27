"""one live booking per service and time

Revision ID: 7c1d9e4a2b10
Revises: 1aa85ce8a62e

Fails if duplicate live bookings already exist; resolve those first.
"""

import sqlalchemy as sa
from alembic import op

revision = "7c1d9e4a2b10"
down_revision = "1aa85ce8a62e"
branch_labels = None
depends_on = None

_ACTIVE = sa.text("status NOT IN ('CANCELLED', 'FAILED')")


def upgrade() -> None:
    op.create_index(
        "uq_active_booking_slot", "bookings", ["service_id", "booking_datetime"],
        unique=True, postgresql_where=_ACTIVE, sqlite_where=_ACTIVE,
    )


def downgrade() -> None:
    op.drop_index("uq_active_booking_slot", table_name="bookings")
