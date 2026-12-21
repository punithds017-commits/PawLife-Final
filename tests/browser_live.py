"""Opt-in three-context test. Requires Playwright and installed Chrome."""
import threading
from time import monotonic
from datetime import datetime, timedelta

from werkzeug.serving import make_server
from test_network import network, post, PASSWORD


def test_live(network):
    from playwright.sync_api import sync_playwright
    import app

    new, _, _, _ = network
    new("clinic", "hospital")
    pro = new("walker", "professional")
    post(pro, "/listing", category="Walking", species="Cat", description="walk",
         price=100, minutes=60, enabled="on")
    server = make_server("127.0.0.1", 0, app.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            def login(name):
                page = browser.new_page()
                page.set_default_timeout(9000)
                page.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(base) else route.abort())
                page.goto(base + "/login")
                page.fill("[name=email]", name + "@x.test")
                page.fill("[name=password]", PASSWORD)
                page.get_by_role("main").get_by_role("button", name="Log in").click()
                page.goto(base + "/care")
                page.wait_for_selector("main[data-live]")
                return page

            owner, hospital, professional = map(login, ("owner", "clinic", "walker"))

            def observe(page, selector, start):
                page.wait_for_selector(selector)
                print(selector, round(monotonic() - start, 3))

            start = monotonic()
            created = owner.request.post(base + "/dogs", form={
                "csrf": owner.locator('meta[name=csrf-token]').get_attribute("content"),
                "name":"Miso", "pet_type":"Cat", "age":"3", "weight":"4", "breed":"Mix", "blood":"A"})
            assert created.ok
            observe(hospital, "text=2 linked pets", start)
            hospital.wait_for_selector("text=Pet #2 linked")
            owner.goto(base + "/care?category=Blood")
            owner.fill("[name=blood]", "A")
            owner.fill("[name=details]", "Urgent need")
            start = monotonic()
            owner.click("form[action='/new'] button.btn >> nth=-1")
            observe(hospital, "a[href='/case/1']", start)
            hospital.wait_for_selector("text=Blood - Submitted")
            hospital.click("a[href='/case/1']")
            owner.context.set_offline(True)
            hospital.click("button[value=accept]")
            owner.wait_for_selector("text=Live updates interrupted")
            start = monotonic()
            owner.context.set_offline(False)
            observe(owner, "text=Assigned to clinic", start)

            owner.goto(base + "/care?category=Walking")
            owner.fill("[name=start]", (datetime.now()+timedelta(days=2)).isoformat(timespec="minutes"))
            owner.fill("[name=details]", "Walk")
            start = monotonic()
            owner.click("form[action='/new'] button.btn >> nth=-1")
            observe(professional, "a[href='/case/2']", start)
            professional.click("a[href='/case/2']")
            start = monotonic()
            professional.click("button[value=accept]")
            observe(owner, "button[value=choose]", start)
            start = monotonic()
            owner.click("button[value=choose]")
            observe(professional, "button[value=start]", start)
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
