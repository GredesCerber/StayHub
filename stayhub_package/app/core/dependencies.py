"""Зависимости (DI) для приложения StayHub."""
from typing import Generator
from fastapi import Depends
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.services.room_type_service import RoomTypeService


def get_db() -> Generator[Session, None, None]:
    """Зависимость сессии БД."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_room_colors(db: Session = Depends(get_db)) -> dict[str, int]:
    """Цвета типов номеров для страницы, см. RoomTypeService.color_map."""
    return RoomTypeService(db).color_map()
