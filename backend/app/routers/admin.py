"""Тарифы и зоны: чтение — всем, создание — оператору."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db
from ..models import Tariff, Zone
from ..redis_client import cache_get, cache_invalidate, cache_set
from ..schemas import TariffIn, TariffOut, ZoneIn, ZoneOut

router = APIRouter(tags=["tariffs & zones"])
operator = require_role("operator")


def _list(db: Session, model, schema, key: str):
    if (cached := cache_get(key)) is not None:
        return cached
    data = [schema.model_validate(o).model_dump() for o in db.scalars(select(model).order_by(model.id))]
    cache_set(key, data, ttl=300)
    return data


def _create(db: Session, obj, key: str):
    db.add(obj)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Name already exists")
    cache_invalidate(key)
    return obj


@router.get("/tariffs", response_model=list[TariffOut])
def list_tariffs(db: Session = Depends(get_db)):
    return _list(db, Tariff, TariffOut, "tariffs:all")


@router.post("/tariffs", response_model=TariffOut, status_code=201)
def create_tariff(data: TariffIn, db: Session = Depends(get_db), _=Depends(operator)):
    return _create(db, Tariff(**data.model_dump()), "tariffs:all")


@router.get("/zones", response_model=list[ZoneOut])
def list_zones(db: Session = Depends(get_db)):
    return _list(db, Zone, ZoneOut, "zones:all")


@router.post("/zones", response_model=ZoneOut, status_code=201)
def create_zone(data: ZoneIn, db: Session = Depends(get_db), _=Depends(operator)):
    return _create(db, Zone(**data.model_dump()), "zones:all")
