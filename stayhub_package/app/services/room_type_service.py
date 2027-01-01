"""Сервис управления типами номеров."""
from typing import List
from sqlalchemy.orm import Session
from app.repositories.room_repository import RoomRepository
from app.repositories.room_type_repository import RoomTypeRepository
from app.i18n import t
from app.core.exceptions import DuplicateException, NotFoundException, ValidationException, ConflictException
from app.models.room_type import RoomType


class RoomTypeService:
    """Бизнес-логика для справочника типов номеров."""

    COLORS = 6

    def __init__(self, db: Session):
        self.db = db
        self.repository = RoomTypeRepository(db)
        self.room_repository = RoomRepository(db)

    def list_types(self) -> List[RoomType]:
        return self.repository.list_sorted()

    def color_map(self) -> dict[str, int]:
        """Номер цвета для названия и кода типа. Порядок по id: новый тип не перекрашивает старые.

        Цветов COLORS: больше глаз не различит, поэтому у остальных типов цвет общий.
        """
        colors = {}
        types = sorted(self.repository.list_sorted(), key=lambda room_type: room_type.id)
        for index, room_type in enumerate(types[:self.COLORS]):
            colors[(room_type.code or "").lower()] = index
            colors[(room_type.name or "").lower()] = index
        return colors

    def get_type(self, type_id: int) -> RoomType:
        room_type = self.repository.get_by_id(type_id)
        if not room_type:
            raise NotFoundException("room_type", type_id)
        return room_type

    def create_type(self, data: dict) -> RoomType:
        code = data.get("code", "").strip().upper()
        if not code:
            raise ValidationException(t("errors.type_code_required"))

        if self.repository.get_by_code(code):
            raise DuplicateException("room_type", "code", code)

        name = data.get("name", "").strip()
        if not name:
            raise ValidationException(t("errors.type_name_required"))

        if self.repository.get_by_name(name) is not None:
            raise DuplicateException("room_type", "name", name)

        data["code"] = code
        data["name"] = name

        if "description" in data and data.get("description") is not None:
            description = data["description"].strip()
            data["description"] = description or None

        if data.get("default_capacity") is not None and data["default_capacity"] <= 0:
            raise ValidationException(t("errors.default_capacity_positive"))

        if data.get("default_price") is not None and data["default_price"] <= 0:
            raise ValidationException(t("errors.default_price_positive"))
        return self.repository.create(data)

    def update_type(self, type_id: int, data: dict) -> RoomType:
        room_type = self.get_type(type_id)
        if "code" in data:
            raise ValidationException(t("errors.type_code_immutable"))

        if "name" in data and data.get("name"):
            name = data["name"].strip()
            existing = self.repository.get_by_name(name)
            if existing and existing.id != type_id:
                raise DuplicateException("room_type", "name", name)
            data["name"] = name

        if "description" in data and data.get("description") is not None:
            description = data["description"].strip()
            data["description"] = description or None

        if data.get("default_capacity") is not None and data["default_capacity"] <= 0:
            raise ValidationException(t("errors.default_capacity_positive"))

        if data.get("default_price") is not None and data["default_price"] <= 0:
            raise ValidationException(t("errors.default_price_positive"))

        # Номера хранят название типа текстом, поэтому переименовываем и у них
        if data.get("name") and data["name"] != room_type.name:
            for room in self.room_repository.get_by_type(room_type.name):
                room.room_type = data["name"]

        return self.repository.update(room_type, data)

    def delete_type(self, type_id: int) -> None:
        room_type = self.get_type(type_id)
        if self.room_repository.get_by_type(room_type.name):
            raise ConflictException(t("errors.type_has_rooms"))
        self.repository.delete(room_type)
