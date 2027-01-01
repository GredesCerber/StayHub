from app.i18n import t
from fastapi import APIRouter, Depends, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.dependencies import get_db, get_room_colors
from app.core.validators import check_form
from app.services.room_service import RoomService, door_order
from app.core.exceptions import ConflictException
from app.filters import ListFilter
from app.schemas.room import RoomCreate, RoomUpdate, Room as RoomSchema
from app.repositories.booking_repository import BookingRepository

router = APIRouter(prefix="/rooms", tags=["rooms"])
from app.templating import error_text, redirect_saved, redirect_with_error, templates


def get_room_service(db: Session = Depends(get_db)) -> RoomService:
    """Зависимость для RoomService."""
    return RoomService(db)


def get_booking_repo(db: Session = Depends(get_db)) -> BookingRepository:
    """Зависимость для BookingRepository."""
    return BookingRepository(db)


# Маршруты API
@router.get("/api", response_model=List[RoomSchema])
def get_rooms(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    room_type: Optional[str] = None,
    min_capacity: Optional[int] = None,
    is_available: Optional[bool] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    service: RoomService = Depends(get_room_service)
):
    """Получить номера с фильтрами."""
    if any([room_type, min_capacity, is_available is not None, min_price, max_price]):
        return service.search_rooms(
            room_type=room_type,
            min_capacity=min_capacity,
            is_available=is_available,
            min_price=min_price,
            max_price=max_price
        )
    return service.get_all_rooms(skip, limit)


@router.get("/api/available", response_model=List[RoomSchema])
def get_available_rooms(service: RoomService = Depends(get_room_service)):
    """Получить все доступные номера."""
    return service.get_available_rooms()


@router.get("/api/{room_id}", response_model=RoomSchema)
def get_room(room_id: int, service: RoomService = Depends(get_room_service)):
    """Получить номер по ID."""
    return service.get_room(room_id)


@router.post("/api", response_model=RoomSchema, status_code=201)
def create_room(room: RoomCreate, service: RoomService = Depends(get_room_service)):
    """Создать новый номер."""
    return service.create_room(room.model_dump())


@router.put("/api/{room_id}", response_model=RoomSchema)
def update_room(
    room_id: int, 
    room: RoomUpdate, 
    service: RoomService = Depends(get_room_service)
):
    """Обновить номер."""
    return service.update_room(room_id, room.model_dump(exclude_unset=True))


@router.delete("/api/{room_id}")
def delete_room(room_id: int, service: RoomService = Depends(get_room_service)):
    """Удалить номер."""
    service.delete_room(room_id)
    return {"message": t("messages.room_deleted")}


@router.post("/api/{room_id}/toggle-availability", response_model=RoomSchema)
def toggle_availability(room_id: int, service: RoomService = Depends(get_room_service)):
    """Переключить доступность номера."""
    return service.toggle_availability(room_id)


# Веб-маршруты
@router.get("/", response_class=HTMLResponse)
def rooms_list(
    request: Request,
    room_type: Optional[str] = None,
    is_available: Optional[str] = None,
    error: Optional[str] = None,
    service: RoomService = Depends(get_room_service),
    booking_repo: BookingRepository = Depends(get_booking_repo),
    room_colors: dict = Depends(get_room_colors)
):
    """Список номеров с фильтрами."""
    all_rooms = sorted(service.get_all_rooms(limit=None), key=door_order)
    found = ListFilter(
        request, all_rooms,
        room_type=lambda room: room.room_type,
        is_available=lambda room: "true" if room.is_available else "false",
    )
    rooms = found.rows()

    room_type_options = service.get_room_type_options()
    room_type_map = {}
    for room_type in room_type_options:
        if room_type.name:
            room_type_map[room_type.name.lower()] = room_type
        if getattr(room_type, "code", None):
            room_type_map[room_type.code.lower()] = room_type

    # В фильтре - справочник и типы, которые ввели в номер вручную
    type_names = [room_type.name for room_type in room_type_options]
    type_names += sorted({room.room_type for room in all_rooms if room.room_type.lower() not in room_type_map})

    # Подтянем ближайшую активную бронь для каждого номера, чтобы показывать детали резерва
    upcoming_map = {}
    for room in rooms:
        upcoming = booking_repo.get_next_active_booking(room.id)
        if upcoming:
            upcoming_map[room.id] = upcoming

    return templates.TemplateResponse(request, "rooms/list.html", {
        "request": request,
        "rooms": rooms,
        "type_filters": found.links("room_type", type_names),
        "availability_filters": found.links("is_available", ["true", "false"]),
        "room_colors": room_colors,
        "room_type_map": room_type_map,
        "upcoming_map": upcoming_map,
        "error": error
    })


@router.get("/new", response_class=HTMLResponse)
def new_room_form(request: Request, service: RoomService = Depends(get_room_service)):
    """Страница формы нового номера."""
    room_type_options = service.get_room_type_options()
    return templates.TemplateResponse(request, "rooms/form.html", {
        "request": request,
        "room": None,
        "room_types": room_type_options
    })


@router.post("/new")
def create_room_form(
    request: Request,
    room_number: str = Form(...),
    room_type: str = Form(...),
    capacity: int = Form(...),
    price_per_night: float = Form(...),
    is_available: bool = Form(False),
    description: str = Form(None),
    service: RoomService = Depends(get_room_service)
):
    """Создать номер из формы."""
    form = {
        "room_number": room_number,
        "room_type": room_type,
        "capacity": capacity,
        "price_per_night": price_per_night,
        "is_available": is_available,
        "description": description
    }
    try:
        check_form(RoomCreate, form)
        room = service.create_room(dict(form))
        return redirect_saved("/rooms", room.id)
    except Exception as e:
        room_type_options = service.get_room_type_options()
        return templates.TemplateResponse(request, "rooms/form.html", {
            "request": request,
            "room": None,
            "room_types": room_type_options,
            "form": form,
            "error": error_text(e)
        })


@router.get("/{room_id}/edit", response_class=HTMLResponse)
def edit_room_form(
    request: Request, 
    room_id: int, 
    service: RoomService = Depends(get_room_service)
):
    """Страница редактирования номера."""
    room = service.get_room(room_id)
    room_type_options = service.get_room_type_options()
    return templates.TemplateResponse(request, "rooms/form.html", {
        "request": request,
        "room": room,
        "room_types": room_type_options
    })


@router.post("/{room_id}/edit")
def update_room_form(
    room_id: int,
    request: Request,
    room_number: str = Form(...),
    room_type: str = Form(...),
    capacity: int = Form(...),
    price_per_night: float = Form(...),
    is_available: bool = Form(False),
    description: str = Form(None),
    service: RoomService = Depends(get_room_service)
):
    """Обновить номер из формы."""
    form = {
        "room_number": room_number,
        "room_type": room_type,
        "capacity": capacity,
        "price_per_night": price_per_night,
        "is_available": is_available,
        "description": description
    }
    try:
        check_form(RoomUpdate, form, stored=service.get_room(room_id))
        service.update_room(room_id, dict(form))
        return redirect_saved("/rooms", room_id)
    except Exception as e:
        room = service.get_room(room_id)
        room_type_options = service.get_room_type_options()
        return templates.TemplateResponse(request, "rooms/form.html", {
            "request": request,
            "room": room,
            "room_types": room_type_options,
            "form": form,
            "error": error_text(e)
        })


@router.post("/{room_id}/delete")
def delete_room_web(room_id: int, service: RoomService = Depends(get_room_service)):
    """Удалить номер через веб-интерфейс."""
    try:
        service.delete_room(room_id)
    except ConflictException as exc:
        return redirect_with_error("/rooms", exc)
    return RedirectResponse(url="/rooms", status_code=303)
