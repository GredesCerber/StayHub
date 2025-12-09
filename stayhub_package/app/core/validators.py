"""Общие утилиты валидации для StayHub."""
import re

# Шаблон проверки email
EMAIL_PATTERN = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'


def validate_email(email: str) -> bool:
    """Проверить формат email."""
    return bool(re.match(EMAIL_PATTERN, email))


# Допустимые значения для Literal-типов
BOOKING_STATUSES = ["pending", "confirmed", "cancelled", "completed"]
PAYMENT_STATUSES = ["pending", "pending_refund", "completed", "refunded"]
PAYMENT_METHODS = ["cash", "card", "transfer"]
