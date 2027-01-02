<p align="center">
  <img src="docs/demo/banner-en.png" width="100%" alt="StayHub, front desk for a small hotel">
</p>

<h1 align="center">StayHub</h1>

<p align="center"><b>English</b> | <a href="README.ru.md">Русский</a></p>

<p align="center">A front desk for a small hotel or hostel: who arrives and leaves today, which rooms are free, who owes what.</p>

<p align="center">
  <a href="https://gredescerber.github.io/StayHub/"><img src="docs/demo/button-en.png" height="48" alt="Try it in the browser"></a><br>
  <sub>Runs on your side, with made-up guests. Nothing to install; the first visit downloads about 14 MB.</sub>
</p>

<p align="center">
  <a href="https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml"><img src="https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT"></a>
</p>

<p align="center">
  <img src="docs/demo/demo-en.gif" alt="A click on a free day of the booking grid opens a booking with the room and date filled in; the new booking appears on the grid; an overlapping one is refused with a conflict message; then the floors, the reports and the language switch">
</p>

<p align="center"><i>26 seconds: book a room from the grid, get an overlapping booking refused, look at the floors and reports, switch the language.</i></p>

## What it can do

- **Front desk**: today's arrivals and departures and tomorrow's guests on one page. Taking a payment, confirming a booking and checking a guest out start right there.
- **Booking grid and floors**: rooms by day with bookings, the two-day turnover window and rooms off sale. A click on a free day starts a booking. The other view shows every room today, floor by floor.
- **Bookings**: date validation, overlap check against existing bookings, a two-day turnover window between check-out and the next check-in, automatic cost calculation, statuses: pending, confirmed, cancelled, completed.
- **Services and payments**: paid extras (breakfast, transfer, ...) change the booking total. Cash, card or bank transfer; cancelling a booking marks the payments already made for refund.
- **Guests, rooms and room types**: guest search by name, phone or email; the room and booking lists are searched, filtered (arriving or leaving today, free now) and sorted without page reloads; every room has its own calendar: who stays, until when, and the first date it can be booked again; a catalogue of room types with default capacity and price.
- **Reports**: occupancy by day, two weeks back and two ahead, revenue by month and by payment method, the most popular services.
- **Two languages**: the whole interface, dates, amounts and error messages in English and Russian, switched in the header. The first visit follows the browser language, later ones your choice.

## How it looks

| Booking grid, 30 days | Floors |
|---|---|
| ![Booking grid for 30 days](docs/screenshots/en/grid.jpeg) | ![Rooms today, floor by floor](docs/screenshots/en/floors.jpeg) |
| **One room, day by day** | **Rooms: search, filters, sorting** |
| ![Calendar of room 203 with the next free dates](docs/screenshots/en/room.jpeg) | ![List of rooms with arrivals and departures of the day](docs/screenshots/en/rooms.jpeg) |
| **Reports** | **Bookings** |
| ![Reports with the occupancy chart](docs/screenshots/en/dashboard.jpeg) | ![List of bookings with filters](docs/screenshots/en/bookings.jpeg) |

On a phone:

| Today's work | Booking grid | Bookings |
|---|---|---|
| ![Today's arrivals and departures on a phone](docs/screenshots/en/phone-desk.jpeg) | ![Booking grid on a phone](docs/screenshots/en/phone-grid.jpeg) | ![Bookings on a phone](docs/screenshots/en/phone-bookings.jpeg) |

## Try it

The quickest way is the [live demo](https://gredescerber.github.io/StayHub/). To run it on your own computer:

On Windows with [Python 3.12 or newer](https://www.python.org/downloads/) (tick "Add python.exe to PATH" in the installer) and Git:

```powershell
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub
.\StayHubLauncher.bat
```

Pick **2** first to get demo data (it asks for the language of the demo records, `ru` or `en`), then **1**: the program opens at http://localhost:8000. For Linux and macOS see "Manual start" below.

## What is interesting inside

Python, FastAPI, SQLAlchemy and SQLite, with pages rendered on the server. Everything the pages keep is also available through a JSON API with Swagger docs at `/docs`.

- **Two people cannot book the same room at once.** The check and the save happen under one database write lock, so of two simultaneous requests the second sees the first and is refused: [`booking_service.py`](stayhub_package/app/services/booking_service.py), [the test with six requests at the same moment](stayhub_package/tests/test_stays_and_totals.py).
- **The grid and the booking form agree.** The screen takes the turnover rule from the service that accepts bookings, and a test compares the offered days with the accepted ones: [`desk_service.py`](stayhub_package/app/services/desk_service.py), [`test_ui_desk.py`](stayhub_package/tests/test_ui_desk.py).
- **Charts without a chart library.** Python calculates the points, the templates draw SVG, and every chart can also be read as a table: [`charts.py`](stayhub_package/app/charts.py), [`charts.html`](stayhub_package/app/templates/reports/charts.html).
- **Translations that cannot go missing.** Plain JSON dictionaries, and the tests fail on a missing key, a missing plural form or Russian text left in a template: [`i18n.py`](stayhub_package/app/i18n.py), [`test_i18n.py`](stayhub_package/tests/test_i18n.py).
- **The same program runs without a server.** A browser build starts the unmodified application on Python inside the page, this is how the [live demo](https://gredescerber.github.io/StayHub/) works: [`demo/`](demo).

## Limits

This is a demo project, not a production system:

- no authentication: anyone who opens the app can change data;
- payment accounting is simplified: confirming a booking, or creating it as confirmed, marks its pending payments as completed, and adding a service makes a pending payment, but changing or removing a service does not adjust payments;
- the stored room status (the API, the "Available now" filter of the rooms and the "Available rooms" figure in the reports) is recalculated on booking changes, not on a daily schedule; the front desk, the grid and the floors work it out for today;
- a room taken off sale is not offered by the grid, but the booking form still accepts it, with a note;
- no database migrations (tables are created on start); SQLite only;
- the language of the demo records is chosen when they are loaded; the API docs (Swagger) are not translated: endpoint and field descriptions are in Russian;
- the desk marks check-out but not check-in: a guest counts as staying from the day of arrival.

## Details

It started as a university project on database automation and is kept as a portfolio piece: layered architecture, business rules enforced in one place, tests and CI.

<details>
<summary><b>Launcher (Windows)</b></summary>

The launcher shows a menu. The first action you pick creates a virtual environment in `stayhub_package\venv` and installs the dependencies (later runs only check them):

1. start the server (opens http://localhost:8000 in the browser);
2. load demo data;
3. open the database in an SQLite console;
4. delete the database (asks for confirmation);
5. exit.

Pick **2** first to get demo data (it asks for the language of the demo records, `ru` or `en`), then **1**. The commands also work without the menu: `stayhub_package\stayhub_launcher.bat seed en`, `... server`, `... db`, `... reset`.

</details>

<details>
<summary><b>Manual start (any OS)</b></summary>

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

</details>

<details>
<summary><b>Browser demo</b></summary>

The demo is a set of static files for GitHub Pages: Python ([Pyodide](https://pyodide.org)) runs the application in the visitor's browser, and every visitor has their own made-up data. Building it takes Python, Node.js and the internet.

```bash
python demo/build.py    # puts the files into demo/dist
python demo/serve.py    # shows them at http://localhost:8200/StayHub/
```

The first visit downloads about 14 MB. It takes Chrome or Edge 112, Firefox 114, Safari 16.4 or newer; it has been tried only in Chromium so far.

</details>

<details>
<summary><b>Tests</b></summary>

```bash
cd stayhub_package
pip install -r requirements-dev.txt
python -m pytest
```

The tests run against a temporary database: every page and main API endpoint, booking rules (overlaps, turnover window, availability), regressions for fixed bugs, seeding an empty database, and translations: every page renders in both languages, both dictionaries have the same keys, every key used in code exists, templates contain no Russian text outside the dictionaries, and the language switch works. CI runs them on Ubuntu and Windows with Python 3.12 and the newest Python.

The browser demo has its own: `python -m pytest demo/tests`, and `node demo/check.mjs` walks through the built demo in Chromium (it needs Node.js and `npm install --prefix demo playwright`).

</details>

<details>
<summary><b>API</b></summary>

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

![API docs (Swagger)](docs/screenshots/en/api-docs.jpeg)

</details>

<details>
<summary><b>Architecture and booking rules</b></summary>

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

### Tech stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2
- **Database:** SQLite through SQLAlchemy 2 ORM
- **Frontend:** server-rendered Jinja2 templates, Bootstrap 5, Bootstrap Icons
- **Tests:** pytest + FastAPI TestClient; GitHub Actions on Ubuntu and Windows

### Project structure

```
StayHub/
├── StayHubLauncher.bat         # Windows launcher (calls stayhub_package\stayhub_launcher.bat)
├── stayhub_package/
│   ├── app/                    # application code (routes, services, repositories, models, templates)
│   ├── tests/                  # pytest tests
│   ├── seed_data.py            # demo data
│   ├── requirements.txt        # runtime dependencies
│   └── requirements-dev.txt    # + test dependencies
├── demo/                       # the browser demo: build, local server, checks
└── docs/                       # demo GIFs, screenshots, project status
```

</details>

<details>
<summary><b>Pictures</b></summary>

The GIF and the pictures are retaken from seeded demo data with [`docs/demo/record_demo.py`](docs/demo/record_demo.py) (needs Playwright and ffmpeg) and [`docs/demo/take_pictures.py`](docs/demo/take_pictures.py).

</details>

## License

[MIT](LICENSE)
