"""Подключение к базе данных StayHub.

Адрес базы берётся из переменной окружения STAYHUB_DB_URL
(по умолчанию — файл stayhub.db в текущем каталоге).
"""
import os

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

SQLALCHEMY_DATABASE_URL = os.getenv("STAYHUB_DB_URL", "sqlite:///./stayhub.db")

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def _ensure_rooms_status_column() -> None:
    """Добавляет колонку status в таблицу rooms при апгрейде существующей БД."""
    with engine.begin() as connection:
        table_exists = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='rooms'")
        ).scalar()
        if not table_exists:
            return

        columns = {
            row[1] for row in connection.execute(text("PRAGMA table_info(rooms)"))
        }
        if "status" not in columns:
            connection.execute(
                text(
                    "ALTER TABLE rooms ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'available'"
                )
            )


def init_db() -> None:
    """Создать таблицы и привести схему существующей БД к актуальной."""
    # Импорт моделей, чтобы они зарегистрировались в метаданных ORM
    from app.models import (  # noqa: F401
        booking,
        booking_service,
        guest,
        payment,
        room,
        room_type,
        service,
    )

    _ensure_rooms_status_column()
    Base.metadata.create_all(bind=engine)
