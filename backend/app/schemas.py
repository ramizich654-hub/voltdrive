from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


Currency = Literal["KZT"]  # казахстанский тенге, ₸


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ---
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=3, max_length=20)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=6)


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    name: str
    email: str
    role: str


class MeOut(UserOut):
    phone: str


# --- zones / tariffs ---
class ZoneIn(BaseModel):
    name: str = Field(max_length=100)
    center_lat: float = Field(ge=-90, le=90)
    center_lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(gt=0)


class ZoneOut(ORM, ZoneIn):
    id: int


class TariffIn(BaseModel):
    name: str = Field(max_length=50)
    price_per_min: float = Field(ge=0)
    unlock_fee: float = Field(ge=0)


class TariffOut(ORM, TariffIn):
    id: int
    currency: Currency = "KZT"


# --- cars ---
CarStatus = Literal["available", "reserved", "in_use", "maintenance"]


class CarCreate(BaseModel):
    plate_number: str = Field(max_length=15)
    model: str = Field(max_length=100)
    zone_id: int | None = None
    tariff_id: int | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    battery_pct: int | None = Field(None, ge=0, le=100)


class CarUpdate(BaseModel):
    plate_number: str | None = Field(None, max_length=15)
    model: str | None = Field(None, max_length=100)
    zone_id: int | None = None
    tariff_id: int | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    battery_pct: int | None = Field(None, ge=0, le=100)


class CarStatusIn(BaseModel):
    status: CarStatus


class TelemetryIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    battery_pct: int = Field(ge=0, le=100)


class CarOut(ORM):
    id: int
    plate_number: str
    model: str
    zone_id: int | None
    tariff_id: int | None
    status: str
    lat: float | None
    lon: float | None
    battery_pct: int | None


class StatsOut(BaseModel):
    total: int
    by_status: dict[str, int]
    active_rentals: int
    revenue_total: float
    currency: Currency = "KZT"
    rentals_today: int


# --- rentals ---
class RentalCreate(BaseModel):
    car_id: int


class PaymentOut(ORM):
    id: int
    status: str
    amount: float
    currency: Currency = "KZT"
    external_tx_id: str | None


class RentalOut(ORM):
    id: int
    user_id: int
    car_id: int
    tariff_id: int
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    total_price: float | None
    currency: Currency = "KZT"


class RentalFinishOut(RentalOut):
    payment: PaymentOut
