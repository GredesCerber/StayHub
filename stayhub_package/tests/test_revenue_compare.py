"""Доход рядом с обычным: с чем сравниваем, когда вывода нет и что видно в отчётах."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.database import SessionLocal
from app.services.report_service import ReportService

TODAY = date(2030, 6, 15)


class _Payments:
    """Платежи-заглушки: (дата, сумма); search ведёт себя как PaymentRepository.search."""

    def __init__(self, rows):
        self.rows = rows
        self.asked = []

    def search(self, status=None, start_date=None, end_date=None, **_):
        self.asked.append((start_date, end_date))
        return [SimpleNamespace(amount=amount) for day, amount in self.rows
                if (start_date is None or day >= start_date) and (end_date is None or day <= end_date)]


def _service(rows):
    service = ReportService.__new__(ReportService)
    service.payment_repository = _Payments(rows)
    return service


def _daily(first, last, amount):
    """Один платёж в день с first по last включительно (дни от TODAY, отрицательные - в прошлом)."""
    return [(TODAY + timedelta(days=d), amount) for d in range(first, last + 1)]


def test_default_is_last_30_full_days_against_three_previous():
    service = _service(_daily(-120, 0, 10))
    result = service.get_revenue_comparison(today=TODAY)
    assert result.current.start == TODAY - timedelta(days=30) and result.current.end == TODAY - timedelta(days=1)
    assert [p.end for p in result.previous] == [TODAY - timedelta(days=d) for d in (31, 61, 91)]
    # Сегодняшний платёж не в счёт: день не закончился
    assert result.current.total == 300 and result.verdict == "usual"
    assert (result.low, result.high) == (300, 300)


@pytest.mark.parametrize("recent, verdict", [(20, "more"), (5, "less"), (10, "usual")])
def test_verdict_is_outside_or_inside_the_range_of_previous_periods(recent, verdict):
    rows = _daily(-120, -31, 10) + _daily(-30, -1, recent)
    assert _service(rows).get_revenue_comparison(today=TODAY).verdict == verdict


def test_no_verdict_when_a_previous_period_has_too_few_payments():
    rows = _daily(-60, -1, 10) + [(TODAY - timedelta(days=80), 1000)]  # третий период назад: один платёж
    result = _service(rows).get_revenue_comparison(today=TODAY)
    assert result.verdict == "thin"


def test_chosen_period_is_compared_with_periods_of_the_same_length_and_future_days_are_cut():
    service = _service(_daily(-200, 10, 10))
    start = TODAY - timedelta(days=6)
    result = service.get_revenue_comparison(start, TODAY + timedelta(days=30), today=TODAY)
    assert (result.current.start, result.current.end) == (start, TODAY - timedelta(days=1))
    assert result.days == 6 and all((p.end - p.start).days + 1 == 6 for p in result.previous)
    assert service.get_revenue_comparison(TODAY, TODAY + timedelta(days=3), today=TODAY) is None


def test_huge_period_does_not_crash():
    assert _service([]).get_revenue_comparison(date(1, 1, 2), date(5000, 1, 1), today=TODAY) is None
    assert _service([]).get_revenue_comparison(None, date(1, 1, 10), today=TODAY) is None


def test_revenue_page_with_an_end_date_at_the_start_of_the_calendar(client):
    assert client.get("/reports/revenue", params={"end_date": "0001-01-10"}).status_code == 200


@pytest.mark.parametrize("path", ["/reports", "/reports/revenue"])
@pytest.mark.parametrize("headers, words", [
    ({"Accept-Language": "en"}, ("Earning more than usual", "Earning less than usual", "Earning as usual", "Too early to tell what is usual")),
    ({"Accept-Language": "ru"}, ("Заработали больше обычного", "Заработали меньше обычного", "Заработали как обычно", "Пока не с чем сравнить")),
])
def test_reports_show_the_comparison_and_its_basis(client, path, headers, words):
    page = client.get(path, headers=headers).text
    assert 'class="vs-usual' in page
    # На отчёте по доходам видны сами периоды: нынешний и три прошлых
    assert page.split('class="vs-usual', 1)[1].split('</section>', 1)[0].count('class="bar-fill"') == (4 if path.endswith('revenue') else 0)
    assert sum(word in page for word in words) == 1
    with SessionLocal() as db:
        verdict = ReportService(db).get_revenue_comparison().verdict
    if verdict != "thin":
        assert ("three periods of the same length" if headers["Accept-Language"] == "en" else "трёх таких же периодов") in page


def test_demo_data_gives_a_verdict(client):
    """В демо-данных история платежей за несколько месяцев: сравнение не должно упираться в «мало данных»."""
    with SessionLocal() as db:
        result = ReportService(db).get_revenue_comparison()
    assert result is not None and result.verdict != "thin", result
