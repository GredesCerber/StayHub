"""Интерфейс: подписи карточек на телефоне, страница ошибки, подписи иконок."""
import html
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
    names = [re.sub(r"<[^>]+>", "", th).strip() for th in re.findall(r"<th(?: [^>]*)?>(.*?)</th>", head, re.S)]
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
    styles = client.get(re.search(r'href="(/static/css/style\.css[^"]*)"', page).group(1)).text
    phone = styles.split("@media screen and (max-width: 767.98px)")[1].split("\n}")[0]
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


def _filters(page):
    """Строки фильтров: имя -> (адрес, число записей, выбрана ли)."""
    links = re.findall(
        r'<li><a href="([^"]*)"( aria-current="true")?><span class="filter-name">(?:<span[^>]*></span>)?(.*?)</span> '
        r'<span class="filter-count">(\d+)</span>', page)
    return {name: (html.unescape(href), int(count), bool(current)) for href, current, name, count in links if name != "All"}


def test_filter_counts_match_the_list_after_the_click(client):
    english = {**BROWSER, "Accept-Language": "en"}
    for url in ("/bookings", "/rooms", "/payments"):
        filters = _filters(client.get(url, headers=english).text)
        assert len(filters) >= 5, url
        for name, (href, count, _) in filters.items():
            page = client.get(href, headers=english).text
            rows = page.split("<tbody>")[1].split("</tbody>")[0]
            assert len(re.findall(r'class="cell-room"|class="rec-id"', rows)) in (count, 2 * count), (url, name)
            assert _filters(page)[name][2], (url, name)


def test_filters_narrow_each_other_and_keep_the_guest(client):
    english = {**BROWSER, "Accept-Language": "en"}
    page = client.get("/bookings?guest_id=1&status=confirmed&saved=1", headers=english).text
    href = _filters(page)["Pending"][0]
    assert "guest_id=1" in href and "status=pending" in href and "saved" not in href
    assert "Bookings of one guest" in page and 'href="/bookings" class="alert-link"' in page


def test_unknown_filter_value_gives_an_empty_list(client):
    for url in ("/bookings?status=<x>", "/rooms?is_available=maybe", "/payments?status=x&payment_method=y"):
        page = client.get(url, headers=BROWSER)
        assert page.status_code == 200 and 'class="empty"' in page.text and "<x>" not in page.text, url


def test_rooms_go_in_the_order_of_their_doors(client):
    for number in ("9", "1000", "101A"):
        assert client.post("/rooms/api", json={
            "room_number": number, "room_type": "Test", "capacity": 1, "price_per_night": 10}).status_code == 201
    page = client.get("/rooms", headers=BROWSER).text
    numbers = re.findall(r'<span class="room-no [^"]*"><strong>(.*?)</strong>', page)
    places = [numbers.index(number) for number in ("9", "101", "101A", "102", "1000")]
    assert places == sorted(places)


def test_room_type_keeps_its_color_when_a_new_type_appears(client):
    def color():
        row = re.search(r'type-dot rt-(\w+)"></span><a class="who"[^>]*>Люкс премиум<', client.get("/room-types").text)
        return row.group(1)

    before = color()
    for code in ("AAA", "ZZZ"):
        client.post("/room-types/new", data={"code": code, "name": f"Вид {code}"})
    assert color() == before != "other"
    assert "rt-other" in client.get("/room-types").text


@pytest.mark.parametrize("url", ["/bookings/1/edit", "/rooms/1/edit"])
def test_record_can_be_deleted_from_its_page(client, url):
    """На телефоне в плотном списке кнопок нет, поэтому удаление есть на странице записи."""
    page = client.get(url, headers=BROWSER).text
    form = re.search(r'<form class="delete-form" method="post" action="([^"]*)" onsubmit="return confirm', page)
    assert form.group(1) == url.replace("/edit", "/delete")


def test_fonts_and_styles_are_served(client):
    styles = client.get("/static/css/style.css").text
    for name in re.findall(r"url\(\.\./(fonts/[^)]+)\)", styles):
        assert client.get(f"/static/{name}").status_code == 200, name
