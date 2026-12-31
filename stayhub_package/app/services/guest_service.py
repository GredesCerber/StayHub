"""Сервис работы с гостями (бизнес-логика)."""
from typing import List, Optional
from sqlalchemy.orm import Session
from app.repositories.guest_repository import GuestRepository
from app.repositories.booking_repository import BookingRepository
from app.models.guest import Guest
from app.i18n import t
from app.core.exceptions import NotFoundException, DuplicateException, ValidationException, ConflictException


class GuestService:
    """Бизнес-операции с гостями."""
    
    def __init__(self, db: Session):
        self.db = db
        self.repository = GuestRepository(db)
        self.booking_repository = BookingRepository(db)
    
    def get_guest(self, guest_id: int) -> Guest:
        """Получить гостя по ID с проверкой существования."""
        guest = self.repository.get_by_id(guest_id)
        if not guest:
            raise NotFoundException("guest", guest_id)
        return guest
    
    def get_all_guests(self, skip: int = 0, limit: Optional[int] = None) -> List[Guest]:
        """Получить всех гостей с пагинацией."""
        return self.repository.get_all(skip, limit)

    def list_guests(
        self,
        search: Optional[str] = None,
        sort_field: str = "name",
        sort_direction: str = "asc"
    ) -> List[Guest]:
        """Вернуть гостей с поиском и сортировкой."""
        return self.repository.list_with_filters(search=search, sort_field=sort_field, sort_direction=sort_direction)
    
    def search_guests(
        self,
        name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None
    ) -> List[Guest]:
        """Найти гостей по фильтрам."""
        return self.repository.search(name=name, email=email, phone=phone)
    
    def create_guest(self, guest_data: dict) -> Guest:
        """Создать гостя с проверкой уникальности e-mail и обязательных полей."""
        # Проверяем уникальность email
        email = guest_data.get("email", "")
        if email:
            existing = self.repository.get_by_email(email)
            if existing:
                raise DuplicateException("guest", "email", email)
        
        # Проверяем обязательные поля
        if not guest_data.get("first_name"):
            raise ValidationException(t("errors.first_name_required"))
        if not guest_data.get("last_name"):
            raise ValidationException(t("errors.last_name_required"))
        if not email:
            raise ValidationException(t("errors.email_required"))
        
        return self.repository.create(guest_data)
    
    def update_guest(self, guest_id: int, guest_data: dict) -> Guest:
        """Обновить гостя с проверкой уникальности e-mail."""
        guest = self.get_guest(guest_id)
        
        # Проверяем уникальность email при изменении
        new_email = guest_data.get("email")
        if new_email and new_email != guest.email:
            existing = self.repository.get_by_email(new_email)
            if existing:
                raise DuplicateException("guest", "email", new_email)
        
        return self.repository.update(guest, guest_data, clearable={"phone", "address", "id_document"})
    
    def delete_guest(self, guest_id: int) -> None:
        """Удалить гостя."""
        guest = self.get_guest(guest_id)
        if self.booking_repository.get_by_guest(guest_id):
            raise ConflictException(
                t("errors.guest_has_bookings")
            )
        self.repository.delete(guest)
    
    def count_guests(self) -> int:
        """Подсчитать количество гостей."""
        return self.repository.count()
