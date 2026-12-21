"""Общие фикстуры: отдельная временная SQLite-база с демо-данными."""
import os
import tempfile
from pathlib import Path

import pytest

# Адрес базы нужно задать до импорта приложения: движок создаётся при импорте.
_TMP_DIR = Path(tempfile.mkdtemp(prefix="stayhub-tests-"))
os.environ["STAYHUB_DB_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"

from fastapi.testclient import TestClient  # noqa: E402

from app import i18n  # noqa: E402
from app.main import app  # noqa: E402
from seed_data import seed_database  # noqa: E402


# В тестах отсутствующий ключ перевода - ошибка, а не ключ на странице.
i18n.STRICT = True


@pytest.fixture(scope="session")
def client():
    seed_database()
    with TestClient(app) as test_client:
        yield test_client
