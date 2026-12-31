"""Регрессионные тесты: одновременные брони, окно подготовки, суммы, типы номеров."""
import re
import threading
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import event

from app.database import SessionLocal, engine
from app.models.booking_service import BookingService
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


# Одновременные правки услуг и итога брони

READ_BOOKING = "SELECT bookings"
WRITE_TOTAL = "UPDATE bookings .*total_cost"


def _interrupt(sql, first, second):
    """Выполнить second посреди first - перед его первым запросом к базе, похожим на sql.

    Если first уже занял базу, second ждёт его: тогда first продолжается через секунду.
    """
    responses = []
    thread = threading.Thread(target=lambda: responses.append(second()))

    def pause(_connection, _cursor, statement, *_):
        if thread.ident is None and re.match(sql, statement):
            thread.start()
            thread.join(timeout=1)

    event.listen(engine, "before_cursor_execute", pause)
    try:
        response = first()
    finally:
        event.remove(engine, "before_cursor_execute", pause)
    assert thread.ident is not None, "запрос sql не выполнялся"
    thread.join()
    return response, responses[0]


def _booking_with_service(client):
    """Бронь за 100 с одной услугой за 10."""
    room, service = _room(client), _service(client)
    booking = _booking(client, room, BASE).json()["id"]
    return room, service, booking, _add_service(client, booking, service).json()["id"]


def _add_service(client, booking_id, service_id):
    return client.post("/booking-services/api", json={"booking_id": booking_id, "service_id": service_id})


def _add_service_form(client, booking_id, service_id):
    return client.post(f"/booking-services/booking/{booking_id}/add", data={"service_id": service_id},
                       follow_redirects=False)


def _delete_service(client, added_id):
    return client.delete(f"/booking-services/api/{added_id}")


def _delete_service_form(client, added_id):
    return client.post(f"/booking-services/{added_id}/delete", follow_redirects=False)


def _total(client, booking_id):
    """Итог брони; он должен совпадать с номером и услугами."""
    total = client.get(f"/bookings/api/{booking_id}").json()["total_cost"]
    assert total == client.get(f"/bookings/api/{booking_id}/cost").json()["total_cost"]
    return total


def _payments(client, booking_id):
    return [p["amount"] for p in client.get("/payments/api", params={"booking_id": booking_id}).json()]


@pytest.mark.parametrize("delete", [_delete_service, _delete_service_form])
def test_service_deleted_twice_at_once_leaves_the_total_once(client, delete):
    _, _, booking, added = _booking_with_service(client)
    responses = _interrupt(READ_BOOKING, *[lambda: delete(client, added)] * 2)
    assert sorted(r.status_code for r in responses) in ([200, 404], [303, 404])
    assert _total(client, booking) == 100
    assert _payments(client, booking) == [100, 10]


@pytest.mark.parametrize("add", [_add_service, _add_service_form])
def test_services_added_at_once_are_both_in_the_total(client, add):
    _, service, booking, _ = _booking_with_service(client)
    responses = _interrupt(WRITE_TOTAL, *[lambda: add(client, booking, service)] * 2)
    assert [r.status_code for r in responses] in ([201, 201], [303, 303])
    assert _total(client, booking) == 130
    assert _payments(client, booking) == [100, 10, 10, 10]


def test_service_quantity_changed_twice_at_once_counts_once(client):
    _, _, booking, added = _booking_with_service(client)
    responses = _interrupt(READ_BOOKING, *[
        lambda n=n: client.put(f"/booking-services/api/{added}", json={"quantity": n}) for n in (2, 5)])
    assert [r.status_code for r in responses] == [200, 200]
    assert _total(client, booking) == 100 + client.get(f"/booking-services/api/{added}").json()["subtotal"]


def _move(client, room, booking):
    return client.put(f"/bookings/api/{booking}", json={
        "check_out_date": (BASE + timedelta(days=4)).isoformat()})


def _recalculate(client, room, booking):
    return client.post(f"/bookings/api/{booking}/recalculate")


@pytest.mark.parametrize("change_booking", [_move, _recalculate])
@pytest.mark.parametrize("change_service, services", [
    (lambda client, booking, service, added: _add_service(client, booking, service), 20),
    (lambda client, booking, service, added: _delete_service(client, added), 0),
], ids=["add", "delete"])
def test_service_changed_while_the_booking_is_recalculated(client, change_booking, change_service, services):
    room, service, booking, added = _booking_with_service(client)
    if change_booking is _recalculate:
        assert client.put(f"/rooms/api/{room}", json={"price_per_night": 100}).status_code == 200
    responses = _interrupt(WRITE_TOTAL, lambda: change_booking(client, room, booking),
                           lambda: change_service(client, booking, service, added))
    assert all(r.status_code < 300 for r in responses)
    assert _total(client, booking) == 200 + services


def test_service_added_while_the_booking_is_being_created(client):
    room, service = _room(client), _service(client)

    def add():
        bookings, deadline = [], time.monotonic() + 10
        while not bookings and time.monotonic() < deadline:
            bookings = client.get("/bookings/api", params={"room_id": room}).json()
        return _add_service(client, bookings[0]["id"], service)

    created, added = _interrupt(WRITE_TOTAL, lambda: _booking(client, room, BASE), add)
    assert (created.status_code, added.status_code) == (201, 201)
    assert _total(client, created.json()["id"]) == 110
    assert sorted(_payments(client, created.json()["id"])) == [10, 100]


def test_new_booking_counts_services_already_stored_under_its_id(client):
    """SQLite выдаёт id удалённой брони снова; итог и /cost должны считать одни и те же услуги."""
    room, service = _room(client), _service(client)
    deleted = _booking(client, room, BASE).json()["id"]
    assert client.delete(f"/bookings/api/{deleted}").status_code == 200
    with SessionLocal() as db:
        db.add(BookingService(booking_id=deleted, service_id=service, quantity=1, subtotal=10))
        db.commit()

    created = _booking(client, room, BASE).json()
    assert created["id"] == deleted
    assert created["total_cost"] == _total(client, deleted) == 110
    assert _payments(client, deleted) == [110]


def _services(client, booking_id):
    return client.get("/booking-services/api", params={"booking_id": booking_id}).json()


@pytest.mark.parametrize("add", [_add_service, _add_service_form])
@pytest.mark.parametrize("table", ["payments", "bookings"])
def test_service_added_while_the_booking_is_being_deleted(client, table, add):
    _, service, booking, _ = _booking_with_service(client)
    responses = _interrupt(f"DELETE FROM {table}", lambda: client.delete(f"/bookings/api/{booking}"),
                           lambda: add(client, booking, service))
    assert [r.status_code for r in responses] == [200, 404]
    assert client.get(f"/bookings/api/{booking}").status_code == 404
    assert _services(client, booking) == [] and _payments(client, booking) == []


def test_booking_deleted_twice_at_once(client):
    _, _, booking, _ = _booking_with_service(client)
    responses = _interrupt("DELETE FROM", *[lambda: client.delete(f"/bookings/api/{booking}")] * 2)
    assert [r.status_code for r in responses] == [200, 404]


def _fail_on(sql, request):
    """Выполнить request так, чтобы его первый запрос к базе, похожий на sql, закончился ошибкой."""
    def fail(_connection, _cursor, statement, *_):
        if re.match(sql, statement):
            raise RuntimeError("ошибка базы из теста")

    event.listen(engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="ошибка базы из теста"):
            request()
    finally:
        event.remove(engine, "before_cursor_execute", fail)


@pytest.mark.parametrize("add", [_add_service, _add_service_form])
def test_service_is_saved_together_with_its_payment(client, add):
    _, service, booking, added = _booking_with_service(client)
    _fail_on("INSERT INTO payments", lambda: add(client, booking, service))
    assert [row["id"] for row in _services(client, booking)] == [added]
    assert _total(client, booking) == 110
    assert _payments(client, booking) == [100, 10]


def test_booking_is_saved_together_with_its_payment(client):
    room = _room(client)
    _fail_on("INSERT INTO payments", lambda: _booking(client, room, BASE))
    assert client.get("/bookings/api", params={"room_id": room}).json() == []


@pytest.mark.parametrize("table", ["payments", "bookings"])
def test_booking_is_deleted_with_all_its_rows_or_not_at_all(client, table):
    _, _, booking, added = _booking_with_service(client)
    _fail_on(f"DELETE FROM {table}", lambda: client.delete(f"/bookings/api/{booking}"))
    assert [row["id"] for row in _services(client, booking)] == [added]
    assert _total(client, booking) == 110
    assert _payments(client, booking) == [100, 10]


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


def _on_day(monkeypatch, day):
    """Наступил день day: по нему решается, выехал ли уже гость завершённой брони."""
    class Day(date):
        @classmethod
        def today(cls):
            return day

    monkeypatch.setattr(booking_repository, "date", Day)


@pytest.mark.parametrize("arrival", [2, 6], ids=["planned_nights", "turnover_window"])
def test_stay_can_be_extended_after_the_previous_guest_left_early(client, monkeypatch, arrival):
    """Плановый выезд прошлого гостя уже наступил, а в номере после него давно живёт другой."""
    room = _room(client)
    early = _booking(client, room, BASE, nights=5).json()["id"]
    _status(client, early, "completed")
    stay = _booking(client, room, BASE + timedelta(days=arrival), nights=5, status="confirmed").json()["id"]
    _on_day(monkeypatch, BASE + timedelta(days=arrival + 4))

    def leave_on(day):
        return client.put(f"/bookings/api/{stay}", json={
            "check_out_date": (BASE + timedelta(days=day)).isoformat()}).status_code

    assert leave_on(arrival + 7) == 200
    assert _booking(client, room, BASE + timedelta(days=arrival + 12)).status_code == 201
    assert leave_on(arrival + 11) == 409


def test_cancelled_booking_does_not_come_back_onto_a_completed_stay(client, monkeypatch):
    room = _room(client)
    cancelled = _booking(client, room, BASE + timedelta(days=1), status="cancelled").json()["id"]
    _status(client, _booking(client, room, BASE, nights=5).json()["id"], "completed")
    _on_day(monkeypatch, BASE + timedelta(days=5))
    response = client.put(f"/bookings/api/{cancelled}", json={
        "status": "confirmed", "check_out_date": (BASE + timedelta(days=4)).isoformat()})
    assert response.status_code == 409, response.text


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


# Платёж новой брони

@pytest.mark.parametrize("via_form", [False, True])
@pytest.mark.parametrize("status, payment", [
    ("pending", "pending"), ("confirmed", "completed"), ("completed", "completed"), ("cancelled", "pending")])
def test_payment_of_a_new_booking_follows_its_status(client, via_form, status, payment):
    room = _room(client)
    if via_form:
        page = client.post("/bookings/new", data={
            "guest_id": _guest(client), "room_id": room, "status": status,
            "check_in_date": BASE.isoformat(), "check_out_date": (BASE + timedelta(days=2)).isoformat()})
        assert page.status_code == 200 and page.history
    else:
        assert _booking(client, room, BASE, status=status).status_code == 201
    booking = client.get("/bookings/api", params={"room_id": room}).json()[0]["id"]
    payments = client.get("/payments/api", params={"booking_id": booking}).json()
    assert [(p["amount"], p["status"]) for p in payments] == [(100, payment)]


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
