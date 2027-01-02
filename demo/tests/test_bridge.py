"""Мост демо и настоящее приложение, без браузера. Путь посетителя в браузере проверяет check.mjs.

Запуск: python -m pytest demo/tests (отдельно от тестов приложения: база здесь пересоздаётся).
"""
import asyncio
import html
import json
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest
from bridge import Demo

FORM = {"content-type": "application/x-www-form-urlencoded", "accept": "text/html"}
LOCALES = Path(__file__).resolve().parent.parent / "locales"


@pytest.fixture
def demo():
    demo = Demo("/StayHub/", "ru-RU,ru;q=0.9")
    demo.open(None)
    return demo


def _get(demo, url, accept="text/html"):
    return asyncio.run(demo.handle("GET", url, {"accept": accept}))


def _book(demo, first, last, room=2):
    start = date.today()
    form = {"guest_id": 3, "room_id": room, "status": "pending",
            "check_in_date": start + timedelta(days=first), "check_out_date": start + timedelta(days=last)}
    return asyncio.run(demo.handle("POST", "/bookings/new", FORM, urlencode(form).encode()))


def _bookings(demo):
    """Все брони: API отдаёт не больше сотни за раз."""
    return [booking for skip in (0, 100) for booking in json.loads(_get(demo, f"/bookings/api?skip={skip}", "*/*")["body"])]


@pytest.mark.parametrize("url", ["/", "/?view=floors", "/bookings/", "/bookings/new", "/rooms/", "/reports/", "/nowhere"])
def test_every_address_stays_inside_the_site_folder(demo, url):
    page = _get(demo, url)["body"].decode()
    addresses = re.findall(r'\s(?:href|src|action|formaction)="(/[^"]*)"', page)
    assert len(addresses) > 8 and all(address.startswith("/StayHub/") for address in addresses)


def test_booking_is_taken_and_the_overlap_is_refused(demo):
    answer = _book(demo, 40, 43)
    assert answer["status"] == 303 and answer["save"]
    assert answer["headers"]["location"].startswith("/StayHub/bookings?saved=")
    assert len(_bookings(demo)) == 113
    refused = _book(demo, 42, 44)
    assert "location" not in refused["headers"] and not refused["save"]
    assert "Конфликтующие бронирования" in html.unescape(refused["body"].decode())
    assert len(_bookings(demo)) == 113


def test_state_survives_a_reload_and_starts_afresh_the_next_day(demo):
    _book(demo, 40, 43)
    _get(demo, "/?view=floors")
    saved = demo.snapshot()
    again = Demo("/StayHub/", "ru")
    again.open(saved)
    assert len(_bookings(again)) == 113 and again.touched
    assert 'class="floors"' in _get(again, "/")["body"].decode()
    again.open({**saved, "day": (date.today() - timedelta(days=1)).isoformat()})
    assert len(_bookings(again)) == 112 and not again.touched
    assert 'class="floors"' in _get(again, "/")["body"].decode()  # выбор вида не данные, он остаётся


def test_reset_brings_the_original_data_back(demo):
    _book(demo, 40, 43)
    demo.reset()
    assert len(_bookings(demo)) == 112
    assert _book(demo, 42, 44)["status"] == 303


def test_language_switch_changes_the_data_only_while_nothing_was_changed(demo):
    assert "Иван" in _get(demo, "/guests/")["body"].decode()
    answer = _get(demo, "/lang/en?next=/guests")
    assert (answer["status"], answer["headers"]["location"], answer["lang"]) == (303, "/StayHub/guests", "en")
    page = _get(demo, "/guests/")["body"].decode()
    assert "Ivan" in page and "Иван" not in page
    _book(demo, 40, 43)
    _get(demo, "/lang/ru")
    assert "Ivan" in _get(demo, "/guests/")["body"].decode() and len(_bookings(demo)) == 113


def test_refused_delete_is_not_a_change(demo):
    answer = asyncio.run(demo.handle("POST", "/guests/1/delete", FORM))
    assert answer["status"] == 303 and "error=" in answer["headers"]["location"]
    _get(demo, "/lang/en")
    assert "Ivan" in _get(demo, "/guests/")["body"].decode()


def test_api_description_is_asked_inside_the_site_folder(demo):
    for url in ("/docs", "/redoc"):
        page = _get(demo, url)["body"].decode()
        assert "/StayHub/openapi.json" in page and not re.search(r"['\"]/openapi\.json", page)


def test_text_typed_by_a_visitor_is_not_rewritten(demo):
    form = {"first_name": 'X href="/rooms"', "last_name": "Y", "email": "x@example.com"}
    assert asyncio.run(demo.handle("POST", "/guests/new", FORM, urlencode(form).encode()))["status"] == 303
    assert 'X href="/rooms"' in html.unescape(_get(demo, "/guests/")["body"].decode())


def test_texts_match_in_both_languages():
    texts = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in LOCALES.glob("*.json")}
    assert set(texts) == {"en", "ru"} and texts["en"].keys() == texts["ru"].keys()
    for key, text in texts["en"].items():
        assert re.findall(r"\{\w+\}", text) == re.findall(r"\{\w+\}", texts["ru"][key]), key
    used = set(re.findall(r'data-text="(\w+)"', (LOCALES.parent / "web" / "index.html").read_text(encoding="utf-8")))
    assert used <= texts["en"].keys()
