<p align="center">
  <img src="docs/demo/banner-ru.png" width="100%" alt="StayHub, стойка маленького отеля">
</p>

<h1 align="center">StayHub</h1>

<p align="center"><a href="README.md">English</a> | <b>Русский</b></p>

<p align="center">Стойка мини-отеля или хостела: кто сегодня заезжает и выезжает, какие номера свободны, кто сколько должен.</p>

<p align="center">
  <a href="https://gredescerber.github.io/StayHub/"><img src="docs/demo/button-ru.png" height="48" alt="Попробовать в браузере"></a><br>
  <sub>Работает прямо у вас, с выдуманными гостями. Ставить ничего не нужно, при первом заходе скачивается около 14 МБ.</sub>
</p>

<p align="center">
  <a href="https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml"><img src="https://github.com/GredesCerber/StayHub/actions/workflows/tests.yml/badge.svg" alt="тесты"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="Лицензия: MIT"></a>
</p>

<p align="center">
  <img src="docs/demo/demo-ru.gif" alt="Клик по свободному дню шахматки открывает бронь с номером и датой; новая бронь появляется на шахматке; пересекающаяся получает отказ с объяснением; затем этажи, отчёты и смена языка">
</p>

<p align="center"><i>26 секунд: бронь прямо с шахматки, отказ на пересекающиеся даты, этажи, отчёты, смена языка.</i></p>

## Что умеет

- **Стойка**: сегодняшние заезды и выезды и завтрашние гости на одной странице. Принять оплату, подтвердить бронь и отметить выезд можно прямо там.
- **Шахматка и этажи**: номера по дням с бронями, двумя днями подготовки и номерами, снятыми с продажи. Клик по свободному дню начинает бронь. Второй вид показывает все номера сегодня, этаж за этажом.
- **Бронирования**: проверка дат, проверка пересечений с другими бронями, двухдневное окно подготовки номера между выездом и следующим заездом, автоматический расчёт стоимости, статусы «ожидает», «подтверждено», «отменено», «завершено».
- **Услуги и платежи**: платные услуги (завтрак, трансфер и т. п.) меняют итог брони. Наличные, карта или перевод; при отмене брони уже проведённые платежи помечаются к возврату.
- **Гости, номера и типы номеров**: поиск гостя по имени, телефону или почте; справочник типов с вместимостью и ценой по умолчанию.
- **Отчёты**: загрузка по дням на две недели назад и вперёд, доход по месяцам и по способам оплаты, популярные услуги.
- **Два языка**: весь интерфейс, даты, суммы и сообщения об ошибках на русском и английском, переключатель в шапке. При первом заходе язык берётся из браузера, потом запоминается выбор.

## Как выглядит

| Шахматка на 30 дней | Этажи |
|---|---|
| ![Шахматка на 30 дней](docs/screenshots/ru/grid.jpeg) | ![Номера сегодня по этажам](docs/screenshots/ru/floors.jpeg) |
| **Отчёты** | **Бронирования** |
| ![Отчёты с графиком загрузки](docs/screenshots/ru/dashboard.jpeg) | ![Список броней с фильтрами](docs/screenshots/ru/bookings.jpeg) |

На телефоне:

| Дела дня | Шахматка | Бронирования |
|---|---|---|
| ![Заезды и выезды на телефоне](docs/screenshots/ru/phone-desk.jpeg) | ![Шахматка на телефоне](docs/screenshots/ru/phone-grid.jpeg) | ![Бронирования на телефоне](docs/screenshots/ru/phone-bookings.jpeg) |

## Попробовать

Быстрее всего открыть [живое демо](https://gredescerber.github.io/StayHub/). Чтобы запустить у себя:

На Windows с [Python 3.12 или новее](https://www.python.org/downloads/) (в установщике отметьте «Add python.exe to PATH») и Git:

```powershell
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub
.\StayHubLauncher.bat
```

Сначала выберите **2**, чтобы появились демо-данные (лаунчер спросит язык записей: `ru` или `en`), затем **1**: программа откроется на http://localhost:8000. Для Linux и macOS есть «Запуск вручную» ниже.

## Что интересного внутри

Python, FastAPI, SQLAlchemy и SQLite, страницы собирает сервер. Всё, что хранят страницы, доступно и через JSON API с документацией Swagger на `/docs`.

- **Двое не займут один номер одновременно.** Проверка и запись идут под одной блокировкой базы: из двух одновременных запросов второй видит первый и получает отказ. [`booking_service.py`](stayhub_package/app/services/booking_service.py), [тест с шестью запросами в один момент](stayhub_package/tests/test_stays_and_totals.py).
- **Шахматка и форма брони не расходятся.** Экран берёт правило подготовки у того же сервиса, который принимает брони, а тест сверяет предложенные дни с принятыми. [`desk_service.py`](stayhub_package/app/services/desk_service.py), [`test_ui_desk.py`](stayhub_package/tests/test_ui_desk.py).
- **Графики без библиотеки графиков.** Точки считает Python, шаблоны рисуют SVG, и любой график можно прочитать таблицей. [`charts.py`](stayhub_package/app/charts.py), [`charts.html`](stayhub_package/app/templates/reports/charts.html).
- **Перевод не может потеряться.** Словари лежат в обычном JSON, а тесты падают на пропущенном ключе, пропущенной форме числа и русском тексте, оставленном в шаблоне. [`i18n.py`](stayhub_package/app/i18n.py), [`test_i18n.py`](stayhub_package/tests/test_i18n.py).
- **Та же программа работает без сервера.** Сборка для браузера запускает неизменённое приложение на Python прямо в странице, так работает [живое демо](https://gredescerber.github.io/StayHub/). [`demo/`](demo).

## Ограничения

Это демонстрационный проект, а не готовая система для работы отеля:

- нет авторизации: любой, кто открыл приложение, может менять данные;
- учёт платежей упрощён: подтверждение брони, как и создание сразу подтверждённой, переводит её ожидающие платежи в завершённые, добавленная услуга создаёт ожидающий платёж, а изменение и удаление услуги платежи не меняют;
- сохранённый статус номера (в API, в фильтре номеров «Свободны сейчас» и в цифре «Свободно номеров» в отчётах) пересчитывается при изменениях броней, а не по расписанию каждый день; стойка, шахматка и этажи считают его на сегодня;
- номер, снятый с продажи, шахматка не предлагает, но форма брони его примет, с пометкой;
- нет миграций базы (таблицы создаются при запуске), поддерживается только SQLite;
- язык демо-записей выбирается при загрузке; документация API (Swagger) не переведена: описания эндпоинтов и полей на русском;
- стойка отмечает выезд, но не заселение: гость считается живущим со дня заезда.

## Подробности

Проект начинался как учебная работа по автоматизации баз данных. Теперь это пример для портфолио: слоистая архитектура, бизнес-правила в одном месте, тесты и CI.

<details>
<summary><b>Лаунчер (Windows)</b></summary>

Лаунчер показывает меню. При первом выбранном действии он создаёт виртуальное окружение в `stayhub_package\venv` и ставит зависимости (при следующих запусках только проверяет их):

1. запустить сервер (в браузере откроется http://localhost:8000);
2. заполнить базу демо-данными;
3. открыть базу в консоли SQLite;
4. удалить базу (с подтверждением);
5. выход.

Сначала выберите **2**, чтобы появились демо-данные (лаунчер спросит язык записей: `ru` или `en`), затем **1**. Команды работают и без меню: `stayhub_package\stayhub_launcher.bat seed ru`, `... server`, `... db`, `... reset`.

</details>

<details>
<summary><b>Запуск вручную (любая ОС)</b></summary>

```bash
git clone https://github.com/GredesCerber/StayHub.git
cd StayHub/stayhub_package
python -m venv venv
# активируйте виртуальное окружение:
#   Windows PowerShell:  .\venv\Scripts\Activate.ps1
#   Windows cmd.exe:     venv\Scripts\activate.bat
#   Linux/macOS:         source venv/bin/activate
pip install -r requirements.txt
python seed_data.py                  # демо-данные на русском (по желанию; --lang en - на английском)
python -m uvicorn app.main:app --reload
```

Веб-интерфейс: http://localhost:8000, документация API: http://localhost:8000/docs.

База хранится в файле `stayhub_package/stayhub.db`. Другую базу можно задать переменной `STAYHUB_DB_URL`, например `STAYHUB_DB_URL=sqlite:///./demo.db`. Чтобы начать с нуля, удалите файл; `seed_data.py` не трогает таблицы, в которых уже есть данные. Даты демо-данных считаются от сегодняшнего дня, поэтому демо всегда выглядит актуально.

</details>

<details>
<summary><b>Демо в браузере</b></summary>

Демо состоит из готовых файлов для GitHub Pages: Python ([Pyodide](https://pyodide.org)) запускает приложение в браузере посетителя, и у каждого свои выдуманные данные. Для сборки нужны Python, Node.js и интернет.

```bash
python demo/build.py    # складывает файлы в demo/dist
python demo/serve.py    # показывает их на http://localhost:8200/StayHub/
```

При первом заходе скачивается около 14 МБ. Нужны Chrome или Edge 112, Firefox 114, Safari 16.4 или новее; проверено пока только в Chromium.

</details>

<details>
<summary><b>Тесты</b></summary>

```bash
cd stayhub_package
pip install -r requirements-dev.txt
python -m pytest
```

Тесты работают на временной базе и проверяют все страницы и основные эндпоинты API, правила бронирования (пересечения, окно подготовки, доступность), регрессии по исправленным багам, заполнение пустой базы и переводы: каждая страница открывается на обоих языках, в словарях одинаковые ключи, все ключи из кода существуют, в шаблонах нет русского текста мимо словарей, переключатель языка работает. CI запускает их на Ubuntu и Windows с Python 3.12 и самым новым Python.

У демо для браузера свои проверки: `python -m pytest demo/tests`, а `node demo/check.mjs` проходит собранное демо в Chromium (нужны Node.js и `npm install --prefix demo playwright`).

</details>

<details>
<summary><b>API</b></summary>

| Эндпоинт | Назначение |
|---|---|
| `GET/POST /rooms/api`, `GET/PUT/DELETE /rooms/api/{id}` | номера |
| `GET/POST /room-types/api`, `.../{id}` | типы номеров |
| `GET/POST /guests/api`, `.../{id}` | гости |
| `GET/POST /services/api`, `.../{id}` | услуги |
| `GET/POST /bookings/api`, `.../{id}` | бронирования |
| `GET /bookings/api/availability?room_id=&check_in=&check_out=` | свободен ли номер на эти даты |
| `GET /bookings/api/available-rooms?check_in=&check_out=` | свободные номера на период |
| `GET /bookings/api/{id}/cost` | расчёт стоимости брони |
| `GET/POST /payments/api`, `.../{id}` | платежи |
| `GET /reports/api/summary`, `/occupancy`, `/revenue` | данные отчётов |

Полный интерактивный список: `/docs`.

![Документация API (Swagger)](docs/screenshots/ru/api-docs.jpeg)

</details>

<details>
<summary><b>Архитектура и правила бронирования</b></summary>

```
routes/        HTTP-слой: HTML-страницы и JSON-эндпоинты /<сущность>/api
  -> services/       бизнес-правила: доступность, окно подготовки, стоимость, статус номера, синхронизация платежей
    -> repositories/   запросы к базе (SQLAlchemy)
      -> models/         таблицы ORM
schemas/       модели Pydantic для входа и выхода API
templates/     страницы Jinja2 + Bootstrap
locales/       словари en/ru (JSON) для всех страниц и сообщений
```

Правила бронирования коротко:

- номер нельзя забронировать на даты, которые пересекаются с активной бронью; API отвечает `409 Conflict` со списком конфликтов;
- после выезда номеру нужно два дня на подготовку, поэтому следующий заезд возможен не раньше чем через два дня;
- статус номера пересчитывается при создании, изменении и отмене брони.

### Стек

- **Бэкенд:** Python 3.12+, FastAPI, Pydantic v2
- **База данных:** SQLite через ORM SQLAlchemy 2
- **Фронтенд:** шаблоны Jinja2 на сервере, Bootstrap 5, Bootstrap Icons
- **Тесты:** pytest и TestClient из FastAPI; GitHub Actions на Ubuntu и Windows

### Структура проекта

```
StayHub/
├── StayHubLauncher.bat         # лаунчер для Windows (вызывает stayhub_package\stayhub_launcher.bat)
├── stayhub_package/
│   ├── app/                    # код приложения (маршруты, сервисы, репозитории, модели, шаблоны)
│   ├── tests/                  # тесты pytest
│   ├── seed_data.py            # демо-данные
│   ├── requirements.txt        # зависимости для запуска
│   └── requirements-dev.txt    # + зависимости для тестов
├── demo/                       # демо для браузера: сборка, локальный сервер, проверки
└── docs/                       # демо-GIF, скриншоты, статус проекта
```

</details>

<details>
<summary><b>Картинки</b></summary>

GIF и картинки переснимаются на демо-данных скриптами [`docs/demo/record_demo.py`](docs/demo/record_demo.py) (нужны Playwright и ffmpeg) и [`docs/demo/take_pictures.py`](docs/demo/take_pictures.py).

</details>

## Лицензия

[MIT](LICENSE)
