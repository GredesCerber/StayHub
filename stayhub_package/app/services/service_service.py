"""Сервис работы с дополнительными услугами (бизнес-логика)."""
from typing import List, Optional
from sqlalchemy.orm import Session
from app.repositories.service_repository import ServiceRepository
from app.repositories.booking_service_repository import BookingServiceRepository
from app.models.service import Service
from app.core.exceptions import NotFoundException, DuplicateException, ValidationException, ConflictException


class ServiceService:
    """Бизнес-операции с услугами отеля."""
    
    def __init__(self, db: Session):
        self.db = db
        self.repository = ServiceRepository(db)
        self.booking_service_repository = BookingServiceRepository(db)
    
    def get_service(self, service_id: int) -> Service:
        """Получить услугу по ID с проверкой существования."""
        service = self.repository.get_by_id(service_id)
        if not service:
            raise NotFoundException("Service", service_id)
        return service
    
    def get_all_services(self, skip: int = 0, limit: int = 100) -> List[Service]:
        """Получить все услуги с пагинацией."""
        return self.repository.get_all(skip, limit)
    
    def get_active_services(self) -> List[Service]:
        """Получить только активные услуги."""
        return self.repository.get_active_services()
    
    def search_services(
        self,
        name: Optional[str] = None,
        is_active: Optional[bool] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None
    ) -> List[Service]:
        """Найти услуги по фильтрам."""
        return self.repository.search(
            name=name,
            is_active=is_active,
            min_price=min_price,
            max_price=max_price
        )
    
    def create_service(self, service_data: dict) -> Service:
        """Создать услугу с проверками уникальности и цены."""
        name = service_data.get("name", "")
        
        # Проверяем уникальность названия
        if name:
            existing = self.repository.get_by_name(name)
            if existing:
                raise DuplicateException("Service", "name", name)
        
        # Проверяем обязательные поля
        if not name:
            raise ValidationException("Название услуги обязательно")
        
        # Проверяем цену
        if service_data.get("price", 0) < 0:
            raise ValidationException("Цена не может быть отрицательной")
        
        return self.repository.create(service_data)
    
    def update_service(self, service_id: int, service_data: dict) -> Service:
        """Обновить услугу с проверками уникальности и цены."""
        service = self.get_service(service_id)
        
        # Проверяем уникальность при смене названия
        new_name = service_data.get("name")
        if new_name and new_name != service.name:
            existing = self.repository.get_by_name(new_name)
            if existing:
                raise DuplicateException("Service", "name", new_name)
        
        # Проверяем цену, если она передана
        if service_data.get("price") is not None and service_data["price"] < 0:
            raise ValidationException("Цена не может быть отрицательной")
        
        return self.repository.update(service, service_data)
    
    def delete_service(self, service_id: int) -> None:
        """Удалить услугу."""
        service = self.get_service(service_id)
        if self.booking_service_repository.get_by_service(service_id):
            raise ConflictException(
                f"Нельзя удалить услугу «{service.name}»: она добавлена в бронирования. "
                "Отключите её вместо удаления."
            )
        self.repository.delete(service)
    
    def toggle_active(self, service_id: int) -> Service:
        """Переключить активность услуги."""
        service = self.get_service(service_id)
        return self.repository.update(service, {"is_active": not service.is_active})
    
    def count_services(self) -> int:
        """Подсчитать количество услуг."""
        return self.repository.count()
    
    def count_active(self) -> int:
        """Подсчитать количество активных услуг."""
        return len(self.repository.get_active_services())
