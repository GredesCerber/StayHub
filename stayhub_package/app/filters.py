"""Фильтры-ссылки слева от списка: у каждого значения - адрес и число записей."""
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
        self.query = {k: v for k, v in request.query_params.items() if v and k not in ("saved", "error")}
        self.path = request.url.path
        self.selected = {name: self.query[name].strip().lower() for name in keys if self.query.get(name, "").strip()}

    def _matching(self, skip: Optional[str] = None) -> list:
        checks = [(self.keys[name], value) for name, value in self.selected.items() if name != skip]
        return [r for r in self.records if all((key(r) or "").lower() == value for key, value in checks)]

    def rows(self) -> list:
        return self._matching()

    def links(self, name: str, values: Iterable[str]) -> list[FilterLink]:
        rows = self._matching(skip=name)
        counts: dict[str, int] = {}
        for row in rows:
            value = (self.keys[name](row) or "").lower()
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
