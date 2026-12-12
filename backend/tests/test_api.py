"""Интеграционные тесты VoltDrive: работают с запущенным стеком (api + db + redis + mock).

Запуск: docker compose exec api pytest -v
"""
import os
import threading
import uuid

import httpx
import pytest

BASE = os.getenv("TEST_API_URL", "http://localhost:8000")
API = f"{BASE}/api/v1"
CURRENCY = "KZT"  # все суммы в казахстанских тенге (₸)


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=API, timeout=10) as c:
        yield c


def _register(client: httpx.Client) -> dict:
    uid = uuid.uuid4().hex[:8]
    body = {"name": f"Test {uid}", "phone": f"+7{int(uid, 16) % 10**10:010d}",
            "email": f"test_{uid}@example.com", "password": "secret123"}
    r = client.post("/auth/register", json=body)
    assert r.status_code == 201, r.text
    return body


def _login(client: httpx.Client, email: str, password: str) -> dict:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def driver(client):
    body = _register(client)
    return _login(client, body["email"], body["password"])


@pytest.fixture
def driver2(client):
    body = _register(client)
    return _login(client, body["email"], body["password"])


@pytest.fixture(scope="session")
def operator(client):
    return _login(client, "operator@voltdrive.local", "operator123")


def _available_car(client, headers) -> dict:
    r = client.get("/cars", params={"status": "available"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json(), "нет свободных машин"
    return r.json()[0]


# --- health ---
def test_health():
    r = httpx.get(f"{BASE}/health", timeout=5)
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok", "redis": "ok"}


# --- auth ---
def test_register_login_me(client):
    body = _register(client)
    headers = _login(client, body["email"], body["password"])
    me = client.get("/auth/me", headers=headers).json()
    assert me["email"] == body["email"] and me["phone"] == body["phone"] and me["role"] == "user"


def test_register_duplicate_conflict(client):
    body = _register(client)
    assert client.post("/auth/register", json=body).status_code == 409


def test_login_wrong_password(client):
    r = client.post("/auth/login", json={"email": "driver@voltdrive.local", "password": "wrong"})
    assert r.status_code == 401


def test_auth_required_and_roles(client, driver):
    assert client.get("/cars").status_code == 401
    assert client.get("/cars", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get("/cars/stats", headers=driver).status_code == 403


# --- cars ---
def test_cars_list_and_filters(client, driver):
    cars = client.get("/cars", headers=driver).json()
    assert len(cars) >= 5
    assert {"id", "plate_number", "model", "zone_id", "tariff_id", "status", "lat", "lon", "battery_pct"} <= cars[0].keys()

    zone_id = client.get("/zones").json()[0]["id"]
    in_zone = client.get("/cars", params={"zone_id": zone_id}, headers=driver).json()
    assert in_zone and all(c["zone_id"] == zone_id for c in in_zone)

    avail = client.get("/cars", params={"status": "available"}, headers=driver).json()
    assert all(c["status"] == "available" for c in avail)

    near = client.get("/cars", params={"lat": 43.2567, "lon": 76.9286, "radius_km": 2}, headers=driver).json()
    assert near and all(abs(c["lat"] - 43.2567) < 0.05 for c in near)


def test_tariffs_in_kzt(client):
    tariffs = {t["name"]: t for t in client.get("/tariffs").json()}
    assert all(t["currency"] == CURRENCY for t in tariffs.values())
    assert (tariffs["Эконом"]["unlock_fee"], tariffs["Эконом"]["price_per_min"]) == (300, 75)
    assert (tariffs["Комфорт"]["unlock_fee"], tariffs["Комфорт"]["price_per_min"]) == (500, 110)


def test_mock_pay_in_kzt():
    mock = os.getenv("MOCK_URL", "http://mock:8001")
    r = httpx.post(f"{mock}/pay", json={"rental_id": 1, "amount": 375}, timeout=5)
    assert r.status_code == 200
    assert r.json()["currency"] == CURRENCY and r.json()["status"] == "paid"
    bad = httpx.post(f"{mock}/pay", json={"rental_id": 1, "amount": 1, "currency": "EUR"}, timeout=5)
    assert bad.status_code == 422


def test_operator_stats(client, operator):
    s = client.get("/cars/stats", headers=operator).json()
    assert s["currency"] == CURRENCY
    assert {"total", "by_status", "active_rentals", "revenue_total", "rentals_today"} <= s.keys()
    assert s["total"] == sum(s["by_status"].values())


# --- rentals ---
def test_full_rental_cycle(client, driver):
    car = _available_car(client, driver)
    tariff = next(t for t in client.get("/tariffs").json() if t["id"] == car["tariff_id"])

    r = client.post("/rentals", json={"car_id": car["id"]}, headers=driver)
    assert r.status_code == 201, r.text
    rental = r.json()
    assert rental["status"] == "reserved" and rental["tariff_id"] == car["tariff_id"]
    assert rental["currency"] == CURRENCY
    assert client.get(f"/cars/{car['id']}", headers=driver).json()["status"] == "reserved"

    # нельзя завершить до старта
    assert client.post(f"/rentals/{rental['id']}/finish", headers=driver).status_code == 400

    r = client.post(f"/rentals/{rental['id']}/start", headers=driver)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active" and r.json()["started_at"]
    assert client.get(f"/cars/{car['id']}", headers=driver).json()["status"] == "in_use"

    r = client.post(f"/rentals/{rental['id']}/finish", headers=driver)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "completed" and done["ended_at"]
    # поездка короче минуты => 1 оплачиваемая минута
    assert done["total_price"] == pytest.approx(tariff["unlock_fee"] + tariff["price_per_min"] * 1)
    assert done["currency"] == CURRENCY
    assert done["payment"]["status"] == "paid"
    assert done["payment"]["currency"] == CURRENCY
    assert done["payment"]["amount"] == pytest.approx(done["total_price"])
    assert done["payment"]["external_tx_id"].startswith("tx_")
    assert client.get(f"/cars/{car['id']}", headers=driver).json()["status"] == "available"

    history = client.get("/rentals", headers=driver).json()
    assert [h["id"] for h in history] == [rental["id"]]
    assert client.get("/rentals", params={"status": "completed"}, headers=driver).json()[0]["total_price"] == done["total_price"]


def test_cancel_reservation(client, driver):
    car = _available_car(client, driver)
    rental = client.post("/rentals", json={"car_id": car["id"]}, headers=driver).json()
    r = client.post(f"/rentals/{rental['id']}/cancel", headers=driver)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.get(f"/cars/{car['id']}", headers=driver).json()["status"] == "available"
    # повторная отмена — неверный переход
    assert client.post(f"/rentals/{rental['id']}/cancel", headers=driver).status_code == 400


def test_double_booking_rejected(client, driver, driver2):
    car = _available_car(client, driver)
    r1 = client.post("/rentals", json={"car_id": car["id"]}, headers=driver)
    assert r1.status_code == 201, r1.text
    r2 = client.post("/rentals", json={"car_id": car["id"]}, headers=driver2)
    assert r2.status_code == 409
    client.post(f"/rentals/{r1.json()['id']}/cancel", headers=driver)


def test_concurrent_booking_one_wins(client, driver, driver2):
    """Два пользователя бронируют одну машину одновременно: Redis-lock пропускает только одного."""
    car = _available_car(client, driver)
    barrier = threading.Barrier(2)
    results = {}

    def book(name, headers):
        with httpx.Client(base_url=API, timeout=10) as c:
            barrier.wait()
            results[name] = (c.post("/rentals", json={"car_id": car["id"]}, headers=headers), headers)

    threads = [threading.Thread(target=book, args=(n, h)) for n, h in (("a", driver), ("b", driver2))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    codes = sorted(r.status_code for r, _ in results.values())
    assert codes == [201, 409], codes
    winner, headers = next((r, h) for r, h in results.values() if r.status_code == 201)
    client.post(f"/rentals/{winner.json()['id']}/cancel", headers=headers)


def test_foreign_rental_not_visible(client, driver, driver2):
    car = _available_car(client, driver)
    rental = client.post("/rentals", json={"car_id": car["id"]}, headers=driver).json()
    assert client.get(f"/rentals/{rental['id']}", headers=driver2).status_code == 404
    assert client.post(f"/rentals/{rental['id']}/start", headers=driver2).status_code == 404
    client.post(f"/rentals/{rental['id']}/cancel", headers=driver)


def test_mock_telemetry_requires_service_token(client, driver):
    car = _available_car(client, driver)
    body = {"lat": 43.2567, "lon": 76.9286, "battery_pct": 50}
    assert client.post(f"/cars/{car['id']}/telemetry", json=body).status_code == 401
    assert client.post(f"/cars/{car['id']}/telemetry", json=body,
                       headers={"X-Service-Token": "wrong"}).status_code == 403
