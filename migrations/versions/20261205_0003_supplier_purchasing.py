"""Add supplier purchasing workflow and partial receipt records.

Revision ID: 20261205_0003
Revises: 20261204_0002
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0003"
down_revision = "20261204_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "purchase_items",
        sa.Column("received_quantity", sa.Integer(), server_default="0", nullable=False),
    )
    op.alter_column("purchase_items", "batch_number", existing_type=sa.String(length=100), nullable=True)

    op.create_index("ix_purchases_supplier_id", "purchases", ["supplier_id"], unique=False)
    op.create_index("ix_purchases_status", "purchases", ["status"], unique=False)
    op.create_index("ix_purchase_items_purchase_id", "purchase_items", ["purchase_id"], unique=False)

    op.create_table(
        "purchase_receipts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purchase_id", sa.Integer(), nullable=False),
        sa.Column("reference_number", sa.String(length=100), nullable=False),
        sa.Column("received_by", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["received_by"], ["users.id"]),
        sa.UniqueConstraint("reference_number", name="uq_purchase_receipts_reference_number"),
    )
    op.create_index("ix_purchase_receipts_purchase_id", "purchase_receipts", ["purchase_id"], unique=False)

    op.create_table(
        "purchase_receipt_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("purchase_item_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.CheckConstraint("quantity > 0", name="ck_purchase_receipt_item_quantity_positive"),
        sa.ForeignKeyConstraint(["receipt_id"], ["purchase_receipts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["purchase_item_id"], ["purchase_items.id"]),
        sa.ForeignKeyConstraint(["batch_id"], ["batches.id"]),
    )
    op.create_index("ix_purchase_receipt_items_receipt_id", "purchase_receipt_items", ["receipt_id"], unique=False)
    op.create_index("ix_purchase_receipt_items_purchase_item_id", "purchase_receipt_items", ["purchase_item_id"], unique=False)
    op.create_index("ix_purchase_receipt_items_batch_id", "purchase_receipt_items", ["batch_id"], unique=False)


def downgrade():
    op.drop_index("ix_purchase_receipt_items_batch_id", table_name="purchase_receipt_items")
    op.drop_index("ix_purchase_receipt_items_purchase_item_id", table_name="purchase_receipt_items")
    op.drop_index("ix_purchase_receipt_items_receipt_id", table_name="purchase_receipt_items")
    op.drop_table("purchase_receipt_items")
    op.drop_index("ix_purchase_receipts_purchase_id", table_name="purchase_receipts")
    op.drop_table("purchase_receipts")
    op.drop_index("ix_purchase_items_purchase_id", table_name="purchase_items")
    op.drop_index("ix_purchases_status", table_name="purchases")
    op.drop_index("ix_purchases_supplier_id", table_name="purchases")
    op.alter_column("purchase_items", "batch_number", existing_type=sa.String(length=100), nullable=False)
    op.drop_column("purchase_items", "received_quantity")
