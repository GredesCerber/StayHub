"""Регрессионные тесты: одновременные брони, окно подготовки, суммы, типы номеров."""
import re
import threading
from datetime import date, timedelta

import pytest

from app.repositories import booking_repository
from tests.test_regressions import BASE, _booking, _guest, _room, _service, _uid


def _status(client, booking_id, status):
    response = client.post(f"/bookings/api/{booking_id}/status", params={"status": status})
    assert response.status_code == 200, response.text


def _finish_today(client, room_id, status=None):
    """Бронь номера с выездом сегодня (дату заезда в прошлое можно поставить только правкой)."""
    today = date.today()
    booking = _booking(client, room_id, today, nights=1).json()
    payload = {"check_in_date": (today - timedelta(days=3)).isoformat(), "check_out_date": today.isoformat()}
    assert client.put(f"/bookings/api/{booking['id']}", json=payload).status_code == 200
    if status:
        _status(client, booking["id"], status)
    return booking


def _in_parallel(*calls):
    """Выполнить запросы одновременно и вернуть коды ответов."""
    barrier = threading.Barrier(len(calls))
    codes = []

    def run(call):
        barrier.wait()
        codes.append(call().status_code)

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(codes)


# Одновременные брони одного номера

def test_simultaneous_bookings_do_not_double_book(client):
    guest = _guest(client)
    for _ in range(10):
        room = _room(client)
        codes = _in_parallel(*[lambda: _booking(client, room, BASE, guest_id=guest)] * 6)
        assert codes == [201] + [409] * 5


def test_simultaneous_reactivation_and_move_do_not_double_book(client):
    guest = _guest(client)
    for _ in range(10):
        room = _room(client)
        cancelled = _booking(client, room, BASE, guest_id=guest, status="cancelled").json()["id"]
        moved = _booking(client, room, BASE + timedelta(days=50), guest_id=guest).json()["id"]
        dates = {"check_in_date": BASE.isoformat(), "check_out_date": (BASE + timedelta(days=2)).isoformat()}
        codes = _in_parallel(
            lambda: client.post(f"/bookings/api/{cancelled}/status", params={"status": "confirmed"}),
            lambda: client.put(f"/bookings/api/{moved}", json=dates),
            lambda: _booking(client, room, BASE, guest_id=guest),
        )
        assert [code for code in codes if code < 300] in ([200], [201]) and codes.count(409) == 2


# Окно подготовки после выезда

def test_turnover_window_applies_after_completed_booking(client):
    room = _room(client)
    _finish_today(client, room, "completed")
    today = date.today()
    assert client.get(f"/rooms/api/{room}").json()["status"] == "turnover"
    assert _booking(client, room, today).status_code == 409
    assert _booking(client, room, today + timedelta(days=1)).status_code == 409
    assert _booking(client, room, today + timedelta(days=2)).status_code == 201


def test_stay_completed_early_frees_the_room(client):
    room = _room(client)
    start = BASE + timedelta(days=5)
    _status(client, _booking(client, room, start).json()["id"], "completed")
    assert _booking(client, room, start).status_code == 201


def test_room_vacated_today_is_in_turnover_despite_later_booking(client):
    room = _room(client)
    _finish_today(client, room)
    assert _booking(client, room, date.today() + timedelta(days=10)).status_code == 201
    state = client.get(f"/rooms/api/{room}").json()
    assert (state["status"], state["is_available"]) == ("turnover", False)


# Правка броней

def test_cancelled_booking_can_be_edited_after_room_is_rebooked(client):
    room = _room(client)
    first = _booking(client, room, BASE).json()["id"]
    _status(client, first, "cancelled")
    assert _booking(client, room, BASE).status_code == 201
    guest = _guest(client)
    response = client.put(f"/bookings/api/{first}", json={"guest_id": guest})
    assert response.status_code == 200, response.text
    assert response.json()["guest_id"] == guest


def test_booking_stays_editable_next_to_a_stay_completed_early(client, monkeypatch):
    """Завершённая раньше срока бронь не блокирует правку соседней, и наоборот."""
    room, guest = _room(client), _guest(client)
    early = _booking(client, room, BASE, nights=5).json()["id"]
    _status(client, early, "completed")
    active = _booking(client, room, BASE + timedelta(days=1), nights=7).json()["id"]
    assert client.put(f"/bookings/api/{early}", json={"guest_id": guest}).status_code == 200

    class CheckOutDay(date):
        """Наступил плановый день выезда завершённой брони."""
        @classmethod
        def today(cls):
            return BASE + timedelta(days=5)

    monkeypatch.setattr(booking_repository, "date", CheckOutDay)
    for change in ({"guest_id": guest}, {"status": "completed"}):
        response = client.put(f"/bookings/api/{active}", json=change)
        assert response.status_code == 200, response.text
    moved = {"check_in_date": (BASE + timedelta(days=2)).isoformat()}
    assert client.put(f"/bookings/api/{active}", json=moved).status_code == 409


@pytest.mark.parametrize("field", ["service_id", "quantity"])
def test_null_in_booking_service_update_keeps_the_value(client, field):
    booking = _booking(client, _room(client), BASE).json()["id"]
    added = client.post("/booking-services/api", json={
        "booking_id": booking, "service_id": _service(client), "quantity": 2}).json()
    response = client.put(f"/booking-services/api/{added['id']}", json={field: None})
    assert response.status_code == 200, response.text
    assert response.json() == added


@pytest.mark.parametrize("field", ["room_id", "check_in_date", "check_out_date"])
def test_null_in_booking_update_keeps_the_value(client, field):
    booking = _booking(client, _room(client), BASE).json()
    response = client.put(f"/bookings/api/{booking['id']}", json={field: None})
    assert response.status_code == 200, response.text
    assert response.json() == booking


# Суммы

def test_amounts_are_rounded_to_cents(client):
    room = client.post("/rooms/api", json={
        "room_number": f"R{_uid()}", "room_type": "Стандарт", "capacity": 2, "price_per_night": 33.33}).json()["id"]
    booking = _booking(client, room, BASE, nights=9).json()
    assert booking["total_cost"] == 299.97
    assert client.get("/payments/api", params={"booking_id": booking["id"]}).json()[0]["amount"] == 299.97
    added = client.post("/booking-services/api", json={
        "booking_id": booking["id"], "service_id": _service(client, price=0.1), "quantity": 3})
    assert added.json()["subtotal"] == 0.3
    assert client.put(f"/booking-services/api/{added.json()['id']}", json={"quantity": 3}).json()["subtotal"] == 0.3
    assert [p["amount"] for p in client.get("/payments/api", params={"booking_id": booking["id"]}).json()
            if p["amount"] < 1] == [0.3]
    assert client.get(f"/bookings/api/{booking['id']}").json()["total_cost"] == 300.27
    assert client.get(f"/bookings/api/{booking['id']}/cost").json()["total_cost"] == 300.27


def test_revenue_totals_are_rounded_to_cents(client):
    booking = _booking(client, _room(client), BASE).json()["id"]
    day = date(2001, 5, 7)
    for _ in range(3):
        payment = client.post("/payments/api", json={
            "booking_id": booking, "amount": 0.1, "payment_method": "transfer", "status": "completed"}).json()
        client.put(f"/payments/api/{payment['id']}", json={"payment_date": day.isoformat()})
    report = client.get("/reports/api/revenue", params={"start_date": day, "end_date": day}).json()
    assert report["total_revenue"] == 0.3
    assert report["revenue_by_method"] == {"transfer": 0.3}
    assert report["monthly_revenue"] == {"2001-05": 0.3}
    for total in (client.get("/reports/api/summary").json()["total_revenue"],
                  client.get("/payments/api/revenue").json()["total_revenue"],
                  *client.get("/payments/api/revenue").json()["by_method"].values()):
        assert total == round(total, 2)


def test_revenue_report_accepts_one_boundary(client):
    after = client.get("/reports/api/revenue", params={"start_date": "2999-01-01"}).json()
    before = client.get("/reports/api/revenue", params={"end_date": "1999-01-01"}).json()
    assert after["payment_count"] == before["payment_count"] == 0


def test_renaming_a_room_type_keeps_its_rooms(client):
    old, new = f"Old {_uid()}", f"New {_uid()}"
    type_id = client.post("/room-types/api", json={"code": f"REN{_uid()}", "name": old}).json()["id"]
    room = client.post("/rooms/api", json={
        "room_number": f"R{_uid()}", "room_type": old, "price_per_night": 5}).json()["id"]
    client.post(f"/room-types/{type_id}/edit", data={"name": new})
    assert [r["id"] for r in client.get("/rooms/api", params={"room_type": new}).json()] == [room]
    assert client.delete(f"/room-types/api/{type_id}").status_code == 409


def test_service_preview_is_hidden_until_a_service_is_chosen(client):
    """.d-flex в Bootstrap - display: flex !important, он отменяет атрибут hidden."""
    page = client.get("/booking-services/booking/1/add").text
    preview = re.search(r'<div[^>]*id="service-total-preview"[^>]*>', page).group(0)
    assert " hidden" in preview and "d-flex" not in preview
