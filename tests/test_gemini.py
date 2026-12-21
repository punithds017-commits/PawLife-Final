"""Exercise the real SDK serializer without contacting Google."""
import base64
import httpx
import pytest
import config
from services import gemini
from test_ai import client, login, make_img, post_image

QUESTIONS = [
    ("en", "My dog is not eating. What should I do?"),
    ("kn", "What food is suitable for a Labrador?"),
    ("kn", "ನನ್ನ ನಾಯಿಗೆ ಜ್ವರ ಬಂದಿದೆ. ಏನು ಮಾಡಬೇಕು?"),
    ("auto", "ನನ್ನ ನಾಯಿ ಊಟ ಮಾಡುತ್ತಿಲ್ಲ."),
    ("kn", "ನಾಯಿಗಳಿಗೆ ಯಾವ ಆಹಾರ ಒಳ್ಳೆಯದು?"),
    ("auto", "Nanna nayige jwara bandide enu madabeku?"),
    ("kn", "Nanna nayi oota madtilla."),
]


@pytest.fixture
def capture(monkeypatch, client):
    import json
    calls = []
    monkeypatch.setattr(config, "GEMINI_API_KEY", "dummy-secret")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)

    def send(_, request, **kwargs):
        calls.append(json.loads(request.content))
        return httpx.Response(200, request=request, json={"candidates": [
            {"content": {"role": "model", "parts": [{"text": "ಪರೀಕ್ಷೆ"}]}, "finishReason": "STOP"}]})
    monkeypatch.setattr(httpx.Client, "send", send)
    return calls


def test_questions_and_screenshot(client, capture):
    token = login(client, "test@x.com")
    cid = None
    for lang, question in QUESTIONS:
        r = client.post("/api/ai/chat", json=dict(message=question, language=lang, conversation_id=cid),
                        headers={"X-CSRF-Token": token})
        assert r.status_code == 200, r.json
        cid = r.json["conversation_id"]
        body = capture[-1]
        assert gemini.LANG[lang] in body["systemInstruction"]["parts"][0]["text"]
        assert body["contents"][-1]["parts"][0]["text"] == question
        assert len(body["contents"]) == min(len(capture)*2-1, 7)
    assert len(capture) == len(QUESTIONS)
    r = post_image(client, token, make_img("PNG"), species="", language="kn", message="ಈ ಚಿತ್ರವನ್ನು ವಿಶ್ಲೇಷಿಸಿ.")
    assert r.json["analysis"] == "ಪರೀಕ್ಷೆ"
    inline = capture[-1]["contents"][0]["parts"][1]["inlineData"]
    assert inline.get("mime_type", inline.get("mimeType")) == "image/jpeg", list(inline)
    assert base64.urlsafe_b64decode(inline["data"]).startswith(bytes.fromhex("ffd8ff"))
    assert post_image(client, token, b"bad", language="kn").status_code == 400
    assert len(capture) == 8


@pytest.mark.parametrize("status,code,count", [(429,"quota",1),(403,"key",1),(404,"model",1),
                                              (503,"server",3),(0,"network",3)])
def test_errors(client, capture, monkeypatch, status, code, count):
    def fail(_, request, **kwargs):
        capture.append(status)
        if not status:
            raise httpx.ConnectError("dummy-secret")
        return httpx.Response(status, request=request, json={"error": {"code":status, "message":"dummy-secret"}})
    monkeypatch.setattr(httpx.Client, "send", fail)
    token = login(client, "test@x.com")
    r = client.post("/api/ai/chat", json=dict(message="test", language="kn"), headers={"X-CSRF-Token":token})
    assert r.json == {"error":gemini.MESSAGES[code][1]}
    assert len(capture) == count
    assert client.get("/api/ai/history").json["conversations"] == []
