from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query, Path
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, timedelta

from app.core.dependencies import get_db, get_outcome, get_room_colors
from app.services.booking_service import BookingService
from app.services.room_service import RoomService, door_order
from app.services.guest_service import GuestService
from app.services.desk_service import describe_stay
from app.core.exceptions import NotFoundException, StayHubException
from app.filters import ListFilter, ListSort, matches_words
from app.i18n import safe_next_url
from app.schemas.booking import (
    BookingCreate, BookingUpdate, Booking as BookingSchema,
    AvailabilityResponse, CostBreakdown
)

router = APIRouter(prefix="/bookings", tags=["bookings"])
from app.templating import redirect_deleted, error_text, redirect_saved, templates, with_params


def get_booking_service(db: Session = Depends(get_db)) -> BookingService:
    """Зависимость для BookingService."""
    return BookingService(db)


def get_room_service(db: Session = Depends(get_db)) -> RoomService:
    """Зависимость для RoomService."""
    return RoomService(db)


def get_guest_service(db: Session = Depends(get_db)) -> GuestService:
    """Зависимость для GuestService."""
    return GuestService(db)


def _next_day(day: date) -> date:
    """Следующий день; после date.max дат нет, поэтому остаётся date.max."""
    return day + timedelta(days=1) if day < date.max else day


# Маршруты API
@router.get("/api", response_model=List[BookingSchema])
def get_bookings(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    guest_id: Optional[int] = None,
    room_id: Optional[int] = None,
    status: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    service: BookingService = Depends(get_booking_service)
):
    """Получить брони с фильтрами."""
    if any([guest_id, room_id, status, start_date, end_date]):
        return service.search_bookings(
            guest_id=guest_id,
            room_id=room_id,
            status=status,
            start_date=start_date,
            end_date=end_date
        )
    return service.get_all_bookings(skip, limit)


@router.get("/api/availability", response_model=AvailabilityResponse)
def check_availability(
    room_id: int,
    check_in: date,
    check_out: date,
    service: BookingService = Depends(get_booking_service)
):
    """Проверить доступность номера на даты."""
    is_available = service.check_room_availability(room_id, check_in, check_out)
    return AvailabilityResponse(
        room_id=room_id, 
        available=is_available, 
        check_in=check_in, 
        check_out=check_out
    )


@router.get("/api/available-rooms")
def get_available_rooms_for_dates(
    check_in: date,
    check_out: date,
    room_type: Optional[str] = None,
    min_capacity: Optional[int] = None,
    service: BookingService = Depends(get_booking_service)
):
    """Получить все доступные номера на диапазон дат."""
    rooms = service.get_available_rooms_for_dates(
        check_in, check_out, room_type, min_capacity
    )
    return rooms


@router.get("/api/{booking_id}", response_model=BookingSchema)
def get_booking(booking_id: int, service: BookingService = Depends(get_booking_service)):
    """Получить бронь по ID."""
    return service.get_booking(booking_id)


@router.get("/api/{booking_id}/cost")
def get_booking_cost(booking_id: int, service: BookingService = Depends(get_booking_service)):
    """Рассчитать детализированную стоимость брони."""
    booking = service.get_booking(booking_id)
    breakdown = service.calculate_cost_breakdown(booking)
    return {
        "booking_id": booking_id,
        "room_cost": breakdown.room_cost,
        "nights": breakdown.nights,
        "price_per_night": breakdown.price_per_night,
        "services": breakdown.services,
        "services_total": breakdown.services_total,
        "total_cost": breakdown.total_cost
    }


@router.post("/api", response_model=BookingSchema, status_code=201)
def create_booking(
    booking: BookingCreate, 
    service: BookingService = Depends(get_booking_service)
):
    """Создать новую бронь."""
    return service.create_booking(booking.model_dump())


@router.put("/api/{booking_id}", response_model=BookingSchema)
def update_booking(
    booking_id: int, 
    booking: BookingUpdate, 
    service: BookingService = Depends(get_booking_service)
):
    """Обновить бронь."""
    return service.update_booking(booking_id, booking.model_dump(exclude_unset=True))


@router.delete("/api/{booking_id}")
def delete_booking(booking_id: int, service: BookingService = Depends(get_booking_service)):
    """Удалить бронь."""
    service.delete_booking(booking_id)
    return {"message": "Booking deleted successfully"}


@router.post("/api/{booking_id}/status")
def update_booking_status(
    booking_id: int,
    status: str,
    service: BookingService = Depends(get_booking_service)
):
    """Обновить статус брони."""
    return service.update_status(booking_id, status)


@router.post("/api/{booking_id}/recalculate")
def recalculate_cost(booking_id: int, service: BookingService = Depends(get_booking_service)):
    """Пересчитать стоимость брони."""
    booking = service.recalculate_cost(booking_id)
    return {"booking_id": booking_id, "total_cost": booking.total_cost}


# Веб-маршруты
@router.get("/", response_class=HTMLResponse)
def bookings_list(
    request: Request,
    status: Optional[str] = None,
    guest_id: Optional[int] = None,
    room_id: Optional[int] = None,
    room_type: Optional[str] = None,
    q: Optional[str] = None,
    service: BookingService = Depends(get_booking_service),
    room_colors: dict = Depends(get_room_colors)
):
    """Страница списка броней: поиск по гостю, номеру комнаты или номеру брони, фильтры и сортировка."""
    if guest_id or room_id:
        bookings = service.search_bookings(guest_id=guest_id, room_id=room_id)
    else:
        bookings = service.get_all_bookings(limit=None)
    search = (q or "").strip()
    asked = [b for b in bookings if matches_words(search, b.guest.first_name, b.guest.last_name, b.room.room_number, str(b.id))]
    found = ListFilter(
        request, asked,
        status=lambda booking: booking.status,
        room_type=lambda booking: booking.room.room_type,
    )
    type_names = sorted({booking.room.room_type for booking in bookings}, key=str.lower)
    # По умолчанию - новые заезды сверху, как было; заголовки столбцов меняют порядок
    sorting = ListSort(request, {
        "dates": lambda booking: (booking.check_in_date, booking.check_out_date, booking.id),
        "room": lambda booking: door_order(booking.room),
        "guest": lambda booking: (f"{booking.guest.first_name} {booking.guest.last_name}".casefold() if booking.guest else ""),
        "nights": lambda booking: (booking.check_out_date - booking.check_in_date).days,
        "cost": lambda booking: booking.total_cost or 0,
        "status": lambda booking: BOOKING_STATUS_ORDER.get(booking.status, 9),
    }, default="dates", direction="desc", then=lambda booking: -booking.check_in_date.toordinal(), desc_first=("dates", "nights", "cost"))

    return templates.TemplateResponse(request, "bookings/list.html", {
        "request": request, 
        "bookings": sorting.apply(found.rows()),
        "bookings_total": len(bookings),
        "narrowed": bool(search or found.selected),
        "search_query": search,
        "hidden_by_filters": len(asked) if search and not found.rows() else 0,
        "search_href": found.search_href,
        "sorting": sorting,
        "status_filters": found.links("status", ["pending", "confirmed", "completed", "cancelled"]),
        "type_filters": found.links("room_type", type_names),
        "room_colors": room_colors,
        "filter_guest_id": guest_id,
        "filter_room_id": room_id
    })


BOOKING_STATUS_ORDER = {"pending": 0, "confirmed": 1, "completed": 2, "cancelled": 3}


def _query_date(value: Optional[str]) -> Optional[date]:
    """Дата из адреса; непонятное значение - как будто его не было."""
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def _query_id(value: Optional[str]) -> Optional[int]:
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 19 else None


@router.get("/new", response_class=HTMLResponse)
def new_booking_form(
    request: Request,
    room_id: Optional[str] = None,
    guest_id: Optional[str] = None,
    check_in: Optional[str] = None,
    check_out: Optional[str] = None,
    status: Optional[str] = None,
    next: Optional[str] = None,
    room_service: RoomService = Depends(get_room_service),
    guest_service: GuestService = Depends(get_guest_service)
):
    """Страница формы новой брони. Номер, гость и даты могут прийти из шахматки или от формы гостя."""
    rooms = sorted(room_service.get_all_rooms(limit=None), key=door_order)
    guests = guest_service.get_all_guests(limit=None)
    today_value = date.today()
    first_day = max(_query_date(check_in) or today_value, today_value)
    min_check_out = _next_day(first_day)
    last_day = max(_query_date(check_out) or min_check_out, min_check_out)
    return templates.TemplateResponse(request, "bookings/form.html", {
        "request": request, 
        "booking": None, 
        "form": {"guest_id": _query_id(guest_id), "room_id": _query_id(room_id), "status": status},
        "next": safe_next_url(next) if next else None,
        "rooms": rooms, 
        "guests": guests,
        "default_check_in": first_day.isoformat(),
        "default_check_out": last_day.isoformat(),
        "min_check_in": today_value.isoformat(),
        "min_check_out": min_check_out.isoformat()
    })


@router.post("/new/guest")
def new_guest_for_booking(
    room_id: str = Form(""),
    check_in_date: str = Form(""),
    check_out_date: str = Form(""),
    status: str = Form(""),
    next: str = Form("")
):
    """Гостя ещё нет в базе: открыть его форму и вернуться в бронь с уже введённым."""
    entered = {"room_id": room_id, "check_in": check_in_date, "check_out": check_out_date, "status": status, "next": next}
    back = with_params("/bookings/new", **{name: value for name, value in entered.items() if value})
    return RedirectResponse(with_params("/guests/new", next=back), status_code=303)


@router.post("/{booking_id}/status")
def change_status_from_page(
    booking_id: int = Path(le=2**63 - 1),
    status: str = Form(...),
    next: str = Form("/"),
    service: BookingService = Depends(get_booking_service)
):
    """Подтвердить бронь или отметить выезд одной кнопкой и вернуться, где были."""
    path = safe_next_url(next)
    try:
        service.update_status(booking_id, status)
    except NotFoundException:
        raise
    except StayHubException as exc:
        return RedirectResponse(with_params(path, error=error_text(exc), done=None), status_code=303)
    return RedirectResponse(with_params(path, done=booking_id, error=None), status_code=303)


@router.post("/new")
def create_booking_form(
    request: Request,
    guest_id: int = Form(...),
    room_id: int = Form(...),
    check_in_date: date = Form(...),
    check_out_date: date = Form(...),
    status: str = Form("pending"),
    next: Optional[str] = Form(None),
    booking_service: BookingService = Depends(get_booking_service),
    room_service: RoomService = Depends(get_room_service),
    guest_service: GuestService = Depends(get_guest_service)
):
    """Создать бронь из формы."""
    try:
        booking = booking_service.create_booking({
            "guest_id": guest_id,
            "room_id": room_id,
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "status": status
        })
        if next:
            return RedirectResponse(with_params(safe_next_url(next), done=booking.id), status_code=303)
        return redirect_saved("/bookings", booking.id)
    except Exception as e:
        booking_service.db.rollback()  # иначе после сбоя запроса сессия непригодна
        rooms = sorted(room_service.get_all_rooms(limit=None), key=door_order)
        guests = guest_service.get_all_guests(limit=None)
        today_value = date.today()
        min_check_in = today_value.isoformat()
        min_check_out = _next_day(today_value).isoformat()
        if check_in_date:
            min_check_in = min(check_in_date, today_value).isoformat()
            min_check_out = max(_next_day(check_in_date), _next_day(today_value)).isoformat()

        # Показываем человеку понятное сообщение: detail для HTTPException, иначе str(e)
        error_message = getattr(e, "detail", None)
        if isinstance(error_message, dict):
            error_message = error_message.get("detail") or str(e)
        if not error_message:
            error_message = str(e)

        return templates.TemplateResponse(request, "bookings/form.html", {
            "request": request, 
            "booking": None, 
            "form": {"guest_id": guest_id, "room_id": room_id, "status": status},
            "next": safe_next_url(next) if next else None,
            "rooms": rooms, 
            "guests": guests,
            "error": error_message,
            "default_check_in": check_in_date.isoformat() if check_in_date else min_check_in,
            "default_check_out": check_out_date.isoformat() if check_out_date else min_check_out,
            "min_check_in": min_check_in,
            "min_check_out": min_check_out
        })


@router.get("/{booking_id}/edit", response_class=HTMLResponse)
def edit_booking_form(
    request: Request, 
    booking_id: int,
    booking_service: BookingService = Depends(get_booking_service),
    room_service: RoomService = Depends(get_room_service),
    guest_service: GuestService = Depends(get_guest_service),
    room_colors: dict = Depends(get_room_colors),
    result: dict = Depends(get_outcome)
):
    """Страница редактирования брони."""
    booking = booking_service.get_booking(booking_id)
    rooms = sorted(room_service.get_all_rooms(limit=None), key=door_order)
    guests = guest_service.get_all_guests(limit=None)
    today_value = date.today()
    min_check_in = today_value.isoformat()
    if booking.check_in_date and booking.check_in_date < today_value:
        min_check_in = booking.check_in_date.isoformat()
    min_check_out_date = _next_day(booking.check_in_date or today_value)
    min_check_out = min_check_out_date.isoformat()
    default_check_in = booking.check_in_date.isoformat() if booking.check_in_date else today_value.isoformat()
    default_check_out = booking.check_out_date.isoformat() if booking.check_out_date else min_check_out
    return templates.TemplateResponse(request, "bookings/form.html", {
        "request": request, 
        "booking": booking, 
        "stay": describe_stay(booking),
        "result": result,
        "today": today_value,
        "room_colors": room_colors,
        "rooms": rooms, 
        "guests": guests,
        "min_check_in": min_check_in,
        "min_check_out": min_check_out,
        "default_check_in": default_check_in,
        "default_check_out": default_check_out
    })


@router.post("/{booking_id}/edit")
def update_booking_form(
    booking_id: int,
    request: Request,
    guest_id: int = Form(...),
    room_id: int = Form(...),
    check_in_date: date = Form(...),
    check_out_date: date = Form(...),
    status: str = Form("pending"),
    booking_service: BookingService = Depends(get_booking_service),
    room_service: RoomService = Depends(get_room_service),
    guest_service: GuestService = Depends(get_guest_service),
    room_colors: dict = Depends(get_room_colors)
):
    """Обновить бронь из формы."""
    try:
        booking_service.update_booking(booking_id, {
            "guest_id": guest_id,
            "room_id": room_id,
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "status": status
        })
        return redirect_saved("/bookings", booking_id)
    except Exception as e:
        booking_service.db.rollback()
        booking = booking_service.get_booking(booking_id)
        rooms = sorted(room_service.get_all_rooms(limit=None), key=door_order)
        guests = guest_service.get_all_guests(limit=None)
        today_value = date.today()
        min_check_in = today_value.isoformat()
        if booking.check_in_date and booking.check_in_date < today_value:
            min_check_in = booking.check_in_date.isoformat()
        min_check_out = _next_day(check_in_date).isoformat()

        error_message = getattr(e, "detail", None)
        if isinstance(error_message, dict):
            error_message = error_message.get("detail") or str(e)
        if not error_message:
            error_message = str(e)

        return templates.TemplateResponse(request, "bookings/form.html", {
            "request": request, 
            "booking": booking, 
            "stay": describe_stay(booking),
            "today": today_value,
            "room_colors": room_colors,
            "form": {"guest_id": guest_id, "room_id": room_id, "status": status},
            "rooms": rooms, 
            "guests": guests,
            "error": error_message,
            "min_check_in": min_check_in,
            "min_check_out": min_check_out,
            "default_check_in": check_in_date.isoformat(),
            "default_check_out": check_out_date.isoformat()
        })


@router.post("/{booking_id}/delete")
def delete_booking_web(
    booking_id: int, 
    service: BookingService = Depends(get_booking_service)
):
    """Удалить бронь через веб-интерфейс."""
    service.delete_booking(booking_id)
    return redirect_deleted("/bookings", "booking")


@router.post("/{booking_id}/recalculate")
def recalculate_booking_cost(
    booking_id: int, 
    service: BookingService = Depends(get_booking_service)
):
    """Пересчитать и обновить итоговую стоимость брони."""
    service.recalculate_cost(booking_id)
    return RedirectResponse(url="/bookings", status_code=303)
