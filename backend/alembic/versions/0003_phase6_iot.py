"""Phase 6 migration: sensor_telemetry.message_id unique column for dedup/replay protection.

Revision ID: 0003_phase6_iot
Revises: 0002_phase5_payments
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_phase6_iot"
down_revision = "0002_phase5_payments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("sensor_telemetry")}
    if "message_id" not in cols:
        with op.batch_alter_table("sensor_telemetry") as batch_op:
            batch_op.add_column(sa.Column("message_id", sa.String(100), nullable=True))
            batch_op.create_index("ix_sensor_telemetry_message_id", ["message_id"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("sensor_telemetry") as batch_op:
        batch_op.drop_index("ix_sensor_telemetry_message_id")
        batch_op.drop_column("message_id")
