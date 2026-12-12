"""Начальные данные. Запуск: python seed.py (повторный запуск ничего не дублирует).

Учётные записи:
  оператор: operator@voltdrive.local / operator123
  водитель: driver@voltdrive.local   / driver123
"""
from sqlalchemy import select

from app.auth import hash_password
from app.database import SessionLocal
from app.models import Car, Tariff, User, Zone
from app.redis_client import cache_invalidate, geo_update


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            print("Seed: data already present, skipping")
            return
        # Алматы, Казахстан
        center = Zone(name="Центр / Алмалы", center_lat=43.256700, center_lon=76.928600, radius_km=2.5)
        bostandyk = Zone(name="Бостандык / Сатпаева", center_lat=43.235000, center_lon=76.909700, radius_km=2.5)
        # Цены в казахстанских тенге (KZT, ₸)
        econom = Tariff(name="Эконом", price_per_min=75, unlock_fee=300, currency="KZT")
        comfort = Tariff(name="Комфорт", price_per_min=110, unlock_fee=500, currency="KZT")
        db.add_all([center, bostandyk, econom, comfort])
        db.flush()
        cars = [
            # пр. Абылай хана / ул. Толе би
            Car(plate_number="101 VDA 02", model="Tesla Model 3", zone_id=center.id, tariff_id=comfort.id,
                lat=43.256600, lon=76.944200, battery_pct=88),
            # ул. Панфилова / ул. Жибек Жолы (Арбат)
            Car(plate_number="102 VDA 02", model="Nissan Leaf", zone_id=center.id, tariff_id=econom.id,
                lat=43.261000, lon=76.940300, battery_pct=72),
            # ул. Байзакова / ул. Толе би
            Car(plate_number="103 VDA 02", model="Renault Zoe", zone_id=center.id, tariff_id=econom.id,
                lat=43.256000, lon=76.916500, battery_pct=95),
            # ул. Сатпаева / ул. Розыбакиева
            Car(plate_number="104 VDA 02", model="Hyundai Kona EV", zone_id=bostandyk.id, tariff_id=comfort.id,
                lat=43.235900, lon=76.903500, battery_pct=64),
            # ул. Тимирязева / ул. Байзакова
            Car(plate_number="105 VDA 02", model="Kia EV6", zone_id=bostandyk.id, tariff_id=comfort.id,
                lat=43.228300, lon=76.917800, battery_pct=51),
        ]
        users = [
            User(name="Оператор", phone="+70000000001", email="operator@voltdrive.local",
                 password_hash=hash_password("operator123"), role="operator"),
            User(name="Водитель", phone="+70000000002", email="driver@voltdrive.local",
                 password_hash=hash_password("driver123"), role="user"),
        ]
        db.add_all(cars + users)
        db.commit()
        for c in cars:
            geo_update(c.id, c.lat, c.lon)
        cache_invalidate("cars:list:*", "tariffs:all", "zones:all")
        print("Seed: 2 zones, 2 tariffs (KZT), 5 cars, 1 operator, 1 driver created")


if __name__ == "__main__":
    main()
