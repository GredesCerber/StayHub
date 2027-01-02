"""Репозиторий гостей для работы с БД."""
from typing import List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.repositories.base_repository import BaseRepository
from app.models.guest import Guest


class GuestRepository(BaseRepository[Guest]):
    """Операции с моделью Guest."""

    clearable_fields = frozenset({"phone", "address", "id_document"})
    
    def __init__(self, db: Session):
        super().__init__(Guest, db)
    
    def get_by_email(self, email: str) -> Optional[Guest]:
        """Получить гостя по email."""
        return self.db.query(Guest).filter(Guest.email == email).first()
    
    def get_by_id_document(self, id_document: str) -> Optional[Guest]:
        """Получить гостя по документу."""
        return self.db.query(Guest).filter(Guest.id_document == id_document).first()
    
    def search_by_name(self, name: str) -> List[Guest]:
        """Искать гостей по имени или фамилии."""
        search_term = f"%{name}%"
        return self.db.query(Guest).filter(
            (Guest.first_name.ilike(search_term)) | 
            (Guest.last_name.ilike(search_term))
        ).all()
    
    def search(
        self,
        name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None
    ) -> List[Guest]:
        """Искать гостей по фильтрам."""
        query = self.db.query(Guest)
        
        if name:
            search_term = f"%{name}%"
            query = query.filter(
                (Guest.first_name.ilike(search_term)) | 
                (Guest.last_name.ilike(search_term))
            )
        if email:
            query = query.filter(Guest.email.ilike(f"%{email}%"))
        if phone:
            query = query.filter(Guest.phone.ilike(f"%{phone}%"))
        
        return query.all()

    def list_with_filters(
        self,
        search: Optional[str] = None,
        sort_field: str = "name",
        sort_direction: str = "asc"
    ) -> List[Guest]:
        """Вернуть гостей с поиском и сортировкой."""
        query = self.db.query(Guest)

        # Каждое слово ищем отдельно: «Павел Орлов» и «Орлов Павел» лежат в двух полях
        for word in (search or "").split():
            term = f"%{word}%"
            query = query.filter(
                or_(
                    Guest.first_name.ilike(term),
                    Guest.last_name.ilike(term),
                    Guest.email.ilike(term),
                    Guest.phone.ilike(term),
                    Guest.address.ilike(term),
                    Guest.id_document.ilike(term)
                )
            )

        sort_field = (sort_field or "name").lower()
        sort_direction = sort_direction.lower()
        descending = sort_direction == "desc"

        sort_map = {
            "name": [Guest.last_name, Guest.first_name],
            "email": [Guest.email],
            "phone": [Guest.phone],
            "address": [Guest.address],
            "document": [Guest.id_document],
        }

        columns = sort_map.get(sort_field, sort_map["name"])
        ordered_columns = [col.desc() if descending else col.asc() for col in columns]
        query = query.order_by(*ordered_columns)

        return query.all()
