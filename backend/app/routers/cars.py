from datetime import datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import require_role, require_service
from ..database import get_db
from ..models import Car, Payment, Rental, Tariff, Zone
from ..redis_client import cache_get, cache_invalidate, cache_set, geo_search, geo_update
from ..schemas import CarCreate, CarOut, CarStatus, CarStatusIn, CarUpdate, StatsOut, TelemetryIn

router = APIRouter(prefix="/cars", tags=["cars"])

any_user = require_role("user", "operator")
operator = require_role("operator")


def _get_car(db: Session, car_id: int, lock: bool = False) -> Car:
    stmt = select(Car).where(Car.id == car_id)
    if lock:
        stmt = stmt.with_for_update()
    car = db.scalar(stmt)
    if not car:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Car not found")
    return car


def _check_refs(db: Session, zone_id, tariff_id) -> None:
    if zone_id is not None and not db.get(Zone, zone_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    if tariff_id is not None and not db.get(Tariff, tariff_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tariff not found")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Plate number already exists")


@router.get("", response_model=list[CarOut])
def list_cars(
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
    radius_km: float | None = Query(None, gt=0),
    zone_id: int | None = None,
    status_: CarStatus | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    _=Depends(any_user),
):
    geo = lat is not None and lon is not None and radius_km is not None
    key = f"cars:list:{zone_id}:{status_}"
    if not geo and (cached := cache_get(key)) is not None:
        return cached
    stmt = select(Car).order_by(Car.id)
    if zone_id is not None:
        stmt = stmt.where(Car.zone_id == zone_id)
    if status_:
        stmt = stmt.where(Car.status == status_)
    if geo:
        ids = geo_search(lat, lon, radius_km)
        if not ids:
            return []
        stmt = stmt.where(Car.id.in_(ids))
    result = [CarOut.model_validate(c).model_dump() for c in db.scalars(stmt)]
    if not geo:
        cache_set(key, result)
    return result


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db), _=Depends(operator)):
    by_status = dict(db.execute(select(Car.status, func.count()).group_by(Car.status)).all())
    today = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    return StatsOut(
        total=sum(by_status.values()),
        by_status=by_status,
        active_rentals=db.scalar(select(func.count()).select_from(Rental).where(Rental.status == "active")),
        revenue_total=float(db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.status == "paid"))),
        rentals_today=db.scalar(select(func.count()).select_from(Rental).where(
            Rental.started_at >= today)
            ) or 0,
    )


@router.get("/{car_id}", response_model=CarOut)
def get_car(car_id: int, db: Session = Depends(get_db), _=Depends(any_user)):
    return _get_car(db, car_id)


@router.post("", response_model=CarOut, status_code=201)
def create_car(data: CarCreate, db: Session = Depends(get_db), _=Depends(operator)):
    _check_refs(db, data.zone_id, data.tariff_id)
    car = Car(**data.model_dump(), status="available")
    db.add(car)
    _commit(db)
    geo_update(car.id, car.lat, car.lon)
    cache_invalidate("cars:list:*")
    return car


@router.patch("/{car_id}", response_model=CarOut)
def update_car(car_id: int, data: CarUpdate, db: Session = Depends(get_db), _=Depends(operator)):
    car = _get_car(db, car_id)
    fields = data.model_dump(exclude_unset=True)
    _check_refs(db, fields.get("zone_id"), fields.get("tariff_id"))
    for k, v in fields.items():
        setattr(car, k, v)
    _commit(db)
    geo_update(car.id, car.lat, car.lon)
    cache_invalidate("cars:list:*")
    return car


@router.patch("/{car_id}/status", response_model=CarOut)
def set_status(car_id: int, data: CarStatusIn, db: Session = Depends(get_db), _=Depends(operator)):
    car = _get_car(db, car_id, lock=True)
    if data.status not in ("available", "maintenance"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Operator may set only 'available' or 'maintenance'")
    if car.status in ("reserved", "in_use"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Car is '{car.status}', status change not allowed")
    car.status = data.status
    db.commit()
    cache_invalidate("cars:list:*")
    return car


@router.post("/{car_id}/telemetry", dependencies=[Depends(require_service)])
def telemetry(car_id: int, data: TelemetryIn, db: Session = Depends(get_db)):
    car = _get_car(db, car_id)
    car.lat, car.lon, car.battery_pct = data.lat, data.lon, data.battery_pct
    db.commit()
    geo_update(car.id, car.lat, car.lon)
    cache_invalidate("cars:list:*")
    return {"ok": True}
