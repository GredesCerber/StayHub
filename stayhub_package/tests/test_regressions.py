"""Регрессионные тесты для ошибок, найденных при аудите."""
import html
import itertools
import re
from datetime import date, timedelta

import pytest

from app.database import SessionLocal
from app.models.booking import Booking
from app.models.booking_service import BookingService
from app.models.guest import Guest
from app.models.payment import Payment
from app.models.room import Room
from app.models.room_type import RoomType
from app.models.service import Service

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


# Формы номеров, услуг и гостей: сохраняется ровно то, что отправил браузер

def _service_form(**overrides):
    data = {"name": f"Форма-услуга {_uid()}", "description": "Описание", "price": "10", "is_active": "true"}
    return {key: value for key, value in {**data, **overrides}.items() if value is not None}


def _room_form(**overrides):
    data = {"room_number": f"F{_uid()}", "room_type": "Стандарт", "capacity": "2",
            "price_per_night": "50", "is_available": "true", "description": "Описание"}
    return {key: value for key, value in {**data, **overrides}.items() if value is not None}


def _submit(client, url, data):
    response = client.post(url, data=data, follow_redirects=False)
    assert response.status_code == 303, response.text[:500]


@pytest.mark.parametrize("ticked", [True, False])
def test_service_form_saves_checkbox(client, ticked):
    """Браузер не отправляет неотмеченный флажок совсем."""
    data = _service_form(is_active="true" if ticked else None)
    _submit(client, "/services/new", data)
    created = client.get("/services/api", params={"name": data["name"]}).json()[0]
    assert created["is_active"] is ticked

    edited = _service_form(name=data["name"], is_active=None if ticked else "true")
    _submit(client, f"/services/{created['id']}/edit", edited)
    assert client.get(f"/services/api/{created['id']}").json()["is_active"] is not ticked


@pytest.mark.parametrize("ticked", [True, False])
def test_room_form_saves_checkbox(client, ticked):
    data = _room_form(room_type=f"Тип {_uid()}", is_available="true" if ticked else None)
    _submit(client, "/rooms/new", data)
    created = client.get("/rooms/api", params={"room_type": data["room_type"]}).json()[0]
    assert created["is_available"] is ticked

    edited = {**data, "is_available": None if ticked else "true"}
    _submit(client, f"/rooms/{created['id']}/edit", _room_form(**edited))
    assert client.get(f"/rooms/api/{created['id']}").json()["is_available"] is not ticked


def test_api_still_creates_active_records_by_default(client):
    assert client.get(f"/services/api/{_service(client)}").json()["is_active"] is True
    assert client.get(f"/rooms/api/{_room(client)}").json()["is_available"] is True


# Пустые необязательные поля в формах правки

def _field(page_text, field_id):
    """Значение поля ввода или текстовой области на странице."""
    area = re.search(rf'<textarea[^>]*id="{field_id}"[^>]*>(.*?)</textarea>', page_text, re.S)
    return html.unescape(area.group(1) if area else _input_value(page_text, field_id))


def _room_type(client, **fields):
    n = _uid()
    r = client.post("/room-types/api", json={"code": f"REG{n}", "name": f"Рег-тип {n}", **fields})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.parametrize("url, create, fields", [
    ("/guests", _guest, ["phone", "id_document", "address"]),
    ("/rooms", _room, ["description"]),
    ("/services", _service, ["description"]),
    ("/room-types", _room_type, ["description", "default_capacity", "default_price"]),
])
def test_edit_form_shows_empty_optional_fields_as_empty(client, url, create, fields):
    page = client.get(f"{url}/{create(client)}/edit")
    assert page.status_code == 200
    assert {field: _field(page.text, field) for field in fields} == dict.fromkeys(fields, "")


# Необязательные поля можно очистить

def _record(client, url, record_id):
    if url == "/room-types":  # у типов номеров нет GET по id
        return next(row for row in client.get(f"{url}/api").json() if row["id"] == record_id)
    return client.get(f"{url}/api/{record_id}").json()


@pytest.mark.parametrize("url, create, filled", [
    ("/guests", _guest, {"phone": "+7701", "id_document": "N123", "address": "Алматы"}),
    ("/rooms", _room, {"description": "Вид на горы"}),
    ("/services", _service, {"description": "Завтрак"}),
    ("/room-types", _room_type, {"description": "Тип", "default_capacity": 2, "default_price": 40}),
])
def test_optional_fields_can_be_cleared(client, url, create, filled):
    record = create(client)
    empty = dict.fromkeys(filled)

    def stored():
        row = _record(client, url, record)
        return {field: row[field] for field in filled}

    assert client.put(f"{url}/api/{record}", json=filled).status_code == 200
    assert stored() == filled
    # Поле, которого нет в запросе, не меняется.
    assert client.put(f"{url}/api/{record}", json={}).status_code == 200
    assert stored() == filled
    assert client.put(f"{url}/api/{record}", json=empty).status_code == 200
    assert stored() == empty

    # То же через форму: стёртые поля приходят пустыми строками.
    client.put(f"{url}/api/{record}", json=filled)
    form = {key: str(value) for key, value in _record(client, url, record).items()
            if key not in ("id", "code", "status")}
    _submit(client, f"{url}/{record}/edit", {**form, **dict.fromkeys(filled, "")})
    assert stored() == empty


def test_null_does_not_erase_required_fields(client):
    guest, room = _guest(client), _room(client)
    before = client.get(f"/guests/api/{guest}").json()
    response = client.put(f"/guests/api/{guest}", json={"first_name": None, "email": None})
    assert response.status_code == 200, response.text
    assert response.json() == before
    response = client.put(f"/rooms/api/{room}", json={"is_available": None, "price_per_night": None})
    assert response.status_code == 200, response.text
    assert response.json()["is_available"] is True
    assert response.json()["price_per_night"] == 50


# Отклонённые формы показывают причину и сохраняют введённое

def _rejected_forms(client):
    """Раздел -> id записи для правки, данные формы, текст ошибки на en и ru."""
    guest = client.get(f"/guests/api/{_guest(client)}").json()
    service = client.get(f"/services/api/{_service(client)}").json()
    room = client.get(f"/rooms/api/{_room(client)}").json()
    room_type = _record(client, "/room-types", _room_type(client))
    booking, _ = _own_booking(client)
    payment = client.get("/payments/api", params={"booking_id": booking["id"]}).json()[0]
    return {
        "guests": (_guest(client), {"first_name": "Новое", "last_name": "Имя", "email": guest["email"],
                                    "phone": "+7702", "id_document": "N-9", "address": "Астана"},
                   "already exists", "уже существует"),
        "services": (_service(client), {"name": service["name"], "description": "Новое", "price": "12.5"},
                     "already exists", "уже существует"),
        "payments": (payment["id"], {"booking_id": str(booking["id"]), "amount": "0.0",
                                     "payment_method": "transfer", "status": "refunded"},
                     "must be positive", "должна быть положительной"),
        "rooms": (_room(client), {"room_number": room["room_number"], "room_type": "Новый", "capacity": "3",
                                  "price_per_night": "70.5", "description": "Новое"},
                  "already exists", "уже существует"),
        "room-types": (_room_type(client), {"code": f"REJ{_uid()}", "name": room_type["name"],
                                            "description": "Новое", "default_capacity": "3",
                                            "default_price": "70.5"},
                       "already exists", "уже существует"),
    }


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("area", ["guests", "services", "payments", "rooms", "room-types"])
def test_rejected_form_shows_error_and_keeps_entered_values(client, area, editing):
    record, data, en, ru = _rejected_forms(client)[area]
    url = f"/{area}/{record}/edit" if editing else f"/{area}/new"
    for lang, expected in (("en", en), ("ru", ru)):
        page = client.post(url, data=data, headers={"Accept-Language": lang}, follow_redirects=False)
        assert page.status_code == 200
        alert = re.search(r'<div class="alert alert-danger"[^>]*>(.*?)</div>', page.text, re.S)
        message = html.unescape(alert.group(1)).strip()
        assert expected in message
        assert not re.match(r"\d{3}:", message)

    selects = {"booking_id", "payment_method", "status"}
    hidden = {"room_type"}  # в форме номера тип хранится в скрытом поле room_type_value
    for field, value in data.items():
        if field in selects:
            assert _selected(page.text, field) == [value]
        elif field in hidden:
            assert f'id="room_type_value" value="{value}"' in page.text
        elif not (editing and field == "code"):  # код при правке не меняется
            assert _field(page.text, field) == value
    if area in ("services", "rooms"):  # флажок не был отправлен
        assert not re.search(r'type="checkbox"[^>]*\bchecked\b', page.text)


# Ограничения ввода проверяются при сохранении, а не при чтении

def _insert(*rows):
    """Записать строки мимо проверок (так выглядит база, заполненная прежней версией)."""
    with SessionLocal() as db:
        db.add_all(rows)
        db.commit()
        return [row.id for row in rows]


@pytest.mark.parametrize("url, make", [
    ("/rooms", lambda n: Room(room_number=f"BIG{n}", room_type="Хостел", capacity=12, price_per_night=20)),
    ("/guests", lambda n: Guest(first_name="Рег", last_name="Тест", email=f"old{n}@localhost", phone="7" * 25)),
    ("/services", lambda n: Service(name=f"{n} " + "у" * 120, price=5)),
    ("/room-types", lambda n: RoomType(code=f"BIG{n}", name=f"Общий {n}", default_capacity=12)),
])
def test_record_outside_input_limits_does_not_break_the_api(client, url, make):
    [record] = _insert(make(_uid()))
    assert client.get(f"{url}/api").status_code == 200
    assert _record(client, url, record)["id"] == record


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("area, field, value, en, ru", [
    ("rooms", "capacity", "12", "The capacity must be at most 10", "Поле «вместимость»: не больше 10"),
    ("rooms", "room_number", "N" * 11, "The room number must be at most 10 characters long",
     "Поле «номер комнаты»: не больше 10 символов"),
    ("guests", "phone", "7" * 21, "The phone must be at most 20 characters long",
     "Поле «телефон»: не больше 20 символов"),
    ("guests", "email", "name@localhost", "Invalid email format", "Неверный формат email"),
    ("services", "name", "n" * 101, "The name must be at most 100 characters long",
     "Поле «название»: не больше 100 символов"),
    ("room-types", "default_capacity", "12", "The recommended capacity must be at most 10",
     "Поле «рекомендуемая вместимость»: не больше 10"),
])
def test_forms_apply_the_same_limits_as_the_api(client, area, field, value, en, ru, editing):
    n = _uid()
    create, data = {
        "rooms": (_room, _room_form()),
        "guests": (_guest, {"first_name": "Рег", "last_name": "Тест", "email": f"limit{n}@example.com"}),
        "services": (_service, _service_form()),
        "room-types": (_room_type, {"code": f"LIM{n}", "name": f"Лимит {n}"}),
    }[area]
    record = create(client)
    before = _record(client, f"/{area}", record)
    url = f"/{area}/{record}/edit" if editing else f"/{area}/new"
    for lang, expected in (("en", en), ("ru", ru)):
        page = client.post(url, data={**data, field: value}, headers={"Accept-Language": lang},
                           follow_redirects=False)
        assert page.status_code == 200
        assert expected in html.unescape(page.text)
        assert _field(page.text, field) == value
    assert _record(client, f"/{area}", record) == before


def test_room_form_still_takes_zero_as_the_type_default(client):
    room_type = _record(client, "/room-types", _room_type(client, default_capacity=3, default_price=45))
    _submit(client, "/rooms/new", _room_form(room_type=room_type["name"], capacity="0", price_per_night="0"))
    created = client.get("/rooms/api", params={"room_type": room_type["name"]}).json()[0]
    assert (created["capacity"], created["price_per_night"]) == (3, 45)


@pytest.mark.parametrize("editing", [False, True])
def test_payment_form_rejects_unknown_status(client, editing):
    booking, _ = _own_booking(client)
    [payment] = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    url = f"/payments/{payment['id']}/edit" if editing else "/payments/new"
    page = client.post(url, follow_redirects=False, data={
        "booking_id": booking["id"], "amount": "5", "payment_method": "cash", "status": "bogus"})
    assert page.status_code == 200
    assert "Invalid status" in page.text
    assert client.get("/payments/api", params={"booking_id": booking["id"]}).json() == [payment]


# Смена статуса брони в форме правки и через PUT меняет и платежи

@pytest.mark.parametrize("via_form", [True, False])
def test_changing_booking_status_syncs_payments(client, via_form):
    booking, start = _own_booking(client)

    def change(status):
        if via_form:
            _submit(client, f"/bookings/{booking['id']}/edit",
                    _form(booking["guest_id"], booking["room_id"], start, status=status))
        else:
            r = client.put(f"/bookings/api/{booking['id']}", json={"status": status})
            assert r.status_code == 200, r.text
            assert r.json()["status"] == status
        payments = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
        return [payment["status"] for payment in payments]

    revenue = client.get("/payments/api/revenue").json()["total_revenue"]
    assert change("confirmed") == ["completed"]
    assert client.get("/payments/api/revenue").json()["total_revenue"] == revenue + booking["total_cost"]
    assert change("cancelled") == ["pending_refund"]
    assert client.get("/payments/api/revenue").json()["total_revenue"] == revenue


def test_editing_booking_without_status_change_keeps_payments(client):
    booking, start = _own_booking(client)
    client.post(f"/bookings/api/{booking['id']}/status", params={"status": "confirmed"})
    [payment] = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    assert client.put(f"/payments/api/{payment['id']}", json={"status": "pending"}).status_code == 200
    _submit(client, f"/bookings/{booking['id']}/edit",
            _form(_guest(client), booking["room_id"], start, status="confirmed"))
    [payment] = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    assert payment["status"] == "pending"


# Стоимость брони меняется только вместе с номером или датами

@pytest.mark.parametrize("via_form", [True, False])
def test_new_room_price_does_not_change_existing_booking(client, via_form):
    booking, start = _own_booking(client)
    room, cost = booking["room_id"], booking["total_cost"]
    assert client.put(f"/rooms/api/{room}", json={"price_per_night": 80}).status_code == 200

    def change(guest_id, nights, status):
        data = _form(guest_id, room, start, nights=nights, status=status)
        if via_form:
            _submit(client, f"/bookings/{booking['id']}/edit", data)
        else:
            r = client.put(f"/bookings/api/{booking['id']}", json=data)
            assert r.status_code == 200, r.text
        return client.get(f"/bookings/api/{booking['id']}").json()["total_cost"]

    assert change(booking["guest_id"], 2, "completed") == cost
    assert change(_guest(client), 2, "confirmed") == cost
    assert change(booking["guest_id"], 3, "confirmed") == 80 * 3


def test_total_cost_in_a_request_is_ignored(client):
    booking, _ = _own_booking(client)
    response = client.put(f"/bookings/api/{booking['id']}", json={"total_cost": 1})
    assert response.status_code == 200, response.text
    assert response.json()["total_cost"] == booking["total_cost"]


# Платёж нельзя перенести на несуществующую бронь

def test_payment_cannot_be_moved_to_missing_booking(client):
    booking, _ = _own_booking(client)
    [payment] = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    data = {"booking_id": 999999, "amount": 5, "payment_method": "cash", "status": "pending"}
    assert client.put(f"/payments/api/{payment['id']}", json=data).status_code == 404
    page = client.post(f"/payments/{payment['id']}/edit", data=data, follow_redirects=False)
    assert page.status_code == 200
    assert "999999 was not found" in page.text
    assert client.get(f"/payments/api/{payment['id']}").json() == payment
    assert client.get("/payments/").status_code == 200

    other, _ = _own_booking(client)
    moved = client.put(f"/payments/api/{payment['id']}", json={"booking_id": other["id"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["booking_id"] == other["id"]


def test_zero_is_not_an_existing_room_or_service(client):
    booking = _booking(client, _room(client), BASE + timedelta(days=420)).json()
    url = f"/bookings/{booking['id']}/edit"
    data = {key: booking[key] for key in ("guest_id", "check_in_date", "check_out_date", "status")}
    page = client.post(url, data={**data, "room_id": 0}, follow_redirects=False, headers={"Accept-Language": "en"})
    assert page.status_code == 200
    assert "Room with ID 0 was not found" in page.text
    assert client.get(f"/bookings/api/{booking['id']}").json()["room_id"] == booking["room_id"]

    added = client.post("/booking-services/api", json={
        "booking_id": booking["id"], "service_id": _service(client), "quantity": 1}).json()
    assert client.put(f"/booking-services/api/{added['id']}", json={"service_id": 0}).status_code == 404
    assert client.get(f"/booking-services/api/{added['id']}").json() == added


def test_payments_page_opens_with_a_payment_without_booking(client):
    # Такая запись могла остаться в базе от прежних версий.
    [payment] = _insert(Payment(booking_id=999999, amount=10, payment_method="card", status="refunded"))
    page = client.get("/payments/")
    assert page.status_code == 200
    assert f'href="/payments/{payment}/edit"' in page.text


# Русские названия и имена находятся в любом регистре

def test_russian_names_are_found_in_any_case(client):
    n = _uid()
    room_type = _record(client, "/room-types", _room_type(client, name=f"Люкс Панорама {n}"))
    assert client.post("/room-types/api", json={"code": f"DUP{n}", "name": room_type["name"]}).status_code == 409
    guest = client.post("/guests/api", json={
        "first_name": "Айгерим", "last_name": f"Поисковая{n}", "email": f"case{n}@example.com"}).json()
    found = client.get("/guests/", params={"q": f"поисковая{n}"})
    assert f'href="/guests/{guest["id"]}/edit"' in found.text


# Страницы показывают все записи, а не первые 100

def test_pages_show_more_than_100_records(client):
    count, n = 101, _uid()
    rooms = _insert(*(Room(room_number=f"M{n}-{i}", room_type="Массовый", capacity=1, price_per_night=10)
                      for i in range(count)))
    guests = _insert(*(Guest(first_name="Рег", last_name=f"Массовый{n}-{i}", email=f"mass{n}-{i}@example.com")
                       for i in range(count)))
    services = _insert(*(Service(name=f"Массовая {n}-{i}", price=1) for i in range(count)))
    bookings = _insert(*(Booking(guest_id=guest, room_id=room, check_in_date=BASE, total_cost=20,
                                 check_out_date=BASE + timedelta(days=2), status="cancelled")
                         for guest, room in zip(guests, rooms)))
    payments = _insert(*(Payment(booking_id=booking, amount=20, payment_method="card", status="refunded")
                         for booking in bookings))

    for url, ids in (("/rooms", rooms), ("/services", services), ("/bookings", bookings), ("/payments", payments)):
        page = client.get(f"{url}/").text
        assert [i for i in ids if f'href="{url}/{i}/edit"' not in page] == [], url

    new_form = client.get("/bookings/new").text
    edit_form = client.get(f"/bookings/{bookings[-1]}/edit").text
    for page in (new_form, edit_form):
        assert f'<option value="{guests[-1]}"' in page
        assert f'<option value="{rooms[-1]}"' in page
    assert _selected(edit_form, "guest_id") == [str(guests[-1])]
    assert _selected(client.get(f"/payments/{payments[-1]}/edit").text, "booking_id") == [str(bookings[-1])]

    summary = client.get("/reports/api/summary").json()
    assert client.get("/reports/api/occupancy").json()["total_rooms"] == summary["total_rooms"]
    # В API постраничный вывод остаётся прежним.
    assert len(client.get("/bookings/api").json()) == 100


# Платежи меняются только на том переходе статуса, который их касается

def _payments(client, booking_id):
    """Статусы платежей брони по сумме."""
    rows = client.get("/payments/api", params={"booking_id": booking_id}).json()
    return {payment["amount"]: payment["status"] for payment in rows}


def _set_status(client, booking, start, status, via):
    if via == "form":
        _submit(client, f"/bookings/{booking['id']}/edit",
                _form(booking["guest_id"], booking["room_id"], start, status=status))
    elif via == "put":
        r = client.put(f"/bookings/api/{booking['id']}", json={"status": status})
        assert r.status_code == 200, r.text
    else:
        r = client.post(f"/bookings/api/{booking['id']}/status", params={"status": status})
        assert r.status_code == 200, r.text


@pytest.mark.parametrize("via", ["form", "put", "status"])
def test_completing_a_confirmed_booking_keeps_its_payments(client, via):
    booking, start = _own_booking(client)
    _set_status(client, booking, start, "confirmed", via)
    for amount, status in ((30, "pending_refund"), (20, "pending")):
        r = client.post("/payments/api", json={
            "booking_id": booking["id"], "amount": amount, "payment_method": "cash", "status": status})
        assert r.status_code == 201, r.text
    before = {booking["total_cost"]: "completed", 30: "pending_refund", 20: "pending"}
    assert _payments(client, booking["id"]) == before
    _set_status(client, booking, start, "completed", via)
    assert _payments(client, booking["id"]) == before


@pytest.mark.parametrize("via", ["form", "put", "status"])
@pytest.mark.parametrize("status", ["pending", "confirmed", "completed"])
def test_restoring_a_cancelled_booking_restores_paid_payments(client, via, status):
    booking, start = _own_booking(client)
    _set_status(client, booking, start, "confirmed", via)
    _set_status(client, booking, start, "cancelled", via)
    assert _payments(client, booking["id"]) == {booking["total_cost"]: "pending_refund"}
    _set_status(client, booking, start, status, via)
    assert _payments(client, booking["id"]) == {booking["total_cost"]: "completed"}


# Услуги меняют итог брони только на свою стоимость

def _add_extra(client, booking_id, price, quantity=1):
    r = client.post("/booking-services/api", json={
        "booking_id": booking_id, "service_id": _service(client, price), "quantity": quantity})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _total(client, booking_id):
    return client.get(f"/bookings/api/{booking_id}").json()["total_cost"]


@pytest.mark.parametrize("via_page", [True, False])
def test_removing_a_booking_service_lowers_the_total(client, via_page):
    booking, _ = _own_booking(client)
    extra = _add_extra(client, booking["id"], 5)
    assert _total(client, booking["id"]) == booking["total_cost"] + 5
    client.put(f"/rooms/api/{booking['room_id']}", json={"price_per_night": 80})
    if via_page:
        _submit(client, f"/booking-services/{extra}/delete", {})
    else:
        assert client.delete(f"/booking-services/api/{extra}").status_code == 200
    assert _total(client, booking["id"]) == booking["total_cost"]


def test_editing_a_booking_service_changes_the_total(client):
    booking, _ = _own_booking(client)
    other, _ = _own_booking(client)
    extra = _add_extra(client, booking["id"], 5)
    client.put(f"/rooms/api/{booking['room_id']}", json={"price_per_night": 80})
    url = f"/booking-services/api/{extra}"
    assert client.put(url, json={"quantity": 3}).json()["subtotal"] == 15
    assert _total(client, booking["id"]) == booking["total_cost"] + 15

    assert client.put(url, json={"booking_id": 999999}).status_code == 404
    assert _total(client, booking["id"]) == booking["total_cost"] + 15
    assert client.put(url, json={"booking_id": other["id"]}).json()["booking_id"] == other["id"]
    assert _total(client, booking["id"]) == booking["total_cost"]
    assert _total(client, other["id"]) == other["total_cost"] + 15


@pytest.mark.parametrize("via_page", [True, False])
def test_adding_a_booking_service_keeps_the_agreed_room_price(client, via_page):
    booking, _ = _own_booking(client)
    client.put(f"/rooms/api/{booking['room_id']}", json={"price_per_night": 80})
    if via_page:
        _submit(client, f"/booking-services/booking/{booking['id']}/add",
                {"service_id": _service(client, 5), "quantity": 1})
    else:
        _add_extra(client, booking["id"], 5)
    assert _total(client, booking["id"]) == booking["total_cost"] + 5
    assert _payments(client, booking["id"]) == {booking["total_cost"]: "pending", 5: "pending"}
    # Кнопка пересчёта по-прежнему берёт текущую цену номера.
    _submit(client, f"/bookings/{booking['id']}/recalculate", {})
    assert _total(client, booking["id"]) == 80 * 2 + 5


# Старую запись за пределами ограничений можно править, не трогая это поле

@pytest.mark.parametrize("url, make, change, bad", [
    ("/rooms", lambda n: Room(room_number=f"OLD-ROOM-{n}", room_type="Хостел", capacity=12, price_per_night=20,
                              description="Общая\nкомната " * 30),
     {"price_per_night": 25}, {"capacity": 13}),
    ("/guests", lambda n: Guest(first_name="Рег", last_name="Тест", email=f"form{n}@localhost", phone="7" * 25),
     {"last_name": "Новая"}, {"phone": "7" * 26}),
    ("/services", lambda n: Service(name=f"{n} " + "ф" * 120, price=5), {"price": 6}, {"name": "ф" * 121}),
    ("/room-types", lambda n: RoomType(code=f"FORM{n}", name=f"Форма {n}", default_capacity=12),
     {"default_price": 30}, {"default_capacity": 13}),
])
def test_edit_form_checks_only_changed_fields(client, url, make, change, bad):
    [record] = _insert(make(_uid()))
    before = _record(client, url, record)
    form = {key: str(value).replace("\n", "\r\n") for key, value in before.items()
            if key not in ("id", "code", "status") and value is not None}

    page = client.post(f"{url}/{record}/edit", data={**form, **bad}, follow_redirects=False)
    assert page.status_code == 200
    assert "at most" in page.text
    assert _record(client, url, record) == before

    _submit(client, f"{url}/{record}/edit", {**form, **change})
    after = _record(client, url, record)
    assert {key: after[key] for key in change} == change


# Ответы API описывают то, что лежит в базе

def test_unknown_values_in_old_rows_do_not_break_the_api(client):
    booking, _ = _own_booking(client)
    [payment] = _insert(Payment(booking_id=booking["id"], amount=0, payment_method="cheque", status="failed"))
    [old_booking] = _insert(Booking(guest_id=booking["guest_id"], room_id=booking["room_id"], total_cost=0,
                                    check_in_date=BASE, check_out_date=BASE, status="archived"))
    [extra] = _insert(BookingService(booking_id=old_booking, service_id=_service(client), quantity=-1, subtotal=-10))
    for url, record in (("/payments", payment), ("/bookings", old_booking), ("/booking-services", extra)):
        assert client.get(f"{url}/api/{record}").json()["id"] == record
        assert client.get(f"{url}/api").status_code == 200
    # Ввод проверяется, как раньше.
    r = client.post("/payments/api", json={
        "booking_id": booking["id"], "amount": 5, "payment_method": "card", "status": "failed"})
    assert r.status_code == 422
