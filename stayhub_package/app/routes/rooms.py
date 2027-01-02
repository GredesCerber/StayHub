from app.i18n import t
from fastapi import APIRouter, Depends, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from datetime import date, timedelta
from typing import List, Optional
from urllib.parse import urlencode

from app.core.dependencies import get_db, get_outcome, get_room_colors
from app.core.validators import check_form
from app.services.desk_service import DeskService, board_start
from app.services.room_service import RoomService, door_order
from app.core.exceptions import ConflictException
from app.filters import ListFilter, ListSort, matches_words
from app.schemas.room import RoomCreate, RoomUpdate, Room as RoomSchema

router = APIRouter(prefix="/rooms", tags=["rooms"])
from app.templating import redirect_deleted, error_text, redirect_saved, redirect_with_error, templates


def get_room_service(db: Session = Depends(get_db)) -> RoomService:
    """Зависимость для RoomService."""
    return RoomService(db)


def get_desk_service(db: Session = Depends(get_db)) -> DeskService:
    """Зависимость для DeskService."""
    return DeskService(db)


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
# Порядок состояний при сортировке по столбцу «Статус»: сначала то, чем заняться сегодня
STATE_ORDER = {state: index for index, state in enumerate(("arrival", "departure", "occupied", "turnover", "soon", "free", "off"))}
# Прежние адреса фильтров: закладки и ссылки продолжают работать
OLD_FILTERS = {"true": "free", "false": "busy"}


@router.get("/", response_class=HTMLResponse)
def rooms_list(
    request: Request,
    room_type: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    error: Optional[str] = None,
    service: RoomService = Depends(get_room_service),
    desk: DeskService = Depends(get_desk_service),
    room_colors: dict = Depends(get_room_colors)
):
    """Список номеров: поиск, фильтры и сортировка по столбцам работают вместе."""
    query = dict(request.query_params)
    available, old = query.pop("is_available", ""), query.pop("today", "")
    if available or old:
        query["status"] = status or old or OLD_FILTERS.get(available, available)
        return RedirectResponse(f"/rooms/?{urlencode(query)}", status_code=307)

    today = date.today()
    room_states = desk.states(today)
    # Заезды и выезды дня - те же, что на стойке (одно правило в DeskService), поэтому числа совпадают
    arriving = {stay.booking.room_id: stay.booking for stay in desk.arrivals(today)}
    leaving = {stay.booking.room_id: stay.booking for stay in desk.departures(today)}

    def statuses(room) -> set:
        marks = {"free" if room.is_available else "busy"}
        return marks | {mark for mark, rooms in (("arrival", arriving), ("departure", leaving)) if room.id in rooms}

    def guests_today(room) -> list:
        """Кто живёт, заезжает или выезжает сегодня. У свободного номера в состоянии лежит будущая бронь, её гостя тут нет."""
        item = room_states[room.id]
        bookings = [arriving.get(room.id), leaving.get(room.id), item.booking if item.state == "occupied" else None]
        return [f"{booking.guest.first_name} {booking.guest.last_name}" for booking in bookings if booking]

    all_rooms = service.get_all_rooms(limit=None)
    search = (q or "").strip()
    asked = [room for room in all_rooms if matches_words(search, room.room_number, *guests_today(room))]

    room_type_options = service.get_room_type_options()
    room_type_map = {}
    for room_type in room_type_options:
        if room_type.name:
            room_type_map[room_type.name.lower()] = room_type
        if getattr(room_type, "code", None):
            room_type_map[room_type.code.lower()] = room_type

    def type_name(room) -> str:
        matched = room_type_map.get(room.room_type.lower())
        return (matched.name if matched else room.room_type).casefold()

    found = ListFilter(request, asked, room_type=lambda room: room.room_type, status=statuses)
    sorting = ListSort(request, {
        "number": door_order,
        "type": type_name,
        "capacity": lambda room: room.capacity,
        "price": lambda room: room.price_per_night,
        "status": lambda room: STATE_ORDER.get(room_states[room.id].state, len(STATE_ORDER)),
    }, default="number", then=door_order)

    # В фильтре - справочник и типы, которые ввели в номер вручную
    type_names = [room_type.name for room_type in room_type_options]
    type_names += sorted({room.room_type for room in all_rooms if room.room_type.lower() not in room_type_map})

    return templates.TemplateResponse(request, "rooms/list.html", {
        "request": request,
        "rooms": sorting.apply(found.rows()),
        "rooms_total": len(all_rooms),
        "hidden_by_filters": len(asked) if search and not found.rows() else 0,
        "search_href": found.search_href,
        "narrowed": bool(search or found.selected),
        "sorting": sorting,
        "search_query": search,
        "type_filters": found.links("room_type", type_names),
        "status_filters": found.links("status", ["arrival", "departure", "free", "busy"]),
        "room_colors": room_colors,
        "room_type_map": room_type_map,
        "room_states": room_states,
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


PLAN_WEEKS = 6


def _room_page(request: Request, room, service: RoomService, room_colors: dict, result: Optional[dict] = None, **extra):
    """Страница номера: сначала когда он занят и свободен, рядом его данные."""
    today = date.today()
    start = board_start(request.query_params.get("start"), today)
    start -= timedelta(days=start.weekday())
    return templates.TemplateResponse(request, "rooms/form.html", {
        "request": request,
        "room": room,
        "room_types": service.get_room_type_options(),
        "plan": DeskService(service.db).room_plan(room, start, PLAN_WEEKS, today),
        "room_colors": room_colors,
        "result": result or {},
        **extra
    })


@router.get("/{room_id}/edit", response_class=HTMLResponse)
def edit_room_form(
    request: Request, 
    room_id: int, 
    service: RoomService = Depends(get_room_service),
    result: dict = Depends(get_outcome),
    room_colors: dict = Depends(get_room_colors)
):
    """Страница номера: шахматка и правка."""
    return _room_page(request, service.get_room(room_id), service, room_colors, result)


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
    service: RoomService = Depends(get_room_service),
    room_colors: dict = Depends(get_room_colors)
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
        return _room_page(request, service.get_room(room_id), service, room_colors, form=form, error=error_text(e))


@router.post("/{room_id}/delete")
def delete_room_web(room_id: int, service: RoomService = Depends(get_room_service)):
    """Удалить номер через веб-интерфейс."""
    try:
        service.delete_room(room_id)
    except ConflictException as exc:
        return redirect_with_error("/rooms", exc)
    return redirect_deleted("/rooms", "room")
