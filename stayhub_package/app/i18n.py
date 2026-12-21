"""Двуязычный интерфейс (английский и русский).

Строки лежат в JSON-словарях ``app/locales/<язык>/<раздел>.json``: плоские ключи
с точками и подстановками ``{param}``. Язык запроса выбирает ``LanguageMiddleware``
(cookie -> заголовок Accept-Language -> английский) и кладёт его в ContextVar,
поэтому ``t()`` работает и в шаблонах, и в сервисах, и в валидаторах Pydantic.

``t()`` можно вызывать только во время запроса (внутри функций), а не при импорте
модуля: строка, вычисленная при импорте, навсегда останется на языке по умолчанию.
"""
from __future__ import annotations

import json
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

SUPPORTED_LANGUAGES = ("en", "ru")
DEFAULT_LANGUAGE = "en"
LANGUAGE_COOKIE = "stayhub_lang"
LANGUAGE_NAMES = {"en": "EN", "ru": "RU"}

LOCALES_DIR = Path(__file__).resolve().parent / "locales"

current_language: ContextVar[str] = ContextVar("current_language", default=DEFAULT_LANGUAGE)

# Строгий режим (включают тесты): отсутствующий ключ - ошибка, а не сам ключ на странице.
STRICT = False


def load_translations(locales_dir: Path = LOCALES_DIR) -> dict[str, dict[str, str]]:
    """Собрать словари всех языков из файлов разделов; повтор ключа - ошибка."""
    result: dict[str, dict[str, str]] = {}
    for lang in SUPPORTED_LANGUAGES:
        merged: dict[str, str] = {}
        for path in sorted((locales_dir / lang).glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for key, value in data.items():
                if key in merged:
                    raise ValueError(f"Duplicate translation key {key!r} in {path}")
                merged[key] = value
        result[lang] = merged
    return result


TRANSLATIONS = load_translations()


def get_language() -> str:
    return current_language.get()


def t(key: str, lang: str | None = None, **params: Any) -> str:
    """Перевести ключ на язык текущего запроса (или на ``lang``)."""
    lang = lang or current_language.get()
    table = TRANSLATIONS.get(lang) or TRANSLATIONS[DEFAULT_LANGUAGE]
    text = table.get(key)
    if text is None:
        if STRICT:
            raise KeyError(f"Missing translation {key!r} for {lang!r}")
        text = TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key)
    return text.format(**params) if params else text


PLURAL_FORMS = {"en": 2, "ru": 3}


def plural_index(count: int, lang: str) -> int:
    """Номер формы: en - one/other; ru - one/few/many (1 ночь, 3 ночи, 5 ночей)."""
    n = abs(int(count))
    if lang == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return 0
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return 1
        return 2
    return 0 if n == 1 else 1


def tn(key: str, count: int, lang: str | None = None, **params: Any) -> str:
    """Перевод с числом: значение ключа - формы через '|', например
    en "{count} night|{count} nights", ru "{count} ночь|{count} ночи|{count} ночей"."""
    lang = lang or current_language.get()
    forms = t(key, lang).split("|")
    form = forms[min(plural_index(count, lang), len(forms) - 1)]
    return form.format(count=count, **params)


def normalize_language(value: str | None) -> str | None:
    """'ru-RU' -> 'ru'; неподдерживаемый язык -> None."""
    if not value:
        return None
    primary = value.strip().lower().replace("_", "-").split("-")[0]
    return primary if primary in SUPPORTED_LANGUAGES else None


def parse_accept_language(header: str | None) -> str | None:
    """Первый поддерживаемый язык из Accept-Language с учётом весов q."""
    if not header:
        return None
    candidates: list[tuple[float, int, str]] = []
    for index, part in enumerate(header.split(",")):
        pieces = part.strip().split(";")
        tag = pieces[0].strip()
        weight = 1.0
        for param in pieces[1:]:
            name, _, raw = param.strip().partition("=")
            if name.strip() == "q":
                try:
                    weight = float(raw)
                except ValueError:
                    weight = 0.0
        if tag and weight > 0:
            candidates.append((-weight, index, tag))
    for _, _, tag in sorted(candidates):
        lang = normalize_language(tag)
        if lang:
            return lang
    return None


def resolve_language(cookie_value: str | None, accept_language: str | None) -> str:
    return (
        normalize_language(cookie_value)
        or parse_accept_language(accept_language)
        or DEFAULT_LANGUAGE
    )


class LanguageMiddleware:
    """Чистый ASGI-middleware: определяет язык запроса и ставит ContextVar.

    Чистый ASGI (а не BaseHTTPMiddleware), чтобы значение ContextVar видели
    обработчики, зависимости и синхронные эндпоинты в пуле потоков.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        cookie_value = None
        if "cookie" in headers:
            jar = SimpleCookie()
            try:
                jar.load(headers["cookie"])
            except Exception:  # битая cookie не должна ронять запрос
                jar = SimpleCookie()
            if LANGUAGE_COOKIE in jar:
                cookie_value = jar[LANGUAGE_COOKIE].value
        lang = resolve_language(cookie_value, headers.get("accept-language"))
        scope.setdefault("state", {})["lang"] = lang
        token = current_language.set(lang)
        try:
            await self.app(scope, receive, send)
        finally:
            current_language.reset(token)


def safe_next_url(value: str | None) -> str:
    """Вернуть только локальный путь (защита от открытого редиректа)."""
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return "/"
    return value


# --- Форматирование под язык (без Babel: форматов немного) ---

_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _to_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, (date, datetime)):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def format_date(value: Any, lang: str | None = None) -> str:
    """en: 'Dec 21, 2026'; ru: '21.12.2026'. Нераспознанное значение - как есть."""
    parsed = _to_date(value)
    if parsed is None:
        return "" if value is None else str(value)
    lang = lang or current_language.get()
    if lang == "ru":
        return f"{parsed.day:02d}.{parsed.month:02d}.{parsed.year}"
    return f"{_MONTHS_EN[parsed.month - 1]} {parsed.day}, {parsed.year}"


def format_datetime(value: Any, lang: str | None = None) -> str:
    parsed = _to_date(value)
    if not isinstance(parsed, datetime):
        return format_date(value, lang)
    return f"{format_date(parsed, lang)} {parsed:%H:%M}"


def format_number(value: Any, decimals: int = 0, lang: str | None = None) -> str:
    """en: '1,234.50'; ru: '1 234,50' (неразрывный пробел)."""
    try:
        number = Decimal(str(value if value is not None else 0))
    except InvalidOperation:
        return str(value)
    text = f"{number:,.{decimals}f}"
    lang = lang or current_language.get()
    if lang == "ru":
        text = text.replace(",", "\u00a0").replace(".", ",")
    return text


def format_money(value: Any, lang: str | None = None) -> str:
    """Валюта одна ($) в обоих языках, меняется только запись числа."""
    lang = lang or current_language.get()
    amount = format_number(value, 2, lang)
    if lang == "ru":
        return f"{amount}\u00a0$"
    if amount.startswith("-"):
        return f"-${amount[1:]}"
    return f"${amount}"


def install_jinja(env) -> None:
    """Подключить t() и фильтры к окружению Jinja2."""
    env.globals["t"] = t
    env.globals["tn"] = tn
    env.globals["get_language"] = get_language
    env.globals["SUPPORTED_LANGUAGES"] = SUPPORTED_LANGUAGES
    env.globals["LANGUAGE_NAMES"] = LANGUAGE_NAMES
    env.filters["fmt_date"] = format_date
    env.filters["fmt_datetime"] = format_datetime
    env.filters["fmt_number"] = format_number
    env.filters["fmt_money"] = format_money
