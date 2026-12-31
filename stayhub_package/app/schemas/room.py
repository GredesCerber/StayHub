from pydantic import BaseModel, Field, ConfigDict
from typing import Optional


class RoomBase(BaseModel):
    room_number: str = Field(..., min_length=1, max_length=10, description="Уникальный номер комнаты")
    room_type: str = Field(..., min_length=1, max_length=100, description="Тип номера")
    capacity: int = Field(default=1, ge=1, le=10, description="Вместимость")
    price_per_night: float = Field(..., gt=0, description="Цена за ночь")
    is_available: bool = Field(default=True, description="Доступен для бронирования")
    description: Optional[str] = Field(default=None, max_length=255, description="Описание номера")


class RoomCreate(RoomBase):
    """Схема создания номера."""
    pass


class RoomUpdate(BaseModel):
    """Схема обновления номера."""
    room_number: Optional[str] = Field(default=None, min_length=1, max_length=10)
    room_type: Optional[str] = Field(default=None, min_length=1, max_length=100)
    capacity: Optional[int] = Field(default=None, ge=1, le=10)
    price_per_night: Optional[float] = Field(default=None, gt=0)
    is_available: Optional[bool] = None
    description: Optional[str] = Field(default=None, max_length=255)


class RoomFilter(BaseModel):
    """Схема фильтрации номеров."""
    room_type: Optional[str] = Field(default=None, min_length=1, max_length=100)
    min_capacity: Optional[int] = Field(default=None, ge=1)
    is_available: Optional[bool] = None
    min_price: Optional[float] = Field(default=None, ge=0)
    max_price: Optional[float] = Field(default=None, ge=0)


class Room(RoomBase):
    """Схема ответа с номером."""
    id: int
    # Записи из форм не проходят ограничения API, поэтому ответ их не повторяет:
    # иначе одна такая запись ломает весь список.
    room_number: str = Field(..., description="Уникальный номер комнаты")
    room_type: str = Field(..., description="Тип номера")
    capacity: int = Field(..., description="Вместимость")
    description: Optional[str] = Field(default=None, description="Описание номера")
    status: str = Field(default="available", description="Текущий статус номера")

    model_config = ConfigDict(from_attributes=True)
