"""Номера: поиск, фильтры «Заезд/Выезд сегодня», сортировка по столбцам и всё это вместе.

Ожидания считаются через DeskService во время теста: другие тесты добавляют номера и брони в ту же базу.
"""
import html
import re
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from app.database import SessionLocal
from app.services.desk_service import DeskService
from app.services.room_service import door_order
from app.models.room import Room

RU = {"Accept-Language": "ru"}
EN = {"Accept-Language": "en"}


def _desk():
    db = SessionLocal()
    return db, DeskService(db)


def _room_numbers(page: str) -> list:
    """Номера комнат в строках таблицы, по порядку."""
    body = page.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    return re.findall(r'<td class="cell-room"[^>]*><a href="/rooms/\d+/edit"[^>]*>.*?>([^<>]+)</', body, re.S)


def _today_ids(kind: str) -> set:
    db, desk = _desk()
    try:
        stays = desk.arrivals(date.today()) if kind == "arrival" else desk.departures(date.today())
        return {stay.booking.room.room_number for stay in stays}
    finally:
        db.close()


def _filter_link(page: str, label: str):
    """(адрес, число) ссылки фильтра по её названию."""
    match = re.search(r'<li><a href="([^"]*)"[^>]*><span class="filter-name">' + re.escape(label)
                      + r'</span> <span class="filter-count">(\d+)</span>', page)
    assert match, label
    return html.unescape(match.group(1)), int(match.group(2))


@pytest.mark.parametrize("headers, arriving, leaving", [
    (EN, "Arriving today", "Leaving today"), (RU, "Заезд сегодня", "Выезд сегодня"),
])
def test_today_filters_match_the_front_desk(client, headers, arriving, leaving):
    page = client.get("/rooms/", headers=headers).text
    arrivals, departures = _today_ids("arrival"), _today_ids("departure")
    assert arrivals and departures, "demo data has arrivals and departures today"
    # Числа те же, что на стойке: там заезды и выезды дня считаются тем же DeskService
    desk = client.get("/", headers=headers).text
    for (label, rooms) in ((arriving, arrivals), (leaving, departures)):
        href, count = _filter_link(page, label)
        assert count == len(rooms)
        filtered = client.get(href, headers=headers).text
        assert sorted(_room_numbers(filtered)) == sorted(rooms)
        for number in rooms:
            assert number in desk
        # Повторное нажатие снимает отбор
        again, _ = _filter_link(filtered, label)
        assert "today=" not in again


def test_search_by_room_number_and_by_guest_today(client):
    db, desk = _desk()
    try:
        stay = desk.arrivals(date.today())[0]
        number = stay.booking.room.room_number
        last_name = stay.booking.guest.last_name
        states = desk.states(date.today())
        # Гость следующей брони свободного номера - не «живёт, заезжает или выезжает»
        future = next(item for item in states.values()
                      if item.state in ("free", "soon") and item.booking and item.booking.check_in_date > date.today())
        current = {s.booking.guest_id for s in desk.arrivals(date.today()) + desk.departures(date.today())}
        current |= {item.booking.guest_id for item in states.values() if item.state in ("occupied", "arrival", "departure")}
    finally:
        db.close()

    assert _room_numbers(client.get("/rooms/", params={"q": number}).text)[0] == number
    found = _room_numbers(client.get("/rooms/", params={"q": last_name.lower()}).text)
    assert number in found
    if future.booking.guest_id not in current:
        found = _room_numbers(client.get("/rooms/", params={"q": future.booking.guest.last_name}).text)
        assert future.room.room_number not in found
    nothing = client.get("/rooms/", params={"q": "no-such-room-or-guest"}, headers=RU).text
    assert _room_numbers(nothing) == [] and "Нет номеров под поиск и фильтры" in nothing


def test_search_filters_and_sort_work_together(client):
    arrivals = _today_ids("arrival")
    number = sorted(arrivals)[0]
    page = client.get("/rooms/", params={"q": number, "today": "arrival", "sort": "price", "direction": "desc"}).text
    assert _room_numbers(page) == [number]
    # Ссылки фильтров и заголовков сохраняют поиск и остальные условия
    href, count = _filter_link(page, "Leaving today")
    assert parse_qs(urlparse(href).query)["q"] == [number] and parse_qs(urlparse(href).query)["sort"] == ["price"]
    sort_links = [html.unescape(h) for h in re.findall(r'class="table-sort-link" href="([^"]+)"', page)]
    assert sort_links and all("q=" + number in link and "today=arrival" in link for link in sort_links)
    assert 'value="arrival"' in page.split('class="list-search"', 1)[1].split("</form>", 1)[0]


def _all_rooms():
    with SessionLocal() as db:
        return db.query(Room).all()


@pytest.mark.parametrize("field, key", [
    ("number", door_order),
    ("capacity", lambda room: (room.capacity, door_order(room))),
    ("price", lambda room: (room.price_per_night, door_order(room))),
])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_rooms_sort_by_column(client, field, key, direction):
    page = client.get("/rooms/", params={"sort": field, "direction": direction}).text
    expected = [room.room_number for room in sorted(_all_rooms(), key=key, reverse=direction == "desc")]
    assert _room_numbers(page) == expected
    assert f'aria-sort="{"descending" if direction == "desc" else "ascending"}"' in page


def test_rooms_sort_by_status_puts_todays_work_first(client):
    page = client.get("/rooms/", params={"sort": "status"}).text
    numbers = _room_numbers(page)
    arrivals = _today_ids("arrival")
    assert set(numbers[:len(arrivals)]) <= arrivals | _today_ids("departure")


def test_sort_header_toggles_direction_and_bad_values_fall_back(client):
    page = client.get("/rooms/").text
    number_link = re.search(r'aria-sort="ascending"><a class="table-sort-link" href="([^"]+)"', page).group(1)
    assert "direction=desc" in html.unescape(number_link)
    fallback = client.get("/rooms/", params={"sort": "drop table", "direction": "sideways"})
    assert fallback.status_code == 200
    assert _room_numbers(fallback.text) == [room.room_number for room in sorted(_all_rooms(), key=door_order)]


def test_bookings_sort_by_column(client):
    def ids(page):
        return [int(i) for i in re.findall(r'<strong class="rec-id">#(\d+)</strong>', page)]

    default = ids(client.get("/bookings/").text)
    by_cost = ids(client.get("/bookings/", params={"sort": "cost", "direction": "desc"}).text)
    assert sorted(default) == sorted(by_cost) and default != by_cost
    costs = {b["id"]: b["total_cost"] or 0 for b in client.get("/bookings/api", params={"limit": 100}).json()}
    shown = [costs[i] for i in by_cost if i in costs]
    assert shown == sorted(shown, reverse=True)
    # Новые заезды сверху остаются порядком по умолчанию
    page = client.get("/bookings/", params={"status": "confirmed", "sort": "guest"}).text
    assert 'aria-sort="ascending"' in page and "status=confirmed" in html.unescape(page.split("<thead>", 1)[1].split("</thead>", 1)[0])


@pytest.mark.parametrize("headers", [EN, RU])
def test_rooms_page_in_both_languages_with_conditions(client, headers):
    response = client.get("/rooms/", params={"q": "1", "today": "departure", "sort": "type", "direction": "desc"}, headers=headers)
    assert response.status_code == 200
    assert 'role="search"' in response.text


def test_unknown_today_value_is_shown_as_is(client):
    page = client.get("/rooms/", params={"today": "zzz"}).text
    assert '<span class="filter-name">zzz</span>' in page
