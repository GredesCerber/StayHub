"""Общие утилиты валидации для StayHub."""
import re

from pydantic import BaseModel, ValidationError

from app.core.exceptions import ValidationException
from app.i18n import t

# Шаблон проверки email
EMAIL_PATTERN = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'


def validate_email(email: str) -> bool:
    """Проверить формат email."""
    return bool(re.match(EMAIL_PATTERN, email))


# Допустимые значения для Literal-типов
BOOKING_STATUSES = ["pending", "confirmed", "cancelled", "completed"]
PAYMENT_STATUSES = ["pending", "pending_refund", "completed", "refunded"]
PAYMENT_METHODS = ["cash", "card", "transfer"]


# Нижние границы проверяют сервисы: у них свои сообщения, а 0 в форме номера
# значит "взять вместимость или цену из типа номера".
_CHECKED_BY_SERVICES = {"greater_than", "greater_than_equal", "string_too_short"}


def check_form(schema: type[BaseModel], data: dict, stored: object = None) -> None:
    """Проверить данные HTML-формы той же схемой, что и JSON API.

    stored - запись, которую правят: поле, которое в форме не меняли, не проверяется,
    иначе старую запись с длинным или большим значением нельзя было бы сохранить.
    """
    try:
        schema(**data)
    except ValidationError as exc:
        for error in exc.errors():
            field = error["loc"][0]
            if error["type"] in _CHECKED_BY_SERVICES or _is_unchanged(stored, field, data.get(field)):
                continue
            raise ValidationException(_describe_error(error)) from exc


def _is_unchanged(stored: object, field: str, value: object) -> bool:
    """Совпадает ли поле формы с сохранённым (браузер отправляет переводы строк как CRLF)."""
    old = getattr(stored, field, None)
    if isinstance(old, str) and isinstance(value, str):
        return old.replace("\r\n", "\n") == value.replace("\r\n", "\n")
    return old is not None and old == value


def _describe_error(error: dict) -> str:
    """Перевести ошибку Pydantic: его собственные сообщения есть только на английском."""
    context = error.get("ctx", {})
    if error["type"] == "value_error":  # наш валидатор, текст уже переведён
        return str(context["error"])
    field = t(f"field.{error['loc'][0]}")
    if error["type"] == "string_too_long":
        return t("errors.field_too_long", field=field, max=context["max_length"])
    if error["type"] == "less_than_equal":
        return t("errors.field_too_large", field=field, max=context["le"])
    return error["msg"]
