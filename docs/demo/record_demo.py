"""Record the README demo GIFs (docs/demo/demo-en.gif and demo-ru.gif).

Dev-only tool, not a runtime or test dependency. Needs, in one virtual environment:

    pip install -r stayhub_package/requirements.txt playwright
    playwright install chromium

and ffmpeg on PATH. Then, from the repository root:

    python docs/demo/record_demo.py            # both languages
    python docs/demo/record_demo.py --lang en  # one language

For each language the script creates a temporary database, fills it with
seed_data.py, starts its own server on a free port, records the scenario and
stops that server. The working database stayhub.db is not used.
"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit(
        "Playwright is not installed. In a virtual environment run:\n"
        "    pip install -r stayhub_package/requirements.txt playwright\n"
        "    playwright install chromium"
    )

DEMO_DIR = Path(__file__).resolve().parent
APP_DIR = DEMO_DIR.parents[1] / "stayhub_package"

VIEWPORT = {"width": 1280, "height": 800}
GIF_WIDTH = 960
MOVE_STEPS = 6
MOVE_FRAME = 0.06       # seconds per cursor or scroll frame
LOCALES = {"en": "en-US", "ru": "ru-RU"}

# Records of seed_data.py; the ids are the same in both languages.
ROOM_ID = "2"            # room 102, no bookings in the demo data
FIRST_GUEST = {"en": "volkov", "ru": "волков"}
SECOND_GUEST = {"en": "morozov", "ru": "морозов"}

# A drawn cursor: screenshots do not contain the system one.
CURSOR_JS = """
document.addEventListener('DOMContentLoaded', () => {
  const cursor = document.createElement('div');
  cursor.innerHTML = '<svg width="22" height="30" viewBox="0 0 22 30">'
    + '<path d="M2 2 L2 24 L8 19 L12 28 L16 26 L12 17 L20 17 Z" '
    + 'fill="#111" stroke="#fff" stroke-width="2"/></svg>';
  Object.assign(cursor.style, {position: 'fixed', zIndex: 2147483647, pointerEvents: 'none'});
  const place = (x, y) => { cursor.style.left = (x - 2) + 'px'; cursor.style.top = (y - 2) + 'px'; };
  place(+sessionStorage.cursorX || 550, +sessionStorage.cursorY || 360);
  document.body.appendChild(cursor);
  document.addEventListener('mousemove', e => {
    sessionStorage.cursorX = e.clientX;
    sessionStorage.cursorY = e.clientY;
    place(e.clientX, e.clientY);
  }, true);
  window.demoRipple = () => {
    const x = +sessionStorage.cursorX, y = +sessionStorage.cursorY;
    const ring = document.createElement('div');
    Object.assign(ring.style, {position: 'fixed', left: (x - 18) + 'px', top: (y - 18) + 'px',
      width: '36px', height: '36px', borderRadius: '50%', border: '3px solid #ff5a1f',
      zIndex: 2147483646, pointerEvents: 'none'});
    ring.id = 'demo-ripple';
    document.body.appendChild(ring);
  };
});
"""


class Actor:
    """Mouse actions at a pace a viewer can follow.

    The GIF is assembled from screenshots, so its text stays sharp and every
    frame is on screen exactly as long as written here.
    """

    def __init__(self, page, frames_dir):
        self.page = page
        self.frames_dir = frames_dir
        self.frames = []  # (file name, seconds)
        self.x, self.y = 550.0, 360.0

    def shot(self, seconds):
        name = f"{len(self.frames):04d}.png"
        self.page.screenshot(path=str(self.frames_dir / name))
        self.frames.append((name, seconds))

    def pause(self, seconds):
        self.shot(seconds)

    def settle(self):
        self.page.wait_for_load_state("networkidle")
        self.page.evaluate("document.fonts.ready.then(() => true)")

    def move(self, locator, at_x=0.5):
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        x, y = box["x"] + box["width"] * at_x, box["y"] + box["height"] * 0.5
        start_x, start_y = self.x, self.y
        for i in range(1, MOVE_STEPS + 1):
            k = i / MOVE_STEPS
            k = k * k * (3 - 2 * k)
            self.page.mouse.move(start_x + (x - start_x) * k, start_y + (y - start_y) * k)
            self.shot(MOVE_FRAME)
        self.x, self.y = x, y

    def ripple(self):
        """Show a click mark for a moment."""
        self.page.evaluate("window.demoRipple()")
        self.shot(0.14)
        self.page.evaluate("document.getElementById('demo-ripple').remove()")

    def scroll_to(self, top):
        start = self.page.evaluate("window.scrollY")
        limit = self.page.evaluate("document.documentElement.scrollHeight - window.innerHeight")
        top = max(0, min(top, limit))
        for i in range(1, 6):
            self.page.evaluate("y => window.scrollTo(0, y)", start + (top - start) * i / 5)
            self.shot(MOVE_FRAME)

    def click(self, selector, navigates=True):
        self.move(self.page.locator(selector).first)
        self.ripple()
        if navigates:
            with self.page.expect_navigation():
                self.page.mouse.down()
                self.page.mouse.up()
            self.settle()
        else:
            self.page.mouse.down()
            self.page.mouse.up()

    def select(self, selector, **option):
        # The native drop-down list is not part of a screenshot, so only the choice is shown.
        field = self.page.locator(selector)
        self.move(field)
        self.ripple()
        field.select_option(**option)
        self.shot(0.3)

    def fill_date(self, selector, value):
        field = self.page.locator(selector)
        self.move(field, at_x=0.3)
        self.ripple()
        field.fill(value.isoformat())
        self.shot(0.3)

    def type(self, selector, text):
        field = self.page.locator(selector)
        self.move(field, at_x=0.3)
        self.ripple()
        field.click()
        for end in range(1, len(text) + 1):
            field.fill(text[:end])
            self.shot(0.09)
        self.shot(0.4)


def scenario(actor, lang):
    page = actor.page
    other_lang = "ru" if lang == "en" else "en"
    # Three to six days ahead is inside the two weeks shown by the grid on any weekday.
    check_in = date.today() + timedelta(days=3)

    actor.pause(2.0)  # the front desk: today's work and the booking grid

    # A click on a free day opens a booking with the room and the date filled in.
    actor.click(f'a.book[href*="room_id={ROOM_ID}&check_in={check_in}"]')
    actor.pause(0.6)
    actor.type("#guest_search", FIRST_GUEST[lang])
    actor.fill_date("#check_out_date", check_in + timedelta(days=3))
    actor.pause(0.8)  # the price is counted at once
    actor.click('main form .btn-primary[type="submit"]')
    bar = page.locator(f'tr:has(a[href="/rooms/{ROOM_ID}/edit"]) .bar').first
    actor.move(bar)
    actor.pause(2.4)

    # Same room, overlapping dates: the conflict message.
    actor.scroll_to(0)
    actor.click('.page-head a[href^="/bookings/new"]')
    actor.type("#guest_search", SECOND_GUEST[lang])
    actor.select("#room_id", value=ROOM_ID)
    actor.fill_date("#check_in_date", check_in + timedelta(days=1))
    actor.fill_date("#check_out_date", check_in + timedelta(days=5))
    actor.click('main form .btn-primary[type="submit"]')
    page.locator(".alert-danger").wait_for()
    actor.scroll_to(0)
    actor.pause(3.0)

    actor.click('a.nav-link[href="/"]')
    actor.click('a[href="/?view=floors#rooms"]')
    actor.pause(2.2)
    actor.click('a.nav-link[href="/reports"]')
    actor.pause(1.8)
    actor.click(f'#language-switcher a[hreflang="{other_lang}"]')
    actor.pause(2.0)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(server, url):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if server.poll() is not None:
            sys.exit("The server exited before it became ready.")
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    sys.exit("The server did not answer in 30 seconds.")


@contextmanager
def app_server(lang, work_dir):
    """Run the app on its own demo data; yields its address."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               STAYHUB_DB_URL=f"sqlite:///{(work_dir / 'demo.db').as_posix()}")
    subprocess.run([sys.executable, "seed_data.py", "--lang", lang], cwd=APP_DIR, env=env,
                   check=True, stdout=subprocess.DEVNULL)

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=APP_DIR, env=env,
    )
    try:
        wait_for_server(server, url)
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


def launch(playwright, lang):
    """Date fields follow --lang on Windows and LANGUAGE on Linux."""
    return playwright.chromium.launch(args=[f"--lang={LOCALES[lang]}"], env=dict(os.environ, LANGUAGE=lang))


def record(lang, work_dir):
    """Record one language; return the frames as (file name, seconds) pairs."""
    with app_server(lang, work_dir) as url, sync_playwright() as playwright:
        browser = launch(playwright, lang)
        context = browser.new_context(base_url=url, viewport=VIEWPORT, locale=LOCALES[lang])
        context.add_init_script(CURSOR_JS)
        page = context.new_page()
        page.set_default_timeout(10_000)
        actor = Actor(page, work_dir)
        page.goto("/")
        actor.settle()
        scenario(actor, lang)
        browser.close()
    return actor.frames


def to_gif(frames, work_dir, target):
    # The concat demuxer ignores the last duration unless the last file is repeated.
    lines = [f"file '{name}'\nduration {seconds}" for name, seconds in frames]
    lines.append(f"file '{frames[-1][0]}'")
    playlist = work_dir / "frames.txt"
    playlist.write_text("\n".join(lines), encoding="utf-8")
    chain = (
        f"scale={GIF_WIDTH}:-1:flags=lanczos,split[a][b];"
        "[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(playlist),
         "-vf", chain, "-fps_mode", "vfr", "-loop", "0", str(target)],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description="Record the README demo GIFs.")
    parser.add_argument("--lang", choices=tuple(LOCALES), help="record one language only")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not on PATH.")

    for lang in [args.lang] if args.lang else list(LOCALES):
        with tempfile.TemporaryDirectory(prefix="stayhub-demo-", ignore_cleanup_errors=True) as tmp:
            frames = record(lang, Path(tmp))
            target = DEMO_DIR / f"demo-{lang}.gif"
            to_gif(frames, Path(tmp), target)
            size = target.stat().st_size / 1_000_000
            seconds = sum(duration for _, duration in frames)
            print(f"{target.name}: {size:.2f} MB, {seconds:.1f} s")


if __name__ == "__main__":
    main()
