from app.i18n import t
from pydantic import BaseModel, Field, model_validator, ConfigDict
from typing import Optional, Literal, List, Dict, Any, get_args
from datetime import date

BookingStatus = Literal["pending", "confirmed", "cancelled", "completed"]
BOOKING_STATUSES = get_args(BookingStatus)


class BookingBase(BaseModel):
    guest_id: int = Field(..., gt=0, description="ID гостя")
    room_id: int = Field(..., gt=0, description="ID номера")
    check_in_date: date = Field(..., description="Дата заезда")
    check_out_date: date = Field(..., description="Дата выезда")
    status: BookingStatus = Field(
        default="pending", description="Статус бронирования"
    )
    
    @model_validator(mode='after')
    def validate_dates(self):
        if self.check_out_date <= self.check_in_date:
            raise ValueError(t("errors.checkout_after_checkin"))
        return self


class BookingCreate(BookingBase):
    """Схема создания бронирования."""
    pass


class BookingUpdate(BaseModel):
    """Схема обновления бронирования."""
    guest_id: Optional[int] = Field(default=None, gt=0)
    room_id: Optional[int] = Field(default=None, gt=0)
    check_in_date: Optional[date] = None
    check_out_date: Optional[date] = None
    total_cost: Optional[float] = Field(default=None, ge=0)
    status: Optional[BookingStatus] = None


class BookingFilter(BaseModel):
    """Схема фильтрации бронирований."""
    guest_id: Optional[int] = None
    room_id: Optional[int] = None
    status: Optional[BookingStatus] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None


class AvailabilityCheck(BaseModel):
    """Схема запроса проверки доступности номера."""
    room_id: int = Field(..., gt=0)
    check_in: date
    check_out: date
    
    @model_validator(mode='after')
    def validate_dates(self):
        if self.check_out <= self.check_in:
            raise ValueError(t("errors.checkout_after_checkin"))
        return self


class AvailabilityResponse(BaseModel):
    """Схема ответа о доступности."""
    room_id: int
    available: bool
    check_in: date
    check_out: date


class CostBreakdown(BaseModel):
    """Схема детализации стоимости бронирования."""
    room_cost: float
    nights: int
    price_per_night: float
    services: List[Dict[str, Any]]
    services_total: float
    total_cost: float


class Booking(BaseModel):
    """Схема ответа с данными бронирования.

    Без ограничений ввода: строгая схема ответа превратила бы одну старую запись
    в ошибку 500 для всего списка.
    """
    guest_id: int
    room_id: int
    check_in_date: date
    check_out_date: date
    status: str
    id: int
    total_cost: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)


class BookingWithDetails(Booking):
    """Схема бронирования с деталями гостя и номера."""
    guest_name: Optional[str] = None
    room_number: Optional[str] = None
    room_type: Optional[str] = None
