# VoltDrive: каршеринг электромобилей

VoltDrive: учебный сервис каршеринга. Водитель регистрируется, ищет свободные машины по зоне или радиусу, бронирует авто, начинает и завершает поездку и получает чек. Оплата проходит через mock-сервис. Оператор управляет автопарком, переводит машины на обслуживание и смотрит статистику. Полная спецификация лежит в [SPEC.md](SPEC.md).

## Стек

| Компонент | Технология |
|---|---|
| Backend API | Python 3.12, FastAPI, Pydantic |
| БД | PostgreSQL 16, SQLAlchemy 2.x, Alembic |
| Кэш / блокировки / гео | Redis: кэш списков с TTL, `SET lock:car:{id} NX EX 30`, `GEOSEARCH` |
| Mock-сервис | FastAPI: оплата и телематика (GPS, заряд) |
| Auth | JWT (HS256), bcrypt |
| Frontend | `frontend/index.html` (HTML + vanilla JS) |
| Инфраструктура | Docker, docker compose |
| Тесты | pytest, httpx |

Валюта: все цены, стоимость поездок и платежи указываются в казахстанских тенге (KZT, ₸). Поле `currency` со значением `KZT` есть в тарифах, арендах, платежах и в ответе mock-сервиса `/pay`.

## Структура

```
backend/         API: app/ (роутеры, модели, схемы), alembic/, seed.py, tests/
mock_service/    mock оплаты и телематики
frontend/        index.html и nginx.conf
docker-compose.yml, .env.example, SPEC.md
```

## Запуск

```bash
cp .env.example .env        # перед реальным использованием поменяйте секреты
docker compose up -d --build
```

При старте контейнер `api` сам выполняет `alembic upgrade head` и `python seed.py`. Seed идемпотентен: при повторном запуске данные не дублируются.

| Сервис compose | Порт | Что внутри |
|---|---|---|
| `db` | 5432 | PostgreSQL 16 |
| `redis` | 6379 | Redis 7 |
| `api` | 8000 | FastAPI backend |
| `mock` | 8001 | mock-сервис |
| `frontend` | 8080 | nginx: статика и прокси `/api` |

Ссылки:
- Сайт: http://localhost:8080/ (тот же `index.html` отдаётся и на http://localhost:8000/)
- Swagger UI: http://localhost:8000/docs
- Health: http://localhost:8000/health

Остановить: `docker compose down`. Остановить и удалить данные БД: `docker compose down -v`.

## Тестовые пользователи (seed.py)

| Роль | Email | Пароль |
|---|---|---|
| Оператор | `operator@voltdrive.local` | `operator123` |
| Водитель | `driver@voltdrive.local` | `driver123` |

Seed также создаёт 2 зоны в Алматы («Центр / Алмалы», «Бостандык / Сатпаева»), 2 тарифа («Эконом»: старт 300 ₸ + 75 ₸/мин, «Комфорт»: старт 500 ₸ + 110 ₸/мин) и 5 машин.

## Тесты

Интеграционные тесты (`backend/tests/test_api.py`) работают с поднятым стеком. Они проверяют health, регистрацию и вход, права ролей, список машин с фильтрами, полный цикл аренды (бронь → старт → завершение → оплата через mock), отмену брони и отказ при двойном (в том числе одновременном) бронировании одной машины.

```bash
docker compose exec api pytest -v
```

Тесты создают своих пользователей и возвращают машины в статус `available`, поэтому их можно запускать повторно.

## Примеры curl

```bash
# health
curl http://localhost:8000/health

# регистрация и вход
curl -X POST http://localhost:8000/api/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"name":"Иван","phone":"+79990001122","email":"ivan@example.com","password":"secret123"}'
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"driver@voltdrive.local","password":"driver123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

# свободные машины: в зоне / в радиусе 2 км
curl -H "Authorization: Bearer $TOKEN" 'http://localhost:8000/api/v1/cars?status=available&zone_id=1'
curl -H "Authorization: Bearer $TOKEN" 'http://localhost:8000/api/v1/cars?lat=43.2567&lon=76.9286&radius_km=2'

# бронь → старт → завершение (id аренды берётся из ответа на бронь)
curl -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"car_id":1}' http://localhost:8000/api/v1/rentals
curl -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/rentals/1/start
curl -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/rentals/1/finish

# история поездок
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/rentals

# оператор: статистика и перевод машины на обслуживание
OP=$(curl -s -X POST http://localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"operator@voltdrive.local","password":"operator123"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -H "Authorization: Bearer $OP" http://localhost:8000/api/v1/cars/stats
curl -X PATCH -H "Authorization: Bearer $OP" -H 'Content-Type: application/json' \
  -d '{"status":"maintenance"}' http://localhost:8000/api/v1/cars/3/status

# mock: оплата, телеметрия, отправка телеметрии в API
curl -X POST -H 'Content-Type: application/json' -d '{"rental_id":1,"amount":375,"currency":"KZT"}' http://localhost:8001/pay
curl http://localhost:8001/telemetry/1
curl -X POST -H 'Content-Type: application/json' -d '{}' http://localhost:8001/telemetry/tick
```

## Переменные окружения

Все настройки (БД, Redis, JWT, URL mock-сервиса, сервисный токен для телеметрии) задаются только через `.env`. Полный список с комментариями лежит в [.env.example](.env.example).
