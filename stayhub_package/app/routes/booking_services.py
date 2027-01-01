from app.i18n import t
from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.dependencies import get_db, get_room_colors
from app.core.exceptions import ValidationException
from app.repositories.booking_service_repository import BookingServiceRepository
from app.services.booking_service import BookingService as BookingServiceClass
from app.services.service_service import ServiceService
from app.models.booking_service import BookingService
from app.templating import redirect_with_error
from app.schemas.booking_service import BookingServiceCreate, BookingServiceUpdate, BookingService as BookingServiceSchema

router = APIRouter(prefix="/booking-services", tags=["booking-services"])
from app.templating import templates


def get_booking_service_repo(db: Session = Depends(get_db)) -> BookingServiceRepository:
    """Зависимость для BookingServiceRepository."""
    return BookingServiceRepository(db)


def get_booking_service(db: Session = Depends(get_db)) -> BookingServiceClass:
    """Зависимость для BookingService."""
    return BookingServiceClass(db)


def get_service_service(db: Session = Depends(get_db)) -> ServiceService:
    """Зависимость для ServiceService."""
    return ServiceService(db)


# Маршруты API
@router.get("/api", response_model=List[BookingServiceSchema])
def get_booking_services(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    booking_id: int = None,
    repo: BookingServiceRepository = Depends(get_booking_service_repo)
):
    """Получить услуги бронирования с фильтрами."""
    if booking_id:
        return repo.get_by_booking(booking_id)
    return repo.get_all(skip, limit)


@router.get("/api/{booking_service_id}", response_model=BookingServiceSchema)
def get_booking_service_by_id(
    booking_service_id: int, 
    repo: BookingServiceRepository = Depends(get_booking_service_repo)
):
    """Получить услугу в бронировании по ID."""
    bs = repo.get_by_id(booking_service_id)
    if bs is None:
        raise HTTPException(status_code=404, detail=t("errors.booking_service_not_found"))
    return bs


@router.post("/api", response_model=BookingServiceSchema, status_code=201)
def create_booking_service(
    booking_service: BookingServiceCreate, 
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    service_svc: ServiceService = Depends(get_service_service),
    booking_svc: BookingServiceClass = Depends(get_booking_service)
):
    """Создать новую услугу в бронировании."""
    booking_svc.lock_for_write()
    # Сначала проверяем, что бронь и услуга существуют, и только потом создаём запись
    booking_svc.get_booking(booking_service.booking_id)
    service = service_svc.get_service(booking_service.service_id)
    subtotal = service.price * booking_service.quantity
    
    data = booking_service.model_dump()
    data["subtotal"] = subtotal
    
    booking_svc.change_total(booking_service.booking_id, subtotal)
    booking_svc.create_auto_payment(booking_service.booking_id, subtotal)
    return repo.create(data)


@router.put("/api/{booking_service_id}", response_model=BookingServiceSchema)
def update_booking_service(
    booking_service_id: int, 
    booking_service: BookingServiceUpdate,
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    service_svc: ServiceService = Depends(get_service_service),
    booking_svc: BookingServiceClass = Depends(get_booking_service)
):
    """Обновить услугу в бронировании."""
    booking_svc.lock_for_write()
    bs = repo.get_by_id(booking_service_id)
    if bs is None:
        raise HTTPException(status_code=404, detail=t("errors.booking_service_not_found"))
    
    update_data = booking_service.model_dump(exclude_unset=True)
    
    # Пересчитать сумму, если изменилось количество или услуга
    service_id = update_data.get("service_id")
    if service_id is None:
        service_id = bs.service_id
    quantity = update_data.get("quantity") or bs.quantity
    service = service_svc.get_service(service_id)
    update_data["subtotal"] = round(service.price * quantity, 2)
    booking_id = update_data.get("booking_id")
    if booking_id is None:
        booking_id = bs.booking_id
    else:
        booking_svc.get_booking(booking_id)
    
    booking_svc.change_total(bs.booking_id, -(bs.subtotal or 0))
    booking_svc.change_total(booking_id, update_data["subtotal"])
    return repo.update(bs, update_data)


@router.delete("/api/{booking_service_id}")
def delete_booking_service(
    booking_service_id: int, 
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    booking_svc: BookingServiceClass = Depends(get_booking_service)
):
    """Удалить услугу в бронировании."""
    booking_svc.lock_for_write()
    bs = repo.get_by_id(booking_service_id)
    if bs is None:
        raise HTTPException(status_code=404, detail=t("errors.booking_service_not_found"))
    
    booking_svc.change_total(bs.booking_id, -(bs.subtotal or 0))
    repo.delete(bs)
    return {"message": t("messages.booking_service_deleted")}


# Веб-маршруты — добавление услуги к брони
@router.get("/booking/{booking_id}/add", response_class=HTMLResponse)
def add_service_to_booking_form(
    request: Request, 
    booking_id: int,
    error: Optional[str] = None,
    booking_svc: BookingServiceClass = Depends(get_booking_service),
    service_svc: ServiceService = Depends(get_service_service),
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    room_colors: dict = Depends(get_room_colors)
):
    """Форма добавления услуг к бронированию."""
    booking = booking_svc.get_booking(booking_id)
    services = service_svc.get_active_services()
    booking_services = repo.get_by_booking(booking_id)
    
    return templates.TemplateResponse(request, "bookings/services.html", {
        "request": request, 
        "booking": booking,
        "room_colors": room_colors,
        "services": services,
        "booking_services": booking_services,
        "error": error
    })


@router.post("/booking/{booking_id}/add")
def add_service_to_booking(
    booking_id: int,
    service_id: int = Form(...),
    quantity: int = Form(1),
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    service_svc: ServiceService = Depends(get_service_service),
    booking_svc: BookingServiceClass = Depends(get_booking_service)
):
    """Добавить услугу к брони."""
    booking_svc.lock_for_write()
    # Сначала проверяем, что бронь и услуга существуют, и только потом создаём запись
    booking_svc.get_booking(booking_id)
    service = service_svc.get_service(service_id)
    if quantity < 1:
        return redirect_with_error(
            f"/booking-services/booking/{booking_id}/add",
            ValidationException(t("errors.quantity_min"))
        )
    subtotal = service.price * quantity
    
    booking_svc.change_total(booking_id, subtotal)
    booking_svc.create_auto_payment(booking_id, subtotal)
    repo.create({
        "booking_id": booking_id,
        "service_id": service_id,
        "quantity": quantity,
        "subtotal": subtotal
    })
    
    return RedirectResponse(url=f"/booking-services/booking/{booking_id}/add", status_code=303)


@router.post("/{booking_service_id}/delete")
def delete_booking_service_web(
    booking_service_id: int, 
    repo: BookingServiceRepository = Depends(get_booking_service_repo),
    booking_svc: BookingServiceClass = Depends(get_booking_service)
):
    """Удалить услугу из брони через веб."""
    booking_svc.lock_for_write()
    bs = repo.get_by_id(booking_service_id)
    if bs is None:
        raise HTTPException(status_code=404, detail=t("errors.booking_service_not_found"))
    
    booking_id = bs.booking_id
    booking_svc.change_total(booking_id, -(bs.subtotal or 0))
    repo.delete(bs)
    
    return RedirectResponse(url=f"/booking-services/booking/{booking_id}/add", status_code=303)
