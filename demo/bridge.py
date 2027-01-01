"""Мост между страницей демо и настоящим приложением StayHub.

Приложение не знает, что работает в браузере: сюда приходит запрос, отсюда уходит ответ,
как от обычного сервера. Здесь только то, чего в браузере нет: адрес с приставкой
(/StayHub/ на GitHub Pages), cookie, база в памяти вкладки и её возврат к исходным данным.
"""
import contextlib
import io
import os
import re
from datetime import date
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, unquote, urlsplit

import anyio.to_thread


async def _run_inline(func, *args, **_kwargs):
    """Потоков в браузере нет: синхронные обработчики выполняются сразу."""
    return func(*args)


# Ссылки приложения начинаются с корня сайта, а демо живёт в папке. Кавычки внутри данных
# Jinja2 экранирует, поэтому текст, введённый человеком, под это правило не попадёт
_LINK = re.compile(r'(\s(?:href|src|action|formaction)=")/(?!/)')
_HOST = "demo.invalid"


class Demo:
    def __init__(self, base: str, languages: str):
        anyio.to_thread.run_sync = _run_inline
        from app.database import engine, init_db
        from app.main import app

        self.app = app
        self.base = base
        self.languages = languages
        self._engine = engine
        self._init_db = init_db
        self._file = engine.url.database
        self.cookies: dict[str, str] = {}
        self.data_lang = ""
        self.touched = False

    @property
    def lang(self) -> str:
        from app.i18n import LANGUAGE_COOKIE, resolve_language

        return resolve_language(self.cookies.get(LANGUAGE_COOKIE), self.languages)

    # База

    def _replace_file(self, content: bytes | None) -> None:
        self._engine.dispose()
        with contextlib.suppress(FileNotFoundError):
            os.remove(self._file)
        if content is not None:
            with open(self._file, "wb") as file:
                file.write(content)
        self._init_db()

    def reset(self) -> None:
        """Исходные данные на языке интерфейса; даты броней считаются от сегодня."""
        import seed_data

        self._replace_file(None)
        with contextlib.redirect_stdout(io.StringIO()):
            seed_data.seed_database(self.lang)
        self.data_lang, self.touched = self.lang, False

    def open(self, saved: dict | None) -> None:
        """Продолжить с сохранённого сегодня; вчерашние и чужой сборки данные не годятся."""
        saved = saved or {}
        self.cookies = dict(saved.get("cookies") or {})
        if saved.get("day") == date.today().isoformat() and saved.get("file"):
            self._replace_file(bytes(saved["file"]))
            self.data_lang, self.touched = saved["data_lang"], saved["touched"]
        else:
            self.reset()

    def snapshot(self) -> dict:
        with open(self._file, "rb") as file:
            content = file.read()
        return {
            "day": date.today().isoformat(), "file": content, "cookies": dict(self.cookies),
            "data_lang": self.data_lang, "touched": self.touched,
        }

    # Запросы

    async def handle(self, method: str, url: str, headers: dict, body: bytes = b"") -> dict:
        """Выполнить запрос; url - адрес внутри приложения, без приставки."""
        parts = urlsplit(url)
        sent = {"host": _HOST, "accept-language": self.languages, **{k.lower(): v for k, v in headers.items()}}
        if self.cookies:
            sent["cookie"] = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "scheme": "https",
            "method": method, "path": unquote(parts.path), "raw_path": parts.path.encode(),
            "query_string": parts.query.encode(), "root_path": "",
            "headers": [(k.encode("latin-1"), v.encode("latin-1", "replace")) for k, v in sent.items()],
            "client": (_HOST, 1), "server": (_HOST, 443),
        }
        answer = {"status": 500, "headers": [], "body": b""}
        incoming = [{"type": "http.request", "body": bytes(body), "more_body": False}]

        async def receive():
            return incoming.pop() if incoming else {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                answer["status"] = message["status"]
                answer["headers"] = [(k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in message["headers"]]
            else:
                answer["body"] += message.get("body", b"")

        await self.app(scope, receive, send)
        return self._finish(method, parts.path, answer)

    def _finish(self, method: str, path: str, answer: dict) -> dict:
        before = dict(self.cookies)
        kept = {}
        for name, value in answer["headers"]:
            if name == "set-cookie":
                self.cookies.update({key: item.value for key, item in SimpleCookie(value).items()})
            elif name == "location":
                kept[name] = self._address(value)
            elif name == "content-type":
                kept[name] = value
        is_page = kept.get("content-type", "").startswith("text/html")
        # Принятая форма отвечает переходом, а страница в ответ на отправку - это отказ с объяснением
        changed = method not in ("GET", "HEAD", "OPTIONS") and answer["status"] < 400 and not is_page
        # Отказ удалить возвращает на список с ?error=: данные остались исходными
        refused = "error" in parse_qs(urlsplit(kept.get("location", "")).query)
        self.touched = self.touched or (changed and not refused)
        if not self.touched and self.lang != self.data_lang:
            # Сменили язык, ничего не поменяв: имена гостей и типы номеров тоже на новом языке
            self.reset()
            changed = True
        content = answer["body"]
        if is_page:
            content = _LINK.sub(lambda match: match[1] + self.base, content.decode()).encode()
            if path in ("/docs", "/redoc"):  # здесь ссылку на описание API строит скрипт
                content = re.sub(rb"(['\"])/(openapi\.json['\"])", rb"\1" + self.base.encode() + rb"\2", content)
        return {
            "status": answer["status"], "headers": kept, "body": content,
            "lang": self.lang, "save": changed or before != self.cookies,
        }

    def _address(self, location: str) -> str:
        parts = urlsplit(location)
        if parts.netloc not in ("", _HOST):
            return location
        query = f"?{parts.query}" if parts.query else ""
        anchor = f"#{parts.fragment}" if parts.fragment else ""
        return self.base + parts.path.lstrip("/") + query + anchor
