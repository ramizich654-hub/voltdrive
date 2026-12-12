"""Mock-сервис VoltDrive: эмуляция оплаты и телематики (GPS, заряд)."""
import logging
import os
import random
import uuid

import httpx
from fastapi import FastAPI, HTTPException
from typing import Literal

from pydantic import BaseModel, Field

API_URL = os.environ["API_URL"]                  # напр. http://api:8000
SERVICE_TOKEN = os.environ["SERVICE_TOKEN"]      # общий с API токен роли mock
PAY_FAIL_RATE = float(os.getenv("PAY_FAIL_RATE", "0"))
CAR_COUNT = int(os.getenv("MOCK_CAR_COUNT", "5"))
# Центр генерации телеметрии по умолчанию: Алматы
BASE_LAT, BASE_LON = float(os.getenv("BASE_LAT", "43.245")), float(os.getenv("BASE_LON", "76.920"))

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s mock: %(message)s")
log = logging.getLogger("mock")
app = FastAPI(title="VoltDrive Mock Service", version="1.0.0")

_state: dict[int, dict] = {}


CURRENCY = "KZT"  # казахстанский тенге, ₸


class PayIn(BaseModel):
    rental_id: int
    amount: float = Field(ge=0)
    currency: Literal["KZT"] = CURRENCY


class TickIn(BaseModel):
    car_id: int | None = None


def _telemetry(car_id: int) -> dict:
    s = _state.setdefault(car_id, {
        "lat": BASE_LAT + random.uniform(-0.02, 0.02),
        "lon": BASE_LON + random.uniform(-0.03, 0.03),
        "battery_pct": random.randint(50, 100),
    })
    s["lat"] = round(s["lat"] + random.uniform(-0.002, 0.002), 6)
    s["lon"] = round(s["lon"] + random.uniform(-0.002, 0.002), 6)
    s["battery_pct"] = max(0, s["battery_pct"] - random.randint(0, 2))
    return {"car_id": car_id, **s}


@app.post("/pay")
def pay(data: PayIn):
    status = "failed" if random.random() < PAY_FAIL_RATE else "paid"
    tx = f"tx_{uuid.uuid4().hex[:16]}"
    log.info("pay rental=%s amount=%.2f %s -> %s %s", data.rental_id, data.amount, data.currency, status, tx)
    return {"external_tx_id": tx, "status": status, "amount": data.amount, "currency": data.currency}


@app.get("/telemetry/{car_id}")
def get_telemetry(car_id: int):
    return _telemetry(car_id)


@app.post("/telemetry/tick")
def tick(data: TickIn | None = None):
    ids = [data.car_id] if data and data.car_id else list(range(1, CAR_COUNT + 1))
    sent, errors = [], []
    for car_id in ids:
        t = _telemetry(car_id)
        try:
            resp = httpx.post(f"{API_URL}/api/v1/cars/{car_id}/telemetry",
                              json={k: t[k] for k in ("lat", "lon", "battery_pct")},
                              headers={"X-Service-Token": SERVICE_TOKEN}, timeout=5)
            resp.raise_for_status()
            sent.append(t)
        except httpx.HTTPError as e:
            log.error("telemetry car=%s failed: %s", car_id, e)
            errors.append({"car_id": car_id, "error": str(e)})
    if errors and not sent:
        raise HTTPException(502, {"errors": errors})
    return {"sent": sent, "errors": errors}


@app.get("/health")
def health():
    return {"status": "ok"}
