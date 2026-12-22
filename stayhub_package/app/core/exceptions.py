"""Пользовательские исключения приложения StayHub."""
from typing import Optional
from fastapi import HTTPException, status

from app.i18n import format_date, t


class StayHubException(HTTPException):
    """Базовый класс исключений StayHub."""
    def __init__(self, detail: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(status_code=status_code, detail=detail)


class NotFoundException(StayHubException):
    """Исключение отсутствия ресурса; resource - ключ из resource.* (booking, room, ...)."""
    def __init__(self, resource: str, resource_id: int):
        super().__init__(
            detail=t("errors.not_found", resource=t(f"resource.{resource}"), id=resource_id),
            status_code=status.HTTP_404_NOT_FOUND
        )


class RoomNotAvailableException(StayHubException):
    """Исключение недоступности номера для бронирования."""
    def __init__(self, room_number: str, check_in: str, check_out: str, conflicts: Optional[str] = None):
        message = t("errors.room_not_available", room=room_number,
                    check_in=format_date(check_in), check_out=format_date(check_out))
        if conflicts:
            message = t("errors.room_conflicts", message=message, conflicts=conflicts)
        super().__init__(
            detail=message,
            status_code=status.HTTP_409_CONFLICT
        )


class ConflictException(StayHubException):
    """Исключение конфликта состояния (например, удаление используемой записи)."""
    def __init__(self, detail: str):
        super().__init__(
            detail=detail,
            status_code=status.HTTP_409_CONFLICT
        )


class ValidationException(StayHubException):
    """Исключение ошибки валидации."""
    def __init__(self, detail: str):
        super().__init__(
            detail=detail,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT
        )


class DuplicateException(StayHubException):
    """Исключение дублирования ресурса; resource - ключ resource.*, field - ключ field.*."""
    def __init__(self, resource: str, field: str, value: str):
        super().__init__(
            detail=t("errors.duplicate", resource=t(f"resource.{resource}"),
                     field=t(f"field.{field}"), value=value),
            status_code=status.HTTP_409_CONFLICT
        )
