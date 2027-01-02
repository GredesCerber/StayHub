"""Страница номера: шахматка по неделям и ответ, когда его можно сдать. Ответ сверяется с тем, что примет бронь."""
import re
from datetime import date, timedelta

import pytest

from app.database import SessionLocal
from app.models.room import Room
from app.services.desk_service import DeskService
from tests.test_ui_desk import _room, _stay

TODAY = date.today()
RU = {"Accept-Language": "ru"}
EN = {"Accept-Language": "en"}


def _day(shift):
    return TODAY + timedelta(days=shift)


def _plan(room_id, start=None, weeks=6):
    with SessionLocal() as db:
        monday = (start or TODAY) - timedelta(days=(start or TODAY).weekday())
        plan = DeskService(db).room_plan(db.get(Room, room_id), monday, weeks)
        return plan, plan.free_from, plan.nights


def _book(client, room_id, first, last):
    return client.post("/bookings/api", json={"guest_id": 1, "room_id": room_id, "check_in_date": first.isoformat(),
                                              "check_out_date": last.isoformat()}).status_code


@pytest.mark.parametrize("stays, free_from, nights", [
    ([], 0, None),
    ([(-1, 3)], 5, None),                      # живёт: после выезда два дня подготовки
    ([(-5, 0)], 2, None),                      # выезжает сегодня
    ([(6, 9)], 0, 4),                          # свободен до брони
    ([(2, 5)], 7, None),                       # до брони не втиснуть и ночи
    ([(-1, 3), (7, 9), (20, 22)], 11, 7),      # узкий промежуток пропущен, за ним окно
])
def test_answer_matches_what_a_booking_accepts(client, stays, free_from, nights):
    room_id = _room()
    for first, last in stays:
        _stay(room_id, _day(first), _day(last))
    _, day, count = _plan(room_id)
    assert (day, count) == (_day(free_from), nights)
    # Раньше не примут, в обещанный день примут, на ночь дольше обещанного - нет
    if free_from:
        assert _book(client, room_id, day - timedelta(days=1), day) == 409
    if nights:
        assert _book(client, room_id, day, day + timedelta(days=nights + 1)) == 409
    assert _book(client, room_id, day, day + timedelta(days=nights or 30)) == 201


@pytest.mark.parametrize("headers, occupied, again", [(RU, "Занят", "Снова можно заселить с"), (EN, "Occupied", "Can be taken again from")])
def test_room_page_shows_the_guest_and_the_next_free_day(client, headers, occupied, again):
    room_id = _room()
    booking = _stay(room_id, _day(-1), _day(3), name="Planguest")
    page = client.get(f"/rooms/{room_id}/edit", headers=headers).text
    answer = page.split('class="plan-answer"', 1)[1].split("</div>", 1)[0]
    assert occupied in answer and again in answer and "Planguest" in answer
    assert f"check_in={_day(5)}" in answer
    assert page.count('class="cell ') == 42
    # Бронь на две недели рисуется в каждой строке и ведёт к себе
    assert f'href="/bookings/{booking}/edit"' in page.split('<table class="plan', 1)[1]


def test_paging_keeps_six_whole_weeks(client):
    room_id = _room()
    page = client.get(f"/rooms/{room_id}/edit", params={"start": "2030-05-15"}, headers=EN).text
    assert "start=2030-04-15" in page and "start=2030-06-10" in page  # неделя с понедельника 13 мая, шаг 4 недели
    for strange in ("", "завтра", "9999-12-31", "0001-01-01"):
        assert client.get(f"/rooms/{room_id}/edit", params={"start": strange}).status_code == 200


def test_room_off_sale_offers_no_dates(client):
    room_id = _room(is_available=False, status="available")
    page = client.get(f"/rooms/{room_id}/edit", headers=RU).text
    answer = page.split('class="plan-answer"', 1)[1].split("</div>", 1)[0]
    assert "Снят с продажи" in answer and "/bookings/new" not in answer


def test_rejected_form_keeps_the_input_and_the_plan(client):
    room_id = _room()
    answer = client.post(f"/rooms/{room_id}/edit", data={"room_number": "PLAN-X", "room_type": "Desk", "capacity": "2",
                                                         "price_per_night": "-5"}, headers=RU)
    assert 'value="PLAN-X"' in answer.text and "form-first" in answer.text and '<table class="plan' in answer.text


def test_booking_made_from_the_room_returns_to_it(client):
    room_id = _room()
    here = f"/rooms/{room_id}/edit"
    answer = client.post("/bookings/new", data={"guest_id": "1", "room_id": str(room_id), "check_in_date": TODAY.isoformat(),
                                                "check_out_date": _day(2).isoformat(), "status": "confirmed", "next": here})
    assert answer.url.path == here and 'role="status"' in answer.text
