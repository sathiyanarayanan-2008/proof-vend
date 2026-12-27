"""Phase 7 migration: FaultEvent lifecycle, Receipt integrity fields & ReceiptVerification table.

Revision ID: 0004_phase7_faults_receipts
Revises: 0003_phase6_iot
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_phase7_faults_receipts"
down_revision = "0003_phase6_iot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    fault_cols = {c["name"] for c in inspector.get_columns("fault_events")}
    with op.batch_alter_table("fault_events") as batch:
        if "status" not in fault_cols:
            batch.add_column(sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"))
            batch.create_index("ix_fault_events_status", ["status"], unique=False)
        if "stop_command_dispatched" not in fault_cols:
            batch.add_column(sa.Column("stop_command_dispatched", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "acknowledged_at" not in fault_cols:
            batch.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
        if "acknowledged_by" not in fault_cols:
            batch.add_column(sa.Column("acknowledged_by", sa.String(120), nullable=True))
        if "resolution_notes" not in fault_cols:
            batch.add_column(sa.Column("resolution_notes", sa.Text(), nullable=True))

    rcp_cols = {c["name"] for c in inspector.get_columns("receipts")}
    with op.batch_alter_table("receipts") as batch:
        if "device_uid" not in rcp_cols:
            batch.add_column(sa.Column("device_uid", sa.String(64), nullable=True))
        if "price_per_litre" not in rcp_cols:
            batch.add_column(sa.Column("price_per_litre", sa.Numeric(10, 2), nullable=False, server_default="2.00"))
        if "verification_status" not in rcp_cols:
            batch.add_column(sa.Column("verification_status", sa.String(24), nullable=False, server_default="UNVERIFIED"))
            batch.create_index("ix_receipts_verification_status", ["verification_status"], unique=False)
        if "integrity_hash" not in rcp_cols:
            batch.add_column(sa.Column("integrity_hash", sa.String(64), nullable=True))
            batch.create_index("ix_receipts_integrity_hash", ["integrity_hash"], unique=False)
        if "delivery_started_at" not in rcp_cols:
            batch.add_column(sa.Column("delivery_started_at", sa.DateTime(timezone=True), nullable=True))
        if "delivery_completed_at" not in rcp_cols:
            batch.add_column(sa.Column("delivery_completed_at", sa.DateTime(timezone=True), nullable=True))

    if "receipt_verifications" not in inspector.get_table_names():
        op.create_table(
            "receipt_verifications",
            sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
            sa.Column("receipt_id", sa.Uuid(), sa.ForeignKey("receipts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("receipt_number", sa.String(48), nullable=False),
            sa.Column("verified_ok", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("integrity_match", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("payment_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("sensor_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("verification_status", sa.String(24), nullable=False),
            sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_receipt_verifications_receipt_id", "receipt_verifications", ["receipt_id"])
        op.create_index("ix_receipt_verifications_receipt_number", "receipt_verifications", ["receipt_number"])


def downgrade() -> None:
    op.drop_table("receipt_verifications")
    with op.batch_alter_table("receipts") as batch:
        batch.drop_column("delivery_completed_at")
        batch.drop_column("delivery_started_at")
        batch.drop_column("integrity_hash")
        batch.drop_column("verification_status")
        batch.drop_column("price_per_litre")
        batch.drop_column("device_uid")
    with op.batch_alter_table("fault_events") as batch:
        batch.drop_column("resolution_notes")
        batch.drop_column("acknowledged_by")
        batch.drop_column("acknowledged_at")
        batch.drop_column("stop_command_dispatched")
        batch.drop_column("status")
