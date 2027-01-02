"""Фильтры-ссылки слева от списка: у каждого значения - адрес и число записей."""
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlencode

from fastapi import Request


@dataclass
class FilterLink:
    """Строка фильтра; value=None - ссылка «Все»."""

    value: Optional[str]
    count: int
    href: str
    active: bool


class ListFilter:
    """Отбор списка по нескольким признакам с числом записей у каждого значения.

    Число у значения учитывает остальные выбранные признаки: сколько строк
    будет в списке после нажатия.
    """

    def __init__(self, request: Request, records: Iterable[Any], **keys: Callable[[Any], Optional[str]]):
        self.records = list(records)
        self.keys = keys
        # Сообщения о прошлом действии в ссылки не переносим
        self.query = {k: v for k, v in request.query_params.items() if v and k not in ("saved", "error", "deleted")}
        self.path = request.url.path
        self.selected = {name: self.query[name].strip().lower() for name in keys if self.query.get(name, "").strip()}

    @staticmethod
    def _values(found) -> set:
        """Значения записи по признаку: одно или несколько (номер и занят, и ждёт выезда сегодня)."""
        if isinstance(found, (set, frozenset, list, tuple)):
            return {str(value).lower() for value in found if value}
        return {(found or "").lower()}

    def _matching(self, skip: Optional[str] = None) -> list:
        checks = [(self.keys[name], value) for name, value in self.selected.items() if name != skip]
        return [r for r in self.records if all(value in self._values(key(r)) for key, value in checks)]

    def rows(self) -> list:
        return self._matching()

    @property
    def search_href(self) -> str:
        """Тот же поиск и порядок, но без фильтров."""
        return f"{self.path}?{urlencode({k: v for k, v in self.query.items() if k not in self.keys})}"

    def links(self, name: str, values: Iterable[str]) -> list[FilterLink]:
        rows = self._matching(skip=name)
        counts: dict[str, int] = {}
        for row in rows:
            for value in self._values(self.keys[name](row)):
                counts[value] = counts.get(value, 0) + 1
        chosen = self.selected.get(name)
        values = list(values)
        if chosen and chosen not in (v.lower() for v in values):
            values.append(self.query[name])  # значение из адреса видно, даже если записей с ним нет
        links = [FilterLink(None, len(rows), self._href(name, None), chosen is None)]
        for value in values:
            links.append(FilterLink(value, counts.get(value.lower(), 0), self._href(name, value), chosen == value.lower()))
        return links

    def _href(self, name: str, value: Optional[str]) -> str:
        query = {k: v for k, v in self.query.items() if k != name}
        if value is not None:
            query[name] = value
        return f"{self.path}?{urlencode(query)}" if query else self.path


class ListSort:
    """Сортировка списка нажатием на заголовок столбца: ?sort=поле&direction=asc|desc.

    Ссылки заголовков сохраняют поиск и фильтры из адреса; keys - поле и ключ сортировки записи.
    """

    def __init__(self, request: Request, keys: dict[str, Callable[[Any], Any]], default: str, direction: str = "asc",
                 then: Optional[Callable[[Any], Any]] = None, desc_first: Iterable[str] = ()):
        self.keys = keys
        self.desc_first = set(desc_first)  # столбцы, где сначала ищут самое большое
        self.then = then  # порядок строк с равным значением; направление столбца его не переворачивает
        self.query = {k: v for k, v in request.query_params.items() if v and k not in ("saved", "error", "deleted", "sort", "direction")}
        self.path = request.url.path
        asked = (request.query_params.get("sort") or "").lower()
        self.asked = asked in keys
        self.field = asked if self.asked else default
        asked_direction = (request.query_params.get("direction") or "").lower()
        self.direction = asked_direction if asked_direction in ("asc", "desc") else (direction if self.field == default else "asc")

    @property
    def reset_href(self) -> str:
        """Весь список в том же порядке: без поиска и фильтров."""
        return f"{self.path}?{urlencode({'sort': self.field, 'direction': self.direction})}" if self.asked else self.path

    def apply(self, rows: Iterable[Any]) -> list:
        rows = sorted(rows, key=self.then) if self.then else rows
        return sorted(rows, key=self.keys[self.field], reverse=self.direction == "desc")  # сортировка устойчивая

    def header(self, field: str) -> dict:
        """Адрес и состояние заголовка: повторное нажатие меняет направление."""
        active = field == self.field
        first = "desc" if field in self.desc_first else "asc"
        direction = {"asc": "desc", "desc": "asc"}[self.direction] if active else first
        href = f"{self.path}?{urlencode({**self.query, 'sort': field, 'direction': direction})}"
        return {"href": href, "active": active, "aria": ("descending" if self.direction == "desc" else "ascending") if active else None,
                "direction": self.direction if active else None}


def _words(text: Optional[str]) -> list[str]:
    return re.findall(r"\w+", (text or "").casefold().replace("ё", "е"))


def matches_words(search: str, *texts: Optional[str]) -> bool:
    """Каждое слово запроса - начало какого-нибудь слова записи: «орлов пав» находит Павла Орлова."""
    found = [word for text in texts for word in _words(text)]
    return all(any(word.startswith(asked) for word in found) for asked in _words(search))
