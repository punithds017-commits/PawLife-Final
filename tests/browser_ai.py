from threading import Thread
from werkzeug.serving import make_server
import test_ai
from test_gemini import response
import config
from services import gemini_service

client = test_ai.client


def test_assistant_ui(client, monkeypatch):
    import app
    from playwright.sync_api import sync_playwright

    test_ai.login(client, "browser@example.org")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-placeholder")

    def stream(*args):
        if args[0] == "Cancel this":
            import time

            time.sleep(2)
        yield response(answer="**Hello** <img src=x onerror=alert(1)>")

    monkeypatch.setattr(gemini_service, "stream", stream)
    server = make_server("127.0.0.1", 0, app.app, threaded=True)
    thread = Thread(target=server.serve_forever)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.context.add_cookies(
                [
                    dict(
                        name="session",
                        value=client.get_cookie("session").value,
                        url=base,
                    )
                ]
            )
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda r: (
                    r.continue_() if r.request.url.startswith(base) else r.abort()
                ),
            )
            page.add_init_script("""navigator.mediaDevices.getDisplayMedia=async()=>{
                const c=document.createElement('canvas'); c.width=c.height=500;
                c.getContext('2d').fillRect(0,0,500,500);
                window.share=c.captureStream(10);return share;
            }""")
            for w in (1440, 820, 390):
                page.set_viewport_size({"width": w, "height": 850})
                page.goto(base + "/ai/assistant")
                assert not errors, errors
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth+1"
                ), w
            page.select_option("#language", "kn")
            page.reload()
            assert page.input_value("#language") == "kn"
            assert page.inner_text("#send") == "ಕಳುಹಿಸಿ"
            assert page.evaluate(
                "document.fonts.load('16px \"Noto Sans Kannada\"', 'ಕನ್ನಡ').then(f=>f.length>0)"
            )
            for w in (1440, 390):
                page.set_viewport_size({"width": w, "height": 850})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth+1"
                ), w
            page.fill("#msg", "ನನ್ನ ನಾಯಿ ಉಸಿರಾಡುತ್ತಿಲ್ಲ")
            page.click("#send")
            page.wait_for_selector(".level-emergency")
            assert "ತುರ್ತು ಪರಿಸ್ಥಿತಿ" in page.inner_text("#log")
            page.select_option("#language", "auto")
            page.reload()
            assert page.input_value("#language") == "auto"
            assert "ನನ್ನ ನಾಯಿ ಉಸಿರಾಡುತ್ತಿಲ್ಲ" in page.inner_text("#log")
            page.on("dialog", lambda d: d.accept())
            page.click(".ai-history summary")
            page.click("#delete-chat")
            page.wait_for_function(
                "document.querySelector('#threads').options.length===1"
            )
            page.click(".ai-history summary")
            page.select_option("#language", "en")
            page.fill("#msg", "How to groom?")
            page.click("#send")
            page.wait_for_selector(".regenerate")
            assert not page.locator("#log img").count()
            page.click(".regenerate")
            page.wait_for_function("document.querySelectorAll('#log strong').length>=2")
            page.click("#clear")
            page.click(".ai-history summary")
            page.select_option("#threads", index=1)
            page.get_by_text("Copy response").first.wait_for()

            page.click("#delete-chat")
            page.wait_for_function(
                "document.querySelector('#threads').options.length===1"
            )
            for field in ["camera-file", "photo-file", "screen-file"]:
                page.set_input_files(
                    "#" + field,
                    dict(
                        name="photo.png",
                        mimeType="image/png",
                        buffer=test_ai.make_img("PNG"),
                    ),
                )
                page.wait_for_selector("#preview")
                if field == "camera-file":
                    page.click("#remove-image")
                else:
                    page.click("#send")
                    page.wait_for_selector("#preview", state="hidden")
            page.click("#capture-screen")
            page.wait_for_selector("#preview")
            assert page.evaluate("share.getTracks()[0].readyState==='ended'")
            assert not errors, errors
            page.click("#remove-image")
            for event in ("drop", "paste"):
                page.evaluate(
                    """event=>{
                    const dt=new DataTransfer();
                    dt.items.add(new File(['preview'],'test.png',{type:'image/png'}));
                    document.querySelector('#chat').dispatchEvent(event==='drop'?
                        new DragEvent(event,{dataTransfer:dt,bubbles:true}):
                        new ClipboardEvent(event,{clipboardData:dt,bubbles:true}));
                }""",
                    event,
                )
                page.wait_for_selector("#preview")
                page.click("#remove-image")
            page.fill("#msg", "Cancel this")
            page.click("#send")
            page.click("#stop")
            page.get_by_text("Generation stopped.").wait_for()
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        thread.join()
