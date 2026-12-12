# VoltDrive — спецификация сервиса каршеринга

## 1. Роли

| Роль | Код | Описание |
|---|---|---|
| Водитель | `user` | Регистрация, поиск авто, бронь, аренда, оплата, история |
| Оператор автопарка | `operator` | Управление авто, статусы, статистика |
| Mock-сервис | `mock` | Эмуляция оплаты и телематики (GPS, заряд) |

## 2. Функциональные требования

| № | Роль | Требование |
|---|---|---|
| FR-01 | user | Регистрация и вход (JWT) |
| FR-02 | user | Просмотр доступных авто по координатам/зоне |
| FR-03 | user | Бронирование авто |
| FR-04 | user | Отмена брони |
| FR-05 | user | Старт аренды |
| FR-06 | user | Завершение аренды с расчётом стоимости |
| FR-07 | user | Просмотр истории поездок |
| FR-08 | operator | Добавление/редактирование авто |
| FR-09 | operator | Перевод авто в статус `maintenance` |
| FR-10 | operator | Просмотр статистики |
| FR-11 | mock | Оплата поездки |
| FR-12 | mock | Обновление GPS-координат авто |

Формула стоимости: `total_price = unlock_fee + price_per_min × ceil((ended_at − started_at) / 60 с)`.

Валюта: все цены тарифов, стоимость поездок и платежи указываются в казахстанских тенге (KZT, ₸). Код валюты `currency = "KZT"` хранится в tariffs, rentals и payments и возвращается в ответах API.

## 3. Схема БД (PostgreSQL)

### users
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| name | VARCHAR(100) | NOT NULL |
| phone | VARCHAR(20) | UNIQUE, NOT NULL |
| email | VARCHAR(255) | UNIQUE, NOT NULL |
| password_hash | VARCHAR(255) | NOT NULL |
| role | VARCHAR(20) | `user` / `operator`, DEFAULT `user` |
| created_at | TIMESTAMPTZ | DEFAULT now() |

### zones
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| name | VARCHAR(100) | UNIQUE, NOT NULL |
| center_lat | NUMERIC(9,6) | NOT NULL |
| center_lon | NUMERIC(9,6) | NOT NULL |
| radius_km | NUMERIC(6,2) | > 0 |

### tariffs
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| name | VARCHAR(50) | UNIQUE, NOT NULL |
| price_per_min | NUMERIC(10,2) | ≥ 0, ₸ |
| unlock_fee | NUMERIC(10,2) | ≥ 0, ₸ |
| currency | VARCHAR(3) | DEFAULT `KZT`, только `KZT` |

### cars
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| plate_number | VARCHAR(15) | UNIQUE, NOT NULL |
| model | VARCHAR(100) | NOT NULL |
| zone_id | INT | FK → zones.id |
| tariff_id | INT | FK → tariffs.id |
| status | VARCHAR(20) | `available` / `reserved` / `in_use` / `maintenance` |
| lat | NUMERIC(9,6) | |
| lon | NUMERIC(9,6) | |
| battery_pct | SMALLINT | 0–100 |

### rentals (центральная)
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| user_id | INT | FK → users.id |
| car_id | INT | FK → cars.id |
| tariff_id | INT | FK → tariffs.id |
| status | VARCHAR(20) | `reserved` / `active` / `completed` / `cancelled` |
| started_at | TIMESTAMPTZ | NULL до старта |
| ended_at | TIMESTAMPTZ | NULL до завершения |
| total_price | NUMERIC(10,2) | NULL до завершения, ₸ |
| currency | VARCHAR(3) | DEFAULT `KZT`, только `KZT` |

### payments
| Поле | Тип | Ограничения |
|---|---|---|
| id | SERIAL | PK |
| rental_id | INT | FK → rentals.id |
| amount | NUMERIC(10,2) | ≥ 0, ₸ |
| currency | VARCHAR(3) | DEFAULT `KZT`, только `KZT` |
| status | VARCHAR(20) | `pending` / `paid` / `failed` |
| external_tx_id | VARCHAR(100) | ID транзакции mock |
| created_at | TIMESTAMPTZ | DEFAULT now() |

### Связи
- users 1 — N rentals
- cars 1 — N rentals
- tariffs 1 — N rentals, tariffs 1 — N cars
- zones 1 — N cars
- rentals 1 — N payments

### Переходы статусов
| Действие | rentals.status | cars.status |
|---|---|---|
| Бронь | → `reserved` | `available` → `reserved` |
| Отмена брони | `reserved` → `cancelled` | → `available` |
| Старт | `reserved` → `active` | → `in_use` |
| Завершение | `active` → `completed` | → `available` |
| Обслуживание | — | → `maintenance` |

## 4. REST API

Базовый префикс `/api/v1`. Авторизация: `Authorization: Bearer <JWT>`.

### Auth
| Метод | Путь | Роль | Запрос (JSON) | Ответ (JSON) |
|---|---|---|---|---|
| POST | `/auth/register` | все | `name, phone, email, password` | `id, name, email, role` |
| POST | `/auth/login` | все | `email, password` | `access_token, token_type` |
| GET | `/auth/me` | user, operator | — | `id, name, phone, email, role` |

### Cars
| Метод | Путь | Роль | Запрос (JSON / query) | Ответ (JSON) |
|---|---|---|---|---|
| GET | `/cars` | user, operator | query: `lat, lon, radius_km` или `zone_id`, `status` | `[ {id, plate_number, model, zone_id, tariff_id, status, lat, lon, battery_pct} ]` |
| GET | `/cars/{id}` | user, operator | — | объект car |
| POST | `/cars` | operator | `plate_number, model, zone_id, tariff_id, lat, lon, battery_pct` | объект car |
| PATCH | `/cars/{id}` | operator | любые поля car | объект car |
| PATCH | `/cars/{id}/status` | operator | `status` | объект car |
| POST | `/cars/{id}/telemetry` | mock | `lat, lon, battery_pct` | `ok` |
| GET | `/cars/stats` | operator | — | `total, by_status{}, active_rentals, revenue_total, rentals_today, currency` |

### Rentals
| Метод | Путь | Роль | Запрос (JSON) | Ответ (JSON) |
|---|---|---|---|---|
| POST | `/rentals` | user | `car_id` | `id, car_id, tariff_id, status=reserved, currency=KZT` |
| POST | `/rentals/{id}/cancel` | user | — | `id, status=cancelled` |
| POST | `/rentals/{id}/start` | user | — | `id, status=active, started_at` |
| POST | `/rentals/{id}/finish` | user | — | `id, status=completed, ended_at, total_price, currency=KZT, payment{id, status, amount, currency, external_tx_id}` |
| GET | `/rentals` | user | query: `status` | `[ {id, car_id, status, started_at, ended_at, total_price, currency} ]` |
| GET | `/rentals/{id}` | user, operator | — | объект rental |

### Tariffs / Zones / Health
| Метод | Путь | Роль | Ответ (JSON) |
|---|---|---|---|
| GET | `/tariffs` | все | `[ {id, name, price_per_min, unlock_fee, currency} ]` |
| POST | `/tariffs` | operator | запрос `name, price_per_min, unlock_fee` |
| GET | `/zones` | все | `[ {id, name, center_lat, center_lon, radius_km} ]` |
| POST | `/zones` | operator | запрос `name, center_lat, center_lon, radius_km` |
| GET | `/health` (без префикса) | все | `status, db, redis` |

### Mock-сервис (отдельный)
| Метод | Путь | Запрос (JSON) | Ответ (JSON) |
|---|---|---|---|
| POST | `/pay` | `rental_id, amount, currency=KZT` | `external_tx_id, status (paid/failed), amount, currency` |
| POST | `/telemetry/tick` | `car_id?` | отправляет `POST /api/v1/cars/{id}/telemetry` |
| GET | `/health` | — | `status` |

### Коды ошибок
| Код | Случай |
|---|---|
| 400 | Неверный переход статуса |
| 401 | Нет/невалидный JWT |
| 403 | Недостаточно прав роли |
| 404 | Объект не найден |
| 409 | Авто уже забронировано (блокировка Redis) |
| 502 | Mock-сервис недоступен |

## 5. Стек

| Компонент | Технология |
|---|---|
| Backend API | Python 3.12, FastAPI, Pydantic |
| БД | PostgreSQL 16 |
| ORM / миграции | SQLAlchemy 2.x, Alembic |
| Кэш | Redis: список авто, тарифы, зоны (TTL) |
| Блокировка | Redis `SET lock:car:{id} NX EX 30` при бронировании |
| Гео-данные | Redis GEO: `GEOADD cars:geo`, `GEOSEARCH` по радиусу |
| Mock-сервис | Отдельный лёгкий FastAPI (оплата + телематика) |
| Auth | JWT (HS256), bcrypt |
| Frontend | Один файл `index.html` (HTML + vanilla JS, fetch) |
| Контейнеризация | Docker, docker-compose |
| Тесты | pytest, httpx |

### Сервисы docker-compose
| Сервис | Порт | Зависит от |
|---|---|---|
| `db` (postgres) | 5432 | — |
| `redis` | 6379 | — |
| `api` | 8000 | db, redis |
| `mock` | 8001 | api |
| `frontend` (nginx) | 8080 | api |
