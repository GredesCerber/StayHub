"""Двуязычный интерфейс: полнота словарей, рендер страниц на обоих языках, переключатель."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import i18n
from app.main import app
from tests.test_pages import PAGES

APP_DIR = Path(i18n.__file__).resolve().parent
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
# t("key") / t('key') с литеральным ключом в шаблонах и в Python-коде
KEY_LITERAL = re.compile(r"""\btn?\(\s*["']([a-z0-9_]+(?:\.[a-z0-9_]+)+)["']""")
# ключи, которые собираются динамически: t("status.booking." ~ x), t(f"resource.{x}")
KEY_PREFIX = re.compile(r"""\btn?\(\s*f?["']([a-z0-9_]+(?:\.[a-z0-9_]+)*\.)(?:\{|["'])""")


def test_dictionaries_have_the_same_keys():
    en, ru = i18n.TRANSLATIONS["en"], i18n.TRANSLATIONS["ru"]
    assert en, "English dictionary is empty"
    assert sorted(set(en) - set(ru)) == [], "keys missing in ru"
    assert sorted(set(ru) - set(en)) == [], "keys missing in en"


def test_same_keys_per_area_file():
    for en_file in sorted((APP_DIR / "locales" / "en").glob("*.json")):
        ru_file = APP_DIR / "locales" / "ru" / en_file.name
        assert ru_file.exists(), f"no ru/{en_file.name}"
        en_keys = set(json.loads(en_file.read_text(encoding="utf-8")))
        ru_keys = set(json.loads(ru_file.read_text(encoding="utf-8")))
        assert en_keys == ru_keys, en_file.name


def test_placeholders_match():
    fields = re.compile(r"\{(\w*)\}")
    en, ru = i18n.TRANSLATIONS["en"], i18n.TRANSLATIONS["ru"]
    for key, text in en.items():
        assert set(fields.findall(text)) == set(fields.findall(ru[key])), key


def test_plural_keys_have_all_forms():
    en, ru = i18n.TRANSLATIONS["en"], i18n.TRANSLATIONS["ru"]
    for key in en:
        if "|" in en[key] or "|" in ru[key]:
            assert len(en[key].split("|")) == i18n.PLURAL_FORMS["en"], key
            assert len(ru[key].split("|")) == i18n.PLURAL_FORMS["ru"], key


@pytest.mark.parametrize("count, en, ru", [
    (1, "1 night", "1 ночь"), (3, "3 nights", "3 ночи"), (5, "5 nights", "5 ночей"),
    (11, "11 nights", "11 ночей"), (21, "21 nights", "21 ночь"), (0, "0 nights", "0 ночей"),
])
def test_plurals(count, en, ru):
    assert i18n.tn("bookings.nights", count, "en") == en
    assert i18n.tn("bookings.nights", count, "ru") == ru


def test_no_empty_or_untranslated_values():
    for lang, table in i18n.TRANSLATIONS.items():
        for key, text in table.items():
            assert text.strip(), f"{lang}:{key} is empty"
    for key, text in i18n.TRANSLATIONS["en"].items():
        assert not CYRILLIC.search(text), f"en:{key} contains Cyrillic: {text!r}"


def _sources():
    yield from (APP_DIR / "templates").rglob("*.html")
    yield from APP_DIR.rglob("*.py")


def test_every_key_used_in_code_exists():
    en = i18n.TRANSLATIONS["en"]
    missing = []
    for path in _sources():
        text = path.read_text(encoding="utf-8")
        for key in KEY_LITERAL.findall(text):
            if key not in en:
                missing.append(f"{path.relative_to(APP_DIR)}: {key}")
        for prefix in KEY_PREFIX.findall(text):
            if not any(k.startswith(prefix) for k in en):
                missing.append(f"{path.relative_to(APP_DIR)}: {prefix}*")
    assert missing == []


def test_templates_have_no_hardcoded_russian():
    """Весь текст интерфейса - в словарях; в шаблонах допускаются только комментарии {# #}."""
    offenders = []
    for path in (APP_DIR / "templates").rglob("*.html"):
        text = re.sub(r"\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)
        for number, line in enumerate(text.splitlines(), 1):
            if CYRILLIC.search(line):
                offenders.append(f"{path.relative_to(APP_DIR)}:{number}: {line.strip()[:80]}")
    assert offenders == []


@pytest.mark.parametrize("lang", ["en", "ru"])
@pytest.mark.parametrize("path", PAGES)
def test_page_renders_in_both_languages(client, path, lang):
    response = client.get(path, headers={"Accept-Language": lang})
    assert response.status_code == 200, response.text[:500]
    assert f'<html lang="{lang}">' in response.text
    marker = {"en": "Bookings", "ru": "Бронирования"}[lang]
    assert marker in response.text


@pytest.mark.parametrize(
    "header, expected",
    [
        (None, "en"),
        ("ru-RU,ru;q=0.9,en;q=0.8", "ru"),
        ("de-DE,de;q=0.9", "en"),
        ("de;q=1, ru;q=0.5, en;q=0.4", "ru"),
        ("en;q=0.2, ru;q=0.8", "ru"),
        ("fr, en-GB;q=0.7", "en"),
    ],
)
def test_language_from_accept_language(header, expected):
    assert i18n.resolve_language(None, header) == expected


def test_cookie_wins_over_accept_language():
    assert i18n.resolve_language("ru", "en-US") == "ru"
    assert i18n.resolve_language("xx", "ru") == "ru"


def test_switcher_sets_cookie_and_redirects_back():
    # Отдельный клиент: cookie не должна протечь в общий session-клиент.
    with TestClient(app) as browser:
        page = browser.get("/rooms/", headers={"Accept-Language": "en"})
        assert 'href="/lang/ru?next=/rooms/"' in page.text
        response = browser.get("/lang/ru?next=/rooms/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/rooms/"
        assert "stayhub_lang=ru" in response.headers["set-cookie"]
        page = browser.get("/rooms/", headers={"Accept-Language": "en"})
        assert '<html lang="ru">' in page.text
        browser.get("/lang/en?next=/", follow_redirects=False)
        assert '<html lang="en">' in browser.get("/rooms/").text


def test_language_cookie_survives_broken_neighbour_cookie(client):
    page = client.get("/rooms/", headers={"Cookie": 'junk="a\\"b; x y=1; stayhub_lang=ru'})
    assert '<html lang="ru">' in page.text


def test_switcher_ignores_unknown_language():
    with TestClient(app) as browser:
        response = browser.get("/lang/xx?next=/rooms/", follow_redirects=False)
        assert response.status_code == 303
        assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    "target", ["https://evil.example", "//evil.example", "/\\evil.example", "/ok\r\nX: y", "rooms"]
)
def test_switcher_rejects_external_redirect(target):
    assert i18n.safe_next_url(target) == "/"


def test_api_errors_follow_request_language(client):
    en = client.get("/bookings/api/999999")
    ru = client.get("/bookings/api/999999", headers={"Accept-Language": "ru"})
    assert en.status_code == ru.status_code == 404
    assert en.json()["detail"] == "Booking with ID 999999 was not found"
    assert "не найден" in ru.json()["detail"]


def test_formatting():
    assert i18n.format_money(1234.5, "en") == "$1,234.50"
    assert i18n.format_money(1234.5, "ru") == "1\u00a0234,50\u00a0$"
    assert i18n.format_date("2026-12-21", "en") == "Dec 21, 2026"
    assert i18n.format_date("2026-12-21", "ru") == "21.12.2026"
    assert i18n.format_number(0.456 * 100, 1, "ru") == "45,6"
