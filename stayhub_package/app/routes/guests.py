from app.i18n import safe_next_url, t
from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.dependencies import get_db
from app.core.validators import check_form
from app.services.guest_service import GuestService
from app.core.exceptions import ConflictException
from app.schemas.guest import GuestCreate, GuestUpdate, Guest as GuestSchema

router = APIRouter(prefix="/guests", tags=["guests"])
from app.templating import redirect_deleted, error_text, redirect_saved, redirect_with_error, templates, with_params


def get_guest_service(db: Session = Depends(get_db)) -> GuestService:
    """Зависимость для GuestService."""
    return GuestService(db)


# Маршруты API
@router.get("/api", response_model=List[GuestSchema])
def get_guests(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    name: Optional[str] = None,
    email: Optional[str] = None,
    phone: Optional[str] = None,
    service: GuestService = Depends(get_guest_service)
):
    """Получить гостей с фильтрами."""
    if any([name, email, phone]):
        return service.search_guests(name=name, email=email, phone=phone)
    return service.get_all_guests(skip, limit)


@router.get("/api/{guest_id}", response_model=GuestSchema)
def get_guest(guest_id: int, service: GuestService = Depends(get_guest_service)):
    """Получить гостя по ID."""
    return service.get_guest(guest_id)


@router.post("/api", response_model=GuestSchema, status_code=201)
def create_guest(guest: GuestCreate, service: GuestService = Depends(get_guest_service)):
    """Создать нового гостя."""
    return service.create_guest(guest.model_dump())


@router.put("/api/{guest_id}", response_model=GuestSchema)
def update_guest(
    guest_id: int, 
    guest: GuestUpdate, 
    service: GuestService = Depends(get_guest_service)
):
    """Обновить гостя."""
    return service.update_guest(guest_id, guest.model_dump(exclude_unset=True))


@router.delete("/api/{guest_id}")
def delete_guest(guest_id: int, service: GuestService = Depends(get_guest_service)):
    """Удалить гостя."""
    service.delete_guest(guest_id)
    return {"message": t("messages.guest_deleted")}


# Веб-маршруты
@router.get("/", response_class=HTMLResponse)
def guests_list(
    request: Request,
    q: Optional[str] = Query(None, description="Поиск по гостям"),
    sort: str = Query("name", description="Поле сортировки"),
    direction: str = Query("asc", description="Направление сортировки"),
    error: Optional[str] = None,
    service: GuestService = Depends(get_guest_service)
):
    """Список гостей с поиском и сортировкой."""
    allowed_sort_fields = {"name", "email", "phone", "address", "document"}
    sort_field = sort.lower() if sort and sort.lower() in allowed_sort_fields else "name"
    sort_direction = direction.lower() if direction and direction.lower() in {"asc", "desc"} else "asc"

    guests = service.list_guests(search=q, sort_field=sort_field, sort_direction=sort_direction)
    
    return templates.TemplateResponse(request, "guests/list.html", {
        "request": request,
        "guests": guests,
        "search_query": q,
        "sort_field": sort_field,
        "sort_direction": sort_direction,
        "error": error
    })


def _booking_form_url(value: Optional[str]) -> Optional[str]:
    """Адрес формы брони, из которой завели гостя; другие адреса не принимаются."""
    path = safe_next_url(value)
    return path if path.split("?")[0] == "/bookings/new" else None


@router.get("/new", response_class=HTMLResponse)
def new_guest_form(request: Request, next: Optional[str] = None):
    """Страница формы нового гостя."""
    return templates.TemplateResponse(request, "guests/form.html", {
        "request": request, "guest": None, "next": _booking_form_url(next)
    })


@router.post("/new")
def create_guest_form(
    request: Request,
    first_name: str = Form(...),
    last_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(None),
    address: str = Form(None),
    id_document: str = Form(None),
    next: str = Form(None),
    service: GuestService = Depends(get_guest_service)
):
    """Создать гостя из формы."""
    back = _booking_form_url(next)
    form = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "phone": phone,
        "address": address,
        "id_document": id_document
    }
    try:
        check_form(GuestCreate, form)
        guest = service.create_guest(form)
        if back:
            return RedirectResponse(with_params(back, guest_id=guest.id), status_code=303)
        return redirect_saved("/guests", guest.id)
    except Exception as e:
        return templates.TemplateResponse(request, "guests/form.html", {
            "request": request, 
            "guest": None,
            "next": back,
            "form": form,
            "error": error_text(e)
        })


@router.get("/{guest_id}/edit", response_class=HTMLResponse)
def edit_guest_form(
    request: Request, 
    guest_id: int, 
    service: GuestService = Depends(get_guest_service)
):
    """Страница редактирования гостя."""
    guest = service.get_guest(guest_id)
    return templates.TemplateResponse(request, "guests/form.html", {"request": request, "guest": guest})


@router.post("/{guest_id}/edit")
def update_guest_form(
    guest_id: int,
    request: Request,
    first_name: str = Form(...),
    last_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(None),
    address: str = Form(None),
    id_document: str = Form(None),
    service: GuestService = Depends(get_guest_service)
):
    """Обновить гостя из формы."""
    form = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "phone": phone,
        "address": address,
        "id_document": id_document
    }
    try:
        check_form(GuestUpdate, form, stored=service.get_guest(guest_id))
        service.update_guest(guest_id, form)
        return redirect_saved("/guests", guest_id)
    except Exception as e:
        guest = service.get_guest(guest_id)
        return templates.TemplateResponse(request, "guests/form.html", {
            "request": request, 
            "guest": guest,
            "form": form,
            "error": error_text(e)
        })


@router.post("/{guest_id}/delete")
def delete_guest_web(guest_id: int, service: GuestService = Depends(get_guest_service)):
    """Удалить гостя через веб-интерфейс."""
    try:
        service.delete_guest(guest_id)
    except ConflictException as exc:
        return redirect_with_error("/guests", exc)
    return redirect_deleted("/guests", "guest")
