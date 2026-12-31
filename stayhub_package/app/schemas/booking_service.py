from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class BookingServiceBase(BaseModel):
    booking_id: int
    service_id: int
    quantity: int = Field(default=1, ge=1, description="Количество (не меньше 1)")


class BookingServiceCreate(BookingServiceBase):
    pass


class BookingServiceUpdate(BaseModel):
    booking_id: Optional[int] = None
    service_id: Optional[int] = None
    quantity: Optional[int] = Field(default=None, ge=1)
    subtotal: Optional[float] = None


class BookingService(BaseModel):
    """Схема ответа с услугой брони.

    Без ограничений ввода: строгая схема ответа превратила бы одну старую запись
    в ошибку 500 для всего списка.
    """
    booking_id: int
    service_id: int
    quantity: int
    id: int
    subtotal: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)
