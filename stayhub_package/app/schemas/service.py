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


class Service(ServiceBase):
    """Схема ответа с услугой."""
    id: int
    # Записи из форм не проходят ограничения API, поэтому ответ их не повторяет:
    # иначе одна такая запись ломает весь список.
    name: str = Field(..., description="Название услуги")
    description: Optional[str] = Field(default=None, description="Описание услуги")

    model_config = ConfigDict(from_attributes=True)
