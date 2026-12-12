import logging
import math
from datetime import datetime, timezone
from decimal import Decimal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_role
from ..config import settings
from ..database import get_db
from ..models import CURRENCY, Car, Payment, Rental, User
from ..redis_client import acquire_lock, cache_invalidate, release_lock
from ..schemas import RentalCreate, RentalFinishOut, RentalOut

router = APIRouter(prefix="/rentals", tags=["rentals"])
log = logging.getLogger("voltdrive.rentals")

driver = require_role("user")
any_user = require_role("user", "operator")


def _own_rental(db: Session, rental_id: int, user: User) -> Rental:
    rental = db.scalar(select(Rental).where(Rental.id == rental_id).with_for_update())
    if not rental or (user.role != "operator" and rental.user_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rental not found")
    return rental


def _expect(rental: Rental, expected: str) -> None:
    if rental.status != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Invalid transition: rental is '{rental.status}', expected '{expected}'")


def _car(db: Session, car_id: int) -> Car:
    return db.scalar(select(Car).where(Car.id == car_id).with_for_update())


# Стоимость в тенге (KZT): unlock_fee + price_per_min × ceil(секунды / 60)
def calc_price(unlock_fee: Decimal, price_per_min: Decimal, started: datetime, ended: datetime) -> Decimal:
    minutes = math.ceil(max((ended - started).total_seconds(), 0) / 60)
    return (Decimal(unlock_fee) + Decimal(price_per_min) * minutes).quantize(Decimal("0.01"))


@router.post("", response_model=RentalOut, status_code=201)
def reserve(data: RentalCreate, db: Session = Depends(get_db), user: User = Depends(driver)):
    lock_key = f"lock:car:{data.car_id}"
    token = acquire_lock(lock_key)
    if not token:
        raise HTTPException(status.HTTP_409_CONFLICT, "Car is already being reserved")
    try:
        car = _car(db, data.car_id)
        if not car:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Car not found")
        if car.status != "available":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Car is '{car.status}'")
        if car.tariff_id is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Car has no tariff")
        busy = db.scalar(select(Rental.id).where(
            Rental.user_id == user.id, Rental.status.in_(("reserved", "active"))))
        if busy:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You already have a reserved or active rental")
        rental = Rental(user_id=user.id, car_id=car.id, tariff_id=car.tariff_id, status="reserved",
                        currency=CURRENCY)
        car.status = "reserved"
        db.add(rental)
        db.commit()
    finally:
        release_lock(lock_key, token)
    cache_invalidate("cars:list:*")
    return rental


@router.post("/{rental_id}/cancel", response_model=RentalOut)
def cancel(rental_id: int, db: Session = Depends(get_db), user: User = Depends(driver)):
    rental = _own_rental(db, rental_id, user)
    _expect(rental, "reserved")
    rental.status = "cancelled"
    _car(db, rental.car_id).status = "available"
    db.commit()
    cache_invalidate("cars:list:*")
    return rental


@router.post("/{rental_id}/start", response_model=RentalOut)
def start(rental_id: int, db: Session = Depends(get_db), user: User = Depends(driver)):
    rental = _own_rental(db, rental_id, user)
    _expect(rental, "reserved")
    rental.status = "active"
    rental.started_at = datetime.now(timezone.utc)
    _car(db, rental.car_id).status = "in_use"
    db.commit()
    cache_invalidate("cars:list:*")
    return rental


@router.post("/{rental_id}/finish", response_model=RentalFinishOut)
def finish(rental_id: int, db: Session = Depends(get_db), user: User = Depends(driver)):
    rental = _own_rental(db, rental_id, user)
    _expect(rental, "active")
    ended = datetime.now(timezone.utc)
    total = calc_price(rental.tariff.unlock_fee, rental.tariff.price_per_min, rental.started_at, ended)
    try:
        resp = httpx.post(f"{settings.MOCK_URL}/pay", json={"rental_id": rental.id, "amount": float(total), "currency": rental.currency}, timeout=5)
        resp.raise_for_status()
        pay = resp.json()
    except (httpx.HTTPError, ValueError) as e:
        db.rollback()
        log.error("Mock payment unavailable: %s", e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Payment service unavailable")
    rental.status, rental.ended_at, rental.total_price = "completed", ended, total
    payment = Payment(rental_id=rental.id, amount=total, currency=rental.currency,
                      status="paid" if pay.get("status") == "paid" else "failed",
                      external_tx_id=pay.get("external_tx_id"))
    _car(db, rental.car_id).status = "available"
    db.add(payment)
    db.commit()
    cache_invalidate("cars:list:*")
    return RentalFinishOut(**RentalOut.model_validate(rental).model_dump(), payment=payment)


@router.get("", response_model=list[RentalOut])
def history(status_: str | None = Query(None, alias="status"), db: Session = Depends(get_db), user: User = Depends(driver)):
    stmt = select(Rental).where(Rental.user_id == user.id).order_by(Rental.id.desc())
    if status_:
        stmt = stmt.where(Rental.status == status_)
    return db.scalars(stmt).all()


@router.get("/{rental_id}", response_model=RentalOut)
def get_rental(rental_id: int, db: Session = Depends(get_db), user: User = Depends(any_user)):
    rental = db.get(Rental, rental_id)
    if not rental or (user.role != "operator" and rental.user_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rental not found")
    return rental
