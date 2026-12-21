"""Регрессионные тесты для ошибок, найденных при аудите."""
import html
import itertools
import re
from datetime import date, timedelta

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
