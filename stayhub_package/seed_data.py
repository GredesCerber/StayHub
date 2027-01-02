"""
Заполнение базы данных StayHub демонстрационными данными.
Запустите скрипт, чтобы создать тестовые записи:

    python seed_data.py            # демо-данные на русском (по умолчанию)
    python seed_data.py --lang en  # те же записи на английском

Язык влияет только на тексты записей (названия, описания, имена, адреса);
номера, цены, даты, брони и платежи одинаковые.
"""
import argparse
import sys
from datetime import date, timedelta
from app.database import SessionLocal, init_db
from app.models.room import Room
from app.models.room_type import RoomType
from app.models.guest import Guest
from app.models.service import Service
from app.models.booking import Booking
from app.models.booking_service import BookingService as BookingServiceModel
from app.models.payment import Payment
from app.services.booking_service import BookingService as BookingServiceLogic


# Английские тексты тех же записей (порядок и ключи совпадают с русскими).
EN_ROOM_TYPES = {
    "STD_SNGL": ("Standard single", "Classic room for solo travellers"),
    "DBL_CMFT": ("Comfort double", "Cosy room for a couple or friends"),
    "FAM_ROOM": ("Family room", "Space for a family with children"),
    "LUX_PREM": ("Premium suite", "Extra comfort with a living area"),
    "PR_RESID": ("Presidential suite", "Executive apartment with a separate work area"),
    "PAN_SKY": ("Panoramic penthouse", "Panoramic views and extra space for large groups"),
}
EN_ROOM_DESCRIPTIONS = {
    "101": "Cosy single room with a city view",
    "102": "Single room with a garden view",
    "201": "Spacious double room with a balcony",
    "202": "Double room with a king-size bed",
    "301": "Suite with a living area",
    "302": "Presidential suite with a panoramic view",
    "103": "Single room with a desk",
    "203": "Double room with a sofa",
    "104": "Single room in Kazakh Art Nouveau style with a view of Baiterek",
    "204": "Double room overlooking the Yesil River and Expo",
    "205": "Steppe interior with Kyzylorda ornaments",
    "206": "Family room with a Kazakh crafts corner",
    "207": "Room reserved for a delegation from Atyrau",
    "303": "'National Colours' suite with a dombra and a tea table",
    "304": "'Shymbulak' suite with a mini fireplace and a winter garden",
    "305": "'Presidential Visit' suite with a meeting area",
    "401": "Panoramic suite overlooking Khan Shatyr",
    "402": "Premium suite with a collection of Zharkent teas",
    "403": "Sky suite with a private terrace above the Yesil River",
    "501": "'Altyn Adam' penthouse with a private sauna",
}
EN_GUESTS = {  # email -> (имя, фамилия, адрес)
    "ivan.petrov@example.com": ("Ivan", "Petrov", "Moscow, 12 Tverskaya St"),
    "anna.smirnova@example.com": ("Anna", "Smirnova", "St Petersburg, 45 Nevsky Prospekt"),
    "m.volkov@example.com": ("Mikhail", "Volkov", "Yekaterinburg, 8 Lenina St"),
    "svetlana.k@example.com": ("Svetlana", "Kuznetsova", "Novosibirsk, 64 Krasny Prospekt"),
    "d.ivanov@example.com": ("Dmitry", "Ivanov", "Kazan, 7 Baumana St"),
    "a.nurlanova@stayhub.kz": ("Aigul", "Nurlanova", "Almaty, 15 Abai Ave"),
    "ernar.sadykov@stayhub.kz": ("Yernar", "Sadykov", "Astana, 12 Kabanbay Batyr Ave"),
    "zhanar.abdrahmanova@stayhub.kz": ("Zhanar", "Abdrakhmanova", "Aktobe, 8 Saryarka St"),
    "bekzat.ualikhanov@stayhub.kz": ("Bekzat", "Ualikhanov", "Kokshetau, 23 Nazarbayev Ave"),
    "alibek.zhaks@stayhub.kz": ("Alibek", "Zhaksylykov", "Shymkent, 44 Baidibek Bi St"),
    "saniya.rahimova@stayhub.kz": ("Saniya", "Rakhimova", "Pavlodar, 19 Toraighyrov St"),
    "assel.ermekova@stayhub.kz": ("Assel", "Yermekova", "Kostanay, 65 Abai St"),
    "rustem.karimov@stayhub.kz": ("Rustem", "Karimov", "Atyrau, 17 Satpayev St"),
    "aliya.mukhamedzhan@stayhub.kz": ("Aliya", "Mukhamedzhan", "Taldykorgan, 3 Zhetysu St"),
    "timur.seitov@stayhub.kz": ("Timur", "Seitov", "Karaganda, 71 Bukhar Zhyrau Ave"),
    "olga.belova@example.com": ("Olga", "Belova", "Samara, 30 Kuibysheva St"),
    "pavel.orlov@example.com": ("Pavel", "Orlov", "Perm, 52 Komsomolsky Ave"),
    "dana.akhmetova@example.com": ("Dana", "Akhmetova", "Almaty, 110 Dostyk Ave"),
    "marat.ospanov@example.com": ("Marat", "Ospanov", "Semey, 21 Shakarim Ave"),
    "elena.fedorova@example.com": ("Elena", "Fedorova", "Omsk, 9 Lenina St"),
    "kamila.iskakova@example.com": ("Kamila", "Iskakova", "Oral, 155 Nazarbayev Ave"),
    "artem.sokolov@example.com": ("Artem", "Sokolov", "Chelyabinsk, 40 Kirova St"),
    "madina.tulegenova@example.com": ("Madina", "Tulegenova", "Taraz, 18 Tole Bi St"),
    "nikita.morozov@example.com": ("Nikita", "Morozov", "Tyumen, 60 Respubliki St"),
    "sabina.kassymova@example.com": ("Sabina", "Kassymova", "Turkistan, 5 Tauke Khan Ave"),
}
EN_SERVICES = [  # в том же порядке, что и русский список услуг
    ("Breakfast", "Continental buffet"),
    ("Room service", "24/7 in-room dining"),
    ("Laundry", "Same-day washing and ironing"),
    ("Airport transfer", "Private car transfer"),
    ("Spa treatment", "One-hour relaxing massage"),
    ("Parking", "Daily parking"),
    ("Minibar", "In-room minibar charges"),
    ("Gym", "Fitness room access"),
    ("Astana city tour", "Guided tour of Baiterek, Khan Shatyr and the Yesil embankment"),
    ("Kazakh cuisine tasting", "Beshbarmak, baursaks and kumis from the chef"),
    ("Yurt lounge", "Tea house in a yurt with carpets and a dombra"),
    ("Zharkent tea ceremony", "Selection and tasting of Zharkent teas"),
    ("Scooter rental", "Ride along the embankment on branded scooters"),
    ("Dombra lesson", "Private lesson with a folk musician"),
]


# Ещё брони, чтобы шахматка и графики были похожи на работающий отель:
# (гость, номер, заезд от сегодня, ночей, статус, способ оплаты или None, если ещё не платили)
MORE_STAYS = [
    (16, 3, -4, 4, "confirmed", "card"), (17, 9, -2, 2, "confirmed", None),  # выезжают сегодня
    (18, 4, -12, 26, "confirmed", "transfer"),  # живёт долго: полоса пересекает весь период
    (19, 14, -3, 5, "confirmed", "card"), (20, 17, -5, 8, "confirmed", "transfer"),
    (21, 5, 2, 5, "confirmed", None), (22, 3, 5, 4, "confirmed", "card"),
    (23, 9, 4, 3, "pending", None), (24, 11, 3, 3, "pending", None),
    (25, 20, 4, 6, "confirmed", "card"), (16, 12, 6, 6, "confirmed", None),
    (17, 13, 2, 2, "pending", None), (21, 1, 8, 4, "pending", None),
    (4, 7, 5, 5, "confirmed", "cash"), (23, 15, 9, 4, "pending", None),
    (24, 10, -6, 4, "completed", "card"), (25, 8, -7, 4, "completed", "cash"),
    (3, 1, -9, 5, "completed", "card"), (2, 5, -9, 4, "completed", "card"),
    (6, 7, -12, 6, "completed", "card"), (9, 9, -11, 6, "completed", "cash"),
    (11, 15, -13, 8, "completed", "card"), (1, 16, -10, 7, "completed", "card"),
    (13, 18, -9, 6, "completed", "transfer"), (14, 19, -14, 8, "completed", "card"),
    (15, 20, -17, 9, "completed", "card"), (19, 6, -16, 7, "completed", "cash"),
    (20, 5, -20, 8, "completed", "card"), (21, 10, -18, 9, "completed", "card"),
    # прошлые месяцы
    (21, 4, -40, 7, "completed", "card"), (18, 19, -50, 6, "completed", "transfer"),
    (22, 17, -60, 6, "completed", "card"), (23, 18, -75, 7, "completed", "card"),
    (24, 20, -90, 6, "completed", "cash"), (25, 4, -110, 7, "completed", "card"),
    (16, 15, -125, 6, "completed", "card"), (17, 14, -140, 6, "completed", "transfer"),
    (4, 18, -24, 3, "completed", "card"), (5, 15, -31, 5, "completed", "transfer"),
    (6, 20, -38, 2, "completed", "card"), (7, 3, -52, 6, "completed", "cash"),
    (8, 14, -64, 4, "completed", "card"), (9, 12, -71, 3, "completed", "card"),
    (10, 17, -83, 5, "completed", "transfer"), (11, 8, -95, 4, "completed", "cash"),
    (12, 19, -102, 3, "completed", "card"), (13, 10, -118, 5, "completed", "card"),
    (14, 16, -131, 4, "completed", "transfer"), (15, 7, -145, 7, "completed", "card"),
    # прошлые месяцы загружены почти как нынешний: доход есть с чем сравнить. Новые - в конце, номера прежних броней не меняются
    (3, 17, -39, 5, "completed", "cash"), (23, 18, -40, 7, "completed", "card"),
    (24, 14, -40, 7, "completed", "card"), (17, 12, -40, 7, "completed", "card"),
    (5, 3, -42, 5, "completed", "cash"), (16, 16, -43, 10, "completed", "cash"),
    (15, 5, -48, 7, "completed", "cash"), (5, 10, -51, 7, "completed", "card"),
    (25, 15, -53, 8, "completed", "card"), (1, 14, -54, 7, "completed", "card"),
    (2, 18, -59, 5, "completed", "card"), (17, 10, -59, 5, "completed", "cash"),
    (16, 16, -60, 8, "completed", "card"), (11, 12, -61, 7, "completed", "transfer"),
    (1, 20, -62, 7, "completed", "card"), (10, 15, -70, 8, "completed", "card"),
    (24, 14, -77, 7, "completed", "cash"), (21, 20, -79, 7, "completed", "cash"),
    (22, 8, -83, 6, "completed", "transfer"), (8, 16, -84, 9, "completed", "transfer"),
    (7, 10, -86, 5, "completed", "cash"), (5, 15, -87, 5, "completed", "card"),
    (3, 18, -88, 7, "completed", "card"), (10, 17, -91, 6, "completed", "card"),
    (3, 19, -97, 7, "completed", "card"), (22, 18, -101, 10, "completed", "card"),
    (2, 20, -102, 6, "completed", "card"), (23, 16, -106, 7, "completed", "card"),
    (16, 8, -107, 7, "completed", "card"), (24, 12, -110, 7, "completed", "transfer"),
    (17, 15, -110, 9, "completed", "transfer"), (10, 5, -115, 5, "completed", "card"),
    (3, 18, -116, 8, "completed", "card"), (19, 20, -118, 9, "completed", "card"),
    (20, 19, -118, 7, "completed", "card"), (5, 8, -118, 5, "completed", "card"),
    (17, 17, -120, 8, "completed", "cash"), (15, 16, -121, 8, "completed", "card"),
    (10, 5, -128, 9, "completed", "transfer"), (1, 18, -134, 10, "completed", "card"),
    (2, 20, -135, 5, "completed", "card"), (16, 12, -135, 6, "completed", "card"),
    (14, 8, -136, 5, "completed", "transfer"), (18, 17, -140, 6, "completed", "card"),
    (6, 3, -141, 7, "completed", "transfer"), (12, 15, -145, 8, "completed", "cash"),
    (10, 8, -149, 10, "completed", "transfer"), (4, 12, -149, 10, "completed", "cash"),
]
OFF_SALE_ROOM = "302"  # снят с продажи, чтобы в демо было видно и это


def _apply_english(room_types=None, rooms=None, guests=None, services=None):
    """Заменить русские тексты записей английскими, не трогая остальные поля."""
    for room_type in room_types or []:
        room_type.name, room_type.description = EN_ROOM_TYPES[room_type.code]
    for room in rooms or []:
        room.description = EN_ROOM_DESCRIPTIONS[room.room_number]
    for guest in guests or []:
        guest.first_name, guest.last_name, guest.address = EN_GUESTS[guest.email]
    if services:
        for service, (name, description) in zip(services, EN_SERVICES, strict=True):
            service.name, service.description = name, description


def _all_exist(db, model, ids) -> bool:
    """Есть ли в таблице все записи, на которые ссылаются демо-данные."""
    return set(ids) <= {row.id for row in db.query(model.id)}


def seed_database(lang: str = "ru"):
    if lang not in ("ru", "en"):
        raise ValueError(f"Unsupported demo data language: {lang!r}")
    english = lang == "en"
    skipped = False  # были ли таблицы с данными (их тексты остались на прежнем языке)
    init_db()
    db = SessionLocal()
    
    try:
        # Заполняем типы номеров
        if not db.query(RoomType).first():
            room_types = [
                RoomType(code="STD_SNGL", name="Одноместный стандарт", description="Классический номер для индивидуальных путешественников", default_capacity=1, default_price=55.0),
                RoomType(code="DBL_CMFT", name="Двухместный комфорт", description="Уютный номер для пары или друзей", default_capacity=2, default_price=90.0),
                RoomType(code="FAM_ROOM", name="Семейный номер", description="Пространство для семьи с детьми", default_capacity=3, default_price=120.0),
                RoomType(code="LUX_PREM", name="Люкс премиум", description="Повышенный комфорт с гостиной зоной", default_capacity=4, default_price=180.0),
                RoomType(code="PR_RESID", name="Президентский люкс", description="Представительские апартаменты с отдельной рабочей зоной", default_capacity=5, default_price=230.0),
                RoomType(code="PAN_SKY", name="Панорамный пентхаус", description="Панорамные виды и расширенное пространство для больших компаний", default_capacity=6, default_price=260.0),
            ]
            if english:
                _apply_english(room_types=room_types)
            db.add_all(room_types)
            db.commit()
            print("Справочник типов номеров успешно загружен.")
        else:
            print("Справочник типов номеров уже заполнен. Пропускаем создание справочника.")
            skipped = True

        type_lookup = {rt.code: rt.name for rt in db.query(RoomType).all()}
        type_single = type_lookup.get("STD_SNGL", "Одноместный стандарт")
        type_double = type_lookup.get("DBL_CMFT", "Двухместный комфорт")
        type_family = type_lookup.get("FAM_ROOM", "Семейный номер")
        type_premium = type_lookup.get("LUX_PREM", "Люкс премиум")
        type_president = type_lookup.get("PR_RESID", "Президентский люкс")
        type_panorama = type_lookup.get("PAN_SKY", "Панорамный пентхаус")

        # Заполняем номера
        if not db.query(Room).first():
            rooms = [
                Room(room_number="101", room_type=type_single, capacity=1, price_per_night=55.0, is_available=True, description="Уютный одноместный номер с видом на город"),
                Room(room_number="102", room_type=type_single, capacity=1, price_per_night=55.0, is_available=True, description="Одноместный номер с видом на сад"),
                Room(room_number="201", room_type=type_double, capacity=2, price_per_night=88.0, is_available=True, description="Просторный двухместный номер с балконом"),
                Room(room_number="202", room_type=type_double, capacity=2, price_per_night=90.0, is_available=True, description="Двухместный номер с кроватью king-size"),
                Room(room_number="301", room_type=type_premium, capacity=4, price_per_night=180.0, is_available=True, description="Люксовый номер с гостиной зоной"),
                Room(room_number="302", room_type=type_premium, capacity=4, price_per_night=190.0, is_available=True, description="Президентский люкс с панорамным видом"),
                Room(room_number="103", room_type=type_single, capacity=1, price_per_night=58.0, is_available=True, description="Одноместный номер с рабочим столом"),
                Room(room_number="203", room_type=type_double, capacity=2, price_per_night=92.0, is_available=True, description="Двухместный номер с диваном"),
                Room(room_number="104", room_type=type_single, capacity=1, price_per_night=62.0, is_available=True, description="Одноместный номер в стиле казахского модерна с видом на Байтерек"),
                Room(room_number="204", room_type=type_double, capacity=2, price_per_night=99.0, is_available=True, description="Двухместный номер с панорамой на реку Есиль и Expo"),
                Room(room_number="205", room_type=type_double, capacity=2, price_per_night=95.0, is_available=True, description="Степной интерьер с орнаментами из Кызылорды"),
                Room(room_number="206", room_type=type_family, capacity=3, price_per_night=110.0, is_available=True, description="Семейный номер с уголком казахских ремёсел"),
                Room(room_number="207", room_type=type_double, capacity=2, price_per_night=98.0, is_available=False, description="Номер, зарезервированный для делегации из Атырау"),
                Room(room_number="303", room_type=type_premium, capacity=4, price_per_night=195.0, is_available=True, description="Люкс 'Национальный колорит' с домброй и чайным столом"),
                Room(room_number="304", room_type=type_premium, capacity=4, price_per_night=200.0, is_available=True, description="Люкс 'Шымбулак' с мини-камином и зимним садом"),
                Room(room_number="305", room_type=type_president, capacity=5, price_per_night=215.0, is_available=False, description="Люкс 'Визит Президента' с переговорной зоной"),
                Room(room_number="401", room_type=type_president, capacity=4, price_per_night=220.0, is_available=True, description="Панорамный люкс с видом на Хан Шатыр"),
                Room(room_number="402", room_type=type_president, capacity=4, price_per_night=230.0, is_available=True, description="Премиальный люкс с коллекцией чаёв из Жаркента"),
                Room(room_number="403", room_type=type_panorama, capacity=6, price_per_night=255.0, is_available=False, description="Sky-люкс с приватной террасой над рекой Есиль"),
                Room(room_number="501", room_type=type_panorama, capacity=6, price_per_night=270.0, is_available=True, description="Пентхаус 'Алтын адам' с частной сауной"),
            ]
            if english:
                _apply_english(rooms=rooms)
            db.add_all(rooms)
            db.commit()
            print("Данные по номерам успешно загружены.")
        else:
            print("Данные по номерам уже существуют — пропускаем вставку.")
            skipped = True
        
        # Заполняем гостей
        if not db.query(Guest).first():
            guests = [
            Guest(first_name="Иван", last_name="Петров", email="ivan.petrov@example.com", phone="+74951234567", address="Москва, ул. Тверская, 12", id_document="45 01 123456"),
            Guest(first_name="Анна", last_name="Смирнова", email="anna.smirnova@example.com", phone="+78124567890", address="Санкт-Петербург, Невский проспект, 45", id_document="40 98 765432"),
            Guest(first_name="Михаил", last_name="Волков", email="m.volkov@example.com", phone="+73432894567", address="Екатеринбург, ул. Ленина, 8", id_document="82 34 567890"),
            Guest(first_name="Светлана", last_name="Кузнецова", email="svetlana.k@example.com", phone="+73832334455", address="Новосибирск, Красный проспект, 64", id_document="70 90 123456"),
            Guest(first_name="Дмитрий", last_name="Иванов", email="d.ivanov@example.com", phone="+78432567890", address="Казань, ул. Баумана, 7", id_document="12 34 567123"),
            Guest(first_name="Айгуль", last_name="Нурланова", email="a.nurlanova@stayhub.kz", phone="+77014567890", address="Алматы, проспект Абая, 15", id_document="900512401234"),
            Guest(first_name="Ернар", last_name="Садыков", email="ernar.sadykov@stayhub.kz", phone="+77017894561", address="Астана, проспект Кабанбай батыра, 12", id_document="920803500321"),
            Guest(first_name="Жанар", last_name="Абдрахманова", email="zhanar.abdrahmanova@stayhub.kz", phone="+77021234567", address="Актобе, ул. Сарыарка, 8", id_document="881224600987"),
            Guest(first_name="Бекзат", last_name="Уалиханов", email="bekzat.ualikhanov@stayhub.kz", phone="+77025551234", address="Кокшетау, проспект Назарбаева, 23", id_document="950101300456"),
            Guest(first_name="Алибек", last_name="Жаксылыков", email="alibek.zhaks@stayhub.kz", phone="+77029993456", address="Шымкент, ул. Байдибек би, 44", id_document="930709500214"),
            Guest(first_name="Сания", last_name="Рахимова", email="saniya.rahimova@stayhub.kz", phone="+77034561234", address="Павлодар, ул. Торайгырова, 19", id_document="940417600321"),
            Guest(first_name="Асель", last_name="Ермекова", email="assel.ermekova@stayhub.kz", phone="+77037894567", address="Костанай, ул. Абая, 65", id_document="970215400632"),
            Guest(first_name="Рустем", last_name="Каримов", email="rustem.karimov@stayhub.kz", phone="+77041230987", address="Атырау, ул. Сатпаева, 17", id_document="910430300145"),
            Guest(first_name="Алия", last_name="Мухамеджан", email="aliya.mukhamedzhan@stayhub.kz", phone="+77045556789", address="Талдыкорган, ул. Жетысу, 3", id_document="990911200758"),
            Guest(first_name="Тимур", last_name="Сеитов", email="timur.seitov@stayhub.kz", phone="+77048881234", address="Караганда, проспект Бухар жырау, 71", id_document="940321500987"),
            Guest(first_name="Ольга", last_name="Белова", email="olga.belova@example.com", phone="+70000000016", address="Самара, ул. Куйбышева, 30", id_document="36 00 000016"),
            Guest(first_name="Павел", last_name="Орлов", email="pavel.orlov@example.com", phone="+70000000017", address="Пермь, Комсомольский проспект, 52", id_document="57 00 000017"),
            Guest(first_name="Дана", last_name="Ахметова", email="dana.akhmetova@example.com", phone="+70000000018", address="Алматы, проспект Достык, 110", id_document="000000000018"),
            Guest(first_name="Марат", last_name="Оспанов", email="marat.ospanov@example.com", phone="+70000000019", address="Семей, проспект Шакарима, 21", id_document="000000000019"),
            Guest(first_name="Елена", last_name="Фёдорова", email="elena.fedorova@example.com", phone="+70000000020", address="Омск, ул. Ленина, 9", id_document="52 00 000020"),
            Guest(first_name="Камила", last_name="Искакова", email="kamila.iskakova@example.com", phone="+70000000021", address="Уральск, проспект Назарбаева, 155", id_document="000000000021"),
            Guest(first_name="Артём", last_name="Соколов", email="artem.sokolov@example.com", phone="+70000000022", address="Челябинск, ул. Кирова, 40", id_document="75 00 000022"),
            Guest(first_name="Мадина", last_name="Тулегенова", email="madina.tulegenova@example.com", phone="+70000000023", address="Тараз, ул. Толе би, 18", id_document="000000000023"),
            Guest(first_name="Никита", last_name="Морозов", email="nikita.morozov@example.com", phone="+70000000024", address="Тюмень, ул. Республики, 60", id_document="71 00 000024"),
            Guest(first_name="Сабина", last_name="Касымова", email="sabina.kassymova@example.com", phone="+70000000025", address="Туркестан, проспект Тауке хана, 5", id_document="000000000025"),
            ]
            if english:
                _apply_english(guests=guests)
            db.add_all(guests)
            db.commit()
            print("Данные по гостям успешно загружены.")
        else:
            print("Данные по гостям уже существуют — пропускаем вставку.")
            skipped = True
        
        # Заполняем услуги
        if not db.query(Service).first():
            services = [
            Service(name="Завтрак", description="Континентальный шведский стол", price=15.0, is_active=True),
            Service(name="Обслуживание в номере", description="Доставка блюд в номер 24/7", price=25.0, is_active=True),
            Service(name="Прачечная", description="Стирка и глажка в день обращения", price=20.0, is_active=True),
            Service(name="Трансфер в аэропорт", description="Индивидуальный трансфер на автомобиле", price=50.0, is_active=True),
            Service(name="SPA-процедура", description="Часовой расслабляющий массаж", price=80.0, is_active=True),
            Service(name="Парковка", description="Посуточная парковка", price=10.0, is_active=True),
            Service(name="Мини-бар", description="Расходы по мини-бару в номере", price=30.0, is_active=True),
            Service(name="Фитнес-зал", description="Посещение тренажёрного зала", price=5.0, is_active=True),
            Service(name="Экскурсия по Астане", description="Гид по Байтереку, Хан Шатыр и набережной Есиля", price=65.0, is_active=True),
            Service(name="Дегустация казахской кухни", description="Бешбармак, баурсаки и кумыс от шеф-повара", price=45.0, is_active=True),
            Service(name="Юрта-лаунж", description="Чайхана в юрте с килимами и домброй", price=35.0, is_active=True),
            Service(name="Чайная церемония Жаркент", description="Подбор и дегустация чаёв из Жаркента", price=18.0, is_active=True),
            Service(name="Прокат самокатов", description="Прогулка по набережной на брендовых самокатах", price=12.0, is_active=True),
            Service(name="Урок игры на домбре", description="Индивидуальное занятие с музыкантом-фольклористом", price=55.0, is_active=True),
            ]
            if english:
                _apply_english(services=services)
            db.add_all(services)
            db.commit()
            print("Данные по услугам успешно загружены.")
        else:
            print("Данные по услугам уже существуют — пропускаем вставку.")
            skipped = True
        
        # Заполняем бронирования
        # Брони, их услуги и платежи сохраняются вместе: услуги и платежи имеют смысл только для демо-броней
        today = date.today()
        booking_service = BookingServiceLogic(db)
        demo_bookings = []
        # Платежи или услуги без броней остаются в старых базах: демо-записи легли бы поверх них
        if not any(db.query(model).first() for model in (Booking, BookingServiceModel, Payment)):
            bookings = [
            Booking(guest_id=1, room_id=1, check_in_date=today, check_out_date=today + timedelta(days=3), status="confirmed"),
            Booking(guest_id=6, room_id=10, check_in_date=today + timedelta(days=1), check_out_date=today + timedelta(days=5), status="confirmed"),
            Booking(guest_id=7, room_id=17, check_in_date=today + timedelta(days=10), check_out_date=today + timedelta(days=15), status="pending"),
            Booking(guest_id=8, room_id=11, check_in_date=today - timedelta(days=4), check_out_date=today - timedelta(days=1), status="completed"),
            Booking(guest_id=9, room_id=18, check_in_date=today + timedelta(days=3), check_out_date=today + timedelta(days=6), status="confirmed"),
            Booking(guest_id=10, room_id=12, check_in_date=today, check_out_date=today + timedelta(days=2), status="pending"),
            Booking(guest_id=11, room_id=14, check_in_date=today + timedelta(days=7), check_out_date=today + timedelta(days=11), status="confirmed"),
            Booking(guest_id=12, room_id=13, check_in_date=today - timedelta(days=10), check_out_date=today - timedelta(days=5), status="completed"),
            Booking(guest_id=13, room_id=15, check_in_date=today - timedelta(days=2), check_out_date=today + timedelta(days=2), status="confirmed"),
            Booking(guest_id=14, room_id=16, check_in_date=today + timedelta(days=2), check_out_date=today + timedelta(days=8), status="pending"),
            Booking(guest_id=15, room_id=19, check_in_date=today + timedelta(days=1), check_out_date=today + timedelta(days=4), status="pending"),
            Booking(guest_id=2, room_id=4, check_in_date=today + timedelta(days=12), check_out_date=today + timedelta(days=14), status="cancelled"),
            Booking(guest_id=3, room_id=20, check_in_date=today + timedelta(days=20), check_out_date=today + timedelta(days=25), status="pending"),
            Booking(guest_id=4, room_id=7, check_in_date=today - timedelta(days=3), check_out_date=today + timedelta(days=1), status="confirmed"),
            Booking(guest_id=5, room_id=8, check_in_date=today + timedelta(days=5), check_out_date=today + timedelta(days=7), status="pending"),
            ] + [
                Booking(guest_id=guest, room_id=room, check_in_date=today + timedelta(days=start),
                        check_out_date=today + timedelta(days=start + nights), status=status)
                for guest, room, start, nights, status, _ in MORE_STAYS
            ]
            if _all_exist(db, Guest, (b.guest_id for b in bookings)) and _all_exist(db, Room, (b.room_id for b in bookings)):
                db.add_all(bookings)
                db.flush()
                demo_bookings = bookings
                print("Данные по бронированиям успешно загружены.")
            else:
                print("Демо-брони пропущены: в базе нет гостей или номеров, для которых они созданы.")
                skipped = True
        else:
            print("Брони, их услуги или платежи уже существуют — пропускаем вставку.")
            skipped = True
        
        # Заполняем услуги внутри бронирований
        if demo_bookings:
            booking_services = [
                BookingServiceModel(booking_id=1, service_id=1, quantity=3, subtotal=45.0),
                BookingServiceModel(booking_id=1, service_id=6, quantity=3, subtotal=30.0),
                BookingServiceModel(booking_id=2, service_id=4, quantity=1, subtotal=50.0),
                BookingServiceModel(booking_id=2, service_id=10, quantity=1, subtotal=45.0),
                BookingServiceModel(booking_id=3, service_id=9, quantity=2, subtotal=130.0),
                BookingServiceModel(booking_id=3, service_id=12, quantity=3, subtotal=54.0),
                BookingServiceModel(booking_id=4, service_id=5, quantity=1, subtotal=80.0),
                BookingServiceModel(booking_id=4, service_id=3, quantity=1, subtotal=20.0),
                BookingServiceModel(booking_id=5, service_id=11, quantity=1, subtotal=35.0),
                BookingServiceModel(booking_id=5, service_id=7, quantity=2, subtotal=60.0),
                BookingServiceModel(booking_id=6, service_id=2, quantity=1, subtotal=25.0),
                BookingServiceModel(booking_id=6, service_id=8, quantity=2, subtotal=10.0),
                BookingServiceModel(booking_id=7, service_id=1, quantity=4, subtotal=60.0),
                BookingServiceModel(booking_id=7, service_id=14, quantity=1, subtotal=55.0),
                BookingServiceModel(booking_id=8, service_id=3, quantity=2, subtotal=40.0),
                BookingServiceModel(booking_id=8, service_id=12, quantity=2, subtotal=36.0),
                BookingServiceModel(booking_id=9, service_id=5, quantity=2, subtotal=160.0),
                BookingServiceModel(booking_id=9, service_id=10, quantity=1, subtotal=45.0),
                BookingServiceModel(booking_id=10, service_id=11, quantity=2, subtotal=70.0),
                BookingServiceModel(booking_id=10, service_id=9, quantity=1, subtotal=65.0),
                BookingServiceModel(booking_id=11, service_id=13, quantity=3, subtotal=36.0),
                BookingServiceModel(booking_id=11, service_id=7, quantity=1, subtotal=30.0),
                BookingServiceModel(booking_id=12, service_id=4, quantity=1, subtotal=50.0),
                BookingServiceModel(booking_id=13, service_id=5, quantity=1, subtotal=80.0),
                BookingServiceModel(booking_id=13, service_id=2, quantity=2, subtotal=50.0),
                BookingServiceModel(booking_id=14, service_id=1, quantity=4, subtotal=60.0),
                BookingServiceModel(booking_id=14, service_id=6, quantity=4, subtotal=40.0),
                BookingServiceModel(booking_id=15, service_id=9, quantity=1, subtotal=65.0),
                BookingServiceModel(booking_id=15, service_id=3, quantity=1, subtotal=20.0),
            ] + [  # остальные берут завтрак на каждый день
                BookingServiceModel(booking_id=16 + i, service_id=1, quantity=nights, subtotal=15.0 * nights)
                for i, (_, _, _, nights, _, _) in enumerate(MORE_STAYS)
            ]
            if _all_exist(db, Service, (bs.service_id for bs in booking_services)):
                db.add_all(booking_services)
                db.flush()
                print("Позиции услуг в бронированиях успешно загружены.")
            else:
                print("Позиции услуг пропущены: в базе нет услуг, на которые они ссылаются.")
                skipped = True
            # Итог считает само приложение: номер за все ночи плюс услуги
            for booking in demo_bookings:
                booking.total_cost = booking_service.calculate_booking_cost(booking)
        else:
            print("Демо-брони не добавлялись — пропускаем их услуги.")
        
        # Заполняем платежи
        if demo_bookings:
            totals = {booking.id: booking.total_cost for booking in demo_bookings}
            payments = [
            Payment(booking_id=1, amount=totals[1], payment_date=today, payment_method="card", status="completed"),
            Payment(booking_id=4, amount=totals[4], payment_date=today - timedelta(days=3), payment_method="card", status="completed"),
            Payment(booking_id=8, amount=totals[8], payment_date=today - timedelta(days=6), payment_method="cash", status="completed"),
            Payment(booking_id=9, amount=totals[9], payment_date=today - timedelta(days=1), payment_method="transfer", status="completed"),
            Payment(booking_id=12, amount=totals[12], payment_date=today + timedelta(days=5), payment_method="card", status="refunded"),
            Payment(booking_id=3, amount=round(totals[3] / 2, 2), payment_date=today + timedelta(days=2), payment_method="transfer", status="pending"),
            Payment(booking_id=5, amount=round(totals[5] / 2, 2), payment_date=today + timedelta(days=4), payment_method="card", status="pending"),
            Payment(booking_id=10, amount=round(totals[10] / 2, 2), payment_date=today + timedelta(days=1), payment_method="transfer", status="pending"),
            Payment(booking_id=11, amount=totals[11], payment_date=today + timedelta(days=1), payment_method="card", status="pending"),
            Payment(booking_id=15, amount=totals[15], payment_date=today + timedelta(days=2), payment_method="cash", status="pending"),
            ] + [
                Payment(booking_id=16 + i, amount=totals[16 + i], payment_date=today + timedelta(days=min(start, 0)),
                        payment_method=method, status="completed")
                for i, (_, _, start, _, _, method) in enumerate(MORE_STAYS) if method
            ]
            db.add_all(payments)
            db.commit()
            print("Данные по платежам успешно загружены.")
        else:
            print("Демо-брони не добавлялись — пропускаем их платежи.")
        
        # Синхронизируем статусы номеров и доступность после вставки броней
        for room in db.query(Room).all():
            booking_service.refresh_room_state(room.id)
        # Снимается после пересчёта: пересчёт вернул бы номер в продажу
        if demo_bookings:
            db.query(Room).filter(Room.room_number == OFF_SALE_ROOM).update({"is_available": False})
            db.commit()

        print("\nДемонстрационные данные успешно загружены!")
        if skipped:
            print(
                f"Внимание: часть таблиц уже была заполнена, их записи не изменены (язык --lang {lang} к ним не применён). "
                "Чтобы загрузить демо-данные заново, удалите базу (пункт 4 лаунчера) и запустите заполнение ещё раз.\n"
                f"Note: some tables already had data and were left as they are (--lang {lang} was not applied to them). "
                "Delete the database (launcher option 4) and seed again to reload the demo data."
            )
        
    except Exception as e:
        db.rollback()
        print(f"Ошибка заполнения базы: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load StayHub demo data.")
    parser.add_argument("--lang", type=str.lower, choices=("ru", "en"), default="ru",
                        help="language of the demo records (default: ru)")
    args = parser.parse_args()
    try:
        seed_database(args.lang)
    except Exception:
        sys.exit(1)
