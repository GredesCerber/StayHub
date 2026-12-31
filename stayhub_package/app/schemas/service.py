from pydantic import BaseModel, Field, ConfigDict
from typing import Optional


class ServiceBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Название услуги")
    description: Optional[str] = Field(default=None, max_length=255, description="Описание услуги")
    price: float = Field(..., ge=0, description="Цена услуги")
    is_active: bool = Field(default=True, description="Услуга активна")


class ServiceCreate(ServiceBase):
    """Схема создания услуги."""
    pass


class ServiceUpdate(BaseModel):
    """Схема обновления услуги."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=255)
    price: Optional[float] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class ServiceFilter(BaseModel):
    """Схема фильтрации услуг."""
    name: Optional[str] = None
    is_active: Optional[bool] = None
    min_price: Optional[float] = Field(default=None, ge=0)
    max_price: Optional[float] = Field(default=None, ge=0)


class Service(BaseModel):
    """Схема ответа с услугой.

    Без ограничений ввода: строгая схема ответа превратила бы одну старую запись
    в ошибку 500 для всего списка.
    """
    name: str
    description: Optional[str] = None
    price: float
    is_active: bool
    id: int

    model_config = ConfigDict(from_attributes=True)
