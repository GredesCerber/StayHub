"""Данные для графиков: что и за какие дни показать. Рисуют шаблоны reports/charts.html."""
from datetime import date, timedelta
from typing import Any, Dict, List

DAYS_BACK = 14
DAYS_AHEAD = 15
MONTHS = 6


def occupancy_line(days: List[Dict[str, Any]], today: date) -> Dict[str, Any]:
    """Линия загрузки: точки в процентах ширины и высоты; после сегодня идёт то, что уже забронировано."""
    last = max(len(days) - 1, 1)
    points = [
        {**day, "x": round(index / last * 100, 3), "y": round(100 - day["occupancy_rate"], 3)}
        for index, day in enumerate(days)
    ]

    def path(part: List[Dict[str, Any]]) -> str:
        return " ".join(f"{'L' if i else 'M'}{point['x']} {point['y']}" for i, point in enumerate(part))

    return {
        "points": points,
        "past": path([point for point in points if point["date"] <= today]),
        "ahead": path([point for point in points if point["date"] >= today]),
        "today": next((point for point in points if point["date"] == today), None),
    }


def month_columns(monthly_revenue: Dict[str, float], today: date, count: int = MONTHS) -> List[Dict[str, Any]]:
    """Последние месяцы подряд: месяц без оплат остаётся на графике нулём."""
    months: List[date] = []
    month = today.replace(day=1)
    for _ in range(count):
        months.insert(0, month)
        month = (month - timedelta(days=1)).replace(day=1)
    amounts = [monthly_revenue.get(month.strftime("%Y-%m"), 0) for month in months]
    top = max(amounts) or 1
    return [
        {"month": month, "amount": amount, "share": round(amount / top * 100, 2), "current": month == months[-1]}
        for month, amount in zip(months, amounts)
    ]


def occupancy_by_type(room_details: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Сколько номеров каждого типа занято; порядок - по числу номеров."""
    types: Dict[str, Dict[str, Any]] = {}
    for details in room_details:
        name = details["room"].room_type
        row = types.setdefault(name.lower(), {"name": name, "total": 0, "occupied": 0})
        row["total"] += 1
        row["occupied"] += bool(details["is_occupied"])
    for row in types.values():
        row["share"] = round(row["occupied"] / row["total"] * 100, 2)
    return sorted(types.values(), key=lambda row: (-row["total"], row["name"].lower()))
