"""Add batch supplier and quarantine controls.

Revision ID: 20261204_0002
Revises: 20261204_0001
Create Date: 2026-12-04
"""
from alembic import op
import sqlalchemy as sa

revision = "20261204_0002"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("batches", sa.Column("supplier_id", sa.Integer(), nullable=True))
    op.add_column("batches", sa.Column("is_quarantined", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("batches", sa.Column("quarantine_reason", sa.String(length=500), nullable=True))
    op.create_foreign_key("fk_batches_supplier_id_suppliers", "batches", "suppliers", ["supplier_id"], ["id"])
    op.create_index("ix_batches_supplier_id", "batches", ["supplier_id"], unique=False)
    op.create_index("ix_batches_is_quarantined", "batches", ["is_quarantined"], unique=False)
    op.create_index("ix_stock_movements_reference", "stock_movements", ["reference"], unique=False)
    op.create_check_constraint("ck_dispensing_item_quantity_positive", "dispensing_items", "quantity > 0")


def downgrade():
    op.drop_constraint("ck_dispensing_item_quantity_positive", "dispensing_items", type_="check")
    op.drop_index("ix_stock_movements_reference", table_name="stock_movements")
    op.drop_index("ix_batches_is_quarantined", table_name="batches")
    op.drop_index("ix_batches_supplier_id", table_name="batches")
    op.drop_constraint("fk_batches_supplier_id_suppliers", "batches", type_="foreignkey")
    op.drop_column("batches", "quarantine_reason")
    op.drop_column("batches", "is_quarantined")
    op.drop_column("batches", "supplier_id")
