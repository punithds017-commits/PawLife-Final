"""Opt-in Chrome checks with a disposable database and no live credentials."""
import threading
from werkzeug.serving import make_server
from test_ai import client, make_img
from playwright.sync_api import sync_playwright, expect


def test_mobile(client, monkeypatch):
    import config
    server = make_server("127.0.0.1", 0, client.application, threaded=True)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width":375, "height":812})
            page.set_default_timeout(5000)
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/register")
            token = page.locator("[name=csrf]").first.input_value()
            page.request.post(base + "/register", form=dict(csrf=token, name="test", email="test@x.com",
                                                         password="test-only-password"))
            page.goto(base + "/ai/assistant")
            page.select_option("#ai-language", "kn")
            expect(page.get_by_text("Offline · Limited FAQ")).to_be_visible()
            # Exercise a key removed after render. No request ever reaches a hosted model.
            monkeypatch.setattr(config, "GEMINI_API_KEY", "test-render-only")
            page.reload()
            monkeypatch.setattr(config, "GEMINI_API_KEY", "")
            expect(page.locator("#ai-language")).to_have_value("kn")
            page.fill("#msg", "ನನ್ನ ನಾಯಿ ಊಟ ಮಾಡುತ್ತಿಲ್ಲ.")
            page.click("#send")
            expect(page.get_by_text("Gemini API ಕೀ ಇಲ್ಲ", exact=False).last).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.evaluate(
                "[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth).map(e=>e.tagName+'.'+e.className).slice(0,10)")
            monkeypatch.setattr(config, "GEMINI_API_KEY", "test-render-only")
            page.goto(base + "/ai/image-screening")
            monkeypatch.setattr(config, "GEMINI_API_KEY", "")
            expect(page.locator("#ai-language")).to_have_value("kn")
            page.set_input_files("#file", dict(name="screen.png",mimeType="image/png",buffer=make_img("PNG")))
            expect(page.locator("#preview img")).to_be_visible()
            page.evaluate("""() => {
                const transfer = new DataTransfer();
                transfer.items.add(document.querySelector('#file').files[0]);
                document.querySelector('#preview').replaceChildren();
                document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: transfer}));
            }""")
            expect(page.locator("#preview img")).to_be_visible()
            page.fill("#image-question", "ಈ ಚಿತ್ರವನ್ನು ವಿಶ್ಲೇಷಿಸಿ.")
            page.check("#consent")
            page.click("#analyse")
            expect(page.locator("#form-error")).to_contain_text("ಕೀ ಇಲ್ಲ")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.evaluate(
                "[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth).map(e=>e.tagName+'.'+e.className).slice(0,10)")
            page.select_option("#ai-language", "en")
            page.click("#analyse")
            expect(page.locator("#form-error")).to_contain_text("API key missing")
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
