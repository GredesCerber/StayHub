"""Репозиторий платежей для операций с БД."""
from typing import List, Optional
from datetime import date
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.repositories.base_repository import BaseRepository
from app.models.payment import Payment


class PaymentRepository(BaseRepository[Payment]):
    """Операции с моделью Payment."""
    
    def __init__(self, db: Session):
        super().__init__(Payment, db)
    
    def get_by_booking(self, booking_id: int) -> List[Payment]:
        """Получить все платежи для брони."""
        return self.db.query(Payment).filter(Payment.booking_id == booking_id).all()
    
    def delete_by_booking(self, booking_id: int) -> int:
        """Удалить все платежи конкретной брони. Без commit: его делает вызывающий код."""
        return self.db.query(Payment).filter(Payment.booking_id == booking_id).delete()

    def get_by_status(self, status: str) -> List[Payment]:
        """Получить платежи по статусу."""
        return self.db.query(Payment).filter(Payment.status == status).all()
    
    def get_by_method(self, payment_method: str) -> List[Payment]:
        """Получить платежи по способу оплаты."""
        return self.db.query(Payment).filter(Payment.payment_method == payment_method).all()
    
    def get_by_date_range(self, start_date: date, end_date: date) -> List[Payment]:
        """Получить платежи в диапазоне дат."""
        return self.db.query(Payment).filter(
            Payment.payment_date >= start_date,
            Payment.payment_date <= end_date
        ).all()
    
    def get_total_revenue(self, status: str = "completed") -> float:
        """Получить суммарную выручку по платежам заданного статуса."""
        result = self.db.query(func.sum(Payment.amount)).filter(
            Payment.status == status
        ).scalar()
        return round(result or 0.0, 2)
    
    def get_revenue_by_method(self) -> dict:
        """Получить выручку в разрезе способов оплаты."""
        results = self.db.query(
            Payment.payment_method,
            func.sum(Payment.amount)
        ).filter(
            Payment.status == "completed"
        ).group_by(Payment.payment_method).all()
        
        return {method: round(amount, 2) for method, amount in results}
    
    def get_recent_payments(self, limit: int = 10, until: Optional[date] = None) -> List[Payment]:
        """Получить последние платежи; until - не позже этого дня, без назначенных на будущее."""
        query = self.db.query(Payment)
        if until:
            query = query.filter(Payment.payment_date <= until)
        return query.order_by(Payment.payment_date.desc(), Payment.id.desc()).limit(limit).all()
    
    def search(
        self,
        booking_id: Optional[int] = None,
        status: Optional[str] = None,
        payment_method: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> List[Payment]:
        """Найти платежи по фильтрам."""
        query = self.db.query(Payment)
        
        if booking_id:
            query = query.filter(Payment.booking_id == booking_id)
        if status:
            query = query.filter(Payment.status == status)
        if payment_method:
            query = query.filter(Payment.payment_method == payment_method)
        if start_date:
            query = query.filter(Payment.payment_date >= start_date)
        if end_date:
            query = query.filter(Payment.payment_date <= end_date)
        
        return query.order_by(Payment.payment_date.desc()).all()
