import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text

from .config import settings
from .database import SessionLocal
from .models import Car
from .redis_client import geo_update, r
from .routers import admin, auth, cars, rentals

logging.basicConfig(level=settings.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("voltdrive")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Синхронизируем Redis GEO с БД при старте
    try:
        with SessionLocal() as db:
            for car in db.scalars(select(Car)):
                geo_update(car.id, car.lat, car.lon)
    except Exception as e:  # noqa: BLE001
        log.warning("GEO sync skipped: %s", e)
    yield


app = FastAPI(title="VoltDrive API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("Unhandled error: %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)
    ms = (time.perf_counter() - start) * 1000
    level = logging.WARNING if response.status_code >= 400 else logging.INFO
    log.log(level, "%s %s -> %s (%.1f ms)", request.method, request.url.path, response.status_code, ms)
    return response


API = "/api/v1"
for router in (auth.router, cars.router, rentals.router, admin.router):
    app.include_router(router, prefix=API)


@app.get("/health", tags=["health"])
def health():
    db_ok = redis_ok = "ok"
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = "error"
    try:
        r.ping()
    except Exception:  # noqa: BLE001
        redis_ok = "error"
    return {"status": "ok" if db_ok == redis_ok == "ok" else "degraded", "db": db_ok, "redis": redis_ok}


INDEX = Path(settings.FRONTEND_DIR) / "index.html"


@app.get("/", include_in_schema=False)
def index():
    if INDEX.exists():
        return FileResponse(INDEX)
    return JSONResponse({"detail": "Frontend not found", "docs": "/docs"}, status_code=404)
