from app.i18n import t
from fastapi import APIRouter, Depends, HTTPException, Request, Form, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional

from app.core.dependencies import get_db
from app.core.validators import check_form
from app.services.service_service import ServiceService
from app.core.exceptions import ConflictException
from app.schemas.service import ServiceCreate, ServiceUpdate, Service as ServiceSchema

router = APIRouter(prefix="/services", tags=["services"])
from app.templating import redirect_deleted, error_text, redirect_saved, redirect_with_error, templates


def get_service_service(db: Session = Depends(get_db)) -> ServiceService:
    """Зависимость для ServiceService."""
    return ServiceService(db)


# Маршруты API
@router.get("/api", response_model=List[ServiceSchema])
def get_services(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    name: Optional[str] = None,
    is_active: Optional[bool] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    service: ServiceService = Depends(get_service_service)
):
    """Получить услуги с фильтрами."""
    if any([name, is_active is not None, min_price, max_price]):
        return service.search_services(
            name=name,
            is_active=is_active,
            min_price=min_price,
            max_price=max_price
        )
    return service.get_all_services(skip, limit)


@router.get("/api/active", response_model=List[ServiceSchema])
def get_active_services(service: ServiceService = Depends(get_service_service)):
    """Получить все активные услуги."""
    return service.get_active_services()


@router.get("/api/{service_id}", response_model=ServiceSchema)
def get_service(service_id: int, service: ServiceService = Depends(get_service_service)):
    """Получить услугу по ID."""
    return service.get_service(service_id)


@router.post("/api", response_model=ServiceSchema, status_code=201)
def create_service(
    svc: ServiceCreate, 
    service: ServiceService = Depends(get_service_service)
):
    """Создать новую услугу."""
    return service.create_service(svc.model_dump())


@router.put("/api/{service_id}", response_model=ServiceSchema)
def update_service(
    service_id: int, 
    svc: ServiceUpdate, 
    service: ServiceService = Depends(get_service_service)
):
    """Обновить услугу."""
    return service.update_service(service_id, svc.model_dump(exclude_unset=True))


@router.delete("/api/{service_id}")
def delete_service(service_id: int, service: ServiceService = Depends(get_service_service)):
    """Удалить услугу."""
    service.delete_service(service_id)
    return {"message": t("messages.service_deleted")}


@router.post("/api/{service_id}/toggle-active", response_model=ServiceSchema)
def toggle_active(service_id: int, service: ServiceService = Depends(get_service_service)):
    """Переключить статус активности услуги."""
    return service.toggle_active(service_id)


# Веб-маршруты
@router.get("/", response_class=HTMLResponse)
def services_list(
    request: Request,
    name: Optional[str] = None,
    is_active: Optional[str] = None,
    error: Optional[str] = None,
    service: ServiceService = Depends(get_service_service)
):
    """Список услуг с фильтрами."""
    active = None
    if is_active == "true":
        active = True
    elif is_active == "false":
        active = False
    
    if name or active is not None:
        services = service.search_services(name=name, is_active=active)
    else:
        services = service.get_all_services(limit=None)
    
    return templates.TemplateResponse(request, "services/list.html", {
        "request": request, 
        "services": services,
        "filter_name": name,
        "filter_is_active": is_active,
        "error": error
    })


@router.get("/new", response_class=HTMLResponse)
def new_service_form(request: Request):
    """Страница формы новой услуги."""
    return templates.TemplateResponse(request, "services/form.html", {"request": request, "service": None})


@router.post("/new")
def create_service_form(
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    price: float = Form(...),
    is_active: bool = Form(False),
    service: ServiceService = Depends(get_service_service)
):
    """Создать услугу из формы."""
    form = {
        "name": name,
        "description": description,
        "price": price,
        "is_active": is_active
    }
    try:
        check_form(ServiceCreate, form)
        created = service.create_service(form)
        return redirect_saved("/services", created.id)
    except Exception as e:
        return templates.TemplateResponse(request, "services/form.html", {
            "request": request, 
            "service": None,
            "form": form,
            "error": error_text(e)
        })


@router.get("/{service_id}/edit", response_class=HTMLResponse)
def edit_service_form(
    request: Request, 
    service_id: int, 
    service: ServiceService = Depends(get_service_service)
):
    """Страница редактирования услуги."""
    svc = service.get_service(service_id)
    return templates.TemplateResponse(request, "services/form.html", {"request": request, "service": svc})


@router.post("/{service_id}/edit")
def update_service_form(
    service_id: int,
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    price: float = Form(...),
    is_active: bool = Form(False),
    service: ServiceService = Depends(get_service_service)
):
    """Обновить услугу из формы."""
    form = {
        "name": name,
        "description": description,
        "price": price,
        "is_active": is_active
    }
    try:
        check_form(ServiceUpdate, form, stored=service.get_service(service_id))
        service.update_service(service_id, form)
        return redirect_saved("/services", service_id)
    except Exception as e:
        svc = service.get_service(service_id)
        return templates.TemplateResponse(request, "services/form.html", {
            "request": request, 
            "service": svc,
            "form": form,
            "error": error_text(e)
        })


@router.post("/{service_id}/delete")
def delete_service_web(service_id: int, service: ServiceService = Depends(get_service_service)):
    """Удалить услугу через веб-интерфейс."""
    try:
        service.delete_service(service_id)
    except ConflictException as exc:
        return redirect_with_error("/services", exc)
    return redirect_deleted("/services", "service")
