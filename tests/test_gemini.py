import io
import json
from types import SimpleNamespace
import pytest
import config
import test_ai
from test_ai import add_pet, login, make_img
from services import gemini_service as gemini

client = test_ai.client


def response(**changes):
    obj = dict.fromkeys(gemini.FIELDS, "")
    obj.update(
        answer="Sample answer",
        urgency="Moderate",
        consult_vet=True,
        next_steps="Contact a veterinarian.",
        limitations="Image quality",
        visible_text="Sample report",
    )
    obj.update(changes)
    return json.dumps(obj)


@pytest.fixture
def calls(monkeypatch):
    from google.genai.models import Models

    requests = []

    def generate(self, **kwargs):
        requests.append(kwargs["contents"].parts)
        prompt = json.loads(kwargs["contents"].parts[0].text)
        if prompt["language"] == "Kannada":
            # Exercise serialization with existing UI labels and unmodified source text.
            labels = gemini.LABELS["kn"]
            data = response(
                answer=labels[0],
                next_steps=labels[4],
                limitations=labels[6],
                visible_text=prompt["question"],
            )
        else:
            data = response()
        yield SimpleNamespace(text=data[:20])
        yield SimpleNamespace(text=data[20:])

    monkeypatch.setattr(Models, "generate_content_stream", generate)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-placeholder")
    return requests


def test_stream_history(client, calls):
    h = {"X-CSRF-Token": login(client, "one@example.org")}
    add_pet(client)
    r = client.post(
        "/api/ai/chat",
        json=dict(message="How to groom?", pet_id=1),
        headers={**h, "Accept": "application/x-ndjson"},
    )
    events = list(map(json.loads, r.data.splitlines()))
    assert events[-1]["event"] == "complete", events
    cid = events[-1]["conversation_id"]
    profile = json.loads(calls[0][0].text)["profile"]
    assert profile["breed"] == "Lab" and "name" not in profile
    r = client.post(
        "/api/ai/chat",
        json=dict(message="How often?", language="kn", pet_id=1, conversation_id=cid),
        headers=h,
    )
    assert r.status_code == 200
    prompt = json.loads(calls[-1][0].text)
    assert prompt["language"] == "Kannada" and "groom" in str(prompt["history"])
    path = f"/api/ai/history/chat-{cid}"
    assert len(client.get(path).json["messages"]) == 4
    import app

    other = app.app.test_client()
    h2 = {"X-CSRF-Token": login(other, "two@example.org")}
    assert other.get(path).status_code == 404
    assert other.delete(path, headers=h2).status_code == 404
    assert other.post(
        "/api/ai/chat", json=dict(message="Hello", pet_id=1), headers=h2
    ).status_code in (400, 403, 404)
    assert len(calls) == 2
    assert client.delete(path, headers=h).status_code == 200
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("kind", ["image", "screen"])
def test_upload(client, calls, kind):
    h = {"X-CSRF-Token": login(client, "photo@example.org")}
    url = "/api/ai/analyze-" + kind
    assert client.post(url, data={}).status_code in (400, 403)
    assert (
        client.post(
            url, headers=h, data={"image": (io.BytesIO(b"invalid"), "fake.jpg")}
        ).status_code
        == 400
    )
    r = client.post(
        url, headers=h, data={"image": (io.BytesIO(make_img("PNG")), "test.png")}
    )
    assert r.json["analysis"]["visible_text"] == "Sample report", r.json
    assert calls[0][1].inline_data.data.startswith(bytes([255, 216]))


def test_safety_and_failure(client, calls, monkeypatch):
    from google.genai.models import Models

    h = {"X-CSRF-Token": login(client, "safe@example.org")}

    def ask(message):
        return client.post("/api/ai/chat", headers=h, json=dict(message=message))

    assert ask("my dog can't breathe").json["urgency"] == "emergency"
    assert not calls

    def fail(*args, **kwargs):
        error = RuntimeError("sensitive")
        error.code = 429
        raise error

    monkeypatch.setattr(Models, "generate_content_stream", fail)
    r = ask("Explain grooming")
    assert r.status_code == 429 and b"sensitive" not in r.data
    for raw in ["{}", response(answer="Give 10 mg/kg twice daily")]:
        with pytest.raises(gemini.Failure):
            gemini.parse(raw, "image", "en")


PROMPTS = [
    "ನನ್ನ ನಾಯಿಗೆ ಜ್ವರ ಬಂದಿದೆ. ಏನು ಮಾಡಬೇಕು?",
    "ನನ್ನ ನಾಯಿ ಊಟ ಮಾಡುತ್ತಿಲ್ಲ. ಇದಕ್ಕೆ ಕಾರಣವೇನು?",
    "ನಾಯಿಗಳಿಗೆ ಯಾವ ಆಹಾರ ಒಳ್ಳೆಯದು?",
    "ನನ್ನ ನಾಯಿಯ ಚರ್ಮದಲ್ಲಿ ಕೆಂಪು ಕಲೆಗಳಿವೆ.",
    "ಈ ಚಿತ್ರವನ್ನು ವಿಶ್ಲೇಷಿಸಿ.",
    "ಈ ವೈದ್ಯಕೀಯ ವರದಿಯನ್ನು ಕನ್ನಡದಲ್ಲಿ ವಿವರಿಸಿ.",
    "Nanna nayige jwara bandide enu madabeku?",
    "My dog is not eating. Explain in Kannada.",
    "ನನ್ನ dog ಗೆ skin infection ಇದೆ. ಏನು ಮಾಡಬೇಕು?",
]


@pytest.mark.parametrize("idx", range(9))
def test_kannada_transport(client, calls, idx):
    text = PROMPTS[idx]
    headers = {
        "X-CSRF-Token": login(client, "language@example.org"),
        "Accept": "application/x-ndjson",
    }
    path = {4: "analyze-image", 5: "analyze-screen"}.get(idx, "chat")
    data = dict(message=text, language="auto")
    if path != "chat":
        data["image"] = (io.BytesIO(make_img("PNG")), "probe.png")
    res = client.post("/api/ai/" + path, data=data, headers=headers)
    events = list(map(json.loads, res.data.splitlines()))
    event = events[-1]
    assert event["language"] == "kn" and event["event"] == "complete"
    assert "ಉತ್ತರ".encode() in res.data
    prompt = json.loads(calls[0][0].text)
    assert prompt["language"] == "Kannada" and prompt["question"] == text
    assert any(e["event"] == "section" for e in events)
    items = client.get("/api/ai/history/chat-" + str(event["conversation_id"])).json[
        "messages"
    ]
    assert items[0]["content"] == text and items[1]["language"] == "kn"
    assert text in items[1]["content"]


def test_explicit_override_and_safety(client, calls):
    h = {"X-CSRF-Token": login(client, "choice@example.org")}
    for text, choice, expected in [
        (PROMPTS[0], "en", "en"),
        ("How often?", "kn", "kn"),
        ("How often?", "auto", "en"),
    ]:
        r = client.post(
            "/api/ai/chat", json=dict(message=text, language=choice), headers=h
        )
        assert r.json["language"] == expected
    for text in ("ನನ್ನ ನಾಯಿ ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "Nanna nayige usirata kashta"):
        assert (
            gemini.guard(text, gemini.resolve_language(text, "auto"))["reply"]
            == gemini.URGENT_KN
        )
    with pytest.raises(gemini.WrongLanguage):
        gemini.parse(response(), "screen", "kn")
