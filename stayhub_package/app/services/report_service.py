"""Сервис отчётов: агрегации и статистика."""
from typing import Dict, List, Any, Optional
from datetime import date, timedelta
from dataclasses import dataclass
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from app.repositories.room_repository import RoomRepository
from app.repositories.guest_repository import GuestRepository
from app.repositories.booking_repository import BookingRepository
from app.repositories.payment_repository import PaymentRepository
from app.repositories.booking_service_repository import BookingServiceRepository
from app.repositories.service_repository import ServiceRepository
from app.core.exceptions import ValidationException
from app.i18n import t
from app.models.booking import Booking
from app.models.payment import Payment


@dataclass
class DashboardStats:
    """Метрики для дашборда."""
    total_rooms: int
    available_rooms: int
    total_guests: int
    total_bookings: int
    active_bookings: int
    total_revenue: float
    todays_checkins: int
    todays_checkouts: int
    pending_payments: int


@dataclass
class OccupancyReport:
    """Отчёт по загрузке номеров."""
    total_rooms: int
    occupied_rooms: int
    available_rooms: int
    occupancy_rate: float
    room_details: List[Dict[str, Any]]


@dataclass
class RevenueReport:
    """Отчёт по выручке."""
    total_revenue: float
    revenue_by_method: Dict[str, float]
    recent_payments: List[Any]
    payment_count: int
    monthly_revenue: Dict[str, float]


@dataclass
class RevenuePeriod:
    start: date
    end: date
    total: float
    count: int


@dataclass
class RevenueComparison:
    """Доход за период рядом с обычным: тремя такими же периодами перед ним.

    verdict: more, usual, less - или thin, когда в каком-то из прошлых периодов слишком мало платежей для вывода.
    """

    current: RevenuePeriod
    previous: List[RevenuePeriod]
    verdict: str
    min_payments: int

    @property
    def low(self) -> float:
        return min(period.total for period in self.previous)

    @property
    def high(self) -> float:
        return max(period.total for period in self.previous)

    @property
    def days(self) -> int:
        return (self.current.end - self.current.start).days + 1


@dataclass
class ServiceUsageReport:
    """Отчёт по использованию услуг: список популярных ограничен, итоги - по всем услугам."""
    most_used_services: List[Dict[str, Any]]
    service_count: int
    total_service_revenue: float


class ReportService:
    """Отчёты и статистика по бронированиям, платежам и услугам."""

    MAX_RANGE_DAYS = 366
    TOP_SERVICES = 10

    def __init__(self, db: Session):
        self.db = db
        self.room_repository = RoomRepository(db)
        self.guest_repository = GuestRepository(db)
        self.booking_repository = BookingRepository(db)
        self.payment_repository = PaymentRepository(db)
        self.booking_service_repository = BookingServiceRepository(db)
        self.service_repository = ServiceRepository(db)
    
    def get_dashboard_stats(self) -> DashboardStats:
        """Получить метрики для дашборда."""
        return DashboardStats(
            total_rooms=self.room_repository.count(),
            available_rooms=len(self.room_repository.get_available_rooms()),
            total_guests=self.guest_repository.count(),
            total_bookings=self.booking_repository.count(),
            active_bookings=len(self.booking_repository.get_active_bookings()),
            total_revenue=self.payment_repository.get_total_revenue(),
            todays_checkins=len(self.booking_repository.get_todays_checkins()),
            todays_checkouts=len(self.booking_repository.get_todays_checkouts()),
            pending_payments=len(self.payment_repository.get_by_status("pending"))
        )
    
    @staticmethod
    def _occupying_statuses(day: date) -> List[str]:
        """Статусы броней, занимающих номер в этот день: завершённая занимала его только в прошлом."""
        statuses = ["pending", "confirmed"]
        return statuses + ["completed"] if day < date.today() else statuses
    
    def get_occupancy_report(self, target_date: Optional[date] = None) -> OccupancyReport:
        """Получить загрузку номеров на выбранную дату."""
        if target_date is None:
            target_date = date.today()
        
        rooms = self.room_repository.get_all(limit=None)
        room_details = []
        occupied_count = 0
        
        # Завершённых на дату может быть две: гость выехал раньше срока, и номер занял следующий -
        # показываем его, поэтому более поздний заезд встаёт в словарь последним
        current = {
            booking.room_id: booking
            for booking in self.db.query(Booking).options(joinedload(Booking.guest)).filter(
                Booking.check_in_date <= target_date,
                Booking.check_out_date > target_date,
                Booking.status.in_(self._occupying_statuses(target_date))
            ).order_by(Booking.check_in_date)
        }

        for room in rooms:
            current_booking = current.get(room.id)
            is_occupied = current_booking is not None
            if is_occupied:
                occupied_count += 1
            
            room_details.append({
                "room": room,
                "is_occupied": is_occupied,
                "current_booking": current_booking,
                "guest": current_booking.guest if current_booking else None
            })
        
        total_rooms = len(rooms)
        occupancy_rate = (occupied_count / total_rooms * 100) if total_rooms > 0 else 0
        
        return OccupancyReport(
            total_rooms=total_rooms,
            occupied_rooms=occupied_count,
            available_rooms=total_rooms - occupied_count,
            occupancy_rate=round(occupancy_rate, 2),
            room_details=room_details
        )
    
    def get_occupancy_by_date_range(
        self, 
        start_date: date, 
        end_date: date
    ) -> List[Dict[str, Any]]:
        """Получить динамику загрузки за диапазон дат (не длиннее MAX_RANGE_DAYS)."""
        days_count = (end_date - start_date).days + 1
        if days_count > self.MAX_RANGE_DAYS:
            raise ValidationException(t("errors.range_too_long", max=self.MAX_RANGE_DAYS))

        # Номера и брони читаются один раз на весь диапазон, а не на каждый день
        room_ids = {room.id for room in self.room_repository.get_all(limit=None)}
        bookings = self.db.query(Booking).filter(
            Booking.room_id.in_(room_ids),
            Booking.check_in_date <= end_date,
            Booking.check_out_date > start_date,
            Booking.status.in_(self._occupying_statuses(start_date))
        ).all()

        occupancy_data = []
        for offset in range(days_count):
            current_date = start_date + timedelta(days=offset)
            statuses = self._occupying_statuses(current_date)
            occupied = len({
                booking.room_id for booking in bookings
                if booking.check_in_date <= current_date < booking.check_out_date and booking.status in statuses
            })
            occupancy_data.append({
                "date": current_date,
                "occupancy_rate": round(occupied / len(room_ids) * 100, 2) if room_ids else 0,
                "occupied_rooms": occupied,
                "available_rooms": len(room_ids) - occupied
            })
        
        return occupancy_data
    
    def get_revenue_report(
        self, 
        start_date: Optional[date] = None, 
        end_date: Optional[date] = None
    ) -> RevenueReport:
        """Получить отчёт по выручке."""
        # Берём завершённые платежи; границы периода можно задать по одной
        payments = self.payment_repository.search(
            status="completed", start_date=start_date, end_date=end_date
        )
        
        total_revenue = round(sum(p.amount for p in payments), 2)
        
        # Доходы по способам оплаты
        revenue_by_method = {}
        for payment in payments:
            method = payment.payment_method
            if method not in revenue_by_method:
                revenue_by_method[method] = 0
            revenue_by_method[method] += payment.amount
        
        # Помесячные доходы
        monthly_revenue = {}
        for payment in payments:
            month_key = payment.payment_date.strftime("%Y-%m")
            if month_key not in monthly_revenue:
                monthly_revenue[month_key] = 0
            monthly_revenue[month_key] += payment.amount
        
        # Сортируем помесячную выручку по дате
        monthly_revenue = {month: round(amount, 2) for month, amount in sorted(monthly_revenue.items())}
        
        return RevenueReport(
            total_revenue=total_revenue,
            revenue_by_method={method: round(amount, 2) for method, amount in revenue_by_method.items()},
            recent_payments=self.payment_repository.get_recent_payments(10, until=date.today()),
            payment_count=len(payments),
            monthly_revenue=monthly_revenue
        )
    
    # Сравнение с обычным: сколько прошлых периодов берём и сколько платежей в каждом нужно для вывода
    COMPARE_PERIODS = 3
    COMPARE_MIN_PAYMENTS = 3
    COMPARE_DEFAULT_DAYS = 30

    def _revenue_period(self, start: date, end: date) -> RevenuePeriod:
        payments = self.payment_repository.search(status="completed", start_date=start, end_date=end)
        return RevenuePeriod(start, end, round(sum(p.amount for p in payments), 2), len(payments))

    def get_revenue_comparison(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        today: Optional[date] = None,
    ) -> Optional[RevenueComparison]:
        """Сравнить доход за период с тремя такими же периодами перед ним.

        Считаем только прошедшие дни: сегодняшний ещё не закончился и занизил бы сумму.
        Без дат - последние 30 полных дней. None - в периоде нет ни одного прошедшего дня.
        """
        yesterday = (today or date.today()) - timedelta(days=1)
        end = min(end_date, yesterday) if end_date else yesterday
        try:
            start = start_date or end - timedelta(days=self.COMPARE_DEFAULT_DAYS - 1)
            if start > end:
                return None
            length = timedelta(days=(end - start).days + 1)
            previous = [
                self._revenue_period(start - length * step, end - length * step)
                for step in range(1, self.COMPARE_PERIODS + 1)
            ]
        except OverflowError:  # период у самого начала календаря или длиной в тысячелетия: сравнивать не с чем
            return None
        current = self._revenue_period(start, end)
        if any(period.count < self.COMPARE_MIN_PAYMENTS for period in previous):
            verdict = "thin"
        elif current.total > max(period.total for period in previous):
            verdict = "more"
        elif current.total < min(period.total for period in previous):
            verdict = "less"
        else:
            verdict = "usual"
        return RevenueComparison(current, previous, verdict, self.COMPARE_MIN_PAYMENTS)

    def get_service_usage_report(self) -> ServiceUsageReport:
        """Получить статистику использования услуг."""
        used = self.booking_service_repository.get_most_used_services(limit=None)
        
        service_details = []
        total_revenue = 0
        
        for service_id, usage_count, revenue in used:
            service = self.service_repository.get_by_id(service_id)
            if service:
                service_details.append({
                    "service": service,
                    "usage_count": usage_count,
                    "total_revenue": round(revenue or 0, 2)
                })
                total_revenue += revenue or 0
        
        return ServiceUsageReport(
            most_used_services=service_details[:self.TOP_SERVICES],
            service_count=len(service_details),
            total_service_revenue=round(total_revenue, 2)
        )
    
    def get_booking_statistics(self) -> Dict[str, Any]:
        """Получить статистику по бронированиям."""
        return {
            "total": self.booking_repository.count(),
            "pending": len(self.booking_repository.get_by_status("pending")),
            "confirmed": len(self.booking_repository.get_by_status("confirmed")),
            "cancelled": len(self.booking_repository.get_by_status("cancelled")),
            "completed": len(self.booking_repository.get_by_status("completed")),
            "upcoming": self.booking_repository.get_upcoming_bookings(10),
            "todays_checkins": self.booking_repository.get_todays_checkins(),
            "todays_checkouts": self.booking_repository.get_todays_checkouts()
        }
