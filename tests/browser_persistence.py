"""Exercise real browser and Flask process restarts with temporary storage."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import Popen, PIPE
from contextlib import contextmanager

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


@contextmanager
def server(folder):
    env=dict(os.environ,PAWLIFE_DB=str(folder/"persistent.db"),SECRET_KEY="",HTTPS_ONLY="0")
    program="""import logging
logging.getLogger("werkzeug").setLevel(logging.ERROR)
from app import app
from werkzeug.serving import make_server
s=make_server('127.0.0.1',0,app,threaded=True)
print(s.server_port,flush=True)
s.serve_forever()
"""
    process=Popen([sys.executable,"-c",program],env=env,cwd=ROOT,stdout=PIPE,text=True)
    try:
        port=int(process.stdout.readline())
        yield f"http://127.0.0.1:{port}"
    finally:
        process.terminate()
        process.wait(timeout=10)


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        folder=Path(tmp)
        for first in (True,False):
            with server(folder) as root:
                ctx=pw.chromium.launch_persistent_context(folder/"chrome",channel="chrome",headless=True)
                page=ctx.new_page()
                page.set_default_timeout(15000)
                if first:
                    page.goto(root+"/register")
                    page.fill('[name=name]',"Persistent Owner")
                    page.fill('[name=email]',"owner@example.test")
                    page.fill('[name=password]',"test-only-password")
                    page.click("main form .btn:not([type=button])")
                    page.wait_for_url("**/dashboard")
                    page.reload()
                    page.goto(root+"/profile")
                    page.fill("[name=phone]","1234567890")
                    page.click("#next")
                    page.click("#next")
                    page.get_by_text("Save profile",exact=True).click()
                    page.click("#sidebar form button")
                    page.goto(root+"/login")
                    page.fill('[name=email]',"owner@example.test")
                    page.fill('[name=password]',"test-only-password")
                    page.check("[name=remember]")
                    page.click("main form .btn")
                    page.wait_for_url("**/dashboard")
                    page.goto(root+"/product/1")
                    page.get_by_text("Add to cart",exact=True).click()
                    page.wait_for_url("**/shop")
                    page=ctx.new_page()
                page.goto(root+"/profile")
                assert page.input_value("[name=phone]")=="1234567890"
                page.goto(root+"/cart")
                assert page.input_value("[name=qty]")=="1"
                if first:
                    page.locator("#forward").click()
                    for key,value in dict(house="12",street="Example Road",city="Bengaluru",state="Karnataka",pin="560001").items():
                        page.fill(f"[name={key}]",value)
                    page.locator("#forward").click()
                    page.locator('[value="Cash on Delivery"]').check()
                    page.locator("#place").click()
                    page.wait_for_url("**/orders/1")
                    page.goto(root+"/product/2")
                    page.get_by_text("Add to cart",exact=True).click()
                    page.wait_for_url("**/shop")
                else:
                    page.locator("#forward").click()
                    assert "560001" in page.locator(".saved").first.inner_text()
                    page.goto(root+"/orders/1")
                    assert "Example Road" in page.locator("main").inner_text()
                ctx.close()
    print("Registration, logout, login, new tab, browser and server restart, profile and cart passed")


if __name__=="__main__":
    run()
