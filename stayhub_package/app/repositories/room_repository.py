"""Репозиторий номеров для операций с БД."""
from typing import List, Optional
from sqlalchemy.orm import Session
from app.repositories.base_repository import BaseRepository
from app.models.room import Room


class RoomRepository(BaseRepository[Room]):
    """Операции с моделью Room."""

    clearable_fields = frozenset({"description"})
    
    def __init__(self, db: Session):
        super().__init__(Room, db)
    
    def get_by_room_number(self, room_number: str) -> Optional[Room]:
        """Получить номер по его обозначению."""
        return self.db.query(Room).filter(Room.room_number == room_number).first()
    
    def get_available_rooms(self) -> List[Room]:
        """Получить все доступные номера."""
        return self.db.query(Room).filter(Room.is_available == True).all()
    
    def get_by_type(self, room_type: str) -> List[Room]:
        """Получить номера по типу."""
        return self.db.query(Room).filter(Room.room_type == room_type).all()
    
    def get_by_capacity(self, min_capacity: int) -> List[Room]:
        """Получить номера с минимальной вместимостью."""
        return self.db.query(Room).filter(Room.capacity >= min_capacity).all()
    
    def get_by_price_range(self, min_price: float, max_price: float) -> List[Room]:
        """Получить номера в ценовом диапазоне."""
        return self.db.query(Room).filter(
            Room.price_per_night >= min_price,
            Room.price_per_night <= max_price
        ).all()
    
    def search(
        self, 
        room_type: Optional[str] = None,
        min_capacity: Optional[int] = None,
        is_available: Optional[bool] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None
    ) -> List[Room]:
        """Найти номера по фильтрам."""
        query = self.db.query(Room)
        
        if room_type:
            query = query.filter(Room.room_type == room_type)
        if min_capacity:
            query = query.filter(Room.capacity >= min_capacity)
        if is_available is not None:
            query = query.filter(Room.is_available == is_available)
        if min_price:
            query = query.filter(Room.price_per_night >= min_price)
        if max_price:
            query = query.filter(Room.price_per_night <= max_price)
        
        return query.all()
