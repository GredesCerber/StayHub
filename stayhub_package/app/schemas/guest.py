from app.i18n import t
from pydantic import BaseModel, Field, field_validator, ConfigDict
from typing import Optional

from app.core.validators import EMAIL_PATTERN, validate_email


class GuestBase(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=50, description="Имя гостя")
    last_name: str = Field(..., min_length=1, max_length=50, description="Фамилия гостя")
    email: str = Field(..., max_length=100, description="Адрес электронной почты")
    phone: Optional[str] = Field(default=None, max_length=20, description="Телефон")
    address: Optional[str] = Field(default=None, max_length=255, description="Адрес")
    id_document: Optional[str] = Field(default=None, max_length=50, description="Номер документа")
    
    @field_validator('email')
    @classmethod
    def validate_email_format(cls, v):
        if not validate_email(v):
            raise ValueError(t("errors.invalid_email"))
        return v


class GuestCreate(GuestBase):
    """Схема создания гостя."""
    pass


class GuestUpdate(BaseModel):
    """Схема обновления гостя."""
    first_name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    last_name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    email: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=20)
    address: Optional[str] = Field(default=None, max_length=255)
    id_document: Optional[str] = Field(default=None, max_length=50)
    
    @field_validator('email')
    @classmethod
    def validate_email_format(cls, v):
        if v is not None and not validate_email(v):
            raise ValueError(t("errors.invalid_email"))
        return v


class GuestFilter(BaseModel):
    """Схема фильтрации гостей."""
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class Guest(BaseModel):
    """Схема ответа с данными гостя.

    Без ограничений ввода: строгая схема ответа превратила бы одну старую запись
    в ошибку 500 для всего списка.
    """
    first_name: str
    last_name: str
    email: str
    phone: Optional[str] = None
    address: Optional[str] = None
    id_document: Optional[str] = None
    id: int

    model_config = ConfigDict(from_attributes=True)
