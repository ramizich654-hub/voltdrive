import json
import uuid

import redis

from .config import settings

r = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)

GEO_KEY = "cars:geo"


# --- cache ---
def cache_get(key: str):
    try:
        raw = r.get(key)
        return json.loads(raw) if raw else None
    except redis.RedisError:
        return None


def cache_set(key: str, value, ttl: int | None = None) -> None:
    try:
        r.set(key, json.dumps(value, default=str), ex=ttl or settings.CACHE_TTL)
    except redis.RedisError:
        pass


def cache_invalidate(*patterns: str) -> None:
    try:
        for p in patterns:
            keys = list(r.scan_iter(p))
            if keys:
                r.delete(*keys)
    except redis.RedisError:
        pass


# --- distributed lock ---
_RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


def acquire_lock(key: str, ttl: int | None = None) -> str | None:
    token = uuid.uuid4().hex
    ok = r.set(key, token, nx=True, ex=ttl or settings.LOCK_TTL)
    return token if ok else None


def release_lock(key: str, token: str) -> None:
    try:
        r.eval(_RELEASE, 1, key, token)
    except redis.RedisError:
        pass


# --- geo ---
def geo_update(car_id: int, lat, lon) -> None:
    if lat is None or lon is None:
        return
    try:
        r.geoadd(GEO_KEY, (float(lon), float(lat), str(car_id)))
    except redis.RedisError:
        pass


def geo_search(lat: float, lon: float, radius_km: float) -> list[int]:
    ids = r.geosearch(GEO_KEY, longitude=lon, latitude=lat, radius=radius_km, unit="km")
    return [int(i) for i in ids]
