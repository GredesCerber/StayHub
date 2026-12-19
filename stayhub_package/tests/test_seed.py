"""Заполнение пустой базы до первого запуска сервера."""
import os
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
