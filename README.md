<p align="right"><b>English</b> | <a href="README.ru.md">Русский</a></p>

# StayHub

[![tests](https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml/badge.svg)](https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A management system for a small hotel or hostel: rooms and room types, guests, bookings, extra services, payments and reports. A bilingual web interface (English and Russian, switchable in the header) plus a REST API with Swagger docs.

It started as a university project on database automation and is kept as a portfolio piece: layered architecture, business rules enforced in one place, tests and CI.

![Demo: the reports dashboard, the room list filtered by type, a new booking with its computed cost, an overlapping booking rejected with a conflict message, and the language switch](docs/demo/demo-en.gif)

*25 seconds: filter rooms, book one, get an overlapping booking rejected, switch the language.*

![Reports dashboard](docs/screenshots/en/dashboard.jpeg)

## Features

- **Rooms and room types** - a catalogue of room types with default capacity and price, room list with filters by type and availability, live room status (free, reserved, turnover, occupied).
- **Guests** - guest records with contacts and documents, search by name or email.
- **Bookings** - date validation, overlap check against existing bookings, a two-day turnover window between check-out and the next check-in, automatic cost calculation, statuses: pending, confirmed, cancelled, completed.
- **Services** - paid extras (breakfast, transfer, ...) added to a booking with a quantity; the booking total changes by their price.
- **Payments** - cash, card or bank transfer; cancelling a booking marks its payments for refund.
- **Reports** - dashboard with key numbers, room occupancy, revenue by payment method, bookings by status, most popular services.
- **REST API** - JSON endpoints for every entity, interactive docs at `/docs`.
- **Two languages** - the whole interface, validation and error messages in English and Russian. The **EN | RU** switch in the header remembers the choice in a cookie; the first visit follows the browser language (`Accept-Language`), otherwise English. Dates, numbers and amounts are formatted for the chosen language. Demo data comes in both languages too.

| Bookings | Rooms |
|---|---|
| ![Bookings](docs/screenshots/en/bookings.jpeg) | ![Rooms](docs/screenshots/en/rooms.jpeg) |
| **Revenue report** | **API docs (Swagger)** |
| ![Revenue](docs/screenshots/en/revenue.jpeg) | ![API docs](docs/screenshots/en/api-docs.jpeg) |

The demo GIF is re-recorded from seeded demo data with [`docs/demo/record_demo.py`](docs/demo/record_demo.py) (needs Playwright and ffmpeg).

## Tech stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2
- **Database:** SQLite through SQLAlchemy 2 ORM
- **Frontend:** server-rendered Jinja2 templates, Bootstrap 5, Bootstrap Icons
- **Tests:** pytest + FastAPI TestClient; GitHub Actions on Ubuntu and Windows

## Quick start (Windows)

Requirements: [Python 3.12 or newer](https://www.python.org/downloads/) (tick "Add python.exe to PATH" in the installer) and Git.

```powershell
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub
.\StayHubLauncher.bat
```

The launcher shows a menu. The first action you pick creates a virtual environment in `stayhub_package\venv` and installs the dependencies (later runs only check them):

1. start the server (opens http://localhost:8000 in the browser);
2. load demo data;
3. open the database in an SQLite console;
4. delete the database (asks for confirmation);
5. exit.

Pick **2** first to get demo data (it asks for the language of the demo records, `ru` or `en`), then **1**. The commands also work without the menu: `stayhub_package\stayhub_launcher.bat seed en`, `... server`, `... db`, `... reset`.

## Manual start (any OS)

```bash
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub/stayhub_package
python -m venv venv
# activate the virtual environment:
#   Windows PowerShell:  .\venv\Scripts\Activate.ps1
#   Windows cmd.exe:     venv\Scripts\activate.bat
#   Linux/macOS:         source venv/bin/activate
pip install -r requirements.txt
python seed_data.py --lang en        # demo data in English (optional; --lang ru for Russian, the default)
python -m uvicorn app.main:app --reload
```

Open http://localhost:8000 for the web interface and http://localhost:8000/docs for the API.

The database is the file `stayhub_package/stayhub.db`. Set `STAYHUB_DB_URL` to use another one, for example `STAYHUB_DB_URL=sqlite:///./demo.db`. Delete the file to start from scratch; `seed_data.py` skips tables that already have data. Demo dates are relative to today, so the demo always looks current.

## Tests

```bash
cd stayhub_package
pip install -r requirements-dev.txt
python -m pytest
```

The tests run against a temporary database: every page and main API endpoint, booking rules (overlaps, turnover window, availability), regressions for fixed bugs, seeding an empty database, and translations: every page renders in both languages, both dictionaries have the same keys, every key used in code exists, templates contain no hard-coded text, and the language switch works. CI runs them on Ubuntu and Windows with Python 3.12 and the newest Python.

## Architecture

```
routes/        HTTP layer: HTML pages and /<entity>/api JSON endpoints
  -> services/       business rules: availability, turnover window, cost, room status, payment sync
    -> repositories/   database queries (SQLAlchemy)
      -> models/         ORM tables
schemas/       Pydantic models for API input and output
templates/     Jinja2 + Bootstrap pages
locales/       en/ru dictionaries (JSON) for every page and message
```

Booking rules in short:

- a room cannot be booked for dates that overlap an active booking; the API answers `409 Conflict` with the list of conflicts;
- after a check-out the room needs two days for turnover, so the next check-in is possible two days later at the earliest;
- room status is recalculated whenever a booking is created, changed or cancelled.

## API overview

| Endpoint | Purpose |
|---|---|
| `GET/POST /rooms/api`, `GET/PUT/DELETE /rooms/api/{id}` | rooms |
| `GET/POST /room-types/api`, `.../{id}` | room types |
| `GET/POST /guests/api`, `.../{id}` | guests |
| `GET/POST /services/api`, `.../{id}` | services |
| `GET/POST /bookings/api`, `.../{id}` | bookings |
| `GET /bookings/api/availability?room_id=&check_in=&check_out=` | is a room free on these dates |
| `GET /bookings/api/available-rooms?check_in=&check_out=` | free rooms for a date range |
| `GET /bookings/api/{id}/cost` | cost breakdown of a booking |
| `GET/POST /payments/api`, `.../{id}` | payments |
| `GET /reports/api/summary`, `/occupancy`, `/revenue` | report data |

Full, interactive list: `/docs`.

## Known limitations

This is a demo project, not a production system:

- no authentication: anyone who opens the app can change data;
- payment accounting is simplified: confirming a booking, or creating it as confirmed, marks its pending payments as completed, and editing the services of a booking does not adjust payments;
- room status is recalculated on booking changes, not on a daily schedule;
- no database migrations (tables are created on start); SQLite only;
- the language of the demo records is chosen when they are loaded; the API docs (Swagger) are not translated: endpoint and field descriptions are in Russian.

## Project structure

```
StayHub/
├── StayHubLauncher.bat         # Windows launcher (calls stayhub_package\stayhub_launcher.bat)
├── stayhub_package/
│   ├── app/                    # application code (routes, services, repositories, models, templates)
│   ├── tests/                  # pytest tests
│   ├── seed_data.py            # demo data
│   ├── requirements.txt        # runtime dependencies
│   └── requirements-dev.txt    # + test dependencies
└── docs/                       # demo GIFs, screenshots, project status
```

## License

[MIT](LICENSE)
