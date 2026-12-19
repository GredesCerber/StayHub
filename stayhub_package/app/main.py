from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

from app.database import init_db
from app.routes import rooms, guests, services, bookings, payments, booking_services, reports, room_types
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


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Домашняя страница с навигацией по модулям."""
    return templates.TemplateResponse(request, "base/home.html", {"request": request})


@app.get("/health")
async def health_check():
    """Эндпоинт для проверки здоровья сервиса."""
    return {"status": "healthy", "app": "StayHub"}
