import os
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
    )
    for width in [1366, 390]:
        page = b.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(4500)
        page.on("pageerror", lambda e: print(e))
        page.goto(sys.argv[1])
        page.wait_for_selector("#prefs:not(:empty)", state="attached")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=f"/tmp/home{width}.png")
        page.locator(".choices button").first.click()
        page.wait_for_selector(".bubble button")
        page.wait_for_selector("#send:enabled")
        print(page.locator("#messages").inner_text())
        page.screenshot(path=f"/tmp/order{width}.png")
        if width == 390:
            assert not page.is_visible("#side")
            page.click("#mobileCart")
            assert page.is_visible("#review")
            assert "Contains" in page.inner_text(
                "#items"
            ) or "No allergens listed" in page.inner_text("#items")
            page.keyboard.press("Escape")
            assert not page.is_visible("#side")
            page.click("#mobileCart")
            page.click("#review")
            page.wait_for_selector("#send:enabled")
            assert not page.is_visible("#side")
        page.get_by_text("Yes", exact=True).click()
        page.wait_for_selector("text=● PLACED")
        page.wait_for_selector("#send:enabled")
        page.fill("#q", "cancel order")
        page.click("#send")
        page.wait_for_selector("text=● CANCELLED")
        print(width, "passed")
    b.close()
