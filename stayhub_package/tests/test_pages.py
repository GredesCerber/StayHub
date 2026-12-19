"""Смоук-тесты: все страницы и основные API отвечают без ошибок."""
import pytest

PAGES = [
    "/",
    "/rooms/",
    "/rooms/new",
    "/rooms/1/edit",
    "/rooms/?available=true",
    "/room-types/",
    "/room-types/new",
    "/room-types/1/edit",
    "/guests/",
    "/guests/new",
    "/guests/1/edit",
    "/guests/?search=a",
    "/services/",
    "/services/new",
    "/services/1/edit",
    "/bookings/",
    "/bookings/new",
    "/bookings/1/edit",
    "/payments/",
    "/payments/new",
    "/payments/1/edit",
    "/booking-services/booking/1/add",
    "/reports/",
    "/reports/occupancy",
    "/reports/revenue",
    "/reports/services",
    "/reports/bookings",
]

API = [
    "/health",
    "/rooms/api",
    "/rooms/api/available",
    "/room-types/api",
    "/guests/api",
    "/services/api",
    "/bookings/api",
    "/payments/api",
    "/bookings/api/1/cost",
    "/reports/api/summary",
    "/reports/api/occupancy",
    "/reports/api/revenue",
]


@pytest.mark.parametrize("path", PAGES)
def test_page_renders(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text[:500]
    assert "text/html" in response.headers["content-type"]


@pytest.mark.parametrize("path", API)
def test_api_endpoint(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text[:500]
    response.json()


def test_seeded_data_present(client):
    assert len(client.get("/rooms/api").json()) == 20
    assert client.get("/guests/api").json()


def test_openapi_docs(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").json()["info"]["title"] == "StayHub"
