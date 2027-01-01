# StayHub

Educational hotel / hostel management system (rooms, room types, guests, bookings, services, payments, reports). FastAPI + SQLAlchemy + SQLite + Jinja2/Bootstrap 5. A student project on database automation, being polished into a portfolio piece (public repo `GredesCerber/StayHub`).

## Run and test
- All app code lives in `stayhub_package/`; run commands from there.
- Windows quick start: `StayHubLauncher.bat` in the repo root (menu: run server, seed demo data, SQLite console, reset DB). It creates `stayhub_package/venv` and installs `requirements.txt` on first run.
- Manual: `python -m venv venv`, `venv\Scripts\python -m pip install -r requirements.txt`, `python seed_data.py`, `python -m uvicorn app.main:app --reload` -> http://localhost:8000 (API docs at `/docs`).
- Database: SQLite file `stayhub_package/stayhub.db` (git-ignored). Delete it to reset; `seed_data.py` skips tables that already have rows.
- Runtime: Python 3.12+ (checked on 3.15.2 locally, 2026-12-19).

## Layout
- `stayhub_package/app/` - `models/` (SQLAlchemy), `schemas/` (Pydantic), `repositories/` (DB access), `services/` (business rules: overlap check, 2-night turnover window, cost), `routes/` (HTML pages + `/…/api` JSON endpoints per entity), `templates/`, `static/`, `core/` (dependencies, validators, exceptions).
- `stayhub_package/seed_data.py` - demo data.
- `demo/` - the browser demo for GitHub Pages: the unmodified app on Pyodide. `build.py` makes `demo/dist`, `serve.py` shows it locally under `/StayHub/`, `check.mjs` walks through it in Chromium, `tests/` test `bridge.py` (run apart from the app tests: `python -m pytest demo/tests`). The app must not know about the demo.
- `docs/STATUS.md` - current state, plan, next steps.

## Conventions
- UI text lives in `app/locales/{en,ru}/*.json` (bilingual interface, `t()`/`tn()` from `app/i18n.py`); code comments are in Russian; README exists in English (`README.md`) and Russian (`README.ru.md`) with a language switch at the top.
- Commits: short imperative English messages, Conventional Commits style (`feat:`, `fix:`, `docs:`, `test:`, `ci:`).
- Branches + pull requests; never push straight to `main`.

## Approval in this project
- Deploying a public demo needs the user's explicit "да" first. `.github/workflows/demo.yml` publishes only when started by hand on `main`, and only after the owner has switched GitHub Pages on.
- Do not change the repository's visibility and do not create new repositories.

## More
- Current state and next steps: `docs/STATUS.md`.
- Drafts, logs and audit clones stay in a local work folder outside the repository (see the user's projects map), never in the repo.
