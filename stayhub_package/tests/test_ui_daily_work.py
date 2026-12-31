"""Ежедневная работа администратора: дела на сегодня, итог сохранения, ожидающий платёж, свободные номера."""
import re
from datetime import date, timedelta

import pytest

EN = {"Accept": "text/html", "Accept-Language": "en"}


def _room(client, number):
    return client.post("/rooms/api", json={
        "room_number": number, "room_type": "Test", "capacity": 2, "price_per_night": 100,
    }).json()["id"]


def _guest(client, name):
    return client.post("/guests/api", json={
        "first_name": name, "last_name": "Daily", "email": f"{name.lower()}@daily.example.com",
    }).json()["id"]


def _book(client, name, number, start=0, nights=2, status="pending"):
    today = date.today()
    response = client.post("/bookings/api", json={
        "guest_id": _guest(client, name), "room_id": _room(client, number), "status": status,
        "check_in_date": str(today + timedelta(days=start)),
        "check_out_date": str(today + timedelta(days=start + nights)),
    })
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("url, form, message", [
    ("/guests/new", {"first_name": "Vera", "last_name": "<b>Saved</b>", "email": "vera@saved.example.com"},
     "Guest saved: Vera &lt;b&gt;Saved&lt;/b&gt;."),
    ("/rooms/new", {"room_number": "S-1", "room_type": "Test", "capacity": 2, "price_per_night": 50}, "Room S-1 saved."),
    ("/services/new", {"name": "Saved service", "price": 5}, "Service saved: Saved service."),
    ("/room-types/new", {"code": "SAVED", "name": "Saved type"}, "Room type saved: Saved type."),
    ("/payments/new", {"booking_id": 1, "amount": 7, "payment_method": "cash", "status": "pending"}, "$7.00 for booking #1."),
    ("/payments/1/edit", {"booking_id": 1, "amount": 240, "payment_method": "card", "status": "completed"},
     "Payment #1 saved: $240.00 for booking #1."),
])
def test_saved_record_is_named_and_marked_in_the_list(client, url, form, message):
    page = client.post(url, data=form, headers=EN)
    assert page.history and page.status_code == 200
    assert message in page.text
    assert page.text.count('id="saved"') == 1


def test_new_booking_is_named_and_marked_in_the_list(client):
    today = date.today()
    guest, room = _guest(client, "Nora"), _room(client, "S-2")
    page = client.post("/bookings/new", headers=EN, data={
        "guest_id": guest, "room_id": room, "status": "pending",
        "check_in_date": str(today + timedelta(days=5)), "check_out_date": str(today + timedelta(days=6)),
    }).text
    booking_id = re.search(r"Booking #(\d+) saved: Nora Daily, room S-2,", page).group(1)
    row = re.search(r'<tr id="saved" class="table-success">(.*?)</tr>', page, re.S).group(1)
    assert f"#{booking_id}</strong>" in row


@pytest.mark.parametrize("query", ["", "?saved=999999", "?saved=abc", "?saved="])
def test_list_without_a_saved_record_has_no_message(client, query):
    page = client.get(f"/bookings{query}", headers=EN)
    assert page.status_code == 200
    assert 'id="saved"' not in page.text and "alert-success" not in page.text


def test_payment_form_shows_the_pending_payment_and_the_rest_to_pay(client):
    booking = _book(client, "Paula", "S-3")
    payment = client.get("/payments/api", params={"booking_id": booking["id"]}).json()
    pending = [p for p in payment if p["booking_id"] == booking["id"]]
    assert [p["status"] for p in pending] == ["pending"]

    def form():
        page = client.get("/payments/new", headers=EN).text
        note = re.search(rf'data-waiting-for="{booking["id"]}" hidden>(.*?)</div>', page, re.S)
        due = re.search(rf'<option value="{booking["id"]}"[^>]*data-due="([\d.]+)"', page).group(1)
        return note and note.group(1), due

    note, due = form()
    assert f'/payments/{pending[0]["id"]}/edit' in note and "$200.00" in note
    assert due == "0.00"

    # Предоплата: остаток суммы предлагается, проведённый платёж ожидающим не считается
    changed = client.put(f'/payments/api/{pending[0]["id"]}', json={"amount": 50, "status": "completed"})
    assert changed.status_code == 200, changed.text
    assert form() == (None, "150.00")


def test_editing_a_payment_does_not_suggest_another_one(client):
    page = client.get("/payments/1/edit", headers=EN).text
    assert "data-waiting-for=" not in page


def test_free_room_with_a_later_booking_is_not_called_reserved(client):
    booking = _book(client, "Rita", "S-4", start=20)
    page = client.get("/rooms?is_available=true", headers=EN).text
    row = next(r for r in re.findall(r"<tr>(.*?)</tr>", page, re.S) if "<strong>S-4</strong>" in r)
    assert "Available, booked from" in row and "for Rita Daily" in row
    assert ">Reserved<" not in page and booking["status"] == "pending"


def test_home_opens_with_the_work_of_today(client):
    booking = _book(client, "Tina", "S-5", status="confirmed")
    home = client.get("/", headers=EN).text
    assert home.index("Arrivals") < home.index("Departures") < home.index("Welcome to StayHub")
    arrivals, departures = home.split("Departures")[0], home.split("Departures")[1].split("Welcome")[0]
    count = int(re.search(r'badge bg-info text-dark">(\d+)<', arrivals).group(1))
    assert count == client.get("/reports/api/summary").json()["todays_checkins"]
    assert arrivals.count("list-group-item") == min(count, 5) + (count > 5)
    if count <= 5:
        assert f'/bookings/{booking["id"]}/edit' in arrivals
    assert "Tina Daily" not in departures


def test_departure_of_an_unconfirmed_booking_is_not_missed(client):
    """Заезд показывается и для брони "Ожидает", значит и выезд по ней тоже."""
    from app.database import SessionLocal
    from app.models.booking import Booking

    booking = _book(client, "Olga", "S-6")
    before = client.get("/reports/api/summary").json()["todays_checkouts"]
    with SessionLocal() as db:
        stay = db.get(Booking, booking["id"])
        stay.check_in_date, stay.check_out_date = date.today() - timedelta(days=2), date.today()
        db.commit()
    assert client.get("/reports/api/summary").json()["todays_checkouts"] == before + 1
    departures = client.get("/", headers=EN).text.split("Departures")[1].split("Welcome")[0]
    assert "Olga Daily" in departures
