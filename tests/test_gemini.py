"""Exercise the real SDK serializer without contacting Google."""
import base64
import httpx
import pytest
import config
from services import gemini, chat_service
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
        assert chat_service.LANG[lang] in body["systemInstruction"]["parts"][0]["text"]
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

CHAT_QUESTIONS = [
    "Which are the types in cat blood?",
    "Which are the types in dog blood?",
    "What is DEA 1 positive?",
    "Can dogs donate blood to cats?",
    "What is the difference between cat and dog blood groups?",
    "What food is suitable for a Labrador?",
    "Why is my dog losing hair?",
    "How often should I groom my Persian cat?",
    "What are the signs of a veterinary emergency?",
    "How can I book an appointment in PawLife?",
    "Tell me more about the previous answer.",
    "ನನ್ನ ನಾಯಿಯನ್ನು ಆರೋಗ್ಯವಾಗಿಡಲು ಏನು ಮಾಡಬೇಕು?",
    "कुत्तों की देखभाल कैसे करें?",
]


def test_chat_routing(client, capture):
    headers = {"X-CSRF-Token": login(client, "test@x.com")}
    cid = None
    for i, question in enumerate(CHAT_QUESTIONS):
        response = client.post("/api/ai/chat", headers=headers,
                               json={"message": question, "conversation_id": cid})
        assert response.status_code == 200 and response.json["source"] == "gemini"
        cid = response.json["conversation_id"]
        assert len(capture) == i + 1
        contents = capture[-1]["contents"]
        assert contents[-1]["parts"][0]["text"] == question
        if i:
            assert contents[-2]["role"] == "model"
            assert contents[-3]["parts"][0]["text"] == CHAT_QUESTIONS[i-1]


def test_profile(capture):
    chat_service.answer("wht shud i feed her?", pet={"name": "Mia", "pet_type": "Cat",
                                                     "breed": "Persian", "user_id": "private"})
    system = capture[-1]["systemInstruction"]["parts"][0]["text"]
    assert "Persian" in system and "private" not in system


@pytest.mark.parametrize("mode,status", [("timeout", 504), ("empty", 502)])
def test_chat_no_reply(client, capture, monkeypatch, mode, status):
    def send(_, request, **kwargs):
        if mode == "timeout":
            raise httpx.ReadTimeout("dummy-secret")
        return httpx.Response(200, request=request, json={"candidates": []})

    monkeypatch.setattr(httpx.Client, "send", send)
    headers = {"X-CSRF-Token": login(client, "test@x.com")}
    r = client.post("/api/ai/chat", headers=headers, json={"message": "hello"})
    assert r.status_code == status and "dummy-secret" not in r.json["error"]
    assert client.get("/api/ai/history").json["conversations"] == []


def test_live_chat():
    """Run explicitly with PAWLIFE_LIVE_CHAT=1. Review printed replies for relevance."""
    import os
    if os.getenv("PAWLIFE_LIVE_CHAT") != "1":
        pytest.skip("Live Gemini generation is opt-in")
    history = []
    for question in CHAT_QUESTIONS:
        result = chat_service.answer(question, history[-config.CHAT_HISTORY_TURNS:])
        reply = result["reply"]
        print(question, reply, sep="\n")
        assert result["source"] == "gemini" and reply
        if len(history) == 2:
            assert reply != history[-1]["content"]
        history.extend([{"role": "user", "content": question}, {"role": "assistant", "content": reply}])
