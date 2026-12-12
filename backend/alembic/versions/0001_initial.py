"""initial schema: users, zones, tariffs, cars, rentals, payments

Revision ID: 0001
Revises:
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False, unique=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="user"),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('user', 'operator')", name="ck_users_role"),
    )
    op.create_index("ix_users_role", "users", ["role"])

    op.create_table(
        "zones",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("center_lat", sa.Numeric(9, 6), nullable=False),
        sa.Column("center_lon", sa.Numeric(9, 6), nullable=False),
        sa.Column("radius_km", sa.Numeric(6, 2), nullable=False),
        sa.CheckConstraint("radius_km > 0", name="ck_zones_radius"),
    )

    op.create_table(
        "tariffs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(50), nullable=False, unique=True),
        sa.Column("price_per_min", sa.Numeric(10, 2), nullable=False),
        sa.Column("unlock_fee", sa.Numeric(10, 2), nullable=False),
        sa.CheckConstraint("price_per_min >= 0", name="ck_tariffs_ppm"),
        sa.CheckConstraint("unlock_fee >= 0", name="ck_tariffs_unlock"),
    )

    op.create_table(
        "cars",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("plate_number", sa.String(15), nullable=False, unique=True),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("zone_id", sa.Integer, sa.ForeignKey("zones.id")),
        sa.Column("tariff_id", sa.Integer, sa.ForeignKey("tariffs.id")),
        sa.Column("status", sa.String(20), nullable=False, server_default="available"),
        sa.Column("lat", sa.Numeric(9, 6)),
        sa.Column("lon", sa.Numeric(9, 6)),
        sa.Column("battery_pct", sa.SmallInteger),
        sa.CheckConstraint("status IN ('available', 'reserved', 'in_use', 'maintenance')", name="ck_cars_status"),
        sa.CheckConstraint("battery_pct BETWEEN 0 AND 100", name="ck_cars_battery"),
    )
    op.create_index("ix_cars_zone_id", "cars", ["zone_id"])
    op.create_index("ix_cars_tariff_id", "cars", ["tariff_id"])
    op.create_index("ix_cars_status", "cars", ["status"])

    op.create_table(
        "rentals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("car_id", sa.Integer, sa.ForeignKey("cars.id"), nullable=False),
        sa.Column("tariff_id", sa.Integer, sa.ForeignKey("tariffs.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("started_at", TZ),
        sa.Column("ended_at", TZ),
        sa.Column("total_price", sa.Numeric(10, 2)),
        sa.CheckConstraint("status IN ('reserved', 'active', 'completed', 'cancelled')", name="ck_rentals_status"),
    )
    op.create_index("ix_rentals_user_id", "rentals", ["user_id"])
    op.create_index("ix_rentals_car_id", "rentals", ["car_id"])
    op.create_index("ix_rentals_tariff_id", "rentals", ["tariff_id"])
    op.create_index("ix_rentals_status", "rentals", ["status"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("rental_id", sa.Integer, sa.ForeignKey("rentals.id"), nullable=False),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("external_tx_id", sa.String(100)),
        sa.Column("created_at", TZ, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending', 'paid', 'failed')", name="ck_payments_status"),
        sa.CheckConstraint("amount >= 0", name="ck_payments_amount"),
    )
    op.create_index("ix_payments_rental_id", "payments", ["rental_id"])
    op.create_index("ix_payments_status", "payments", ["status"])


def downgrade() -> None:
    for t in ("payments", "rentals", "cars", "tariffs", "zones", "users"):
        op.drop_table(t)
