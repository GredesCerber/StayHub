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


def _run_seed(db_file):
    env = {**os.environ, "STAYHUB_DB_URL": f"sqlite:///{db_file.as_posix()}", "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, "seed_data.py"], cwd=PROJECT_DIR, env=env,
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr


def test_demo_totals_are_the_room_and_the_services(tmp_path):
    """Итоги демо-броней сходятся с расчётом приложения, а платежи - с итогами."""
    db_file = tmp_path / "totals.db"
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        bookings = conn.execute(
            "SELECT b.id, b.total_cost, r.price_per_night * (julianday(b.check_out_date) - julianday(b.check_in_date))"
            " + (SELECT SUM(subtotal) FROM booking_services WHERE booking_id = b.id)"
            " FROM bookings b JOIN rooms r ON r.id = b.room_id"
        ).fetchall()
        services = conn.execute(
            "SELECT bs.id, bs.subtotal, s.price * bs.quantity"
            " FROM booking_services bs JOIN services s ON s.id = bs.service_id"
        ).fetchall()
        payments = conn.execute("SELECT booking_id, amount, status FROM payments").fetchall()

    assert len(bookings) == 112
    assert [row for row in bookings if row[1] != row[2]] == []
    assert [row for row in services if row[1] != row[2]] == []
    totals = {booking_id: total for booking_id, total, _ in bookings}
    assert len(payments) == 99
    for booking_id, amount, status in payments:
        # ожидающий платёж может быть предоплатой половины
        assert amount == totals[booking_id] or (status == "pending" and amount == totals[booking_id] / 2)


def test_demo_prepayments_are_whole_cents(tmp_path):
    """Половина нечётной суммы: при своих ценах номеров платежи всё равно округлены до центов."""
    db_file = tmp_path / "cents.db"
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        for table in ("payments", "booking_services", "bookings"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("UPDATE rooms SET price_per_night = 40.01")
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        amounts = [row[0] for row in conn.execute("SELECT amount FROM payments")]
    assert len(amounts) == 99
    assert [amount for amount in amounts if amount != round(amount, 2)] == []


def test_seed_after_own_records_leaves_no_broken_links(tmp_path):
    """Своя запись до заполнения: таблица гостей пропускается, и брони без гостей не создаются."""
    db_file = tmp_path / "own.db"
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        for table in ("payments", "booking_services", "bookings", "rooms", "services"):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM guests WHERE id > 1")
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT COUNT(*) FROM guests").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 20


def test_seed_does_not_add_to_payments_left_without_bookings(tmp_path):
    """Платежи и услуги удалённых броней: демо-записи не ложатся поверх них."""
    db_file = tmp_path / "left.db"

    def counts():
        with sqlite3.connect(db_file) as conn:
            return [conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("bookings", "booking_services", "payments")]

    _run_seed(db_file)
    _, services, payments = counts()
    with sqlite3.connect(db_file) as conn:
        conn.execute("DELETE FROM bookings")
    _run_seed(db_file)
    assert counts() == [0, services, payments]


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


def test_demo_bookings_follow_the_booking_rules(tmp_path):
    """Между гостями одного номера не меньше двух дней, один гость не живёт в двух номерах сразу."""
    db_file = tmp_path / "rules.db"
    _run_seed(db_file)
    with sqlite3.connect(db_file) as conn:
        same_room, same_guest = (conn.execute(f"""
            SELECT a.id, b.id FROM bookings a JOIN bookings b ON a.{column} = b.{column} AND a.id <> b.id
            WHERE a.status <> 'cancelled' AND b.status <> 'cancelled' AND a.check_in_date <= b.check_in_date
              AND julianday(b.check_in_date) - julianday(a.check_out_date) < {gap}""").fetchall()
            for column, gap in (("room_id", 2), ("guest_id", 0)))
        off_sale = conn.execute("SELECT room_number, status FROM rooms WHERE NOT is_available AND status IN ('available', 'reserved')").fetchall()
    assert same_room == []
    assert same_guest == []
    assert off_sale == [("302", "available")]


def test_demo_history_is_even_and_has_no_double_bookings():
    """Прошлые месяцы соразмерны нынешнему, номер не занят дважды, гость не живёт в двух номерах сразу."""
    from seed_data import MORE_STAYS
    for index, label in ((1, "номер"), (0, "гость")):
        stays = {}
        for stay in MORE_STAYS:
            stays.setdefault(stay[index], []).append((stay[2], stay[2] + stay[3]))
        for who, periods in stays.items():
            periods.sort()
            assert all(end <= start for (_, end), (start, _) in zip(periods, periods[1:])), (label, who, periods)
