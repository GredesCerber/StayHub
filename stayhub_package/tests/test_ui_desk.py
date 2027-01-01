"""Стойка: шахматка, этажи, дела дня и короткие пути к брони, гостю и оплате."""
import html
import re
from datetime import date, timedelta

import pytest

from app import charts
from app.database import SessionLocal
from app.models.booking import Booking
from app.models.guest import Guest
from app.models.room import Room
from app.services.desk_service import DeskService, is_off_sale

TODAY = date.today()
FAR = TODAY + timedelta(days=5000)  # период, которого не касаются другие тесты
_numbers = iter(range(1, 10_000))


def _day(offset):
    return FAR + timedelta(days=offset)


def _room(**fields):
    with SessionLocal() as db:
        room = Room(**{"room_number": f"DESK-{next(_numbers)}", "room_type": "Desk", "capacity": 2,
                       "price_per_night": 50, **fields})
        db.add(room)
        db.commit()
        return room.id


def _stay(room_id, check_in, check_out, status="confirmed", total=100, name="Desk"):
    """Бронь прямо в базе: правила приёма проверены в других тестах, здесь важно, как она показана."""
    with SessionLocal() as db:
        guest = Guest(first_name=name, last_name="Guest", email=f"desk{next(_numbers)}@example.com")
        db.add(guest)
        db.flush()
        booking = Booking(guest_id=guest.id, room_id=room_id, check_in_date=check_in, check_out_date=check_out,
                          status=status, total_cost=total)
        db.add(booking)
        db.commit()
        return booking.id


def _row(room_id, start=FAR, days=7, today=TODAY):
    with SessionLocal() as db:
        board = DeskService(db).board(start, days, today)
        row = next(row for group in board.groups for row in group.rows if row.room.id == room_id)
        bars = [(bar.booking.id, index + bar.start, bar.width, bar.cut_left, bar.cut_right)
                for index, cell in enumerate(row.cells) for bar in cell.bars]
        hatches = [(index + strip.start, strip.width)
                   for index, cell in enumerate(row.cells) for strip in cell.turnovers]
        return [cell.state for cell in row.cells], bars, hatches


def _room_html(page, room_id):
    """Строка номера на шахматке."""
    rows = re.findall(r"<tr>.*?</tr>", page, re.S)
    return next(row for row in rows if f'href="/rooms/{room_id}/edit"' in row)


def test_empty_period_offers_every_day(client):
    room = _room()
    states, bars, hatches = _row(room)
    assert states == ["free"] * 7
    assert bars == hatches == []
    page = client.get("/", params={"view": "board", "start": _day(0), "days": 7}, headers={"Accept-Language": "en"}).text
    assert "No bookings in this period" in page
    assert len(re.findall(r'class="book"', _room_html(page, room))) == 7


def test_stay_runs_from_midday_to_midday_with_two_days_of_turnover(client):
    room = _room()
    booking = _stay(room, _day(2), _day(4))
    states, bars, hatches = _row(room, days=14)
    assert bars == [(booking, 2.5, 2, False, False)]
    assert hatches == [(4.5, 1.5)]
    # двух свободных дней до заезда уже не хватает, после выезда два дня подготовки
    assert states[:7] == ["soon", "soon", "busy", "busy", "turnover", "turnover", "free"]


def test_offered_days_are_the_days_the_form_accepts(client):
    """Свободная клетка ведёт в форму, которая не откажет; занятая не предлагается."""
    room = _room()
    _stay(room, _day(3), _day(6))
    states, _, _ = _row(room, days=14)
    for index, state in enumerate(states):
        answer = client.get("/bookings/api/availability", params={
            "room_id": room, "check_in": _day(index), "check_out": _day(index + 1)}).json()
        assert answer["available"] == (state == "free"), index


def test_offered_days_after_an_early_departure(client):
    """Гость заехал и выехал сегодня же: его бронь видна, а номер снова можно отдать."""
    room = _room()
    booking = _stay(room, TODAY, TODAY + timedelta(days=4), status="completed")
    states, bars, _ = _row(room, start=TODAY)
    assert states == ["free"] * 7
    assert [bar[0] for bar in bars] == [booking]
    answer = client.post("/bookings/new", follow_redirects=False, data={
        "guest_id": 1, "room_id": room, "check_in_date": TODAY, "check_out_date": TODAY + timedelta(days=1), "status": "pending"})
    assert answer.status_code == 303


def test_long_stay_is_cut_at_both_edges(client):
    room = _room()
    booking = _stay(room, _day(-20), _day(40))
    states, bars, hatches = _row(room)
    assert states == ["busy"] * 7
    assert bars == [(booking, 0, 7, True, True)]
    assert hatches == []
    page = client.get("/", params={"view": "board", "start": _day(0), "days": 7}).text
    row = _room_html(page, room)
    assert "cut-left" in row and "cut-right" in row
    assert 'class="book"' not in row


def test_turnover_from_before_the_period_is_shown(client):
    room = _room()
    _stay(room, _day(-5), _day(-1))
    states, bars, hatches = _row(room)
    assert states[:2] == ["turnover", "free"]
    assert bars == []
    assert hatches == [(0, 1)]


def test_checkout_on_the_first_day_keeps_half_a_day(client):
    room = _room()
    _stay(room, _day(-3), _day(0))
    _, bars, hatches = _row(room)
    assert [bar[1:] for bar in bars] == [(0, 0.5, True, False)]
    assert hatches == [(0.5, 1.5)]


def test_arrival_right_after_the_period_closes_its_last_days(client):
    room = _room()
    _stay(room, _day(7), _day(9))
    states, bars, _ = _row(room)
    assert states == ["free"] * 5 + ["soon"] * 2
    assert bars == []


def test_cancelled_booking_leaves_the_days_free(client):
    room = _room()
    _stay(room, _day(1), _day(4), status="cancelled")
    states, bars, hatches = _row(room)
    assert states == ["free"] * 7
    assert bars == hatches == []


def test_completed_early_booking_does_not_hold_the_room(client):
    """Гость выехал раньше срока: бронь видна до сегодня, дальше номер свободен."""
    room = _room()
    booking = _stay(room, TODAY - timedelta(days=3), TODAY + timedelta(days=3), status="completed")
    states, bars, hatches = _row(room, start=TODAY - timedelta(days=3), days=7)
    assert bars == [(booking, 0.5, 3, False, False)]
    assert hatches == []
    assert states == ["past"] * 3 + ["free"] * 4


def test_room_off_sale(client):
    room = _room(is_available=False, status="available")
    states, _, _ = _row(room, start=TODAY - timedelta(days=2), days=7)
    assert states == ["past"] * 2 + ["off"] * 5
    for lang, word in (("en", "Off sale"), ("ru", "Снят с продажи")):
        page = client.get("/", params={"view": "board", "start": _day(0), "days": 7}, headers={"Accept-Language": lang}).text
        row = _room_html(page, room)
        assert word in row
        assert 'class="book"' not in row
        assert word in client.get("/", params={"view": "floors"}, headers={"Accept-Language": lang}).text


def test_occupied_room_is_not_called_off_sale():
    """Занятому номеру доступность снимает сама программа: это не «снят с продажи»."""
    assert not is_off_sale(Room(is_available=False, status="occupied"))
    assert not is_off_sale(Room(is_available=False, status="turnover"))
    assert is_off_sale(Room(is_available=False, status="available"))


@pytest.mark.parametrize("lang, status, turnover", [("en", "confirmed", "Turnover"), ("ru", "подтверждено", "Подготовка")])
def test_bar_names_the_guest_and_status_and_opens_the_booking(client, lang, status, turnover):
    room = _room()
    booking = _stay(room, _day(1), _day(4), name="Zarina")
    page = client.get("/", params={"view": "board", "start": _day(0), "days": 7}, headers={"Accept-Language": lang}).text
    row = html.unescape(_room_html(page, room))
    bar = re.search(r'<a class="bar bar-confirmed"[^>]*>', row).group(0)
    assert f'href="/bookings/{booking}/edit"' in bar
    label = re.search(r'aria-label="([^"]*)"', bar).group(1)
    assert "Zarina Guest" in label and label.endswith(status)
    assert turnover in row


def test_free_cell_opens_a_filled_form(client):
    room = _room()
    page = client.get("/", params={"view": "board", "start": _day(0), "days": 7}).text
    href = html.unescape(re.findall(r'class="book" href="([^"]*)"', _room_html(page, room))[3])
    form = client.get(href).text
    assert re.search(rf'<option value="{room}"\s+selected', form)
    assert f'value="{_day(3)}"' in form
    assert f'value="{_day(4)}"' in form


def test_period_controls(client):
    def first_days(params):
        page = client.get("/", params={"view": "board", **params}).text
        return html.unescape(page), re.findall(r'name="start" value="([^"]*)"', page)

    page, start = first_days({"start": "2030-05-06", "days": 7})
    assert start == ["2030-05-06"]
    assert "/?start=2030-04-29&days=7" in page and "/?start=2030-05-13&days=7" in page
    monday = TODAY - timedelta(days=TODAY.weekday())
    for params in ({}, {"start": "мусор", "days": "-3"}, {"start": "", "days": "99999999999"}, {"start": "0001-01-01"}):
        page, start = first_days(params)
        assert start == [str(monday)], params
        assert page.count('scope="col" class="day') == 14
        assert page.count('aria-current="date"') == 1
    assert client.get("/", params={"start": "9999-01-01", "days": 30}).status_code == 200


def test_chosen_view_is_remembered(client):
    try:
        assert 'class="floors"' in client.get("/?view=floors").text
        assert 'class="floors"' in client.get("/").text
        assert 'class="board ' in client.get("/?view=board").text
        assert 'class="board ' in client.get("/").text
        assert 'class="board ' in client.get("/?view=other").text
    finally:
        client.cookies.delete("stayhub_view")


def _today(room_id):
    with SessionLocal() as db:
        item = next(item for floor in DeskService(db).floors() for item in floor.rooms if item.room.id == room_id)
        return item.state, item.until


def test_floors_show_the_state_of_today(client):
    def shifted(start, end, **extra):
        room = _room()
        _stay(room, TODAY + timedelta(days=start), TODAY + timedelta(days=end), **extra)
        return _today(room)

    def day(offset):
        return TODAY + timedelta(days=offset)

    assert _today(_room()) == ("free", None)
    assert shifted(-2, 3) == ("occupied", day(3))
    assert shifted(0, 3) == ("arrival", day(3))
    assert shifted(-2, 0) == ("departure", day(0))
    assert shifted(-4, -1, status="completed") == ("turnover", day(1))
    assert shifted(-4, 0, status="completed") == ("turnover", day(2))
    assert shifted(2, 4) == ("soon", day(2))
    assert shifted(10, 12) == ("free", day(8))  # последний день, когда можно выехать
    assert shifted(1, 4, status="cancelled") == ("free", None)


@pytest.mark.parametrize("number, floor", [("305", "3"), ("1204", "12"), ("501A", "5"), ("А-7", None), ("7", None), ("005", None)])
def test_floor_comes_from_the_room_number(number, floor):
    assert DeskService._floor_number(number) == floor


# Действия со стойки

def _desk_row(client, booking_id, section):
    page = client.get("/", headers={"Accept-Language": "en"}).text
    block = page.split(f'<section id="{section}">')[1].split("</section>")[0]
    return next((row for row in block.split("<li>") if f'/bookings/{booking_id}/edit"' in row), "")


def _pay(client, booking_id, amount, status):
    answer = client.post("/payments/api", json={"booking_id": booking_id, "amount": amount,
                                                "payment_method": "cash", "status": status})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def test_arrival_is_confirmed_and_paid_from_the_desk(client):
    booking = _stay(_room(), TODAY, TODAY + timedelta(days=2), status="pending", total=120)
    payment = _pay(client, booking, 120, "pending")
    row = html.unescape(_desk_row(client, booking, "arrivals"))
    assert f"/payments/{payment}/edit?status=completed" in row
    assert "Take $120.00" in row
    assert "$120.00 will be marked as paid" in row  # подтверждение проводит платёж: сказано до нажатия

    answer = client.post(f"/bookings/{booking}/status", data={"status": "confirmed", "next": "/?days=7"}, follow_redirects=False)
    assert answer.headers["location"] == f"/?days=7&done={booking}"
    assert client.get(f"/payments/api/{payment}").json()["status"] == "completed"
    row = _desk_row(client, booking, "arrivals")
    assert "Paid" in row and "Take" not in row and "<form" not in row
    assert "confirmed" in client.get(answer.headers["location"], headers={"Accept-Language": "en"}).text


def test_check_out_warns_about_the_debt_and_removes_the_guest_from_the_list(client):
    room = _room()
    booking = _stay(room, TODAY - timedelta(days=2), TODAY, total=90)
    _pay(client, booking, 30, "completed")
    row = html.unescape(_desk_row(client, booking, "departures"))
    assert "Take $60.00" in row and "$60.00 is still to be paid" in row
    client.post(f"/bookings/{booking}/status", data={"status": "completed"})
    assert _desk_row(client, booking, "departures") == ""
    assert _today(room)[0] == "turnover"


def _takings(client, booking_id):
    """Кнопки «принять» на странице брони: сумма на кнопке -> сумма в форме, которую она откроет."""
    page = client.get(f"/bookings/{booking_id}/edit", headers={"Accept-Language": "en"}).text.split("<aside")[1]
    takings = []
    for href, amount in re.findall(r'<a href="(/payments/[^"]*)"[^>]*>Take \$([\d.]+)</a>', page):
        form = client.get(html.unescape(href)).text
        filled = re.search(r'id="amount"[^>]*?value="([^"]*)"', form, re.S).group(1)
        if not filled:  # сумму подставит скрипт из остатка выбранной брони
            filled = re.search(rf'<option value="{booking_id}" selected data-due="([\d.]+)"', form).group(1)
        takings.append((float(amount), float(filled)))
    return takings


def test_taking_button_always_opens_its_own_amount(client):
    """Два ожидающих платежа и доплата: каждая сумма отдельно, ничего не просят дважды."""
    booking = _stay(_room(), TODAY, TODAY + timedelta(days=2), status="pending", total=400)
    assert _takings(client, booking) == [(400, 400)]
    _pay(client, booking, 200, "pending")
    _pay(client, booking, 50, "pending")
    assert _takings(client, booking) == [(200, 200), (50, 50), (150, 150)]
    _pay(client, booking, 150, "completed")
    assert _takings(client, booking) == [(200, 200), (50, 50)]
    client.post(f"/bookings/{booking}/status", data={"status": "confirmed"})
    assert _takings(client, booking) == []


def test_debt_can_be_taken_after_check_out(client):
    booking = _stay(_room(), TODAY - timedelta(days=2), TODAY, total=90)
    answer = client.post(f"/bookings/{booking}/status", data={"status": "completed"}, headers={"Accept-Language": "en"})
    assert "Take $90.00" in answer.text  # в сообщении о выезде
    assert _takings(client, booking) == [(90, 90)]
    data = {"booking_id": booking, "amount": 90, "payment_method": "cash", "status": "completed"}
    assert client.post("/payments/new", data=data, follow_redirects=False).status_code == 303
    assert _takings(client, booking) == []


def test_early_departure_is_asked_about(client):
    booking = _stay(_room(), TODAY - timedelta(days=1), TODAY + timedelta(days=3), total=0)
    page = client.get(f"/bookings/{booking}/edit", headers={"Accept-Language": "en"}).text
    assert "the room will be free from today" in html.unescape(page)


def test_room_is_called_the_same_on_every_screen(client):
    """Этажи, список номеров и отчёт о загрузке берут состояние из одного места."""
    english = {"Accept-Language": "en"}
    expected = {}
    for name, first, last, status in (
        ("Arrives today", 0, 2, "pending"), ("Leaves today", -2, 0, "confirmed"), ("Occupied", -1, 2, "confirmed"),
        ("Turnover", -3, -1, "completed"), ("Waits for a guest", 1, 3, "pending"), ("Free", 9, 10, "pending"),
    ):
        room = _room()
        _stay(room, TODAY + timedelta(days=first), TODAY + timedelta(days=last), status=status)
        expected[client.get(f"/rooms/api/{room}").json()["room_number"]] = name
    floors = client.get("/?view=floors", headers=english).text
    rooms, report = (client.get(url, headers=english).text for url in ("/rooms", "/reports/occupancy"))
    for number, name in expected.items():
        assert re.search(rf'<strong>{number}</strong>\s*<span class="state">{name}</span>', floors), (number, name)
        for page in (rooms, report):
            row = next(r for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S) if f"<strong>{number}</strong>" in r)
            assert f">{name}</span>" in row, (number, name)


def test_long_list_of_arrivals_says_how_many_are_folded(client):
    for _ in range(8):
        _stay(_room(), TODAY, TODAY + timedelta(days=1))
    page = client.get("/", headers={"Accept-Language": "en"}).text.split('id="arrivals"')[1].split("</section>")[0]
    count = int(re.search(r'class="count">(\d+)<', page).group(1))
    assert count >= 8 and page.count('class="who"') == count
    assert f"<summary>{count - 5} more</summary>" in page


def test_filtered_lists_start_with_the_latest(client):
    """Отбор по статусу и раньше показывал сначала поздние записи."""
    room = _room()
    first, last = _stay(room, _day(900), _day(901)), _stay(room, _day(800), _day(801))
    page = client.get("/bookings?status=confirmed").text
    assert page.index(f'/bookings/{first}/edit"') < page.index(f'/bookings/{last}/edit"')


def test_refused_action_returns_with_the_reason(client):
    room = _room()
    _stay(room, _day(0), _day(5))
    cancelled = _stay(room, _day(1), _day(3), status="cancelled")
    answer = client.post(f"/bookings/{cancelled}/status", data={"status": "confirmed", "next": "//evil.example"}, follow_redirects=False)
    assert answer.headers["location"].startswith("/?error=")
    assert 'role="alert"' in client.get(answer.headers["location"]).text
    assert client.get(f"/bookings/api/{cancelled}").json()["status"] == "cancelled"
    assert client.post("/bookings/99999999/status", data={"status": "confirmed"}).status_code == 404
    assert client.post(f"/bookings/{10 ** 20}/status", data={"status": "confirmed"}).status_code == 422


def test_payment_form_is_filled_from_the_desk_and_returns_there(client):
    booking = _stay(_room(), TODAY - timedelta(days=1), TODAY, total=70)
    form = client.get(f"/payments/new?booking_id={booking}&next=/").text
    assert re.search(rf'<option value="{booking}" selected data-due="70.00"', form)
    data = {"booking_id": booking, "amount": 70, "payment_method": "cash", "status": "completed", "next": "/"}
    answer = client.post("/payments/new", data=data, follow_redirects=False)
    assert re.fullmatch(r"/\?paid=\d+", answer.headers["location"])
    page = client.get(answer.headers["location"], headers={"Accept-Language": "en"}).text
    assert "$70.00: completed" in page
    assert client.get("/payments/new?booking_id=x").status_code == 200


def test_taking_a_waiting_payment_preselects_completed(client):
    booking = _stay(_room(), TODAY, TODAY + timedelta(days=1), status="pending")
    payment = _pay(client, booking, 50, "pending")

    def status(url):
        return re.findall(r'<option value="(\w+)" selected', client.get(url).text.split('id="status"')[1])

    assert status(f"/payments/{payment}/edit?status=completed") == ["completed"]
    assert status(f"/payments/{payment}/edit") == ["pending"]
    assert client.get(f"/payments/api/{payment}").json()["status"] == "pending"  # открытие ничего не меняет


def test_new_guest_keeps_what_was_entered_in_the_booking(client):
    room = _room()
    entered = {"room_id": room, "check_in_date": _day(1), "check_out_date": _day(4), "status": "confirmed", "next": "/?days=7"}
    answer = client.post("/bookings/new/guest", data=entered, follow_redirects=False)
    form = client.get(answer.headers["location"]).text
    back = html.unescape(re.search(r'name="next" value="([^"]*)"', form).group(1))
    email = f"desk{next(_numbers)}@example.com"
    answer = client.post("/guests/new", follow_redirects=False,
                         data={"first_name": "New", "last_name": "Comer", "email": email, "next": back})
    page = client.get(answer.headers["location"]).text
    with SessionLocal() as db:
        guest = db.query(Guest).filter(Guest.email == email).one().id
    for value in (guest, room, "confirmed"):
        assert re.search(rf'<option value="{value}"\s+selected', page), value
    assert f'value="{_day(1)}"' in page and f'value="{_day(4)}"' in page
    created = client.post("/bookings/new", follow_redirects=False, data={**entered, "guest_id": guest})
    assert re.fullmatch(r"/\?days=7&done=\d+", created.headers["location"])


def test_guest_form_returns_only_to_the_booking_form(client):
    for target in ("https://evil.example/bookings/new", "//evil.example/bookings/new", "/rooms"):
        assert 'name="next"' not in client.get("/guests/new", params={"next": target}).text


def test_booking_page_shows_what_is_left_to_pay(client):
    booking = _stay(_room(), TODAY - timedelta(days=1), TODAY + timedelta(days=1), total=200)
    _pay(client, booking, 80, "completed")
    page = client.get(f"/bookings/{booking}/edit", headers={"Accept-Language": "en"}).text
    summary = page.split("<aside")[1]
    assert "$80.00" in summary and "Take $120.00" in summary and "Check out" in summary


# Графики

def test_month_columns_keep_empty_months():
    columns = charts.month_columns({"2026-11": 50, "2027-01": 100, "2020-01": 999}, date(2027, 1, 31))
    assert [column["month"].month for column in columns] == [8, 9, 10, 11, 12, 1]
    assert [column["amount"] for column in columns] == [0, 0, 0, 50, 0, 100]
    assert [column["share"] for column in columns] == [0, 0, 0, 50, 0, 100]
    assert [column["current"] for column in columns] == [False] * 5 + [True]
    assert all(column["share"] == 0 for column in charts.month_columns({}, TODAY))


def test_occupancy_line_splits_at_today():
    days = [{"date": TODAY + timedelta(days=i), "occupancy_rate": rate, "occupied_rooms": 0} for i, rate in ((-1, 0), (0, 50), (1, 100))]
    line = charts.occupancy_line(days, TODAY)
    assert line["past"] == "M0.0 100 L50.0 50"
    assert line["ahead"] == "M50.0 50 L100.0 0"


@pytest.mark.parametrize("lang, words", [("en", ("Revenue by month", "Show as a table")), ("ru", ("Доход по месяцам", "Показать таблицей"))])
def test_dashboard_charts_have_the_numbers_as_text(client, lang, words):
    page = client.get("/reports/", headers={"Accept-Language": lang}).text
    for word in words:
        assert word in page
    table = page.split('class="chart-table"')[1].split("</table>")[0]
    assert table.count("<tr>") == 1 + charts.DAYS_BACK + 1 + charts.DAYS_AHEAD
    api = client.get("/reports/api/occupancy").json()
    today = re.findall(r"<tr><td>([^<]*)</td><td class=\"num\">(\d+)</td>", table)[charts.DAYS_BACK]
    assert str(TODAY.year) in today[0] and int(today[1]) == api["occupied_rooms"]


def test_charts_without_any_data():
    """Пустая база: вместо пустых осей - слова."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from fastapi.testclient import TestClient
    from app.core.dependencies import get_db
    from app.database import Base
    from app.main import app
    from app.routes import reports

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def empty_db():
        with sessionmaker(bind=engine)() as db:
            yield db

    app.dependency_overrides[get_db] = app.dependency_overrides[reports.get_db] = empty_db
    try:
        empty = TestClient(app, headers={"Accept-Language": "en"})
        page = empty.get("/reports/").text
        assert "No rooms yet." in page and "No completed payments yet." in page
        for view in ("board", "floors"):
            assert "No rooms yet." in empty.get("/", params={"view": view}).text
        assert empty.get("/reports/revenue").status_code == 200
    finally:
        app.dependency_overrides.clear()
