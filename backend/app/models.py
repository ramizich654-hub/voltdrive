from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, SmallInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

CAR_STATUSES = ("available", "reserved", "in_use", "maintenance")
RENTAL_STATUSES = ("reserved", "active", "completed", "cancelled")
PAYMENT_STATUSES = ("pending", "paid", "failed")
CURRENCY = "KZT"  # казахстанский тенге, ₸


def _in(col, values):
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ("user", "operator")), name="ck_users_role"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user", server_default="user", index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (CheckConstraint("radius_km > 0", name="ck_zones_radius"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    center_lat: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    center_lon: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    radius_km: Mapped[Decimal] = mapped_column(Numeric(6, 2))


class Tariff(Base):
    __tablename__ = "tariffs"
    __table_args__ = (
        CheckConstraint("price_per_min >= 0", name="ck_tariffs_ppm"),
        CheckConstraint("unlock_fee >= 0", name="ck_tariffs_unlock"),
        CheckConstraint("currency = 'KZT'", name="ck_tariffs_currency"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    price_per_min: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    unlock_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default=CURRENCY, server_default=CURRENCY)


class Car(Base):
    __tablename__ = "cars"
    __table_args__ = (
        CheckConstraint(_in("status", CAR_STATUSES), name="ck_cars_status"),
        CheckConstraint("battery_pct BETWEEN 0 AND 100", name="ck_cars_battery"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    plate_number: Mapped[str] = mapped_column(String(15), unique=True)
    model: Mapped[str] = mapped_column(String(100))
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id"), index=True)
    tariff_id: Mapped[int | None] = mapped_column(ForeignKey("tariffs.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="available", server_default="available", index=True)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lon: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    battery_pct: Mapped[int | None] = mapped_column(SmallInteger)

    tariff: Mapped["Tariff"] = relationship()


class Rental(Base):
    __tablename__ = "rentals"
    __table_args__ = (
        CheckConstraint(_in("status", RENTAL_STATUSES), name="ck_rentals_status"),
        CheckConstraint("currency = 'KZT'", name="ck_rentals_currency"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("cars.id"), index=True)
    tariff_id: Mapped[int] = mapped_column(ForeignKey("tariffs.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="reserved", index=True)
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    total_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default=CURRENCY, server_default=CURRENCY)

    tariff: Mapped["Tariff"] = relationship()
    car: Mapped["Car"] = relationship()


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(_in("status", PAYMENT_STATUSES), name="ck_payments_status"),
        CheckConstraint("amount >= 0", name="ck_payments_amount"),
        CheckConstraint("currency = 'KZT'", name="ck_payments_currency"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    rental_id: Mapped[int] = mapped_column(ForeignKey("rentals.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default=CURRENCY, server_default=CURRENCY)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    external_tx_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
