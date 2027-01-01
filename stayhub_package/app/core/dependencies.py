"""Зависимости (DI) для приложения StayHub."""
import re
from typing import Generator
from fastapi import Depends
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models.booking import Booking
from app.models.payment import Payment
from app.services.desk_service import describe_stay
from app.services.room_type_service import RoomTypeService


def get_db() -> Generator[Session, None, None]:
    """Зависимость сессии БД."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_outcome(
    done: str | None = None, paid: str | None = None, error: str | None = None, db: Session = Depends(get_db)
) -> dict:
    """Что показать после действия со стойки: адрес приносит номер брони или платежа либо текст отказа."""
    booking = _by_id(db, Booking, done)
    return {
        "done": booking, "stay": describe_stay(booking) if booking else None,
        "paid": _by_id(db, Payment, paid), "error": error,
    }


def _by_id(db: Session, model, value: str | None):
    return db.get(model, int(value)) if re.fullmatch(r"[0-9]{1,18}", value or "") else None


def get_room_colors(db: Session = Depends(get_db)) -> dict[str, int]:
    """Цвета типов номеров для страницы, см. RoomTypeService.color_map."""
    return RoomTypeService(db).color_map()
