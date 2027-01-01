"""Показать собранное демо так, как его отдаст GitHub Pages: python demo/serve.py

Всё лежит в папке /StayHub/, неизвестный адрес внутри неё отдаёт 404.html с кодом 404,
а за её пределами ничего нет: если страница просит файл мимо папки, это сразу видно.
"""
import argparse
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIST = Path(__file__).resolve().parent / "dist"


class Pages(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".js": "text/javascript", ".woff2": "font/woff2"}

    def __init__(self, *args, base: str, **kwargs):
        self.base = base
        super().__init__(*args, directory=str(DIST), **kwargs)

    def do_GET(self):
        if not self.path.startswith(self.base):
            self.send_error(404, "Outside the site folder")
            return
        self.path = "/" + self.path[len(self.base):]
        super().do_GET()

    def list_directory(self, path):
        return self.send_error(404)

    def send_error(self, code, message=None, explain=None):
        if code != 404 or message == "Outside the site folder":
            return super().send_error(code, message, explain)
        page = (DIST / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8200)
    port = parser.parse_args().port
    base = re.search(r'"base": "([^"]+)"', (DIST / "index.html").read_text(encoding="utf-8"))[1]
    print(f"http://localhost:{port}{base}")
    ThreadingHTTPServer(("127.0.0.1", port), partial(Pages, base=base)).serve_forever()
