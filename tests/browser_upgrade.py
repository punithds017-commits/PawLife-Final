"""Run from repository root with python tests/browser_upgrade.py."""
import os, sys, tempfile, threading, logging
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
tmp = tempfile.TemporaryDirectory()
os.environ["PAWLIFE_DB"] = str(Path(tmp.name)/"qa.db")
os.environ["HTTPS_ONLY"]="0"
import app
logging.getLogger('werkzeug').setLevel(logging.ERROR)
server = make_server("127.0.0.1",0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}"
out=Path("screenshots")
out.mkdir(exist_ok=True)
with app.app.app_context():
    for role in ("owner","hospital","professional","admin"):
        app.db().execute("INSERT INTO users(name,role,verified,state,lat,lon) VALUES(?,?,1,'approved',12,77)",
                         (dict(owner="Meera",hospital="Lakeview Animal Hospital",professional="Arun",admin="Sara")[role],role))
    app.db().commit()
    (out/"manifest.csv").write_text(app.app.test_cli_runner().invoke(args=["photo-manifest"]).output,encoding="utf8")
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome",headless=True)
    for uid,(role,path) in enumerate([("landing","/landing"),("owner","/dashboard"),("hospital","/care"),("professional","/care"),("shop","/shop"),("login","/login"),("admin","/care"),("pets","/dogs"),("profile","/profile"),("chat","/ai/assistant"),("screen","/ai/image-screening"),("blood","/requests"),("care","/care"),("register","/register"),("product","/product/1"),("orders","/orders")]):
        page=browser.new_page()
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        if role not in ("landing","login","register"):
            c=app.app.test_client()
            with c.session_transaction() as s:
                s["uid"]={"admin":4,"hospital":2,"professional":3}.get(role,1)
            page.context.add_cookies([dict(name="session",value=c.get_cookie("session").value,url=url)])
        assert page.goto(url+path).ok,role
        for width in (1440,1920,1024,768,390,360):
            page.set_viewport_size(dict(width=width,height=920))
            page.wait_for_timeout(240 if width in (1440,390) else 35)
            if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                errors.append((role,width))
            if width in (1440,390):
                page.screenshot(path=out/f"{role}-{width}.png")
        assert "demo" not in page.locator("body").inner_text().lower()
        page.locator("#menuBtn").click(timeout=3000)
        page.locator("#themeToggle").click(timeout=3000)
        page.keyboard.press("Escape")
        assert page.locator("body.dark-mode").count()
        if role in ("owner","professional","hospital","admin"):
            page.wait_for_timeout(350)
            page.screenshot(path=out/f"{role}-dark.png")
        if role=="admin":
            page.locator('#accounts [data-dialog]').first.click(timeout=5000)
            page.locator('dialog[open] [data-close]').click()
            page.locator('#createProduct').click()
            page.keyboard.press("Escape")
        if role=="chat":
            page.locator('#msg').fill('my orders')
            page.locator('#send').click()
            page.get_by_text('PawLife records:',exact=False).last.wait_for(timeout=5000)
            page.reload()
            page.get_by_text('PawLife records:',exact=False).last.wait_for(timeout=5000)
        if role=="owner":
            page.locator("main .sos").first.click()
            assert page.locator("#urgent").is_visible()
            assert "No verified emergency" in page.locator("#urgent").inner_text()
            page.wait_for_timeout(400)
            page.screenshot(path=out/"emergency.png")
            page.locator("#urgent a[href='/emergency']").click()
            assert page.url.endswith("/emergency")
        if role=="shop":
            page.get_by_placeholder("Product or brand").fill("Pedigree")
            page.get_by_text("Search shop",exact=True).click()
            page.locator(".shelf h3 a").first.click()
            page.get_by_text("Add to cart",exact=True).click()
            page.goto(url+"/cart")
            page.locator('header [data-theme]').click()
            def capture(label):
                for width in (360,390,768,1024,1440,1920):
                    page.set_viewport_size(dict(width=width,height=1000))
                    page.wait_for_timeout(120)
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),(label,width)
                    if width in (390,1440):
                        page.screenshot(path=out/f"{label}-{width}.png")
            page.locator("[name=coupon]").fill("PAW10")
            capture('cart')
            page.locator('#forward').click()
            for k,v in dict(city='Bengaluru',state='Karnataka',mobile='9000000000',house='3A',street='Example street',pin='560001').items():
                page.locator(f'[name={k}]').fill(v)
            capture('address')
            page.locator('#forward').click()
            page.locator('[value="Cash on Delivery"]').check()
            page.get_by_text("Place Order",exact=True).click()
            page.wait_for_url("**/orders/1",timeout=5000)
            assert "confirmed" in page.locator("main").inner_text()
            page.goto(url+"/product/2")
            page.get_by_text("Add to cart",exact=True).click()
            page.goto(url+"/cart")
            page.locator("#forward").click()
            assert page.locator(".saved").first.locator("input").is_checked()
            page.locator("#forward").click()
            assert page.locator('.methods label:visible').count()==6
            for m in ["Google Pay","PhonePe","Paytm","BHIM UPI","Scan UPI QR Code","Cash on Delivery"]:
                page.locator(".methods label",has_text=m).click()
                assert page.locator("#place").inner_text()==("Place Order" if m=="Cash on Delivery" else "Continue to Pay")
            page.locator('[value="Google Pay"]').check()
            capture('checkout')
            page.locator('#place').click()
            page.wait_for_url("**/orders/2",timeout=5000)
            for width in (360,390,768,1024,1440,1920):
                page.set_viewport_size(dict(width=width,height=940))
                page.wait_for_timeout(300)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),width
                assert page.locator(".code img").evaluate("(i)=>i.naturalWidth>0")
                if width in (390,1440):
                    page.screenshot(path=out/f"qr-{width}.png")
            page.get_by_text('Simulate scan').click()
            page.get_by_text('Simulate failure').click()
            page.get_by_text('Simulation failed').wait_for(timeout=5000)
            page.get_by_text('Regenerate QR').click()
            page.get_by_text('Simulate scan').click()
            page.get_by_text('Complete simulation').click()
            page.locator('#processing').wait_for()
            page.screenshot(path=out/'processing.png')
            page.get_by_text('Order Placed Successfully',exact=True).wait_for(timeout=5000)
            page.wait_for_timeout(500)
            page.screenshot(path=out/'confirmation.png')
        page.close()
    browser.close()
server.shutdown()
assert not errors,errors
