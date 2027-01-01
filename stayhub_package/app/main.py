from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.dependencies import get_db, get_outcome, get_room_colors
from app.database import init_db
from app.i18n import LANGUAGE_COOKIE, SUPPORTED_LANGUAGES, LanguageMiddleware, normalize_language, safe_next_url, t
from app.routes import rooms, guests, services, bookings, payments, booking_services, reports, room_types
from app.services.desk_service import PERIODS, DeskService
from app.templating import STATIC_DIR, templates


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Создать таблицы при старте приложения."""
    init_db()
    yield


app = FastAPI(
    title="StayHub",
    description="Система для мини-отеля/хостела: автоматизация бронирований, гостей, номеров, услуг и платежей.",
    version="1.0.0",
    lifespan=lifespan,
)

# Язык интерфейса: cookie -> Accept-Language -> английский
app.add_middleware(LanguageMiddleware)

# Подключаем статические файлы
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Подключаем маршруты
app.include_router(rooms.router)
app.include_router(guests.router)
app.include_router(services.router)
app.include_router(bookings.router)
app.include_router(payments.router)
app.include_router(booking_services.router)
app.include_router(reports.router)
app.include_router(room_types.router)


@app.exception_handler(StarletteHTTPException)
async def not_found_page(request: Request, exc: StarletteHTTPException):
    """Человеку в браузере показать страницу вместо JSON; API и остальные ошибки без изменений."""
    wants_page = "text/html" in request.headers.get("accept", "") and "/api" not in request.url.path
    if exc.status_code != 404 or not wants_page:
        return await http_exception_handler(request, exc)
    # "Not Found" - стандартный текст Starlette для неизвестного адреса
    message = t("errors.page_not_found") if exc.detail == "Not Found" else exc.detail
    # Адрес отправленной формы по GET не открывается, поэтому смена языка ведёт на главную
    context = {"message": message, "language_next": None if request.method == "GET" else "/"}
    return templates.TemplateResponse(request, "base/not_found.html", context, status_code=404)


VIEW_COOKIE = "stayhub_view"


def _board_start(value: str | None, today: date) -> date:
    """Первый день шахматки из адреса; без него и при непонятной дате - понедельник этой недели."""
    monday = today - timedelta(days=today.weekday())
    try:
        start = date.fromisoformat(value or "")
    except ValueError:
        return monday
    return start if date(1900, 1, 1) <= start <= date(9999, 1, 1) else monday


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    view: str | None = None,
    start: str | None = None,
    days: str | None = None,
    result: dict = Depends(get_outcome),
    db: Session = Depends(get_db),
    room_colors: dict = Depends(get_room_colors),
):
    """Стойка: заезды и выезды дня, затем шахматка или этажи."""
    desk = DeskService(db)
    today = date.today()
    chosen = view or request.cookies.get(VIEW_COOKIE)
    chosen = chosen if chosen in ("board", "floors") else "board"
    period = int(days) if days in map(str, PERIODS) else 14
    first_day = _board_start(start, today)
    response = templates.TemplateResponse(request, "base/home.html", {
        "request": request,
        "today": today,
        "arrivals": desk.arrivals(today),
        "departures": desk.departures(today),
        "tomorrow": {
            "arrivals": desk.arrivals(today + timedelta(days=1)),
            "departures": desk.departures(today + timedelta(days=1)),
        },
        "view": chosen,
        "board": desk.board(first_day, period, today) if chosen == "board" else None,
        "floors": desk.floors(today) if chosen == "floors" else None,
        "period": period,
        "week": timedelta(days=7),
        "result": result,
        "room_colors": room_colors,
    })
    if view == chosen:
        # Какой вид выбрали, такой и откроется в следующий раз
        response.set_cookie(VIEW_COOKIE, view, max_age=365 * 24 * 3600, samesite="lax", httponly=True)
    return response


@app.get("/lang/{code}", include_in_schema=False)
async def switch_language(code: str, next: str = "/"):
    """Переключить язык интерфейса: запомнить в cookie на год и вернуться на страницу."""
    response = RedirectResponse(url=safe_next_url(next), status_code=303)
    lang = normalize_language(code)
    if lang in SUPPORTED_LANGUAGES:
        response.set_cookie(LANGUAGE_COOKIE, lang, max_age=365 * 24 * 3600, samesite="lax", httponly=True)
    return response


@app.get("/health")
async def health_check():
    """Эндпоинт для проверки здоровья сервиса."""
    return {"status": "healthy", "app": "StayHub"}
