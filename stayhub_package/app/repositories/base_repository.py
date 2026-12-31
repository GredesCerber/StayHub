"""Базовый репозиторий с общими CRUD-операциями."""
from typing import TypeVar, Generic, Type, List, Optional
from sqlalchemy.orm import Session
from app.database import Base

ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    """Обобщённый репозиторий с типовыми CRUD-операциями."""

    # Необязательные поля, которые update() может очистить: None записывается как NULL.
    # Для остальных полей None значит "не менять".
    clearable_fields: frozenset[str] = frozenset()
    
    def __init__(self, model: Type[ModelType], db: Session):
        self.model = model
        self.db = db
    
    def get_by_id(self, id: int) -> Optional[ModelType]:
        """Получить запись по ID."""
        return self.db.query(self.model).filter(self.model.id == id).first()
    
    def get_all(self, skip: int = 0, limit: Optional[int] = 100) -> List[ModelType]:
        """Получить записи по порядку id с пагинацией; limit=None - без ограничения."""
        return self.db.query(self.model).order_by(self.model.id).offset(skip).limit(limit).all()
    
    def count(self) -> int:
        """Посчитать все записи."""
        return self.db.query(self.model).count()
    
    def create(self, obj_data: dict) -> ModelType:
        """Создать новую запись."""
        db_obj = self.model(**obj_data)
        self.db.add(db_obj)
        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj
    
    def update(self, db_obj: ModelType, obj_data: dict) -> ModelType:
        """Обновить существующую запись."""
        for key, value in obj_data.items():
            if value is not None or key in self.clearable_fields:
                setattr(db_obj, key, value)
        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj
    
    def delete(self, db_obj: ModelType) -> None:
        """Удалить запись."""
        self.db.delete(db_obj)
        self.db.commit()
