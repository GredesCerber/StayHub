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
    return int(re.search(r"Tracked services</h6>\s*<h2[^>]*>(\d+)</h2>", page).group(1))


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
    assert page.count("(top 10)") == 2 and page.count("Place ") == 10
