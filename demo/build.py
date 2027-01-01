"""Собрать демо StayHub в папку demo/dist: готовый набор файлов для GitHub Pages.

    python demo/build.py                   # для адреса https://<кто>.github.io/StayHub/
    python demo/build.py --base /          # для корня сайта

Нужны Python с pip, Node.js и интернет: библиотеки берутся с PyPI, Python для браузера - из npm.
Приложение попадает в сборку как есть, из stayhub_package.
"""
import argparse
import base64
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent / "stayhub_package"
WORK = HERE / "build"
DIST = HERE / "dist"
REPOSITORY = "https://github.com/GredesCerber/StayHub"

PYODIDE = "314.0.8"
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
PYTHON = "3.14"
# Сначала сборки для браузера; если их нет, годится пакет для Linux без его машинного кода (MarkupSafe)
PLATFORMS = ("pyemscripten_2026_0_wasm32", "manylinux2014_x86_64")

# Сервер и движки других баз в браузере не нужны
NOT_NEEDED = ("uvicorn",)
SKIP = shutil.ignore_patterns(
    "__pycache__", "*.pyi", "*.pyx", "*.pxd", "*.c", "testing", "mysql", "postgresql", "oracle", "mssql", "bin",
)


def get_pyodide() -> Path:
    """Python для браузера из npm, с проверкой суммы; скачанное остаётся для следующей сборки."""
    target = WORK / f"pyodide-{PYODIDE}"
    if target.exists():
        return target
    url = f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz"
    with urllib.request.urlopen(url) as answer:
        content = answer.read()
    if base64.b64encode(hashlib.sha512(content).digest()).decode() != PYODIDE_SHA512:
        raise SystemExit(f"Контрольная сумма не совпала: {url}")
    # Папка получает своё имя последней: прерванная распаковка не сойдёт за готовую
    partial = WORK / "pyodide-partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(content)) as archive:
        for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"):
            (partial / name).write_bytes(archive.extractfile(f"package/{name}").read())
    partial.rename(target)
    return target


def collect_code() -> Path:
    """Библиотеки тех же версий, что у программы, сама программа и мост."""
    libraries, site = WORK / "libraries", WORK / "site"
    for folder in (libraries, site):
        shutil.rmtree(folder, ignore_errors=True)
    wanted = [line.strip() for line in (PACKAGE / "requirements.txt").read_text().splitlines()]
    wanted = [line for line in wanted if line and not line.startswith(("#", *NOT_NEEDED))]
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-compile",
         "--target", str(libraries), "--python-version", PYTHON, "--only-binary=:all:",
         *(f"--platform={name}" for name in PLATFORMS), *wanted], check=True)
    for library in libraries.rglob("*.so"):
        if "emscripten" not in library.name:
            library.unlink()
    shutil.copytree(libraries, site, ignore=SKIP)
    shutil.copytree(PACKAGE / "app", site / "app", ignore=shutil.ignore_patterns("__pycache__", "fonts"))
    shutil.copy(PACKAGE / "seed_data.py", site)
    shutil.copy(HERE / "bridge.py", site)
    return site


def build(base: str) -> None:
    node = shutil.which("node")
    if not node:
        raise SystemExit("Для сборки нужен Node.js: https://nodejs.org")
    pyodide, site = get_pyodide(), collect_code()
    archive = WORK / "site.zip"
    subprocess.run([node, str(HERE / "compile.mjs"), str(pyodide), str(site), str(archive)], check=True)

    files = {
        "pyodide/pyodide.mjs": (pyodide / "pyodide.mjs").read_bytes(),
        "pyodide/pyodide.asm.mjs": (pyodide / "pyodide.asm.mjs").read_bytes(),
        "pyodide/pyodide.asm.wasm.gz": gzip.compress((pyodide / "pyodide.asm.wasm").read_bytes(), 9, mtime=0),
        "pyodide/python_stdlib.zip": (pyodide / "python_stdlib.zip").read_bytes(),
        # Список чужих пакетов не нужен: всё, что надо, уже в site.zip
        "pyodide/pyodide-lock.json": json.dumps(
            {**json.loads((pyodide / "pyodide-lock.json").read_text()), "packages": {}}).encode(),
        "pyodide/NOTICE.txt": (
            f"Pyodide {PYODIDE}, unmodified apart from packaging. MPL-2.0. https://github.com/pyodide/pyodide\n"
            "Python standard library: PSF License. https://docs.python.org/3/license.html\n"
            "Licences of the Python packages are inside site.zip, in their *.dist-info folders.\n").encode(),
        "site.zip": archive.read_bytes(),
    }
    downloads = {name: len(content) for name, content in files.items()
                 if name.endswith((".gz", ".zip", ".json"))}
    files["files.json"] = json.dumps({"files": downloads}).encode()
    for name in ("shell.js", "shell.css", "worker.js"):
        files[name] = (HERE / "web" / name).read_bytes()

    texts = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted((HERE / "locales").glob("*.json"))}
    page, worker = ((HERE / "web" / name).read_text(encoding="utf-8") for name in ("index.html", "sw.js"))
    # Новое имя папки при любой перемене: сохранённое у посетителя старьё не смешается с новым
    digest = hashlib.sha256()
    static = sorted(path for path in (PACKAGE / "app" / "static").rglob("*") if path.is_file())
    for content in (*files.values(), *(path.read_bytes() for path in static), json.dumps(texts).encode(), page.encode(), worker.encode()):
        digest.update(hashlib.sha256(content).digest())
    version = digest.hexdigest()[:10]
    assets = f"{base}demo-{version}/"

    shutil.rmtree(DIST, ignore_errors=True)
    for name, content in files.items():
        path = DIST / f"demo-{version}" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    shutil.copytree(PACKAGE / "app" / "static", DIST / "static")
    size = round(sum(len(content) for content in files.values()) / 1e6)
    config = {"base": base, "assets": assets, "build": version, "size": size, "texts": texts}
    values = {
        "base": base, "build": version, "assets": assets, "repository": REPOSITORY, "no_js": texts["en"]["no_js"],
        "config": json.dumps(config, ensure_ascii=False).replace("<", "\\u003c"),
    }

    def fill(text: str) -> str:
        return re.sub(r"\{\{(\w+)\}\}", lambda match: values[match[1]], text)

    for name in ("index.html", "404.html"):  # вторую страницу GitHub Pages отдаёт на любой внутренний адрес
        (DIST / name).write_text(fill(page), encoding="utf-8")
    (DIST / "sw.js").write_text(fill(worker), encoding="utf-8")
    print(f"demo/dist: {size} МБ для первого захода, адрес {base}, сборка {version}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Сборка демо StayHub для GitHub Pages")
    parser.add_argument("--base", default="/StayHub/", help="папка сайта, с косой чертой в начале и в конце")
    base = parser.parse_args().base
    if not re.fullmatch(r"/([\w.-]+/)*", base):
        parser.error("--base: нужна папка вида /StayHub/")
    build(base)
