"""Интерфейс: подписи карточек на телефоне, страница ошибки, подписи иконок."""
import re

import pytest

BROWSER = {"Accept": "text/html,application/xhtml+xml", "Accept-Language": "ru"}


@pytest.mark.parametrize("url", [
    "/rooms", "/guests", "/bookings", "/payments", "/services", "/room-types",
    "/reports/occupancy", "/reports/bookings", "/reports/services",
])
def test_every_table_cell_names_its_column(client, url):
    """На телефоне шапка таблицы скрыта, поэтому подпись колонки есть в каждой ячейке."""
    page = client.get(url, headers=BROWSER).text
    table = re.search(r'<table class="[^"]*table-cards.*?</table>', page, re.S).group(0)
    head, body = table.split("</thead>")
    names = [re.sub(r"<[^>]+>", "", th).strip() for th in re.findall(r"<th>(.*?)</th>", head, re.S)]
    rows = re.findall(r"<tr>(.*?)</tr>", body, re.S)
    assert rows
    for row in rows:
        assert re.findall(r'<td[^>]*data-label="([^"]*)"', row) == names


@pytest.mark.parametrize("url, text", [
    ("/bookings/9999/edit", "Бронирование с идентификатором 9999"),
    ("/no-such-page", "Страница не найдена"),
])
def test_missing_page_is_readable_in_a_browser(client, url, text):
    page = client.get(url, headers=BROWSER)
    assert page.status_code == 404
    assert page.headers["content-type"].startswith("text/html")
    assert text in page.text and 'href="/"' in page.text


def test_missing_record_after_a_form_keeps_the_language_switch_working(client):
    page = client.post("/booking-services/9999/delete", headers={**BROWSER, "Accept-Language": "en"})
    assert page.status_code == 404
    assert "Go to the home page" in page.text
    assert 'href="/lang/ru?next=/"' in page.text


def test_phone_styles_are_on_the_page_and_not_in_print(client):
    """Вид карточек проверяется в браузере; здесь - что правила не потерялись и не попали в печать."""
    page = client.get("/bookings", headers=BROWSER).text
    phone = page.split("@media screen and (max-width: 767.98px)")[1].split("</style>")[0]
    assert ".table-cards tbody tr" in phone and "attr(data-label)" in phone and "min-height: 44px" in phone


def test_api_still_answers_404_with_json(client):
    for headers in (BROWSER, {}):
        missing = client.get("/bookings/api/9999", headers=headers)
        assert missing.status_code == 404
        assert "9999" in missing.json()["detail"]
    assert client.get("/bookings/9999/edit").json()["detail"]


@pytest.mark.parametrize("url", ["/rooms", "/bookings", "/guests", "/payments", "/booking-services/booking/1/add"])
def test_icon_buttons_have_names(client, url):
    page = client.get(url, headers=BROWSER).text
    buttons = re.findall(r'<(?:a|button)[^>]*class="btn btn-sm btn-outline-(?:primary|danger)[^>]*>', page)
    assert buttons
    assert all('aria-label="' in button for button in buttons)


def test_booking_services_page_shows_the_booking_total(client):
    total = client.get("/bookings/api/1").json()["total_cost"]
    page = client.get("/booking-services/booking/1/add", headers={**BROWSER, "Accept-Language": "en"}).text
    assert f"<strong>Booking total:</strong> ${total:,.2f}" in page


@pytest.mark.parametrize("url", ["/payments", "/payments/new"])
def test_taking_a_payment_does_not_look_like_deleting(client, url):
    """Красная заливка на странице платежей не используется: красный здесь значит удаление."""
    page = client.get(url, headers=BROWSER).text
    assert "btn btn-primary" in page and "btn btn-danger" not in page
