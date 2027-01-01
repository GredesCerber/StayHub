import re

from app.i18n import safe_next_url, t
from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date

from app.core.dependencies import get_db, get_room_colors
from app.services.payment_service import PaymentService
from app.services.booking_service import BookingService
from app.filters import ListFilter
from app.schemas.payment import PaymentCreate, PaymentUpdate, Payment as PaymentSchema

router = APIRouter(prefix="/payments", tags=["payments"])
from app.templating import error_text, redirect_saved, templates, with_params


def get_payment_service(db: Session = Depends(get_db)) -> PaymentService:
    """Зависимость для PaymentService."""
    return PaymentService(db)


def get_booking_service(db: Session = Depends(get_db)) -> BookingService:
    """Зависимость для BookingService."""
    return BookingService(db)


# Маршруты API
@router.get("/api", response_model=List[PaymentSchema])
def get_payments(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    booking_id: Optional[int] = None,
    status: Optional[str] = None,
    payment_method: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    service: PaymentService = Depends(get_payment_service)
):
    """Получить платежи с фильтрами."""
    if any([booking_id, status, payment_method, start_date, end_date]):
        return service.search_payments(
            booking_id=booking_id,
            status=status,
            payment_method=payment_method,
            start_date=start_date,
            end_date=end_date
        )
    return service.get_all_payments(skip, limit)


@router.get("/api/revenue")
def get_revenue(service: PaymentService = Depends(get_payment_service)):
    """Получить сумму выручки и разбивку по способам оплаты."""
    return {
        "total_revenue": service.get_total_revenue(),
        "by_method": service.get_revenue_by_method()
    }


@router.get("/api/{payment_id}", response_model=PaymentSchema)
def get_payment(payment_id: int, service: PaymentService = Depends(get_payment_service)):
    """Получить платёж по ID."""
    return service.get_payment(payment_id)


@router.post("/api", response_model=PaymentSchema, status_code=201)
def create_payment(
    payment: PaymentCreate, 
    service: PaymentService = Depends(get_payment_service)
):
    """Создать новый платёж."""
    return service.create_payment(payment.model_dump())


@router.put("/api/{payment_id}", response_model=PaymentSchema)
def update_payment(
    payment_id: int, 
    payment: PaymentUpdate, 
    service: PaymentService = Depends(get_payment_service)
):
    """Обновить платёж."""
    return service.update_payment(payment_id, payment.model_dump(exclude_unset=True))


@router.delete("/api/{payment_id}")
def delete_payment(payment_id: int, service: PaymentService = Depends(get_payment_service)):
    """Удалить платёж."""
    service.delete_payment(payment_id)
    return {"message": t("messages.payment_deleted")}


@router.post("/api/{payment_id}/status")
def update_payment_status(
    payment_id: int,
    status: str,
    service: PaymentService = Depends(get_payment_service)
):
    """Обновить статус платежа."""
    return service.update_status(payment_id, status)


# Веб-маршруты
def _bookings_to_pay(service: BookingService, booking_id: Optional[int]) -> list:
    """Брони для нового платежа: активные и та, с которой пришли (гость мог выехать с долгом)."""
    bookings = service.get_active_bookings()
    asked = service.repository.get_by_id(booking_id) if booking_id else None
    if asked and asked.status == "completed":
        bookings.append(asked)
    return bookings


def _saved(next_url: Optional[str], payment_id: int) -> RedirectResponse:
    """После сохранения - туда, откуда открыли оплату, иначе в список платежей."""
    if next_url:
        return RedirectResponse(with_params(safe_next_url(next_url), paid=payment_id), status_code=303)
    return redirect_saved("/payments", payment_id)


@router.get("/", response_class=HTMLResponse)
def payments_list(
    request: Request,
    status: Optional[str] = None,
    payment_method: Optional[str] = None,
    service: PaymentService = Depends(get_payment_service),
    room_colors: dict = Depends(get_room_colors)
):
    """Список платежей с фильтрами."""
    payments = service.get_all_payments(limit=None)
    if status or payment_method:  # отобранное идёт с последних платежей
        payments = sorted(payments, key=lambda payment: payment.payment_date, reverse=True)
    found = ListFilter(
        request, payments,
        status=lambda payment: payment.status,
        payment_method=lambda payment: payment.payment_method,
    )

    return templates.TemplateResponse(request, "payments/list.html", {
        "request": request, 
        "payments": found.rows(),
        "status_filters": found.links("status", ["pending", "completed", "pending_refund", "refunded"]),
        "method_filters": found.links("payment_method", ["cash", "card", "transfer"]),
        "room_colors": room_colors
    })


@router.get("/new", response_class=HTMLResponse)
def new_payment_form(
    request: Request,
    booking_id: Optional[str] = None,
    next: Optional[str] = None,
    booking_service: BookingService = Depends(get_booking_service)
):
    """Страница формы нового платежа."""
    asked_id = int(booking_id) if re.fullmatch(r"[0-9]{1,18}", booking_id or "") else None
    bookings = _bookings_to_pay(booking_service, asked_id)
    return templates.TemplateResponse(request, "payments/form.html", {
        "request": request, 
        "payment": None, 
        "form": {"booking_id": asked_id, "status": "completed"} if asked_id else None,
        "next": safe_next_url(next) if next else None,
        "bookings": bookings
    })


@router.post("/new")
def create_payment_form(
    request: Request,
    booking_id: int = Form(...),
    amount: float = Form(...),
    payment_method: str = Form(...),
    status: str = Form("completed"),
    next: Optional[str] = Form(None),
    payment_service: PaymentService = Depends(get_payment_service),
    booking_service: BookingService = Depends(get_booking_service)
):
    """Создать платёж из формы."""
    form = {
        "booking_id": booking_id,
        "amount": amount,
        "payment_method": payment_method,
        "status": status
    }
    try:
        payment = payment_service.create_payment(form)
        return _saved(next, payment.id)
    except Exception as e:
        bookings = _bookings_to_pay(booking_service, booking_id)
        return templates.TemplateResponse(request, "payments/form.html", {
            "request": request, 
            "payment": None, 
            "bookings": bookings,
            "next": safe_next_url(next) if next else None,
            "form": form,
            "error": error_text(e)
        })


@router.get("/{payment_id}/edit", response_class=HTMLResponse)
def edit_payment_form(
    request: Request, 
    payment_id: int,
    status: Optional[str] = None,
    next: Optional[str] = None,
    payment_service: PaymentService = Depends(get_payment_service),
    booking_service: BookingService = Depends(get_booking_service)
):
    """Страница редактирования платежа."""
    payment = payment_service.get_payment(payment_id)
    bookings = booking_service.get_all_bookings(limit=None)
    return templates.TemplateResponse(request, "payments/form.html", {
        "request": request, 
        "payment": payment, 
        # Со стойки оплату открывают, чтобы принять: статус уже выбран, сохраняет его человек
        "taking": status == "completed" and payment.status == "pending",
        "next": safe_next_url(next) if next else None,
        "bookings": bookings
    })


@router.post("/{payment_id}/edit")
def update_payment_form(
    payment_id: int,
    request: Request,
    booking_id: int = Form(...),
    amount: float = Form(...),
    payment_method: str = Form(...),
    status: str = Form("completed"),
    next: Optional[str] = Form(None),
    payment_service: PaymentService = Depends(get_payment_service),
    booking_service: BookingService = Depends(get_booking_service)
):
    """Обновить платёж из формы."""
    form = {
        "booking_id": booking_id,
        "amount": amount,
        "payment_method": payment_method,
        "status": status
    }
    try:
        payment_service.update_payment(payment_id, form)
        return _saved(next, payment_id)
    except Exception as e:
        payment = payment_service.get_payment(payment_id)
        bookings = booking_service.get_all_bookings(limit=None)
        return templates.TemplateResponse(request, "payments/form.html", {
            "request": request, 
            "payment": payment, 
            "bookings": bookings,
            "next": safe_next_url(next) if next else None,
            "form": form,
            "error": error_text(e)
        })


@router.post("/{payment_id}/delete")
def delete_payment_web(
    payment_id: int, 
    service: PaymentService = Depends(get_payment_service)
):
    """Удалить платёж через веб-интерфейс."""
    service.delete_payment(payment_id)
    return RedirectResponse(url="/payments", status_code=303)
