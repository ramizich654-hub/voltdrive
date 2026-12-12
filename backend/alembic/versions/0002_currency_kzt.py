"""currency KZT for tariffs, rentals, payments

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = ("tariffs", "rentals", "payments")


def upgrade() -> None:
    for t in TABLES:
        op.add_column(t, sa.Column("currency", sa.String(3), nullable=False, server_default="KZT"))
        op.create_check_constraint(f"ck_{t}_currency", t, "currency = 'KZT'")


def downgrade() -> None:
    for t in TABLES:
        op.drop_constraint(f"ck_{t}_currency", t, type_="check")
        op.drop_column(t, "currency")
