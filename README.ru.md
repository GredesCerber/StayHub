<p align="right"><a href="README.md">English</a> | <b>Русский</b></p>

# StayHub

[![tests](https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml/badge.svg)](https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Система управления мини-отелем или хостелом: номера и типы номеров, гости, бронирования, дополнительные услуги, платежи и отчёты. Веб-интерфейс на русском языке и REST API с документацией Swagger.

Проект начинался как учебная работа по автоматизации баз данных. Теперь это пример для портфолио: слоистая архитектура, бизнес-правила в одном месте, тесты и CI.

![Панель отчётов](docs/screenshots/dashboard.jpeg)

## Возможности

- **Номера и типы номеров**: справочник типов с вместимостью и ценой по умолчанию, список номеров с фильтрами по типу и доступности, текущий статус номера (свободен, забронирован, подготовка, занят).
- **Гости**: карточки с контактами и документами, поиск по ФИО и электронной почте.
- **Бронирования**: проверка дат, проверка пересечений с другими бронями, двухдневное окно подготовки номера между выездом и следующим заездом, автоматический расчёт стоимости, статусы «в ожидании», «подтверждено», «отменено», «завершено».
- **Услуги**: платные услуги (завтрак, трансфер и т. п.) добавляются к брони с количеством, итог брони пересчитывается.
- **Платежи**: наличные, карта или перевод; при отмене брони её платежи помечаются к возврату.
- **Отчёты**: панель с ключевыми показателями, загрузка номеров, доход по способам оплаты, брони по статусам, популярные услуги.
- **REST API**: JSON-эндпоинты для каждой сущности, интерактивная документация на `/docs`.

| Бронирования | Номера |
|---|---|
| ![Бронирования](docs/screenshots/bookings.jpeg) | ![Номера](docs/screenshots/rooms.jpeg) |
| **Отчёт по доходам** | **Документация API (Swagger)** |
| ![Доходы](docs/screenshots/revenue.jpeg) | ![Документация API](docs/screenshots/api-docs.jpeg) |

## Стек

- **Бэкенд:** Python 3.12+, FastAPI, Pydantic v2
- **База данных:** SQLite через ORM SQLAlchemy 2
- **Фронтенд:** шаблоны Jinja2 на сервере, Bootstrap 5, Bootstrap Icons
- **Тесты:** pytest и TestClient из FastAPI; GitHub Actions на Ubuntu и Windows

## Быстрый запуск (Windows)

Нужны [Python 3.12 или новее](https://www.python.org/downloads/) (в установщике отметьте «Add python.exe to PATH») и Git.

```powershell
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub
.\StayHubLauncher.bat
```

Лаунчер показывает меню. При первом выбранном действии он создаёт виртуальное окружение в `stayhub_package\venv` и ставит зависимости (при следующих запусках только проверяет их):

1. запустить сервер (в браузере откроется http://localhost:8000);
2. заполнить базу демо-данными;
3. открыть базу в консоли SQLite;
4. удалить базу (с подтверждением);
5. выход.

Сначала выберите **2**, чтобы появились демо-данные, затем **1**. Команды работают и без меню: `stayhub_package\stayhub_launcher.bat seed`, `... server`, `... db`, `... reset`.

## Запуск вручную (любая ОС)

```bash
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub/stayhub_package
python -m venv venv
# активируйте виртуальное окружение:
#   Windows PowerShell:  .\venv\Scripts\Activate.ps1
#   Windows cmd.exe:     venv\Scripts\activate.bat
#   Linux/macOS:         source venv/bin/activate
pip install -r requirements.txt
python seed_data.py                  # демо-данные (по желанию)
python -m uvicorn app.main:app --reload
```

Веб-интерфейс: http://localhost:8000, документация API: http://localhost:8000/docs.

База хранится в файле `stayhub_package/stayhub.db`. Другую базу можно задать переменной `STAYHUB_DB_URL`, например `STAYHUB_DB_URL=sqlite:///./demo.db`. Чтобы начать с нуля, удалите файл; `seed_data.py` не трогает таблицы, в которых уже есть данные. Даты демо-данных считаются от сегодняшнего дня, поэтому демо всегда выглядит актуально.

## Тесты

```bash
cd stayhub_package
pip install -r requirements-dev.txt
python -m pytest
```

Тесты работают на временной базе и проверяют все страницы и основные эндпоинты API, правила бронирования (пересечения, окно подготовки, доступность), регрессии по исправленным багам и заполнение пустой базы. CI запускает их на Ubuntu и Windows с Python 3.12 и самым новым Python.

## Архитектура

```
routes/        HTTP-слой: HTML-страницы и JSON-эндпоинты /<сущность>/api
  -> services/       бизнес-правила: доступность, окно подготовки, стоимость, статус номера, синхронизация платежей
    -> repositories/   запросы к базе (SQLAlchemy)
      -> models/         таблицы ORM
schemas/       модели Pydantic для входа и выхода API
templates/     страницы Jinja2 + Bootstrap
```

Правила бронирования коротко:

- номер нельзя забронировать на даты, которые пересекаются с активной бронью; API отвечает `409 Conflict` со списком конфликтов;
- после выезда номеру нужно два дня на подготовку, поэтому следующий заезд возможен не раньше чем через два дня;
- статус номера пересчитывается при создании, изменении и отмене брони.

## Обзор API

| Эндпоинт | Назначение |
|---|---|
| `GET/POST /rooms/api`, `GET/PUT/DELETE /rooms/api/{id}` | номера |
| `GET/POST /room-types/api`, `.../{id}` | типы номеров |
| `GET/POST /guests/api`, `.../{id}` | гости |
| `GET/POST /services/api`, `.../{id}` | услуги |
| `GET/POST /bookings/api`, `.../{id}` | бронирования |
| `GET /bookings/api/availability?room_id=&check_in=&check_out=` | свободен ли номер на эти даты |
| `GET /bookings/api/available-rooms?check_in=&check_out=` | свободные номера на период |
| `GET /bookings/api/{id}/cost` | расчёт стоимости брони |
| `GET/POST /payments/api`, `.../{id}` | платежи |
| `GET /reports/api/summary`, `/occupancy`, `/revenue` | данные отчётов |

Полный интерактивный список: `/docs`.

## Ограничения

Это демонстрационный проект, а не готовая система для работы отеля:

- нет авторизации: любой, кто открыл приложение, может менять данные;
- учёт платежей упрощён: подтверждение брони переводит её ожидающие платежи в завершённые, а изменение услуг брони не меняет платежи;
- статус номера пересчитывается при изменениях броней, а не по расписанию каждый день;
- нет миграций базы (таблицы создаются при запуске), поддерживается только SQLite;
- интерфейс и большинство сообщений на русском языке.

## Структура проекта

```
StayHub/
├── StayHubLauncher.bat         # лаунчер для Windows (вызывает stayhub_package\stayhub_launcher.bat)
├── stayhub_package/
│   ├── app/                    # код приложения (маршруты, сервисы, репозитории, модели, шаблоны)
│   ├── tests/                  # тесты pytest
│   ├── seed_data.py            # демо-данные
│   ├── requirements.txt        # зависимости для запуска
│   └── requirements-dev.txt    # + зависимости для тестов
└── docs/                       # скриншоты, статус проекта
```

## Лицензия

[MIT](LICENSE)
