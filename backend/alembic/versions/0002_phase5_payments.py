"""Phase 5 migration: webhook_events table & refund retry/failure tracking columns.

Revision ID: 0002_phase5_payments
Revises: 0001_proofvend_v2_initial
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_phase5_payments"
down_revision = "0001_proofvend_v2_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "webhook_events" not in inspector.get_table_names():
        op.create_table(
            "webhook_events",
            sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
            sa.Column("provider", sa.String(40), nullable=False, server_default="RAZORPAY_TEST"),
            sa.Column("event_id", sa.String(120), nullable=False),
            sa.Column("event_type", sa.String(80), nullable=False),
            sa.Column("signature_valid", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("payload_json", sa.JSON(), nullable=True),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_webhook_events_event_id", "webhook_events", ["event_id"], unique=True)
        op.create_index("ix_webhook_events_event_type", "webhook_events", ["event_type"], unique=False)

    existing_cols = {c["name"] for c in inspector.get_columns("v2_refunds")}
    with op.batch_alter_table("v2_refunds") as batch_op:
        if "failure_reason" not in existing_cols:
            batch_op.add_column(sa.Column("failure_reason", sa.Text(), nullable=True))
        if "retry_count" not in existing_cols:
            batch_op.add_column(sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
        if "last_attempted_at" not in existing_cols:
            batch_op.add_column(sa.Column("last_attempted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("v2_refunds") as batch_op:
        batch_op.drop_column("last_attempted_at")
        batch_op.drop_column("retry_count")
        batch_op.drop_column("failure_reason")
    op.drop_table("webhook_events")
