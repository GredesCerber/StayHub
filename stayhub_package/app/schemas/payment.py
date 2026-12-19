from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Literal
from datetime import date


class PaymentBase(BaseModel):
    booking_id: int = Field(..., gt=0, description="ID брони")
    amount: float = Field(..., gt=0, description="Сумма платежа")
    payment_method: Literal["cash", "card", "transfer"] = Field(..., description="Способ оплаты")
    status: Literal["pending", "completed", "refunded"] = Field(
        default="pending", description="Статус платежа"
    )


class PaymentCreate(PaymentBase):
    """Схема создания платежа."""
    pass


class PaymentUpdate(BaseModel):
    """Схема обновления платежа."""
    booking_id: Optional[int] = Field(default=None, gt=0)
    amount: Optional[float] = Field(default=None, gt=0)
    payment_date: Optional[date] = None
    payment_method: Optional[Literal["cash", "card", "transfer"]] = None
    status: Optional[Literal["pending", "completed", "refunded"]] = None


class PaymentFilter(BaseModel):
    """Схема фильтрации платежей."""
    booking_id: Optional[int] = None
    status: Optional[Literal["pending", "completed", "refunded"]] = None
    payment_method: Optional[Literal["cash", "card", "transfer"]] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None


class Payment(PaymentBase):
    """Схема ответа с данными платежа."""
    id: int
    payment_date: Optional[date] = None

    model_config = ConfigDict(from_attributes=True)
