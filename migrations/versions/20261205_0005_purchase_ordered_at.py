"""Add the purchase order placement timestamp used by the purchasing service.

Revision ID: 20261205_0005
Revises: 20261205_0004
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0005"
down_revision = "20261205_0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("purchases", sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("purchases", "ordered_at")
