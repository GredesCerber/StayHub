"""Репозиторий бронирований для операций с БД."""
from typing import Collection, List, Optional
from datetime import date, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from app.repositories.base_repository import BaseRepository
from app.models.booking import Booking


class BookingRepository(BaseRepository[Booking]):
    """Операции с моделью Booking."""
    
    def __init__(self, db: Session):
        super().__init__(Booking, db)
    
    def get_by_guest(self, guest_id: int) -> List[Booking]:
        """Получить все брони гостя."""
        return self.db.query(Booking).filter(Booking.guest_id == guest_id).all()
    
    def get_by_room(self, room_id: int) -> List[Booking]:
        """Получить все брони номера."""
        return self.db.query(Booking).filter(Booking.room_id == room_id).all()
    
    def get_by_status(self, status: str) -> List[Booking]:
        """Получить брони по статусу."""
        return self.db.query(Booking).filter(Booking.status == status).all()
    
    def get_by_date_range(self, start_date: date, end_date: date) -> List[Booking]:
        """Получить брони в диапазоне дат."""
        return self.db.query(Booking).filter(
            and_(
                Booking.check_in_date >= start_date,
                Booking.check_out_date <= end_date
            )
        ).all()
    
    def get_active_bookings(self) -> List[Booking]:
        """Получить активные брони (pending/confirmed)."""
        return self.db.query(Booking).filter(
            Booking.status.in_(["pending", "confirmed"])
        ).all()
    
    def get_conflicting_bookings(
        self,
        room_id: int,
        check_in: date,
        check_out: date,
        exclude_booking_id: Optional[int] = None,
        buffer_days: int = 0,
        ignored_ids: Collection[int] = ()
    ) -> List[Booking]:
        """Получить брони, пересекающие окно дат с учётом буфера.

        Учитываются активные брони и завершённые, гость которых уже выехал:
        после них номеру тоже нужен буфер. Завершённая раньше срока бронь номер не держит.
        """
        buffer_delta = timedelta(days=buffer_days)
        window_start = check_in - buffer_delta
        window_end = check_out + buffer_delta

        active_statuses = {"pending", "confirmed"}

        query = self.db.query(Booking).filter(
            Booking.room_id == room_id,
            or_(
                Booking.status.in_(active_statuses),
                and_(Booking.status == "completed", Booking.check_out_date <= date.today()),
            ),
            Booking.check_in_date < window_end,
            Booking.check_out_date > window_start,
        )

        if exclude_booking_id:
            query = query.filter(Booking.id != exclude_booking_id)
        if ignored_ids:
            query = query.filter(Booking.id.not_in(ignored_ids))

        return query.all()
    
    def get_todays_checkins(self) -> List[Booking]:
        """Получить сегодняшние заезды."""
        today = date.today()
        return self.db.query(Booking).filter(
            Booking.check_in_date == today,
            Booking.status.in_(["pending", "confirmed"])
        ).all()
    
    def get_todays_checkouts(self) -> List[Booking]:
        """Получить сегодняшние выезды."""
        today = date.today()
        return self.db.query(Booking).filter(
            Booking.check_out_date == today,
            Booking.status.in_(["pending", "confirmed"])
        ).all()
    
    def get_upcoming_bookings(self, limit: int = 10) -> List[Booking]:
        """Получить ближайшие брони."""
        today = date.today()
        return self.db.query(Booking).filter(
            Booking.check_in_date >= today,
            Booking.status.in_(["pending", "confirmed"])
        ).order_by(Booking.check_in_date).limit(limit).all()

    def get_next_active_booking(
        self, room_id: int, reference_date: Optional[date] = None
    ) -> Optional[Booking]:
        """Получить ближайшую активную бронь номера (pending/confirmed)."""
        ref_date = reference_date or date.today()
        return (
            self.db.query(Booking)
            .filter(
                Booking.room_id == room_id,
                Booking.status.in_(["pending", "confirmed"]),
                Booking.check_in_date >= ref_date,
            )
            .order_by(Booking.check_in_date.asc())
            .first()
        )
    
    def search(
        self,
        guest_id: Optional[int] = None,
        room_id: Optional[int] = None,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> List[Booking]:
        """Найти брони по фильтрам."""
        query = self.db.query(Booking)
        
        if guest_id:
            query = query.filter(Booking.guest_id == guest_id)
        if room_id:
            query = query.filter(Booking.room_id == room_id)
        if status:
            query = query.filter(Booking.status == status)
        if start_date:
            query = query.filter(Booking.check_in_date >= start_date)
        if end_date:
            query = query.filter(Booking.check_out_date <= end_date)
        
        return query.order_by(Booking.check_in_date.desc()).all()
