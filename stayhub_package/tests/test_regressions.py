"""Регрессионные тесты для ошибок, найденных при аудите."""
import html
import itertools
import re
import threading
from datetime import date, timedelta

import pytest

# Далёкие даты, чтобы не пересекаться с демо-данными и другими тестами.
BASE = date.today() + timedelta(days=900)
_counter = itertools.count(1)


def _uid():
    return next(_counter)


def _guest(client):
    n = _uid()
    r = client.post("/guests/api", json={
        "first_name": "Рег", "last_name": f"Тест{n}", "email": f"reg{n}@example.com"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _room(client):
    n = _uid()
    r = client.post("/rooms/api", json={
        "room_number": f"R{n}", "room_type": "Стандарт", "capacity": 2, "price_per_night": 50})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _service(client, price=10):
    n = _uid()
    r = client.post("/services/api", json={"name": f"Рег-услуга {n}", "price": price})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _booking(client, room_id, start, nights=2, guest_id=None, status=None):
    payload = {
        "guest_id": guest_id or _guest(client),
        "room_id": room_id,
        "check_in_date": start.isoformat(),
        "check_out_date": (start + timedelta(days=nights)).isoformat(),
    }
    if status:
        payload["status"] = status
    return client.post("/bookings/api", json=payload)


# 1. Статус платежа pending_refund

def test_payments_api_survives_cancelled_booking(client):
    room = _room(client)
    booking = _booking(client, room, BASE).json()
    client.post(f"/bookings/api/{booking['id']}/status", params={"status": "confirmed"})
    client.post(f"/bookings/api/{booking['id']}/status", params={"status": "cancelled"})
    response = client.get("/payments/api", params={"limit": 100})
    assert response.status_code == 200, response.text
    by_booking = client.get("/payments/api", params={"booking_id": booking["id"]})
    assert by_booking.status_code == 200
    assert [p["status"] for p in by_booking.json()] == ["pending_refund"]


# 2. Удаление брони с платежами

def test_delete_booking_with_payment(client):
    room = _room(client)
    booking = _booking(client, room, BASE + timedelta(days=10)).json()
    assert client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    response = client.delete(f"/bookings/api/{booking['id']}")
    assert response.status_code == 200, response.text
    assert client.get(f"/bookings/api/{booking['id']}").status_code == 404
    assert client.get("/payments/api", params={"booking_id": booking["id"]}).json() == []


# 3. Удаление связанных сущностей

RU = {"Accept-Language": "ru"}

def test_delete_guest_with_bookings_is_conflict(client):
    guest = _guest(client)
    assert _booking(client, _room(client), BASE + timedelta(days=20), guest_id=guest).status_code == 201
    response = client.delete(f"/guests/api/{guest}", headers=RU)
    assert response.status_code == 409
    assert "бронирован" in response.json()["detail"]
    # Тот же ответ на английском (язык по умолчанию).
    response = client.delete(f"/guests/api/{guest}")
    assert "have bookings" in response.json()["detail"]


def test_delete_room_with_bookings_is_conflict(client):
    room = _room(client)
    assert _booking(client, room, BASE + timedelta(days=30)).status_code == 201
    assert client.delete(f"/rooms/api/{room}").status_code == 409


def test_delete_service_in_use_is_conflict(client):
    room = _room(client)
    booking = _booking(client, room, BASE + timedelta(days=40)).json()
    service = _service(client)
    r = client.post("/booking-services/api", json={
        "booking_id": booking["id"], "service_id": service, "quantity": 1})
    assert r.status_code == 201, r.text
    assert client.delete(f"/services/api/{service}").status_code == 409


def test_delete_room_type_with_rooms_is_conflict(client):
    types = client.get("/room-types/api").json()
    used = next(t for t in types if client.get("/rooms/api", params={"room_type": t["name"]}).json())
    assert client.delete(f"/room-types/api/{used['id']}").status_code == 409


def test_html_delete_of_referenced_guest_redirects_with_message(client):
    guest = _guest(client)
    assert _booking(client, _room(client), BASE + timedelta(days=50), guest_id=guest).status_code == 201
    response = client.post(f"/guests/{guest}/delete", follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert "have bookings" in page.text
    ru = client.post(f"/guests/{guest}/delete", headers=RU, follow_redirects=False)
    assert "бронирован" in client.get(ru.headers["location"], headers=RU).text


def test_html_delete_of_referenced_room_and_service_do_not_500(client):
    room = _room(client)
    booking = _booking(client, room, BASE + timedelta(days=60)).json()
    service = _service(client)
    client.post("/booking-services/api", json={
        "booking_id": booking["id"], "service_id": service, "quantity": 1})
    for url in (f"/rooms/{room}/delete", f"/services/{service}/delete"):
        response = client.post(url, follow_redirects=False)
        assert response.status_code == 303, url
        assert client.get(response.headers["location"]).status_code == 200


# 4. Повторная активация брони перепроверяет доступность

def test_reactivating_cancelled_booking_checks_conflicts(client):
    room = _room(client)
    start = BASE + timedelta(days=70)
    first = _booking(client, room, start).json()
    client.post(f"/bookings/api/{first['id']}/status", params={"status": "cancelled"})
    assert _booking(client, room, start).status_code == 201
    response = client.post(f"/bookings/api/{first['id']}/status", params={"status": "confirmed"})
    assert response.status_code == 409
    assert client.get(f"/bookings/api/{first['id']}").json()["status"] == "cancelled"


def test_reactivating_via_update_checks_conflicts(client):
    room = _room(client)
    start = BASE + timedelta(days=80)
    first = _booking(client, room, start).json()
    client.post(f"/bookings/api/{first['id']}/status", params={"status": "cancelled"})
    assert _booking(client, room, start).status_code == 201
    response = client.put(f"/bookings/api/{first['id']}", json={"status": "pending"})
    assert response.status_code == 409


def test_reactivating_without_conflict_works(client):
    room = _room(client)
    first = _booking(client, room, BASE + timedelta(days=90)).json()
    client.post(f"/bookings/api/{first['id']}/status", params={"status": "cancelled"})
    response = client.post(f"/bookings/api/{first['id']}/status", params={"status": "confirmed"})
    assert response.status_code == 200, response.text


# 5. Услуги брони

def test_booking_service_for_missing_booking_leaves_no_rows(client):
    service = _service(client)
    before = len(client.get("/booking-services/api", params={"limit": 100}).json())
    r = client.post("/booking-services/api", json={
        "booking_id": 999999, "service_id": service, "quantity": 1})
    assert r.status_code == 404
    r = client.post("/booking-services/booking/999999/add",
                    data={"service_id": service, "quantity": 1}, follow_redirects=False)
    assert r.status_code == 404
    after = client.get("/booking-services/api", params={"limit": 100}).json()
    assert len(after) == before
    assert not [bs for bs in after if bs["booking_id"] == 999999]


def test_booking_service_quantity_must_be_positive(client):
    booking = _booking(client, _room(client), BASE + timedelta(days=100)).json()
    service = _service(client)
    for quantity in (0, -3):
        r = client.post("/booking-services/api", json={
            "booking_id": booking["id"], "service_id": service, "quantity": quantity})
        assert r.status_code == 422
        r = client.post(f"/booking-services/booking/{booking['id']}/add",
                        data={"service_id": service, "quantity": quantity}, follow_redirects=False)
        assert r.status_code in (303, 422)
        if r.status_code == 303:
            assert "error" in r.headers["location"]
    assert client.get("/booking-services/api", params={"booking_id": booking["id"]}).json() == []


# 6. Выбор номера на будущую дату

def test_room_busy_today_is_offered_for_future_dates(client):
    room = _room(client)
    today = date.today()
    assert _booking(client, room, today, nights=3).status_code == 201
    assert client.get(f"/rooms/api/{room}").json()["is_available"] is False
    start = today + timedelta(days=300)
    rooms = client.get("/bookings/api/available-rooms", params={
        "check_in": start.isoformat(), "check_out": (start + timedelta(days=2)).isoformat()}).json()
    assert room in [r["id"] for r in rooms]
    room_number = client.get(f"/rooms/api/{room}").json()["room_number"]
    form = client.get("/bookings/new")
    assert room_number in form.text
    assert _booking(client, room, start).status_code == 201


def test_busy_dates_are_still_excluded(client):
    room = _room(client)
    start = BASE + timedelta(days=110)
    assert _booking(client, room, start, nights=3).status_code == 201
    rooms = client.get("/bookings/api/available-rooms", params={
        "check_in": (start + timedelta(days=1)).isoformat(),
        "check_out": (start + timedelta(days=2)).isoformat()}).json()
    assert room not in [r["id"] for r in rooms]


# 7. Удаление только через POST

def test_get_delete_is_not_allowed(client):
    guest = _guest(client)
    for url in ("/guests", "/rooms", "/services", "/bookings", "/payments",
                "/room-types", "/booking-services"):
        assert client.get(f"{url}/1/delete").status_code in (404, 405), url
    assert client.get(f"/guests/api/{guest}").status_code == 200


def test_post_delete_works_and_templates_use_forms(client):
    guest = _guest(client)
    response = client.post(f"/guests/{guest}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert client.get(f"/guests/api/{guest}").status_code == 404
    for page in ("/guests/", "/rooms/", "/services/", "/bookings/", "/payments/", "/room-types/"):
        html = client.get(page).text
        assert 'href="' not in "".join(
            line for line in html.splitlines() if "/delete" in line and "href=" in line
        ), page


def test_delete_confirm_escapes_names_in_javascript(client):
    """Имя в confirm() не должно ломать JS-строку в onsubmit (XSS)."""
    payload = "X');alert(1);//"
    response = client.post(
        "/room-types/new",
        data={"code": "XSS_TEST", "name": payload, "default_capacity": "1", "default_price": "10"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    page = client.get("/room-types/").text
    handlers = re.findall(r'onsubmit="([^"]*)"', page)
    handler = next(h for h in handlers if "alert(1)" in h)
    # Браузер раскодирует HTML-сущности атрибута до запуска JS: кавычка из имени
    # не должна оказаться там как настоящая одинарная кавычка.
    assert "&#39;" not in handler and "'" not in html.unescape(handler).split("(", 1)[1]


# Сообщение о занятом номере называет номер комнаты, а не id записи

def _numbered_room(client):
    """Комната, у которой номер заведомо не совпадает с id."""
    number = f"N-{_uid()}"
    r = client.post("/rooms/api", json={
        "room_number": number, "room_type": "Стандарт", "capacity": 2, "price_per_night": 50})
    assert r.status_code == 201, r.text
    return r.json()["id"], number


def _form(guest_id, room_id, start, nights=2, status="pending"):
    return {
        "guest_id": guest_id,
        "room_id": room_id,
        "check_in_date": start.isoformat(),
        "check_out_date": (start + timedelta(days=nights)).isoformat(),
        "status": status,
    }


def _selected(page_text, select_id):
    block = re.search(rf'<select[^>]*id="{select_id}".*?</select>', page_text, re.S).group(0)
    return re.findall(r'<option value="([^"]*)"\s+selected', block)


def _input_value(page_text, input_id):
    return re.search(rf'id="{input_id}"[^>]*?value="([^"]*)"', page_text, re.S).group(1)


@pytest.mark.parametrize("lang, expected", [("en", "Room {} is not available"), ("ru", "Номер {} недоступен")])
def test_conflict_message_names_room_number(client, lang, expected):
    headers = {"Accept-Language": lang}
    room, number = _numbered_room(client)
    start = BASE + timedelta(days=100 + 20 * _uid())
    cancelled = _booking(client, room, start, status="cancelled").json()
    assert _booking(client, room, start).status_code == 201
    other = _booking(client, room, start + timedelta(days=10)).json()
    guest = _guest(client)
    payload = _form(guest, room, start)

    created = client.post("/bookings/api", json=payload, headers=headers)
    updated = client.put(f"/bookings/api/{other['id']}", headers=headers, json={
        "check_in_date": payload["check_in_date"], "check_out_date": payload["check_out_date"]})
    reactivated = client.post(f"/bookings/api/{cancelled['id']}/status",
                              params={"status": "confirmed"}, headers=headers)
    for response in (created, updated, reactivated):
        assert response.status_code == 409, response.text
        assert expected.format(number) in response.json()["detail"]

    for url in ("/bookings/new", f"/bookings/{other['id']}/edit"):
        page = client.post(url, data=payload, headers=headers)
        assert expected.format(number) in html.unescape(page.text)


# Отклонённая форма брони сохраняет всё введённое

@pytest.mark.parametrize("editing", [False, True])
def test_rejected_booking_form_keeps_entered_values(client, editing):
    busy_room, _ = _numbered_room(client)
    start = BASE + timedelta(days=300 + 20 * _uid())
    assert _booking(client, busy_room, start).status_code == 201
    url = "/bookings/new"
    if editing:
        own = _booking(client, _numbered_room(client)[0], start + timedelta(days=10)).json()
        url = f"/bookings/{own['id']}/edit"
    guest = _guest(client)
    data = _form(guest, busy_room, start + timedelta(days=1), nights=3, status="confirmed")

    page = client.post(url, data=data)

    assert page.status_code == 200
    assert "is not available" in page.text
    assert _selected(page.text, "guest_id") == [str(guest)]
    assert _selected(page.text, "room_id") == [str(busy_room)]
    assert _selected(page.text, "status") == ["confirmed"]
    assert _input_value(page.text, "check_in_date") == data["check_in_date"]
    assert _input_value(page.text, "check_out_date") == data["check_out_date"]


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_footer_shows_current_year(client, lang):
    page = client.get("/", headers={"Accept-Language": lang})
    assert f"© {date.today().year} StayHub" in html.unescape(page.text)


# Отклонённые данные формы брони не должны ронять сервер или сохраняться

def _own_booking(client):
    start = BASE + timedelta(days=600 + 20 * _uid())
    response = _booking(client, _numbered_room(client)[0], start)
    assert response.status_code == 201, response.text
    return response.json(), start


@pytest.mark.parametrize("editing", [False, True])
def test_rejected_form_with_latest_date_does_not_500(client, editing):
    booking, _ = _own_booking(client)
    url = f"/bookings/{booking['id']}/edit" if editing else "/bookings/new"
    data = _form(booking["guest_id"], booking["room_id"], date.max, nights=0)

    page = client.post(url, data=data)

    assert page.status_code == 200
    assert _input_value(page.text, "check_in_date") == "9999-12-31"


def test_edit_form_with_huge_guest_id_does_not_500(client):
    booking, start = _own_booking(client)

    page = client.post(f"/bookings/{booking['id']}/edit",
                       data=_form(10**30, booking["room_id"], start))

    assert page.status_code == 200
    assert client.get(f"/bookings/api/{booking['id']}").json()["guest_id"] == booking["guest_id"]


def test_update_with_unknown_guest_is_rejected(client):
    booking, start = _own_booking(client)

    page = client.post(f"/bookings/{booking['id']}/edit",
                       data=_form(999999, booking["room_id"], start), follow_redirects=False)
    assert page.status_code == 200
    assert "999999 was not found" in page.text
    api = client.put(f"/bookings/api/{booking['id']}", json={"guest_id": 999999})
    assert api.status_code == 404, api.text
    assert client.get(f"/bookings/api/{booking['id']}").json()["guest_id"] == booking["guest_id"]


@pytest.mark.parametrize("lang, expected", [("en", "Invalid status"), ("ru", "Недопустимый статус")])
@pytest.mark.parametrize("editing", [False, True])
def test_form_rejects_unknown_status(client, editing, lang, expected):
    booking, start = _own_booking(client)
    guest = _guest(client)
    url = f"/bookings/{booking['id']}/edit" if editing else "/bookings/new"
    data = _form(guest, _numbered_room(client)[0], start, status="bogus")

    page = client.post(url, data=data, headers={"Accept-Language": lang}, follow_redirects=False)

    assert page.status_code == 200
    assert expected in page.text
    assert client.get("/bookings/api", params={"guest_id": guest}).json() == []
    assert client.get(f"/bookings/api/{booking['id']}").json()["status"] == "pending"


# Проверка проекта 31.12.2026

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


def _room_form(room, **changes):
    data = {key: room[key] for key in ("room_number", "room_type", "capacity", "price_per_night")}
    return {**data, "description": room["description"] or "", **changes}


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


# Формы

@pytest.mark.parametrize("url, data, expected", [
    ("/guests/new", {"first_name": "A", "last_name": "B", "email": "ivan.petrov@example.com"},
     "уже существует"),
    ("/services/new", {"name": "Завтрак", "price": "5"}, "уже существует"),
    ("/payments/new", {"booking_id": "1", "amount": "0", "payment_method": "cash"}, "Сумма платежа"),
    ("/rooms/new", {"room_number": "101", "room_type": "X", "capacity": "1", "price_per_night": "5"},
     "уже существует"),
    ("/room-types/new", {"code": "STD_SNGL", "name": "X"}, "уже существует"),
])
def test_rejected_form_shows_the_reason(client, url, data, expected):
    page = html.unescape(client.post(url, data=data, headers=RU).text)
    alert = re.search(r'<div class="alert alert-danger"[^>]*>(.*?)</div>', page, re.S)
    assert alert and expected in alert.group(1)
    assert not re.search(r"\b4\d\d:", alert.group(1))  # без кода HTTP в тексте


def test_service_can_be_deactivated_in_the_form(client):
    service = _service(client)
    client.post(f"/services/{service}/edit", data={"name": f"Услуга {_uid()}", "price": "10"})
    assert client.get(f"/services/api/{service}").json()["is_active"] is False


def test_editing_an_occupied_room_does_not_make_it_available(client):
    room = _room(client)
    assert _booking(client, room, date.today()).status_code == 201
    state = client.get(f"/rooms/api/{room}").json()
    # Чекбокс снят, потому что номер занят, и браузер его не отправляет.
    client.post(f"/rooms/{room}/edit", data=_room_form(state, description="new"))
    assert client.get(f"/rooms/api/{room}").json() == {**state, "description": "new"}


def test_optional_fields_can_be_cleared_in_forms(client):
    n = _uid()
    guest = client.post("/guests/api", json={
        "first_name": "A", "last_name": "B", "email": f"clear{n}@example.com",
        "phone": "123", "address": "street", "id_document": "77"}).json()
    client.post(f"/guests/{guest['id']}/edit", data={
        "first_name": "A", "last_name": "B", "email": guest["email"], "phone": "", "address": "", "id_document": ""})
    assert client.get(f"/guests/api/{guest['id']}").json() == {
        **guest, "phone": None, "address": None, "id_document": None}

    room = client.post("/rooms/api", json={
        "room_number": f"R{n}", "room_type": "X", "price_per_night": 5, "description": "old"}).json()
    client.post(f"/rooms/{room['id']}/edit", data=_room_form(room, description="", is_available="true"))
    assert client.get(f"/rooms/api/{room['id']}").json() == {**room, "description": None}

    service = client.post("/services/api", json={"name": f"Clear {n}", "price": 5, "description": "old"}).json()
    client.post(f"/services/{service['id']}/edit", data={
        "name": service["name"], "price": "5", "description": "", "is_active": "true"})
    assert client.get(f"/services/api/{service['id']}").json() == {**service, "description": None}

    room_type = client.post("/room-types/api", json={
        "code": f"CLEAR{n}", "name": f"Clear {n}", "description": "old",
        "default_capacity": 2, "default_price": 5}).json()
    client.post(f"/room-types/{room_type['id']}/edit", data={
        "name": room_type["name"], "description": "", "default_capacity": "", "default_price": ""})
    stored = next(t for t in client.get("/room-types/api").json() if t["id"] == room_type["id"])
    assert stored == {**room_type, "description": None, "default_capacity": None, "default_price": None}


def test_edit_forms_do_not_show_none(client):
    n = _uid()
    room_type = client.post("/room-types/api", json={"code": f"NONE{n}", "name": f"None-type {n}"}).json()["id"]
    for url in (f"/guests/{_guest(client)}/edit", f"/rooms/{_room(client)}/edit",
                f"/services/{_service(client)}/edit", f"/room-types/{room_type}/edit"):
        page = client.get(url).text
        assert 'value="None"' not in page and ">None</textarea>" not in page, url


def test_records_from_forms_do_not_break_the_api(client):
    """Форма допускает значения вне ограничений API (хостел на 12 мест); списки API должны открываться."""
    n = _uid()
    long_text = "x" * 300
    forms = {
        "/guests": {"first_name": "Y" * 60, "last_name": "B", "email": f"user{n}@localhost",
                    "phone": "+7 (900) 000-00-00 ext. 12345", "address": long_text, "id_document": "1" * 60},
        "/rooms": {"room_number": f"Dormitory {n}", "room_type": "Dorm", "capacity": "12",
                   "price_per_night": "9", "description": long_text},
        "/room-types": {"code": f"DORM{n}", "name": f"Dorm {n}", "default_capacity": "12", "description": long_text},
        "/services": {"name": f"Long {n} " + "x" * 100, "price": "1", "description": long_text},
    }
    for url, data in forms.items():
        assert client.post(f"{url}/new", data=data, follow_redirects=False).status_code == 303, url
        assert client.get(f"{url}/api").status_code == 200, url


# Русский текст: регистр букв

def test_search_ignores_case_for_russian_text(client):
    for query in ("иванов", "ИВАНОВ"):
        assert "d.ivanov@example.com" in client.get("/guests/", params={"q": query}).text
        assert client.get("/guests/api", params={"name": query}).json()


def test_duplicate_russian_room_type_name_is_rejected(client):
    name = f"Тип {_uid()}"
    assert client.post("/room-types/api", json={"code": f"RU{_uid()}", "name": name}).status_code == 201
    for duplicate in (name, name.upper()):
        assert client.post("/room-types/api", json={"code": f"RU{_uid()}", "name": duplicate}).status_code == 409


def test_renaming_a_room_type_keeps_its_rooms(client):
    old, new = f"Old {_uid()}", f"New {_uid()}"
    type_id = client.post("/room-types/api", json={"code": f"REN{_uid()}", "name": old}).json()["id"]
    room = client.post("/rooms/api", json={
        "room_number": f"R{_uid()}", "room_type": old, "price_per_night": 5}).json()["id"]
    client.post(f"/room-types/{type_id}/edit", data={"name": new})
    assert [r["id"] for r in client.get("/rooms/api", params={"room_type": new}).json()] == [room]
    assert client.delete(f"/room-types/api/{type_id}").status_code == 409


# Больше ста записей

def test_pages_show_more_than_100_records(client):
    guests = [_guest(client) for _ in range(101)]
    rooms = [_room(client) for _ in range(101)]
    services = [_service(client) for _ in range(101)]
    bookings = [_booking(client, room, BASE, guest_id=guests[-1]).json()["id"] for room in rooms]
    payment = client.get("/payments/api", params={"booking_id": bookings[-1]}).json()[0]["id"]

    form = client.get("/bookings/new").text
    assert f'<option value="{guests[-1]}"' in form and f'<option value="{rooms[-1]}"' in form
    for url, record in (("bookings", bookings[-1]), ("rooms", rooms[-1]),
                        ("services", services[-1]), ("payments", payment)):
        assert f'href="/{url}/{record}/edit"' in client.get(f"/{url}/").text, url
    assert _selected(client.get(f"/payments/{payment}/edit").text, "booking_id") == [str(bookings[-1])]
    total = client.get("/reports/api/summary").json()["total_rooms"]
    assert client.get("/reports/api/occupancy").json()["total_rooms"] == total
    assert len(client.get("/guests/api").json()) == 100  # у API постраничная выдача


def test_service_preview_is_hidden_until_a_service_is_chosen(client):
    """.d-flex в Bootstrap - display: flex !important, он отменяет атрибут hidden."""
    page = client.get("/booking-services/booking/1/add").text
    preview = re.search(r'<div[^>]*id="service-total-preview"[^>]*>', page).group(0)
    assert " hidden" in preview and "d-flex" not in preview
