"""Правила бронирования: пересечения дат и окно подготовки номера (2 дня)."""
from datetime import date, timedelta

# Далёкие даты, чтобы не пересекаться с демо-данными (они строятся от сегодняшнего дня).
BASE = date.today() + timedelta(days=400)


def _create(client, room_id, start, nights, guest_id=1):
    return client.post(
        "/bookings/api",
        json={
            "guest_id": guest_id,
            "room_id": room_id,
            "check_in_date": start.isoformat(),
            "check_out_date": (start + timedelta(days=nights)).isoformat(),
        },
    )


def test_create_booking_calculates_cost(client):
    room = client.get("/rooms/api/2").json()
    response = _create(client, 2, BASE, 3)
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["status"] == "pending"
    assert booking["total_cost"] == room["price_per_night"] * 3


def test_check_out_must_be_after_check_in(client):
    response = _create(client, 2, BASE + timedelta(days=50), 0)
    assert response.status_code == 422


def test_overlapping_booking_is_rejected(client):
    start = BASE + timedelta(days=10)
    assert _create(client, 3, start, 3).status_code == 201
    assert _create(client, 3, start + timedelta(days=1), 2).status_code == 409


def test_turnover_window_between_bookings(client):
    start = BASE + timedelta(days=20)
    assert _create(client, 4, start, 2).status_code == 201
    check_out = start + timedelta(days=2)
    # Заезд в день выезда или на следующий день блокируется окном подготовки.
    assert _create(client, 4, check_out, 1).status_code == 409
    assert _create(client, 4, check_out + timedelta(days=1), 1).status_code == 409
    # Через два дня после выезда номер снова доступен.
    assert _create(client, 4, check_out + timedelta(days=2), 1).status_code == 201


def test_availability_endpoint(client):
    start = BASE + timedelta(days=30)
    assert _create(client, 5, start, 2).status_code == 201
    busy = client.get(
        "/bookings/api/availability",
        params={"room_id": 5, "check_in": start.isoformat(),
                "check_out": (start + timedelta(days=1)).isoformat()},
    ).json()
    free = client.get(
        "/bookings/api/availability",
        params={"room_id": 5, "check_in": (start + timedelta(days=10)).isoformat(),
                "check_out": (start + timedelta(days=12)).isoformat()},
    ).json()
    assert busy["available"] is False
    assert free["available"] is True
