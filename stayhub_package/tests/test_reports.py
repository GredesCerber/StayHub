"""Отчёты и статусы номеров: итог по всем услугам, прошедшая загрузка, снятый с продажи номер, дата оплаты."""
import re
from datetime import date, timedelta

import pytest

from app.database import SessionLocal
from app.models.payment import Payment
from tests.test_regressions import BASE, _booking, _room, _service
from tests.test_stays_and_totals import _finish_today, _status

EN = {"Accept-Language": "en"}
TODAY = date.today()


# Услуги

def _tracked(page):
    return int(re.search(r"<strong>(\d+)</strong>Tracked services<", page).group(1))


def test_service_report_totals_cover_all_services(client):
    before = client.get("/reports/api/services").json()["total_service_revenue"]
    tracked = _tracked(client.get("/reports/services", headers=EN).text)
    booking = _booking(client, _room(client), BASE).json()["id"]
    for _ in range(11):
        added = client.post("/booking-services/api", json={"booking_id": booking, "service_id": _service(client)})
        assert added.status_code == 201, added.text

    report = client.get("/reports/api/services").json()
    assert report["total_service_revenue"] == before + 110
    assert len(report["most_used_services"]) == 10
    page = client.get("/reports/services", headers=EN).text
    assert _tracked(page) == tracked + 11
    assert page.count("(top 10)") == 2 and len(re.findall(r'data-label="Rank">\d+<', page)) == 10


# Загрузка

def _occupied(client, day):
    return client.get("/reports/api/occupancy", params={"target_date": day.isoformat()}).json()["occupied_rooms"]


def _occupied_range(client, start, end):
    days = client.get("/reports/api/occupancy/range", params={
        "start_date": start.isoformat(), "end_date": end.isoformat()}).json()
    return [day["occupied_rooms"] for day in days]


def _row(page, room_number):
    return next(r for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S) if f"<strong>{room_number}</strong>" in r)


def test_past_occupancy_keeps_a_completed_stay(client):
    day, room = TODAY - timedelta(days=2), _room(client)
    booking = _finish_today(client, room)
    while_active = _occupied(client, day)
    in_range = _occupied_range(client, day, TODAY)
    _status(client, booking["id"], "completed")
    assert _occupied(client, day) == while_active
    assert _occupied_range(client, day, TODAY) == in_range

    number = client.get(f"/rooms/api/{room}").json()["room_number"]
    page = client.get("/reports/occupancy", params={"target_date": day.isoformat()}, headers=EN).text
    assert "Occupied" in _row(page, number) and "Рег Тест" in _row(page, number)


def test_stay_completed_early_does_not_hold_the_room_from_today(client):
    booking = _booking(client, _room(client), TODAY, nights=3).json()["id"]
    while_active = _occupied_range(client, TODAY, TODAY + timedelta(days=2))
    _status(client, booking, "completed")
    after = [n - 1 for n in while_active]
    assert _occupied_range(client, TODAY, TODAY + timedelta(days=2)) == after
    assert [_occupied(client, TODAY + timedelta(days=i)) for i in range(3)] == after


# Номер, снятый с продажи

@pytest.mark.parametrize("booked", [False, True])
def test_room_taken_off_sale_is_not_shown_as_available(client, booked):
    room = _room(client)
    if booked:
        _booking(client, room, BASE)
    changed = client.put(f"/rooms/api/{room}", json={"is_available": False}).json()
    for url in ("/rooms/", "/reports/occupancy"):
        row = _row(client.get(url, headers=EN).text, changed["room_number"])
        assert "Off sale" in row, url
        assert ">Free<" not in row and ">Waits for a guest<" not in row, url
    assert ("Next booking:" in _row(client.get("/rooms/", headers=EN).text, changed["room_number"])) is booked


def test_room_in_turnover_is_not_called_off_sale(client):
    room = _room(client)
    _finish_today(client, room, "completed")
    number = client.get(f"/rooms/api/{room}").json()["room_number"]
    assert "Turnover" in _row(client.get("/rooms/", headers=EN).text, number)
    assert "Turnover" in _row(client.get("/reports/occupancy", headers=EN).text, number)


# Дата оплаты

def _old_pending_payment(client):
    """Ожидающий платёж, созданный 40 дней назад."""
    booking = _booking(client, _room(client), BASE).json()["id"]
    payment = client.get("/payments/api", params={"booking_id": booking}).json()[0]["id"]
    with SessionLocal() as db:
        db.get(Payment, payment).payment_date = TODAY - timedelta(days=40)
        db.commit()
    return booking, payment


def _settle_by_form(client, booking, payment):
    return client.post(f"/payments/{payment}/edit", data={
        "booking_id": booking, "amount": 100, "payment_method": "cash", "status": "completed"})


@pytest.mark.parametrize("settle", [
    lambda client, booking, payment: client.post(f"/bookings/api/{booking}/status", params={"status": "confirmed"}),
    lambda client, booking, payment: client.post(f"/payments/api/{payment}/status", params={"status": "completed"}),
    lambda client, booking, payment: client.put(f"/payments/api/{payment}", json={"status": "completed"}),
    _settle_by_form,
], ids=["confirm", "status", "put", "form"])
def test_payment_settled_later_counts_on_the_day_it_is_settled(client, settle):
    params = {"start_date": TODAY.isoformat(), "end_date": TODAY.isoformat()}
    before = client.get("/reports/api/revenue", params=params).json()["total_revenue"]
    booking, payment = _old_pending_payment(client)
    assert settle(client, booking, payment).status_code == 200
    assert client.get(f"/payments/api/{payment}").json()["payment_date"] == TODAY.isoformat()
    assert client.get("/reports/api/revenue", params=params).json()["total_revenue"] == before + 100


def test_payment_date_changes_only_when_the_payment_is_settled(client):
    booking, payment = _old_pending_payment(client)
    given = (TODAY - timedelta(days=3)).isoformat()
    client.put(f"/payments/api/{payment}", json={"status": "completed", "payment_date": given})
    client.put(f"/payments/api/{payment}", json={"status": "completed", "amount": 90})
    for status in ("confirmed", "cancelled", "confirmed"):
        _status(client, booking, status)
    saved = client.get(f"/payments/api/{payment}").json()
    assert (saved["status"], saved["payment_date"]) == ("completed", given)


def test_recent_payments_do_not_start_with_future_ones(client):
    """Ожидаемые платежи стоят будущим днём: в «последних» им не место."""
    from app.services.report_service import ReportService
    with SessionLocal() as db:
        recent = ReportService(db).get_revenue_report().recent_payments
        assert recent and all(payment.payment_date <= date.today() for payment in recent)


def test_guest_leaving_today_is_named_in_the_occupancy_report(client):
    from app.services.desk_service import DeskService
    with SessionLocal() as db:
        stays = [(s.booking.room.room_number, f"{s.booking.guest.first_name} {s.booking.guest.last_name}")
                 for s in DeskService(db).departures(date.today())]
    page = client.get("/reports/occupancy").text
    assert stays
    for number, guest in stays:
        row = next(r for r in page.split("<tr>") if f"<strong>{number}</strong>" in r)
        assert guest in row
