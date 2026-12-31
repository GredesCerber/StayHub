"""Загрузка номеров за диапазон дат."""
from datetime import date, timedelta

import pytest
from sqlalchemy import event

from app.database import engine

URL = "/reports/api/occupancy/range"


def _range(client, start, end, **kwargs):
    return client.get(URL, params={"start_date": str(start), "end_date": str(end)}, **kwargs)


def test_range_matches_the_daily_report(client):
    start, end = date.today() - timedelta(days=12), date.today() + timedelta(days=30)
    days = _range(client, start, end).json()
    assert [day["date"] for day in days] == [str(start + timedelta(days=i)) for i in range(43)]
    assert len({day["occupied_rooms"] for day in days}) > 1
    for day in days:
        report = client.get("/reports/api/occupancy", params={"target_date": day["date"]}).json()
        assert {key: report[key] for key in day if key != "date"} == {k: v for k, v in day.items() if k != "date"}


def test_queries_do_not_grow_with_the_range(client):
    counts = []
    for days in (1, 60):
        statements = []

        def count(_conn, _cursor, statement, *_args):
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", count)
        try:
            assert _range(client, date.today(), date.today() + timedelta(days=days)).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        counts.append(len(statements))
    assert counts[0] == counts[1]


@pytest.mark.parametrize("lang, expected", [("en", "at most 366 days"), ("ru", "не длиннее 366 дней")])
def test_range_is_limited(client, lang, expected):
    start = date(2027, 1, 1)
    assert len(_range(client, start, start + timedelta(days=365)).json()) == 366
    too_long = _range(client, start, start + timedelta(days=366), headers={"Accept-Language": lang})
    assert too_long.status_code == 422
    assert expected in too_long.json()["detail"]


def test_range_edges(client):
    assert len(_range(client, date.max, date.max).json()) == 1
    assert _range(client, date(2027, 1, 2), date(2027, 1, 1)).json() == []
