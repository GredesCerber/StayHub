# Status

Updated: 2027-01-02, Claude

## Goal
Bring StayHub (an old student pet project, last push December 2025) to portfolio level for hh.ru and freelance profiles.

Definition of done (user's decision, 2026-12-19):
- the project starts on a clean Windows machine by following the README;
- README in English (`README.md`) and Russian (`README.ru.md`) with a language switch at the top, screenshots, feature list, stack and quick start;
- repository description and topics on GitHub;
- basic tests and CI on GitHub Actions;
- obvious bugs found in the audit are fixed.
A public demo deploy happens only after a separate "да" from the user.

## Audit (2026-12-19)
Clean clone, fresh venv on Python 3.15.2: `pip install -r requirements.txt` works, `seed_data.py` loads demo data, all HTML pages return 200, the UI (Bootstrap 5) looks fine. Seed dates are relative to today, so the demo never looks stale.

Found (confirmed in code or reproduced):
- **500 on `GET /payments/api` after a booking is cancelled**: the service writes payment status `pending_refund`, the Pydantic schema `Literal` does not allow it.
- **500 when deleting a booking that has payments** (every new booking gets an automatic pending payment): payments are not deleted, `NOT NULL` on `payments.booking_id` fails. Same `IntegrityError` 500 when deleting a guest, room or service that is still referenced.
- Re-confirming a cancelled booking skips the overlap check, so a room can be double-booked.
- Booking services: a row is created before the booking is checked to exist (orphans on 404); `quantity` may be negative.
- Room choice for a future date ignores rooms that are busy *today* (filters on the current `is_available` flag instead of date conflicts).
- Deletes are plain `GET` links (a crawler or link prefetch on a public demo can delete data).
- Launcher: `if errorlevel 0` is always true, so a failed seed prints "success".
- Pinned stack is old (FastAPI 0.104.1 / Starlette 0.27). It installs today, but every `TemplateResponse("x.html", {"request": ...})` call uses the old signature, which returns 500 on current FastAPI/Starlette; no `pydantic` pin.
- Hard to test: DB URL `sqlite:///./stayhub.db` hardcoded and tables created at import time; `get_db` defined twice; relative paths to `app/static` and `app/templates`.
- No tests, no CI, README only in Russian and only inside `stayhub_package/`, no screenshots, no repo description or topics.
- Known design quirks (documented, not changed): payment accounting is simplified (confirming a booking marks pending payments as completed); room status is recalculated on booking actions, not daily; the turnover rule is "two free days between check-out and the next check-in"; status changes through the edit form / `PUT` skip payment sync (changed on 2026-12-31, issue #15), and deleting or editing a booking service does not recalculate the total (changed on 2026-12-31, issue #16: the total changes by the price of the service, payments stay as they are); some error messages are in English while the UI is Russian.

## Plan (approved by the user: 2026-12-19)
Goal: a portfolio-ready repo that a recruiter can open, read and run in a few minutes, with green CI.

In scope: the bug fixes listed above (except the "design quirks"), testability, tests, CI, dependency update, bilingual README with screenshots, repo description and topics, a clean-machine run check.
Out of scope: new features, authentication, payment accounting redesign, a migration framework (Alembic), restructuring the `stayhub_package/` folder layout, a public demo deploy (separate "да").
Reopened by the user on 2027-01-01 for exactly three things: a new look, a room-by-day booking grid with report charts, and a prepared (not published) browser demo. Everything else in this line stays out of scope.
Reopened again by the user on 2027-01-01 for four items from a demo visitor's feedback: sorting the Rooms table by column, "Arriving today" / "Leaving today" filters on Rooms, searching Rooms by room number or today's guest, and calmer interface feedback with a revenue comparison against usual in the reports. Not in scope (user's decision): a staff section, shifts, roles or other new sections; the chosen look stays.

Steps (each is one branch and PR, merged after its checks pass):
1. `docs/project-handoff` - `AGENTS.md`, `CLAUDE.md`, this `STATUS.md`.
2. `chore/testability-ci` - on the current pins: DB URL from `STAYHUB_DB_URL` (default unchanged), table creation and the `rooms.status` column fix in one `init_db()` called by the app lifespan and by `seed_data.py`, one `get_db`, absolute paths for templates/static; `requirements-dev.txt` (pytest, httpx); pytest smoke tests on a temp-file SQLite with `with TestClient(app)` (every page 200 on seeded data, main API endpoints, booking overlap and turnover rule, seeding an empty DB); GitHub Actions on Ubuntu + Windows, Python 3.12 and the newest available (the launcher's `py -3` picks the newest installed).
3. `chore/deps-update` - current FastAPI/Starlette/Jinja2/python-multipart, explicit `pydantic` pin, `TemplateResponse(request, name, context)` everywhere, `ConfigDict` in schemas; the step 2 tests must stay green.
4. `fix/audit-bugs` - each bug from the audit list, a regression test first: payment status `pending_refund`, deleting bookings with payments, friendly message instead of 500 for referenced guest/room/service, re-confirm overlap check, booking-service existence check and `quantity >= 1`, room choice by date conflicts; deletes become `POST` forms (dropped first if time runs short); launcher: real success check after seeding and wait for `/health` before opening the browser.
5. `docs/readme` - `README.md` (English) and `README.ru.md` (Russian) in the repo root with the language switch, screenshots in `docs/screenshots/`, features, stack, architecture sketch, quick start (launcher and manual), tests, known limitations; MIT `LICENSE`; old `stayhub_package/README.md` replaced by a link.
6. GitHub metadata - description and topics (`fastapi`, `sqlalchemy`, `sqlite`, `bootstrap`, `jinja2`, `hotel-management`, `python`, `pytest`, `crud`).
7. Final check - fresh clone into a local work folder, run the launcher (seed + server) as a new user would, all pages open, CI green on `main`.

Risks:
- The dependency update can break templates or validation in places the smoke tests miss - mitigated by landing the tests and CI on the old pins first (green baseline), then updating in a separate PR.
- Moving schema setup out of import time can break `seed_data.py` run before the first server start - covered by a test that seeds an empty DB.
- The launcher is a Windows `.bat` and cannot run in CI interactively - checked by hand in step 7; CI covers the Windows Python path.
- Screenshots must contain only demo data (they do: fictional seed names).

## In progress
- none

## Done recently
- 2027-01-02 README: pictures of the room calendar and the room list in both languages, both demo GIFs recorded again on the current screens. `take_pictures.py` takes the two new pictures too.
- 2027-01-02 PR #37, merged at the user's request after a fresh-context review and green CI, demo republished and checked there in Chromium: the room page opens with a calendar of the room; even demo history, no future payments in "Recent payments", the guest who leaves today is named in the occupancy report. Not tried in Firefox, Safari or on a real phone.
- 2027-01-02 PR #36, merged with the user's "да" after green CI, demo republished: live lists, one status filter, search by words in rooms, bookings and guests, revenue bars. Found by two cold walkthroughs in the role of a front desk clerk. Not tried in Firefox, Safari or on a real phone.
- 2027-01-01 PR #34, merged after green CI and the user's "да", demo republished the same day (checked on the public demo in Chromium: Rooms search, today filters, sort headers, inline confirmation): the four feedback items - Rooms search, "Arriving today" / "Leaving today" filters matching the front desk, column sorting on Rooms and Bookings, calmer feedback with the confirmation next to the button, and revenue compared with usual. Tests: `tests/test_rooms_find.py`, `tests/test_revenue_compare.py`. Not tried in Firefox, Safari or on a real phone.
- 2027-01-01 The browser demo is published with the owner's "да": https://gredescerber.github.io/StayHub/ (GitHub Pages, source "GitHub Actions"). Checked there in Chromium, desktop and phone width: first visit to an inner page, booking, refused overlap, reload, reset, both languages. Both READMEs got the demo button (`docs/demo/button.html`).
- 2027-01-01 PR #31: README in both languages in a new order (what it can do, how it looks, try it, what is inside, limits, the rest folded), a banner, new GIFs and screenshots. Pictures are taken by `docs/demo/take_pictures.py`.
- 2027-01-01 PR #30: browser demo in `demo/`: the unmodified app on Pyodide, static files for GitHub Pages under `/StayHub/`. Every visitor has their own made-up data in their own browser, a note about it, a reset and a language choice. Checked by `demo/check.mjs` in Chromium (ten visitor paths, among them a new release for someone who has been there before, a reset with two tabs, a failed download, no network); not tried in Firefox, Safari or on a real phone.
- 2027-01-01 PR #29: front desk as the home page: arrivals, departures and tomorrow, with payment, confirmation and check-out one click away; the booking grid (`/?view=board`) and the floors (`/?view=floors`); charts in the reports, drawn as SVG by the templates. Rules are not copied: the grid asks `BookingService` for the turnover window. Tests: `tests/test_ui_desk.py` and the report tests.
- 2027-01-01 PR #28: new look on every page: white page, black bold type, an orange header, one colour per room type.
- 2027-01-01 Last round of fixes, each with regression tests (`tests/test_reports.py`, `tests/test_stays_and_totals.py`, `tests/test_launcher.py`): a stay can be extended after the previous guest left early; a booking created as confirmed or completed settles its payment, as confirming it later does; the totals of the services report cover all services, and the table says when it is a top 10; past occupancy counts completed stays by their planned nights, also after an early departure; a room taken off sale is shown as "Not available" in the room list and the occupancy report; a pending payment gets the date of the day it is settled; the launcher clears the previous answer before it asks to delete the database (checked only by reading the file on Linux). `pytest` on Linux: 349 passed, 2 skipped.
- 2026-12-31 PR #26: requests that come at the same time (a double click on delete, two services added, a service changed while the booking is moved, recalculated, created or deleted) no longer lose a service from the booking total or count it twice. These changes take the write lock before reading and save the total in one commit with the row; the second delete answers 404. A booking or an added service is saved in one commit with its pending payment, and a booking is deleted in one commit with its services and payments. The room part of the total is still the price at the time of creating, moving or recalculating, and totals that were wrong before are not corrected by themselves ("Recalculate" does it). Tests in `tests/test_stays_and_totals.py` run the second request at a fixed point of the first one. `pytest` on Linux: 326 passed, 2 skipped.
- 2026-12-31 PR #24, daily work of the administrator, with tests in `tests/test_ui_daily_work.py`: after saving, the list names the record and marks its row (`?saved=ID`, `redirect_saved()`); the new payment form shows the pending payments of the chosen booking and suggests the rest to pay; a free room with a later booking says "Available, booked from ..."; the home page opens with today's arrivals and departures (departures now include pending bookings). Both demo GIFs and the Russian `rooms` screenshot retaken.
- 2026-12-31 PR #25: the rest of the small findings (#18), with tests. Demo totals are calculated by the app (nights plus services) and demo payments follow them, rounded to cents; demo bookings are skipped when their guests or rooms are not in the database, or when payments or booking services are left over; a zero id is no longer accepted as a room or a service in an edit; the payments page opens with a payment that has no booking; the occupancy range reads the bookings once and is limited to 366 days; the launcher stops when the dependencies cannot be installed and says when the server does not answer, also that port 8000 may be in use. `pytest` on Linux: 289 passed, 2 skipped (the launcher tests run only on Windows).
- 2026-12-31 Demo totals and payments in `seed_data.py` equal the calculated cost (#18), checked by a test in `tests/test_seed.py`; both demo GIFs and the `bookings`, `dashboard`, `revenue`, `rooms` screenshots retaken in both languages.
- 2026-12-31 PR #22, interface, with tests in `tests/test_ui.py`: below 768 px table rows are cards, so nothing is hidden to the right; 44 px table buttons on a phone; dark text on cyan and a white menu; accessible names for icon buttons; a 404 page in a browser instead of JSON (the API is unchanged); blue payment buttons; the booking total on the page of its services.
- 2026-12-31 PR #20, merged after green CI and the user's approval. Full check as a new user (README from scratch, browser, both languages), fixed with regression tests: parallel requests could double-book a room; the turnover window was ignored after a completed stay, and a room vacated today with a later booking looked available; a cancelled booking could not be edited once its dates were taken; `null` dates in `PUT` crashed; amounts were not rounded to cents; a revenue period with one boundary was ignored; renaming a room type left its rooms with the old name. `main` with both PRs: 255 tests.
- 2026-12-31 PR #19, merged after green CI and the user's approval, each with regression tests: unticked checkboxes are saved (#10); rejected forms show the reason and keep the input (#11); empty fields no longer show "None" (#12); optional fields can be cleared (#13); response schemas have no input limits, and forms check the same limits as the API, in an edit form only for the changed fields (#14); the booking form and `PUT` sync payments on a status change: confirming settles pending payments, cancelling marks paid ones for refund, leaving `cancelled` takes that mark off, `confirmed` to `completed` changes nothing (#15); the total is recalculated only when the room or the dates change or with the "Recalculate" button, and adding, editing or removing a service changes it by the price of that service (#16); pages show all records (#17); a payment cannot be moved to a missing booking (#18, first item; the filter tests use real parameters); Russian guest names and room types are matched in any case, so the defaults of a Russian room type work again.
- 2026-12-22 After an independent review of PR #9, fixed with regression tests (164 tests): a rejected booking form crashed on the date 9999-12-31 or a huge guest id; an unknown guest or status could be saved through the forms (and an unknown guest through `PUT`).
- 2026-12-22 Fixed with regression tests (156 tests): the conflict message named the room id instead of the room number; a rejected booking form (new and edit) lost the entered guest, room and status; the footer year was fixed at 2025 (PR #9).
- 2026-12-22 Demo GIFs `docs/demo/demo-en.gif` / `demo-ru.gif` at the top of the READMEs, recorded by `docs/demo/record_demo.py` (PR #9).
- 2026-12-19 Step 1: handoff files (PR #2).
- 2026-12-19 Step 2: testability refactor, pytest suite, CI on Ubuntu + Windows (PR #3).
- 2026-12-19 Step 3: dependencies updated to FastAPI 0.168 / Starlette 1.11 / SQLAlchemy 2.1 (PR #4).
- 2026-12-19 Step 4: audit bugs fixed with regression tests, 64 tests (PR #5).
- 2026-12-19 Step 5: bilingual README with screenshots, MIT license; `seed_data.py` no longer crashes on a cp1251 console and exits 1 on errors.
- 2026-12-19 Step 6: repository description and topics set on GitHub.
- 2026-12-19 Step 7: fresh clone, `StayHubLauncher.bat seed` created the venv, installed dependencies and loaded demo data; every page served 200.
- 2026-12-21 Bilingual interface (PR #7, merged after green CI and the user's "да"): every template, flash/validation/API error message, status label and report caption goes through `t()`; EN | RU switch in the navbar; `seed_data.py --lang en`; screenshots retaken in both languages.

## Decisions
- 2027-01-02 - The room page is a six-week calendar of that room next to its form (`DeskService.room_plan()`, `templates/rooms/plan.html`), drawn with the cells, bars and rules of the front desk grid. "Can be taken again from ..." is checked in tests against what the booking rule really accepts. Floor tiles open this page instead of the booking or an empty booking form: one more click to those, but every click on a room leads to the same place.
- 2027-01-02 - Demo data has 112 bookings (was 64), so that the previous months earn about as much as the last one. New rows are at the end, old booking numbers did not change.
- 2027-01-02 - Lists change without a page reload: `static/js/live-list.js` fetches the same page and replaces its `data-live` parts (rooms, bookings, payments). Plain links and the form still work without the script, and a failed request falls back to following the link. No JSON endpoint and no second rendering of a row.
- 2027-01-02 - Rooms have one `status` filter (arrival, departure, free, busy) instead of two lists that were both marked as selected; the old `is_available` and `today` addresses redirect to it. This replaces the switch-off-by-second-click decision of 2027-01-01.
- 2027-01-02 - Search matches the beginning of words in any order ("Орлов Павел"), in rooms, bookings and guests. Typos are not corrected.
- 2027-01-01 - Rooms filters "Arriving today" / "Leaving today" take their rooms from `DeskService.arrivals()` / `departures()`, the lists the front desk shows, not from the room state: a room with a departure and an arrival on the same day shows the state "arrival", so the state alone would undercount departures. `ListFilter` keys may now return several values, and a filter without an "All" link is switched off by clicking it again.
- 2027-01-01 - Rooms search matches the room number or the guest who stays, arrives or leaves today; the guest of a later booking of a free room is not matched.
- 2027-01-01 - Revenue compared with usual: the last 30 complete days (or the chosen period, cut at yesterday) against the three previous periods of the same length; "more" or "less" only outside their lowest and highest totals, no verdict when one of them has fewer than 3 payments. The basis (dates and range) is always shown.
- 2027-01-01 - Delete and status confirmations open next to the button (`static/js/confirm.js`); the form keeps a plain `confirm()` fallback in `onsubmit` if the script does not load.
- 2026-12-31 - SQLite foreign keys stay off: links are checked in the services, which also explain a refusal. Turning them on could break work with an existing database that already holds a broken link.
- 2026-12-21 - i18n without Babel/gettext: flat JSON dictionaries `app/locales/<lang>/<area>.json`, `t(key, **params)` and `tn(key, count)` (plural forms separated by `|`: 2 in en, 3 in ru) in `app/i18n.py`. Why: about 300 strings, no compile step or extra dependency, a completeness test is a set comparison, and per-area files let several people edit without conflicts (advisor review agreed). Language per request: cookie `stayhub_lang` -> `Accept-Language` -> English, set by a pure ASGI middleware into a ContextVar, so services and Pydantic validators translate their messages too (API `detail` follows the request language). Dates/numbers/money formatted by small hand-written filters (`fmt_date`, `fmt_money`, `fmt_number`); currency stays `$` in both languages.
- 2026-12-21 - Demo data in both languages (`seed_data.py --lang en|ru`, default `ru`, launcher asks): same rows, numbers and dates, only texts differ, so English screenshots show no Cyrillic. Swagger descriptions stay Russian (out of scope).
- 2026-12-19 - Plan approved; add an MIT license; keep `AGENTS.md`, `CLAUDE.md` and `docs/STATUS.md` in the public repo (user's decision).
- 2026-12-19 - Update the dependencies (advisor review) - 2023 pins break on current FastAPI and look stale in a showcase repo; done in its own PR after a green test baseline.
- 2026-12-19 - Keep the `stayhub_package/` layout and the launcher - the user's quick start depends on it; moving files would churn the history for no reader benefit.

## Next steps
The project is finished (the user's decision, 2027-01-02). Only real breakage gets fixed; anything new starts with the user.
- After a change in the app or in `demo/`, the public demo stays as it was until the `demo` workflow is started by hand on `main`; that needs the user's "да" each time.
- The open questions below are ideas and known limits, not planned work.

## Open questions
- From the walkthroughs: no filter by number of guests; typos in a name are not corrected.
- #16: store the nightly price on the booking? A date change and the "Recalculate" button still use the current room price. Needs a new column, and the project has no migrations.
- #17: paging? Lists now show the newest first (bookings by check-in date, payments by date); all records are still on one page.
- There is no check-in mark: a guest counts as staying from the day of arrival. Needs a new column or status.
- The real check-out date of a guest who leaves early is not stored, only the planned one. On the planned day and the day after, a new booking of the room is still refused and the room shows "Turnover". Changing the check-out date of the finished booking to the real one avoids it. Needs a new column.
- Should taking a room off sale stop new bookings? Now it is only a mark (the grid does not offer such a room, the booking form accepts it with a note): bookings are checked by dates, and the next change of a booking in this room clears the mark, because the same field holds the calculated availability. Needs a new column.

## Gotchas
- The built-in browser of the Claude app cannot run the demo: it refuses to register the service worker ("An unknown error occurred when fetching the script") although `sw.js` is served with 200. The demo now says that the browser blocked its background helper instead of calling it old.
- Retake the screenshots and the banner: `python docs/demo/take_pictures.py` (the same needs, without ffmpeg). `docs/screenshots/*/api-docs.jpeg` is taken by hand.
- Re-record the demo GIF after UI changes: `python docs/demo/record_demo.py` (dev-only; needs `requirements.txt`, Playwright - tested with 1.63.0 - its Chromium, and ffmpeg on PATH). It uses its own temporary database and server. The GIF is assembled from screenshots, so timings are set in the script; a changed selector or room type name in the seed data needs the script updated.
- Run the app and tests from `stayhub_package/`.
- Without `STAYHUB_DB_URL` the app and `seed_data.py` use `./stayhub.db` in the current directory.
- Screenshots in `docs/screenshots/en/` (English UI, `--lang en` data) and `docs/screenshots/ru/` (Russian UI and data) are 1280 wide (`phone-*` 390) at 2x, JPEG; retake both sets if the UI changes.
- New UI text: add the key to both `app/locales/en/<area>.json` and `ru/<area>.json`; never call `t()` at import time (the string would freeze in English); JS strings via `{{ t(...)|tojson }}` (`|forceescape` inside HTML attributes). Tests run with `i18n.STRICT = True`, so a missing key fails the page test.
