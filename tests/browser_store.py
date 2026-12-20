"""Opt-in UI test using installed Chrome and an isolated local server."""

import os
from threading import Thread
from werkzeug.serving import make_server
import test_network
from test_network import PASSWORD

network = test_network.network


def test_store_ui(network, monkeypatch):
    import app
    from playwright.sync_api import sync_playwright

    monkeypatch.setitem(app.app.config, "LOCAL_SIMULATOR", True)
    server = make_server("127.0.0.1", 0, app.app, threaded=True)
    thread = Thread(target=server.serve_forever)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(7000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(base)
                    else route.abort()
                ),
            )
            overflow = []

            def check(path):
                page.goto(base + path)
                if page.evaluate("document.documentElement.scrollWidth > innerWidth+1"):
                    overflow.append((path, page.viewport_size))

            for width in [390, 820, 1440]:
                page.set_viewport_size(dict(width=width, height=900))
                check("/")
                if os.getenv("SCREEN_DIR"):
                    page.screenshot(
                        path=os.path.join(os.environ["SCREEN_DIR"], f"home{width}.png")
                    )
                for path in ["/login", "/register", "/shop", "/products/1", "/cart"]:
                    check(path)
            page.goto(base + "/products/1")
            page.click("button[value=buy]")
            page.click("main a[href='/login']")
            page.fill("[name=email]", "owner@x.test")
            page.fill("[name=password]", PASSWORD)
            page.click(".auth-form button")
            page.wait_for_url("**/dashboard")
            for width in [1440, 820, 390]:
                page.set_viewport_size(dict(width=width, height=900))
                for path in [
                    "/dashboard",
                    "/dogs",
                    "/care",
                    "/addresses",
                    "/adoption",
                    "/cart",
                ]:
                    check(path)
            for k, v in dict(
                phone="9876543210",
                address="Test Lane",
                city="Bengaluru",
                region="Karnataka",
                pin="560001",
            ).items():
                page.fill(f"[name={k}]", v)
            page.check("[value=demo]")
            page.click("#place")
            page.wait_for_selector("dialog[open] .qr-image")
            assert page.locator(".qr-image").evaluate(
                "async img => { await img.decode(); return img.naturalWidth > 0; }"
            )
            assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth+1")
            page.click("[value=DEMO_FAILED]")
            page.click("[value=retry]")
            page.click("[value=DEMO_SUCCESS]")
            page.wait_for_selector("text=Simulated payment successful")
            check("/cart")
            for k, v in dict(
                phone="9876543210",
                address="Test Lane",
                city="Bengaluru",
                region="Karnataka",
                pin="560001",
            ).items():
                page.fill(f"[name={k}]", v)
            page.get_by_text("Place Cash on Delivery Order", exact=True).click()
            page.wait_for_selector("text=Due on delivery", strict=False)
            assert not errors, errors
            assert not overflow, overflow
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
