"""Сервис бронирований: бизнес-логика, проверка доступности и расчёт стоимости."""
from typing import Collection, List, Optional, Dict, Any
from datetime import date
from dataclasses import dataclass
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.repositories.booking_repository import BookingRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.guest_repository import GuestRepository
from app.repositories.booking_service_repository import BookingServiceRepository
from app.repositories.service_repository import ServiceRepository
from app.repositories.payment_repository import PaymentRepository
from app.services.payment_service import PaymentService
from app.core.validators import PAYMENT_METHODS
from app.models.booking import Booking
from app.models.payment import Payment
from app.schemas.booking import BOOKING_STATUSES
from app.i18n import format_date, t
from app.core.exceptions import (
    NotFoundException, 
    RoomNotAvailableException, 
    ValidationException
)


@dataclass
class CostBreakdown:
    """Детализация стоимости бронирования."""
    room_cost: float
    nights: int
    price_per_night: float
    services: List[Dict[str, Any]]
    services_total: float
    total_cost: float


class BookingService:
    """Бронирования: доступность, стоимость, статусы и платежи."""
    
    DEFAULT_AUTO_PAYMENT_METHOD = "card"
    ROOM_BUFFER_DAYS = 2
    BOOKING_ACTIVE_STATUSES = {"pending", "confirmed"}
    BOOKING_PAID_STATUSES = {"confirmed", "completed"}
    BOOKING_ROOM_RELEVANT_STATUSES = {"pending", "confirmed", "completed"}
    ROOM_STATUS_AVAILABLE = "available"
    ROOM_STATUS_RESERVED = "reserved"
    ROOM_STATUS_TURNOVER = "turnover"
    ROOM_STATUS_OCCUPIED = "occupied"

    def __init__(self, db: Session):
        self.db = db
        self.repository = BookingRepository(db)
        self.room_repository = RoomRepository(db)
        self.guest_repository = GuestRepository(db)
        self.booking_service_repository = BookingServiceRepository(db)
        self.service_repository = ServiceRepository(db)
        self.payment_repository = PaymentRepository(db)
        self.payment_service = PaymentService(db)

    def lock_for_write(self) -> None:
        """Занять базу на запись до чтения данных, от которых зависит запись.

        Иначе два одновременных запроса оба видят свободный номер и оба создают бронь
        или оба меняют один и тот же итог брони.
        Блокировку снимает commit, rollback или закрытие сессии.
        """
        self.db.execute(text("BEGIN IMMEDIATE"))

    def _describe_booking_conflicts(
        self,
        room_id: int,
        check_in: date,
        check_out: date,
        exclude_booking_id: Optional[int] = None,
        ignored_ids: Collection[int] = ()
    ) -> Optional[str]:
        """Сформировать понятное описание пересекающихся бронирований."""
        conflicts = self.repository.get_conflicting_bookings(
            room_id,
            check_in,
            check_out,
            exclude_booking_id,
            buffer_days=self.ROOM_BUFFER_DAYS,
            ignored_ids=ignored_ids
        )
        if not conflicts:
            return None

        conflict_chunks: List[str] = []
        for booking in conflicts[:3]:
            guest_name_parts = []
            if booking.guest and booking.guest.first_name:
                guest_name_parts.append(booking.guest.first_name)
            if booking.guest and booking.guest.last_name:
                guest_name_parts.append(booking.guest.last_name)
            guest_label = " ".join(guest_name_parts).strip() or t("errors.conflict_guest", id=booking.guest_id)
            date_range = f"{format_date(booking.check_in_date)} - {format_date(booking.check_out_date)}"
            conflict_chunks.append(
                t("errors.conflict_item", id=booking.id, dates=date_range, guest=guest_label)
            )

        remaining = len(conflicts) - len(conflict_chunks)
        if remaining > 0:
            conflict_chunks.append(t("errors.conflict_more", count=remaining))

        return "; ".join(conflict_chunks)

    def _room_number(self, room_id: int) -> str:
        """Номер комнаты для сообщений: пользователь не знает id записи."""
        return self.room_repository.get_by_id(room_id).room_number

    def _refresh_room_state(self, room_id: Optional[int]) -> None:
        """Пересчитать статус номера и доступность с учётом буфера."""
        if not room_id:
            return

        room = self.room_repository.get_by_id(room_id)
        if not room:
            return

        today = date.today()
        bookings = [
            b for b in self.repository.get_by_room(room_id)
            if b.status in self.BOOKING_ROOM_RELEVANT_STATUSES
        ]

        new_status = self.ROOM_STATUS_AVAILABLE
        is_available = True

        current_booking = next(
            (
                b for b in bookings
                if b.status in {"pending", "confirmed"}
                and b.check_in_date <= today < b.check_out_date
            ),
            None
        )

        if current_booking:
            new_status = self.ROOM_STATUS_OCCUPIED
            is_available = False
        else:
            upcoming_candidates = sorted(
                (
                    b for b in bookings
                    if b.status in {"pending", "confirmed"} and b.check_in_date >= today
                ),
                key=lambda b: b.check_in_date
            )
            nearest_upcoming = upcoming_candidates[0] if upcoming_candidates else None

            past_candidates = [b for b in bookings if b.check_out_date <= today]
            recent_departure = (
                max(past_candidates, key=lambda b: b.check_out_date)
                if past_candidates
                else None
            )

            arrives_soon = (
                nearest_upcoming
                and (nearest_upcoming.check_in_date - today).days < self.ROOM_BUFFER_DAYS
            )
            just_vacated = (
                recent_departure
                and (today - recent_departure.check_out_date).days < self.ROOM_BUFFER_DAYS
            )

            if arrives_soon or just_vacated:
                new_status = self.ROOM_STATUS_TURNOVER
                is_available = False
            elif nearest_upcoming:
                new_status = self.ROOM_STATUS_RESERVED

        updated = False
        if getattr(room, "status", None) != new_status:
            room.status = new_status
            updated = True
        if room.is_available != is_available:
            room.is_available = is_available
            updated = True

        if updated:
            self.db.add(room)
            self.db.commit()
            self.db.refresh(room)

    def refresh_room_state(self, room_id: int) -> None:
        """Публичный хелпер для синхронизации статуса номера (например, после сидирования)."""
        self._refresh_room_state(room_id)

    def _sync_payments_for_status(self, booking: Booking, old_status: str) -> None:
        """Согласовать связанные платежи при смене статуса брони.

        Подтверждение проводит ожидающие платежи, отмена помечает проведённые к возврату,
        снятие отмены убирает эту пометку. Переход confirmed -> completed платежи не меняет.
        """
        if booking.status == old_status:
            return

        changes: Dict[str, str] = {}
        if booking.status == "cancelled":
            changes["completed"] = "pending_refund"
        if old_status == "cancelled":
            changes["pending_refund"] = "completed"
        if booking.status in self.BOOKING_PAID_STATUSES and old_status not in self.BOOKING_PAID_STATUSES:
            changes["pending"] = "completed"

        for payment in self.payment_service.get_payments_for_booking(booking.id):
            if payment.status in changes:
                self.payment_service.update_status(payment.id, changes[payment.status])
    
    def get_booking(self, booking_id: int) -> Booking:
        """Получить бронь по ID с проверкой существования."""
        booking = self.repository.get_by_id(booking_id)
        if not booking:
            raise NotFoundException("booking", booking_id)
        return booking
    
    def get_all_bookings(self, skip: int = 0, limit: Optional[int] = 100) -> List[Booking]:
        """Получить все брони с пагинацией."""
        return self.repository.get_all(skip, limit)
    
    def search_bookings(
        self,
        guest_id: Optional[int] = None,
        room_id: Optional[int] = None,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> List[Booking]:
        """Найти брони по фильтрам."""
        return self.repository.search(
            guest_id=guest_id,
            room_id=room_id,
            status=status,
            start_date=start_date,
            end_date=end_date
        )
    
    def check_room_availability(
        self,
        room_id: int,
        check_in: date,
        check_out: date,
        exclude_booking_id: Optional[int] = None,
        ignored_ids: Collection[int] = ()
    ) -> bool:
        """Проверить доступность номера в заданном диапазоне дат."""
        # Проверяем даты
        if check_in >= check_out:
            raise ValidationException(t("errors.checkout_after_checkin"))
        
        # Дата заезда не может быть в прошлом (для новой брони, без exclude_booking_id)
        if exclude_booking_id is None and check_in < date.today():
            raise ValidationException(t("errors.checkin_in_past"))
        
        # Проверяем, что номер существует
        room = self.room_repository.get_by_id(room_id)
        if not room:
            raise NotFoundException("room", room_id)
        
        # Ищем пересекающиеся брони
        conflicts = self.repository.get_conflicting_bookings(
            room_id,
            check_in,
            check_out,
            exclude_booking_id,
            buffer_days=self.ROOM_BUFFER_DAYS,
            ignored_ids=ignored_ids
        )
        
        return len(conflicts) == 0
    
    def _stays_before(self, booking: Booking) -> List[int]:
        """Завершённые брони, на плановые даты или буфер которых эта бронь уже приходится.

        Их гости выехали раньше срока, и номер отдан этой брони: продлить её они не мешают,
        даже когда наступил их плановый день выезда.
        """
        return [
            other.id for other in self.repository.get_conflicting_bookings(
                booking.room_id, booking.check_in_date, booking.check_out_date,
                booking.id, buffer_days=self.ROOM_BUFFER_DAYS
            )
            if other.status == "completed"
        ]
    
    def get_available_rooms_for_dates(
        self, 
        check_in: date, 
        check_out: date,
        room_type: Optional[str] = None,
        min_capacity: Optional[int] = None
    ) -> List[Any]:
        """Получить номера, свободные на указанные даты (по пересечениям броней, а не по текущему статусу)."""
        all_rooms = self.room_repository.search(
            room_type=room_type,
            min_capacity=min_capacity
        )
        
        available_rooms = []
        for room in all_rooms:
            if self.check_room_availability(room.id, check_in, check_out):
                available_rooms.append(room)
        
        return available_rooms
    
    def calculate_cost_breakdown(self, booking: Booking) -> CostBreakdown:
        """Посчитать детальную стоимость бронирования."""
        if not booking.check_in_date or not booking.check_out_date:
            return CostBreakdown(
                room_cost=0.0,
                nights=0,
                price_per_night=0.0,
                services=[],
                services_total=0.0,
                total_cost=0.0
            )
        
        # Считаем ночи — даты уже проверены при создании брони
        nights = (booking.check_out_date - booking.check_in_date).days
        if nights <= 0:
            # Не должно случиться при корректной валидации, но подстрахуемся
            nights = 1
        
        # Берём цену номера
        room = self.room_repository.get_by_id(booking.room_id)
        price_per_night = room.price_per_night if room else 0.0
        room_cost = round(price_per_night * nights, 2)
        
        # Подтягиваем услуги брони
        booking_services = self.booking_service_repository.get_by_booking(booking.id)
        services = []
        services_total = 0.0
        
        for bs in booking_services:
            service = self.service_repository.get_by_id(bs.service_id)
            if service:
                services.append({
                    "name": service.name,
                    "quantity": bs.quantity,
                    "unit_price": service.price,
                    "subtotal": bs.subtotal or 0
                })
                services_total += bs.subtotal or 0
        
        services_total = round(services_total, 2)
        total_cost = round(room_cost + services_total, 2)
        
        return CostBreakdown(
            room_cost=room_cost,
            nights=nights,
            price_per_night=price_per_night,
            services=services,
            services_total=services_total,
            total_cost=total_cost
        )
    
    def calculate_booking_cost(self, booking: Booking) -> float:
        """Посчитать итоговую стоимость бронирования."""
        breakdown = self.calculate_cost_breakdown(booking)
        return breakdown.total_cost
    
    def _get_auto_payment_method(self) -> str:
        """Определить способ оплаты для автоматически создаваемых платежей."""
        if self.DEFAULT_AUTO_PAYMENT_METHOD in PAYMENT_METHODS:
            return self.DEFAULT_AUTO_PAYMENT_METHOD
        return PAYMENT_METHODS[0]

    def create_auto_payment(self, booking_id: int, amount: float, status: str = "pending") -> None:
        """Создать платеж по брони (по умолчанию ожидающий), если сумма положительная.

        Вызывать после lock_for_write(). Сохраняет платеж commit, который записывает бронь или услугу.
        """
        amount = round(amount or 0, 2)
        if amount <= 0:
            return

        self.db.add(Payment(
            booking_id=booking_id,
            amount=amount,
            payment_method=self._get_auto_payment_method(),
            status=status
        ))

    def change_total(self, booking_id: int, amount: float) -> None:
        """Изменить итог брони на сумму услуги, не пересчитывая номер по текущей цене.

        Вызывать после lock_for_write(). Сохраняет итог commit, который записывает и саму услугу:
        так они меняются вместе.
        """
        booking = self.repository.get_by_id(booking_id)
        if not booking or not amount:
            return

        booking.total_cost = (booking.total_cost or 0) + amount

    def _ensure_valid_status(self, status: str) -> None:
        """HTML-формы не проходят через схему, поэтому статус проверяется здесь."""
        if status not in BOOKING_STATUSES:
            raise ValidationException(t("errors.invalid_status", allowed=", ".join(BOOKING_STATUSES)))

    def _ensure_guest_exists(self, guest_id: int) -> None:
        if not self.guest_repository.get_by_id(guest_id):
            raise NotFoundException("guest", guest_id)

    def create_booking(self, booking_data: dict) -> Booking:
        """Создать бронь с проверкой доступности и расчётом стоимости."""
        room_id = booking_data.get("room_id")
        guest_id = booking_data.get("guest_id")
        check_in = booking_data.get("check_in_date")
        check_out = booking_data.get("check_out_date")

        self.lock_for_write()

        if "status" in booking_data:
            self._ensure_valid_status(booking_data["status"])
        self._ensure_guest_exists(guest_id)
        
        # Проверяем доступность номера
        if not self.check_room_availability(room_id, check_in, check_out):
            conflicts = self._describe_booking_conflicts(room_id, check_in, check_out)
            raise RoomNotAvailableException(self._room_number(room_id), str(check_in), str(check_out), conflicts)
        
        # Бронь, стоимость и платеж сохраняет один commit: отдельная запись стоимости
        # могла бы затереть сумму услуги, добавленной между ними.
        # Стоимость считается после flush(): услуги брони ищутся по её id
        booking = Booking(**booking_data)
        self.db.add(booking)
        self.db.flush()
        booking.total_cost = self.calculate_booking_cost(booking)
        # Бронь, созданная уже подтверждённой, оплачена так же, как подтверждённая позже
        is_paid = booking.status in self.BOOKING_PAID_STATUSES
        self.create_auto_payment(booking.id, booking.total_cost, "completed" if is_paid else "pending")
        self.db.commit()
        self.db.refresh(booking)

        self._refresh_room_state(room_id)

        return booking
    
    def update_booking(self, booking_id: int, booking_data: dict) -> Booking:
        """Обновить бронь с проверкой доступности."""
        self.lock_for_write()
        booking = self.get_booking(booking_id)
        original_room_id = booking.room_id
        original_status = booking.status

        # None значит "не менять" (см. BaseRepository.update)
        if booking_data.get("status") is not None:
            self._ensure_valid_status(booking_data["status"])
        if booking_data.get("guest_id") is not None:
            self._ensure_guest_exists(booking_data["guest_id"])
        
        # Берём новые значения или оставляем текущие
        room_id = booking_data.get("room_id")
        if room_id is None:
            room_id = booking.room_id
        check_in = booking_data.get("check_in_date") or booking.check_in_date
        check_out = booking_data.get("check_out_date") or booking.check_out_date
        
        # Пересечения важны, если бронь переносят или снова делают активной:
        # правка гостя или статуса номер заново не занимает, отменённая бронь его не держит
        status = booking_data.get("status") or booking.status
        is_moved = (room_id, check_in, check_out) != (
            booking.room_id, booking.check_in_date, booking.check_out_date
        )
        is_reactivated = (
            status in self.BOOKING_ACTIVE_STATUSES
            and booking.status not in self.BOOKING_ACTIVE_STATUSES
        )
        is_extended = (
            (room_id, check_in) == (booking.room_id, booking.check_in_date)
            and booking.status != "cancelled"
            and not is_reactivated
        )
        ignored_ids = self._stays_before(booking) if is_extended else []
        is_available = self.check_room_availability(room_id, check_in, check_out, booking_id, ignored_ids)
        if (is_reactivated or (is_moved and status != "cancelled")) and not is_available:
            conflicts = self._describe_booking_conflicts(room_id, check_in, check_out, booking_id, ignored_ids)
            raise RoomNotAvailableException(self._room_number(room_id), str(check_in), str(check_out), conflicts)
        
        # Обновляем бронь; стоимость считается здесь, а не берётся из запроса
        booking_data = {key: value for key, value in booking_data.items() if key != "total_cost"}
        
        # Пересчитываем стоимость, только если изменились номер или даты:
        # новая цена номера не должна менять уже оформленную бронь.
        # Итог записывается вместе с датами, пока база занята
        if is_moved:
            booking.room_id, booking.check_in_date, booking.check_out_date = room_id, check_in, check_out
            booking.total_cost = self.calculate_booking_cost(booking)
        booking = self.repository.update(booking, booking_data)

        self._sync_payments_for_status(booking, original_status)
        self._refresh_room_state(original_room_id)
        if booking.room_id != original_room_id:
            self._refresh_room_state(booking.room_id)
        
        return booking
    
    def delete_booking(self, booking_id: int) -> None:
        """Удалить бронь вместе со связанными услугами и платежами одним commit."""
        self.lock_for_write()
        booking = self.get_booking(booking_id)
        room_id = booking.room_id
        self.booking_service_repository.delete_by_booking(booking_id)
        self.payment_repository.delete_by_booking(booking_id)
        self.repository.delete(booking)
        self._refresh_room_state(room_id)
    
    def _ensure_can_activate(self, booking: Booking, new_status: str) -> None:
        """Перепроверить пересечения, если бронь снова становится активной.

        При правке брони через update_booking пересечения проверяются всегда.
        """
        if new_status not in self.BOOKING_ACTIVE_STATUSES:
            return
        if booking.status in self.BOOKING_ACTIVE_STATUSES:
            return
        room_id = booking.room_id
        check_in = booking.check_in_date
        check_out = booking.check_out_date
        conflicts = self._describe_booking_conflicts(room_id, check_in, check_out, booking.id)
        if conflicts:
            raise RoomNotAvailableException(self._room_number(room_id), str(check_in), str(check_out), conflicts)

    def update_status(self, booking_id: int, status: str) -> Booking:
        """Сменить статус бронирования."""
        self._ensure_valid_status(status)

        self.lock_for_write()
        booking = self.get_booking(booking_id)
        old_status = booking.status
        self._ensure_can_activate(booking, status)
        updated = self.repository.update(booking, {"status": status})
        self._sync_payments_for_status(updated, old_status)
        self._refresh_room_state(updated.room_id)
        return updated
    
    def recalculate_cost(self, booking_id: int) -> Booking:
        """Пересчитать и сохранить стоимость бронирования."""
        self.lock_for_write()
        booking = self.get_booking(booking_id)
        booking.total_cost = self.calculate_booking_cost(booking)
        self.db.commit()
        self.db.refresh(booking)
        return booking
    
    def get_todays_checkins(self) -> List[Booking]:
        """Получить сегодняшние заезды."""
        return self.repository.get_todays_checkins()
    
    def get_todays_checkouts(self) -> List[Booking]:
        """Получить сегодняшние выезды."""
        return self.repository.get_todays_checkouts()
    
    def get_upcoming_bookings(self, limit: int = 10) -> List[Booking]:
        """Получить ближайшие брони."""
        return self.repository.get_upcoming_bookings(limit)
    
    def get_active_bookings(self) -> List[Booking]:
        """Получить активные брони."""
        return self.repository.get_active_bookings()
    
    def count_bookings(self) -> int:
        """Подсчитать количество броней."""
        return self.repository.count()
    
    def count_by_status(self, status: str) -> int:
        """Подсчитать количество броней по статусу."""
        return len(self.repository.get_by_status(status))
