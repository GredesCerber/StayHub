"""Take the README pictures: the banner, the demo button and the screenshots, in both languages.

Dev-only tool with the same needs as record_demo.py (without ffmpeg), from the repository root:

    python docs/demo/take_pictures.py

Every screenshot shows the real application on demo data. The banner is drawn from banner.html.
docs/screenshots/*/api-docs.jpeg is not retaken: Swagger looks the same.
"""
import tempfile
from pathlib import Path

from record_demo import DEMO_DIR, LOCALES, app_server, launch, sync_playwright

SHOTS = DEMO_DIR.parent / "screenshots"
DESKTOP = {"viewport": {"width": 1280, "height": 800}, "device_scale_factor": 2}
TALL = {**DESKTOP, "viewport": {"width": 1280, "height": 900}}
PHONE = {"viewport": {"width": 390, "height": 780}, "device_scale_factor": 2, "has_touch": True, "is_mobile": True}

# name, device, address, element to put at the top
PICTURES = [
    ("grid", TALL, "/?view=board&days=30", "#rooms"),
    ("floors", TALL, "/?view=floors", "#rooms"),
    ("room", DESKTOP, "/rooms/8/edit", None),  # room 203: a past stay, a free window, a pending booking
    ("rooms", DESKTOP, "/rooms", None),
    ("dashboard", DESKTOP, "/reports", None),
    ("bookings", DESKTOP, "/bookings", None),
    ("phone-desk", PHONE, "/?view=board", None),
    ("phone-grid", PHONE, "/?view=board", "#rooms"),
    ("phone-bookings", PHONE, "/bookings", None),
]


def ready(page):
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready.then(() => true)")


def main():
    with sync_playwright() as playwright:
        for lang, locale in LOCALES.items():
            browser = launch(playwright, lang)
            page = browser.new_page(viewport={"width": 1280, "height": 400}, device_scale_factor=2)
            page.goto(f"{(DEMO_DIR / 'banner.html').as_uri()}?{lang}")
            ready(page)
            page.screenshot(path=DEMO_DIR / f"banner-{lang}.png")
            page.goto(f"{(DEMO_DIR / 'button.html').as_uri()}?{lang}")
            ready(page)
            page.locator("#button").screenshot(path=DEMO_DIR / f"button-{lang}.png", omit_background=True)

            with tempfile.TemporaryDirectory(prefix="stayhub-pictures-", ignore_cleanup_errors=True) as work_dir:
                with app_server(lang, Path(work_dir)) as url:
                    for name, device, address, top in PICTURES:
                        context = browser.new_context(base_url=url, locale=locale, **device)
                        page = context.new_page()
                        page.goto(address)
                        ready(page)
                        if top:
                            page.locator(top).evaluate("element => element.scrollIntoView({ behavior: 'instant' })")
                        page.screenshot(path=SHOTS / lang / f"{name}.jpeg", type="jpeg", quality=82)
                        context.close()
            browser.close()
            print(lang, "done")


if __name__ == "__main__":
    main()
