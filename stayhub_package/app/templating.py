"""Общий объект шаблонов Jinja2 и пути к ресурсам приложения."""
from datetime import date
from pathlib import Path

from urllib.parse import quote

from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.i18n import install_jinja

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
install_jinja(templates.env)
templates.env.globals["current_year"] = lambda: date.today().year


def error_text(exc: Exception) -> str:
    """Текст ошибки для страницы: у HTTPException - detail без кода статуса."""
    return str(getattr(exc, "detail", None) or exc)


def redirect_with_error(path: str, exc: Exception) -> RedirectResponse:
    """Вернуться на страницу списка и показать сообщение об ошибке (PRG-схема)."""
    return RedirectResponse(url=f"{path}?error={quote(error_text(exc))}", status_code=303)


def redirect_saved(path: str, record_id: int) -> RedirectResponse:
    """Вернуться к списку, где сохранённая запись названа и подсвечена (PRG-схема)."""
    return RedirectResponse(url=f"{path}?saved={record_id}", status_code=303)
