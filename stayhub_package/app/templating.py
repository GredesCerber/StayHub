"""Общий объект шаблонов Jinja2 и пути к ресурсам приложения."""
from datetime import date
from pathlib import Path

from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.i18n import install_jinja
from app.services.desk_service import is_off_sale

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
install_jinja(templates.env)
templates.env.globals["current_year"] = lambda: date.today().year
# Версия в адресе стилей: после обновления программы браузер не покажет старые из кэша
templates.env.globals["static_version"] = max(
    int(file.stat().st_mtime) for folder in ("css", "js") for file in (STATIC_DIR / folder).iterdir()
)


def room_color(room_type: str, colors: dict[str, int]) -> int | str:
    """Номер цвета типа номера (класс rt-N); у типа не из справочника цвет общий."""
    return colors.get((room_type or "").lower(), "other")


templates.env.globals["room_color"] = room_color
templates.env.globals["is_off_sale"] = is_off_sale


def error_text(exc: Exception) -> str:
    """Текст ошибки для страницы: у HTTPException - detail без кода статуса."""
    return str(getattr(exc, "detail", None) or exc)


def redirect_with_error(path: str, exc: Exception) -> RedirectResponse:
    """Вернуться на страницу списка и показать сообщение об ошибке (PRG-схема)."""
    return RedirectResponse(url=f"{path}?error={quote(error_text(exc))}", status_code=303)


def with_params(path: str, **params) -> str:
    """Добавить параметры к адресу, в котором они уже могут быть."""
    url = urlsplit(path)
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True) if k not in params]
    query += [(k, str(v)) for k, v in params.items() if v is not None]
    return urlunsplit(("", "", url.path, urlencode(query), ""))


def redirect_deleted(path: str, kind: str) -> RedirectResponse:
    """Вернуться к списку и сказать, что запись удалена; kind - ключ из DELETED в base/saved.html."""
    return RedirectResponse(url=f"{path}?deleted={kind}", status_code=303)


def redirect_saved(path: str, record_id: int) -> RedirectResponse:
    """Вернуться к списку, где сохранённая запись названа и подсвечена (PRG-схема)."""
    return RedirectResponse(url=f"{path}?saved={record_id}", status_code=303)
