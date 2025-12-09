from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse

from app.database import engine, Base
from app.routes import rooms, guests, services, bookings, payments, booking_services, reports, room_types

# Импорт моделей, чтобы они зарегистрировались в ORM
from app.models.room import Room
from app.models.guest import Guest
from app.models.service import Service
from app.models.booking import Booking
from app.models.booking_service import BookingService
from app.models.payment import Payment
from app.models.room_type import RoomType


# Создать таблицы в базе
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="StayHub",
    description="Система для мини-отеля/хостела: автоматизация бронирований, гостей, номеров, услуг и платежей.",
    version="1.0.0"
)

# Подключаем статические файлы
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Шаблоны
templates = Jinja2Templates(directory="app/templates")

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
    return templates.TemplateResponse("base/home.html", {"request": request})


@app.get("/health")
async def health_check():
    """Эндпоинт для проверки здоровья сервиса."""
    return {"status": "healthy", "app": "StayHub"}
