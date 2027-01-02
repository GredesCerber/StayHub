"""Стойка: шахматка номеров по дням, состояние номеров сегодня и дела дня.

Здесь только чтение. Правила броней (кто держит номер, два свободных дня между гостями)
берутся из BookingService, чтобы экран не расходился с тем, что примет форма брони.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.booking import Booking
from app.models.payment import Payment
from app.models.room import Room
from app.repositories.room_type_repository import RoomTypeRepository
from app.services.booking_service import BookingService
from app.services.room_service import door_order

# Дни сравниваются через разность дат: у брони до 31.12.9999 дату выезда нельзя сдвинуть вперёд
BUFFER_DAYS = BookingService.ROOM_BUFFER_DAYS
BUFFER = timedelta(days=BUFFER_DAYS)
ACTIVE = ("pending", "confirmed")
PERIODS = (7, 14, 30)


def is_off_sale(room: Room) -> bool:
    """Номер снял с продажи человек. Занятым и готовящимся номерам доступность снимает сама программа.

    Шахматка такие дни не предлагает, хотя форма брони номер примет: решает человек, а форма его предупредит.
    """
    return not room.is_available and room.status in ("available", "reserved")


def holds_room(booking: Booking, today: date) -> bool:
    """Держит ли бронь номер: как в BookingRepository.get_conflicting_bookings."""
    return booking.status in ACTIVE or (booking.status == "completed" and booking.check_out_date <= today)


def board_start(value: Optional[str], today: date) -> date:
    """Первый день шахматки из адреса; без него и при непонятной дате - понедельник этой недели."""
    monday = today - timedelta(days=today.weekday())
    try:
        start = date.fromisoformat(value or "")
    except ValueError:
        return monday
    return start if date(1900, 1, 1) <= start <= date(9999, 1, 1) else monday


@dataclass
class Strip:
    """Полоса на шахматке; start и width - в днях от начала первой видимой клетки."""

    start: float
    width: float
    cut_left: bool = False
    cut_right: bool = False


@dataclass
class Bar(Strip):
    booking: Optional[Booking] = None


@dataclass
class Cell:
    """День номера. state: free, soon, busy, turnover, past, off."""

    day: date
    state: str
    bars: List[Bar] = field(default_factory=list)
    turnovers: List[Strip] = field(default_factory=list)
    booking_id: Optional[int] = None
    off_days: int = 0  # сколько дней подряд номер снят с продажи, начиная с этой клетки


@dataclass
class BoardRow:
    room: Room
    off_sale: bool
    cells: List[Cell]


@dataclass
class BoardGroup:
    name: str
    rows: List[BoardRow]


@dataclass
class Board:
    days: List[date]
    groups: List[BoardGroup]
    today: date

    @property
    def months(self) -> List[tuple]:
        """Первый видимый день каждого месяца и число его дней в периоде."""
        months: List[list] = []
        for day in self.days:
            if months and months[-1][0].month == day.month:
                months[-1][1] += 1
            else:
                months.append([day, 1])
        return [tuple(month) for month in months]

    @property
    def is_empty(self) -> bool:
        """За период нет ни одной брони."""
        return not any(cell.bars for group in self.groups for row in group.rows for cell in row.cells)


@dataclass
class RoomToday:
    """Номер сегодня. state: arrival, departure, occupied, turnover, off, soon, free."""

    room: Room
    state: str
    booking: Optional[Booking] = None
    until: Optional[date] = None


@dataclass
class RoomPlan:
    """Один номер по неделям и ответ на вопрос «когда его можно сдать».

    free_from - первый день, когда можно заселить; free_until - последний день выезда, None - дальше броней нет.
    """

    now: RoomToday
    weeks: List[BoardRow]
    today: date
    free_from: Optional[date] = None
    free_until: Optional[date] = None
    step: timedelta = timedelta(days=28)  # шаг листания: две недели остаются на виду

    @property
    def nights(self) -> Optional[int]:
        return (self.free_until - self.free_from).days if self.free_until else None

    @property
    def first_day(self) -> date:
        return self.weeks[0].cells[0].day

    @property
    def last_day(self) -> date:
        return self.weeks[-1].cells[-1].day


@dataclass
class Floor:
    number: Optional[str]
    rooms: List[RoomToday]


@dataclass
class DeskStay:
    """Заезд или выезд дня: сколько ещё платить и где принять оплату."""

    booking: Booking
    paid: float
    due: float
    pending: List[Payment]

    @property
    def pending_amount(self) -> float:
        return round(sum(payment.amount for payment in self.pending), 2)

    @property
    def takings(self) -> List[tuple]:
        """Что принять: (сумма, адрес). Сумма всегда та, что откроется в форме.

        Ожидающий платёж уже заведён вместе с бронью или услугой: открываем его, а не заводим второй,
        иначе после подтверждения гость заплатит дважды. Новый платёж - только на остаток сверх ожидающих.
        """
        takings = [(payment.amount, f"/payments/{payment.id}/edit?status=completed") for payment in self.pending]
        rest = round(self.due - self.pending_amount, 2)
        if rest > 0:
            takings.append((rest, f"/payments/new?booking_id={self.booking.id}"))
        return takings


def describe_stay(booking: Booking) -> DeskStay:
    paid = sum(payment.amount for payment in booking.payments if payment.status == "completed")
    return DeskStay(
        booking=booking,
        paid=round(paid, 2),
        due=max(round((booking.total_cost or 0) - paid, 2), 0),
        pending=[payment for payment in booking.payments if payment.status == "pending"],
    )


class DeskService:
    def __init__(self, db: Session):
        self.db = db

    def _rooms(self) -> List[Room]:
        return sorted(self.db.query(Room).all(), key=door_order)

    def _bookings(self, start: date, end: date) -> Dict[int, List[Booking]]:
        """Неотменённые брони по номерам: всё, что задевает дни с start по end, вместе с уборкой."""
        bookings = (
            self.db.query(Booking)
            .options(joinedload(Booking.guest))
            .filter(
                Booking.status.in_((*ACTIVE, "completed")),
                Booking.check_in_date <= end,
                Booking.check_out_date >= start,
            )
            .order_by(Booking.check_in_date, Booking.id)
            .all()
        )
        by_room: Dict[int, List[Booking]] = {}
        for booking in bookings:
            by_room.setdefault(booking.room_id, []).append(booking)
        return by_room

    # Шахматка

    def board(self, start: date, days_count: int, today: Optional[date] = None) -> Board:
        """Номера по строкам, дни по столбцам; номера собраны по типам."""
        today = today or date.today()
        days = [start + timedelta(days=i) for i in range(days_count)]
        # Запас по краям: уборка после выезда до начала периода и заезд сразу после конца
        by_room = self._bookings(start - BUFFER, days[-1] + BUFFER + timedelta(days=1))

        groups: Dict[str, BoardGroup] = {}
        names = {}
        for room_type in RoomTypeRepository(self.db).list_sorted():
            names[(room_type.name or "").lower()] = names[(room_type.code or "").lower()] = room_type.name
        for room in self._rooms():
            name = names.get((room.room_type or "").lower(), room.room_type)
            group = groups.setdefault(name.lower(), BoardGroup(name, []))
            group.rows.append(self._row(room, by_room.get(room.id, []), days, today))
        return Board(days=days, groups=list(groups.values()), today=today)

    def _row(self, room: Room, bookings: List[Booking], days: List[date], today: date) -> BoardRow:
        off_sale = is_off_sale(room)
        cells = [self._cell(day, bookings, off_sale, today) for day in days]
        for index, cell in enumerate(cells):
            if cell.state == "off" and (index == 0 or cells[index - 1].state != "off"):
                while index + cell.off_days < len(cells) and cells[index + cell.off_days].state == "off":
                    cell.off_days += 1
        start, count = days[0], len(days)
        for booking in bookings:
            # Гость заезжает и выезжает днём: полоса идёт от середины дня до середины дня
            check_in = (booking.check_in_date - start).days + 0.5
            check_out = (booking.check_out_date - start).days + 0.5
            if booking.status == "completed" and booking.check_out_date > today:
                # Гость выехал раньше срока: номер занят только до сегодняшнего дня
                check_out = max((today - start).days + 0.5, check_in)
                if check_out == check_in:
                    check_in -= 0.5
            self._place(cells, Bar, check_in, check_out, count, booking=booking)
            if holds_room(booking, today):
                free_from = (booking.check_out_date - start).days + BUFFER_DAYS
                self._place(cells, Strip, check_out, free_from, count)
        return BoardRow(room=room, off_sale=off_sale, cells=cells)

    @staticmethod
    def _place(cells: List[Cell], kind, left: float, right: float, count: int, **extra) -> None:
        """Обрезать полосу по краям периода и положить в клетку, где она начинается."""
        if right <= 0 or left >= count:
            return
        shown_left, shown_right = max(left, 0), min(right, count)
        cell = cells[int(shown_left)]
        strip = kind(
            start=shown_left - int(shown_left), width=shown_right - shown_left,
            cut_left=left < 0, cut_right=right > count, **extra,
        )
        (cell.bars if kind is Bar else cell.turnovers).append(strip)

    @staticmethod
    def _cell(day: date, bookings: List[Booking], off_sale: bool, today: date) -> Cell:
        holding = [booking for booking in bookings if holds_room(booking, today)]
        for booking in holding:
            if booking.check_in_date <= day < booking.check_out_date:
                return Cell(day, "busy", booking_id=booking.id)
        if any(0 <= (day - booking.check_out_date).days < BUFFER_DAYS for booking in holding):
            return Cell(day, "turnover")
        if day < today:
            return Cell(day, "past")
        if off_sale:
            return Cell(day, "off")
        # Даже одна ночь не оставит двух свободных дней до следующего гостя
        if any(0 < (booking.check_in_date - day).days <= BUFFER_DAYS for booking in holding):
            return Cell(day, "soon")
        return Cell(day, "free")

    # Один номер

    def room_plan(self, room: Room, start: date, weeks: int, today: Optional[date] = None) -> RoomPlan:
        """Шахматка одного номера: неделя в строке. Полосы и правила те же, что на общей шахматке."""
        today = today or date.today()
        bookings = self._bookings(min(start, today) - BUFFER, date.max).get(room.id, [])
        rows = [
            self._row(room, bookings, [start + timedelta(days=7 * week + day) for day in range(7)], today)
            for week in range(weeks)
        ]
        plan = RoomPlan(self._room_today(room, bookings, today), rows, today)
        if is_off_sale(room):
            return plan
        holding = [booking for booking in bookings if holds_room(booking, today)]
        # Свободное окно может открыться только сегодня или после уборки за кем-то из гостей
        opens = [today] + [booking.check_out_date + BUFFER for booking in holding
                           if today - BUFFER < booking.check_out_date < date.max - BUFFER]
        for day in sorted(opens):
            if self._cell(day, bookings, False, today).state == "free":
                following = [booking.check_in_date for booking in holding if booking.check_in_date > day]
                plan.free_from = day
                plan.free_until = min(following) - BUFFER if following else None
                break
        return plan

    # Этажи

    def floors(self, today: Optional[date] = None) -> List[Floor]:
        """Состояние номеров на сегодня по этажам, верхний этаж первым."""
        today = today or date.today()
        by_room: Dict[int, List[Booking]] = {}
        # Ближайший заезд может быть когда угодно, поэтому верхней границы нет
        for room_id, bookings in self._bookings(today - BUFFER, date.max).items():
            by_room[room_id] = bookings
        floors: Dict[Optional[str], Floor] = {}
        for room in self._rooms():
            number = self._floor_number(room.room_number)
            floors.setdefault(number, Floor(number, [])).rooms.append(
                self._room_today(room, by_room.get(room.id, []), today)
            )
        return sorted(floors.values(), key=lambda floor: int(floor.number) if floor.number else 0, reverse=True)

    def states(self, today: Optional[date] = None) -> Dict[int, RoomToday]:
        """Состояние каждого номера сегодня: одно и то же на этажах, в списке номеров и в отчёте."""
        return {item.room.id: item for floor in self.floors(today) for item in floor.rooms}

    @staticmethod
    def _floor_number(room_number: str) -> Optional[str]:
        """Этаж из номера комнаты: 305 - третий, 1204 - двенадцатый; «А-7» этажа не говорит."""
        match = re.match(r"([0-9]+)[0-9]{2}(?![0-9])", room_number or "")
        return str(int(match.group(1))) if match and int(match.group(1)) else None

    @staticmethod
    def _room_today(room: Room, bookings: List[Booking], today: date) -> RoomToday:
        active = [booking for booking in bookings if booking.status in ACTIVE]
        for booking in active:
            if booking.check_in_date <= today < booking.check_out_date:
                state = "arrival" if booking.check_in_date == today else "occupied"
                return RoomToday(room, state, booking, booking.check_out_date)
        for booking in active:
            if booking.check_out_date == today:
                return RoomToday(room, "departure", booking, today)
        holding = [booking for booking in bookings if holds_room(booking, today)]
        for booking in holding:
            if 0 <= (today - booking.check_out_date).days < BUFFER_DAYS:
                return RoomToday(room, "turnover", booking, booking.check_out_date + BUFFER)
        arrivals = [booking for booking in active if booking.check_in_date > today]
        upcoming = min(arrivals, key=lambda booking: booking.check_in_date, default=None)
        if is_off_sale(room):
            return RoomToday(room, "off", upcoming)
        if not upcoming:
            return RoomToday(room, "free")
        if (upcoming.check_in_date - today).days <= BUFFER_DAYS:
            return RoomToday(room, "soon", upcoming, upcoming.check_in_date)
        # Свободен до последнего дня, когда ещё можно выехать, а не до самого заезда
        return RoomToday(room, "free", upcoming, upcoming.check_in_date - BUFFER)

    # Дела дня

    def _stays(self, **dates) -> List[DeskStay]:
        bookings = (
            self.db.query(Booking)
            .options(joinedload(Booking.guest), joinedload(Booking.room), selectinload(Booking.payments))
            .filter(Booking.status.in_(ACTIVE))
            .filter_by(**dates)
            .all()
        )
        return [describe_stay(booking) for booking in sorted(bookings, key=lambda b: door_order(b.room))]

    def arrivals(self, day: date) -> List[DeskStay]:
        return self._stays(check_in_date=day)

    def departures(self, day: date) -> List[DeskStay]:
        return self._stays(check_out_date=day)
