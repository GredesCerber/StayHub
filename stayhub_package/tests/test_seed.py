"""Заполнение пустой базы до первого запуска сервера."""
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]


def test_seed_creates_schema_in_empty_db(tmp_path):
    db_file = tmp_path / "fresh.db"
    env = {
        **os.environ,
        "STAYHUB_DB_URL": f"sqlite:///{db_file.as_posix()}",
        "PYTHONIOENCODING": "utf-8",
    }
    for _ in range(2):  # повторный запуск не должен падать и дублировать данные
        result = subprocess.run(
            [sys.executable, "seed_data.py"], cwd=PROJECT_DIR, env=env,
            capture_output=True, text=True, encoding="utf-8",
        )
        assert result.returncode == 0, result.stderr
    assert db_file.exists()

    with sqlite3.connect(db_file) as conn:
        rooms = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
        bookings = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    assert rooms == 20
    assert bookings > 0


def test_english_demo_data_matches_russian(tmp_path):
    """--lang en даёт те же записи (номера, цены, брони), только тексты на английском."""
    snapshots = {}
    for lang in ("ru", "en"):
        db_file = tmp_path / f"{lang}.db"
        env = {**os.environ, "STAYHUB_DB_URL": f"sqlite:///{db_file.as_posix()}",
               "PYTHONIOENCODING": "utf-8"}
        result = subprocess.run(
            [sys.executable, "seed_data.py", "--lang", lang], cwd=PROJECT_DIR, env=env,
            capture_output=True, text=True, encoding="utf-8",
        )
        assert result.returncode == 0, result.stderr
        with sqlite3.connect(db_file) as conn:
            snapshots[lang] = {
                "rooms": conn.execute("SELECT room_number, capacity, price_per_night FROM rooms ORDER BY id").fetchall(),
                "bookings": conn.execute("SELECT guest_id, room_id, status, total_cost FROM bookings ORDER BY id").fetchall(),
                "payments": conn.execute("SELECT booking_id, amount, status FROM payments ORDER BY id").fetchall(),
                "texts": [row for table, cols in (
                    ("room_types", "name, description"), ("rooms", "room_type, description"),
                    ("guests", "first_name, last_name, address"), ("services", "name, description"),
                ) for row in conn.execute(f"SELECT {cols} FROM {table}").fetchall()],
            }
    for key in ("rooms", "bookings", "payments"):
        assert snapshots["en"][key] == snapshots["ru"][key], key
    english_text = " ".join(str(v) for row in snapshots["en"]["texts"] for v in row)
    assert not re.search(r"[А-Яа-яЁё]", english_text)
    assert re.search(r"[А-Яа-яЁё]", " ".join(str(v) for row in snapshots["ru"]["texts"] for v in row))


def test_demo_totals_match_the_calculated_cost(tmp_path):
    """Итог демо-брони равен номеру по цене за ночь плюс услуги, оплаченное равно итогу."""
    db_file = tmp_path / "totals.db"
    env = {**os.environ, "STAYHUB_DB_URL": f"sqlite:///{db_file.as_posix()}",
           "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, "seed_data.py"], cwd=PROJECT_DIR, env=env,
        capture_output=True, text=True, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db_file) as conn:
        stored = dict(conn.execute("SELECT id, total_cost FROM bookings"))
        calculated = dict(conn.execute("""
            SELECT b.id, ROUND(r.price_per_night * (julianday(b.check_out_date) - julianday(b.check_in_date)), 2)
                         + (SELECT COALESCE(SUM(s.price * bs.quantity), 0)
                            FROM booking_services bs JOIN services s ON s.id = bs.service_id
                            WHERE bs.booking_id = b.id)
            FROM bookings b JOIN rooms r ON r.id = b.room_id"""))
        paid = conn.execute("SELECT booking_id, amount FROM payments WHERE status IN ('completed', 'refunded')").fetchall()
    assert stored == calculated
    assert paid
    assert all(amount == stored[booking_id] for booking_id, amount in paid)
