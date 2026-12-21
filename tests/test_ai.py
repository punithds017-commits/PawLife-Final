import io, re, sqlite3, sys, os
import pytest
from PIL import Image, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import config
from ai import safety, knowledge
from services import image_service, chat_service


# ---------- helpers ----------
def make_img(fmt="JPEG", size=(400, 400), blur=False, dark=False):
    import random
    random.seed(1)
    img = Image.effect_noise(size, 60).convert("RGB") if not dark else Image.new("RGB", size, (5, 5, 5))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(25))
    b = io.BytesIO(); img.save(b, fmt); return b.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import app as pawapp, ai_routes
    db = str(tmp_path / "t.db")
    monkeypatch.setattr(pawapp, "DB", db)
    pawapp.init_db()
    c = sqlite3.connect(db); c.executescript(ai_routes.AI_SCHEMA); c.close()
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    monkeypatch.setattr(config, "IMAGE_INFERENCE_URL", "")
    ai_routes._hits.clear()
    pawapp.app.config["TESTING"] = True
    return pawapp.app.test_client()


def login(client, email):
    client.get("/register")
    with client.session_transaction() as sess: token = sess["csrf"]
    client.post("/register", data={"csrf":token,"name": email, "email": email, "password": "test-only-password"})
    html = client.get("/ai/assistant").get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def add_pet(client, name="Rex"):
    with client.session_transaction() as sess: token = sess["csrf"]
    client.post("/dogs", data={"csrf":token,"pet_type": "Dog", "name": name, "breed": "Lab", "age": "3", "weight": "20", "blood": "Unknown"})


# ==========================================================================
# Safety rules
# ==========================================================================
@pytest.mark.parametrize("t", ["my dog can't breathe", "she is having a seizure", "my dog ate chocolate",
                               "bleeding heavily from the leg", "my cat cannot pee"])
def test_emergency_detected(t):
    assert safety.is_emergency(t)

@pytest.mark.parametrize("t", ["how much paracetamol can I give", "can I give my dog ibuprofen", "what dose of amoxicillin 250 mg"])
def test_medication_detected(t):
    assert safety.is_medication_request(t)

def test_normal_question_not_flagged():
    t = "how often should I feed my puppy"
    assert not safety.is_emergency(t) and not safety.is_medication_request(t)

def test_output_filter_blocks_dose():
    assert safety.output_is_unsafe("Give 10 mg/kg twice daily")


# ==========================================================================
# BM25 retrieval
# ==========================================================================
@pytest.mark.parametrize("query,species,expected_id_prefix", [
    ("my dog has not eaten today", "dog", "dog-001"),
    ("puppy vaccinations", "dog", "dog-003"),
    ("my cat is vomiting", "cat", "cat-002"),
    ("can dogs eat grapes", None, "both-012"),
    ("how do paw points work", None, "both-034"),
    ("book a vet consultation", None, "both-033"),
    ("my dog is limping", "dog", "dog-013"),
    ("my cat is hiding", "cat", "cat-008"),
    ("blood donation", None, "both-032"),
    # Regression: synonym variants ("feed"/"food" → "feeding") must score correctly
    ("what should I feed my dog", "dog", "dog-004"),
    ("dog food", "dog", "dog-004"),
    ("how to feed a dog", "dog", "dog-004"),
])
def test_retrieval_top_hit(query, species, expected_id_prefix):
    results = knowledge.search(query, species, min_score=5.0)
    assert results, f"No results for: {query!r}"
    # Semantic search may reorder results; the expected item must be in the top-3.
    ids = [r["id"] for r in results[:3]]
    assert expected_id_prefix in ids, (
        f"Expected {expected_id_prefix} in top-3, got {ids} for query {query!r}"
    )

def test_retrieval_no_match_for_irrelevant_query():
    # Non-pet question should return empty (below threshold)
    results = knowledge.search("what is the capital of france", min_score=5.0)
    assert results == []

def test_retrieval_species_filter():
    dog_res = knowledge.search("not eating", "dog")
    cat_res = knowledge.search("not eating", "cat")
    assert all(r["species"] in ("dog", "both") for r in dog_res)
    assert all(r["species"] in ("cat", "both") for r in cat_res)

def test_retrieval_typo_tolerance():
    # "limpng" should still find the limping article (in top-3)
    results = knowledge.search("my dog is limpng", "dog", min_score=5.0)
    ids = [r["id"] for r in results[:3]]
    assert "dog-013" in ids, f"Expected dog-013 in top-3, got {ids}"

def test_knowledge_base_has_enough_entries():
    assert len(knowledge.ITEMS) >= 60

def test_detect_species():
    assert knowledge.detect_species("my puppy is sick") == "dog"
    assert knowledge.detect_species("my kitten") == "cat"
    assert knowledge.detect_species("my pet", "Cat") == "cat"
    assert knowledge.detect_species("my pet") is None


# ==========================================================================
# Offline chat service
# ==========================================================================
def test_chat_input_validation():
    with pytest.raises(chat_service.ChatInputError): chat_service.clean_message("   ")
    with pytest.raises(chat_service.ChatInputError): chat_service.clean_message("x" * 5000)
    with pytest.raises(chat_service.ChatInputError): chat_service.clean_message(None)

def test_chat_greet_intent():
    r = chat_service.answer("hello")
    assert r["source"] == "intent" and r["urgency"] == "routine"
    assert "pet" in r["reply"].lower() or "paw" in r["reply"].lower()

def test_chat_thanks_intent():
    r = chat_service.answer("thanks!")
    assert r["source"] == "intent"

def test_chat_help_intent():
    r = chat_service.answer("what can you do")
    assert r["source"] == "intent" and "feeding" in r["reply"].lower()

def test_chat_nav_consult():
    r = chat_service.answer("how do I book an appointment")
    assert r["source"] == "intent" and "consult" in r["reply"].lower()

def test_chat_nav_paw_points():
    r = chat_service.answer("how do paw points work")
    # Either intent or faq hit is acceptable
    assert "points" in r["reply"].lower() or "shop" in r["reply"].lower()

def test_chat_faq_hit_no_llm():
    r = chat_service.answer("my dog has not eaten today")
    assert r["source"] == "faq" and "24 hours" in r["reply"]

def test_chat_faq_hit_with_pet_personalised():
    pet = {"name": "Max", "pet_type": "Dog", "id": 1}
    r = chat_service.answer("my dog has not eaten", pet=pet)
    assert "Max" in r["reply"]

def test_chat_triage_urgent_flag():
    r = chat_service.answer("my cat has been vomiting for 3 days")
    assert r["urgency"] == "soon"

def test_chat_no_match_returns_no_answer():
    r = chat_service.answer("tell me a joke about robots")
    assert r["source"] == "no_match"
    assert "vet" in r["reply"].lower()

def test_chat_emergency_skips_offline_engine():
    r = chat_service.answer("my dog is having a seizure")
    assert r["urgency"] == "emergency" and r["source"] == "safety_rule"

def test_chat_medication_blocked():
    r = chat_service.answer("how much paracetamol for my dog")
    assert r["source"] == "safety_rule"

def test_chat_emergency_skips_model(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "k"); monkeypatch.setattr(config, "LLM_MODEL", "m")
    monkeypatch.setattr(chat_service, "_call_llm", lambda *a: pytest.fail("model must not be called"))
    r = chat_service.answer("my dog is having a seizure")
    assert r["urgency"] == "emergency"

def test_chat_provider_failure_falls_back(monkeypatch):
    import requests
    monkeypatch.setattr(config, "LLM_API_KEY", "k"); monkeypatch.setattr(config, "LLM_MODEL", "m")
    def boom(*a): raise requests.Timeout()
    monkeypatch.setattr(chat_service, "_call_llm", boom)
    r = chat_service.answer("my dog has not eaten today")
    # falls back to offline -> faq hit
    assert r["reply"]  # something is returned

def test_chat_unsafe_model_output_replaced(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "k"); monkeypatch.setattr(config, "LLM_MODEL", "m")
    monkeypatch.setattr(chat_service, "_call_llm", lambda *a: "Give 5 mg/kg of it")
    assert chat_service.answer("tell me about grooming")["source"] == "output_filter"


# ==========================================================================
# Local ONNX model
# ==========================================================================
def test_local_model_available():
    from services import local_model
    assert local_model.model_available(), "models/pet_health.onnx missing – run tools/extend_kb.py script"

def test_local_model_predict():
    from services import local_model
    import numpy as np
    rng = np.random.default_rng(0)
    arr = rng.integers(80, 180, (300, 300, 3), dtype="uint8")
    img = Image.fromarray(arr)
    result = local_model.predict(img)
    assert "scores" in result and "model_version" in result
    scores = result["scores"]
    assert all(0.0 <= v <= 1.0 for v in scores.values())
    assert abs(sum(scores.values()) - 1.0) < 0.01, "probabilities must sum to 1"

def test_is_demo_model_returns_bool():
    """is_demo_model() must return a bool regardless of which model is loaded."""
    from services import local_model
    result = local_model.is_demo_model()
    assert isinstance(result, bool)

def test_is_demo_model_true_for_smoke_test():
    """The shipped model (smoke-test-v0) must be identified as a demo model."""
    from services import local_model
    # The smoke-test model is present in the repo; is_demo_model() should return True.
    if local_model.model_available():
        result = local_model.is_demo_model()
        import json
        with open(local_model._META_PATH, encoding="utf-8") as f:
            version = json.load(f).get("model_version", "")
        if version.startswith("smoke-test"):
            assert result is True, "smoke-test model should be identified as demo"
        else:
            assert result is False, "trained model should NOT be identified as demo"

def test_local_model_inference_via_image_service(monkeypatch):
    """With no remote URL, screen() should use the local ONNX model (smoke-test or trained)."""
    monkeypatch.setattr(config, "IMAGE_INFERENCE_URL", "")
    import numpy as np
    rng = np.random.default_rng(0)
    arr = rng.integers(80, 180, (300, 300, 3), dtype="uint8")
    img = Image.fromarray(arr)
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=90); jpeg = buf.getvalue()
    r = image_service.screen(jpeg, "dog")
    # local ONNX model runs (smoke-test or trained) -> uncertain or completed
    assert r["status"] in ("uncertain", "completed")
    assert r["model_version"] is not None  # any non-None version string is valid


# ==========================================================================
# Image validation
# ==========================================================================
def test_valid_image_reencoded_without_exif():
    img = Image.open(io.BytesIO(make_img())); exif = img.getexif(); exif[0x010F] = "Camera"
    b = io.BytesIO(); img.save(b, "JPEG", exif=exif)
    out, issue = image_service.prepare_image(b.getvalue())
    assert not Image.open(io.BytesIO(out)).getexif()

def test_rejects_non_image_and_gif_and_small():
    for data in (b"not an image", make_img("GIF"), make_img(size=(50, 50))):
        with pytest.raises(image_service.ImageRejected): image_service.prepare_image(data)

def test_rejects_oversize(monkeypatch):
    monkeypatch.setattr(config, "MAX_IMAGE_MB", 0)
    with pytest.raises(image_service.ImageRejected): image_service.prepare_image(make_img())

def test_quality_flags():
    assert image_service.prepare_image(make_img(blur=True))[1]
    assert image_service.prepare_image(make_img(dark=True))[1]
    assert image_service.prepare_image(make_img())[1] is None


# ==========================================================================
# Remote inference handling (mocked)
# ==========================================================================
class FakeResp:
    def __init__(self, payload): self.payload = payload
    def raise_for_status(self): pass
    def json(self): return self.payload

def test_screen_remote_thresholds_and_validation(monkeypatch):
    # Disable local ONNX so the test checks the remote path.
    from services import local_model
    monkeypatch.setattr(local_model, "model_available", lambda: False)
    monkeypatch.setattr(config, "IMAGE_INFERENCE_URL", "http://x")
    import requests
    monkeypatch.setattr(requests, "post",
        lambda *a, **k: FakeResp({"scores": {"skin_irritation": 0.9, "normal_appearance": 0.1}, "model_version": "v1"}))
    r = image_service.screen(b"x", "dog")
    assert r["status"] == "completed" and r["predicted_category"] == "skin_irritation"

    monkeypatch.setattr(requests, "post",
        lambda *a, **k: FakeResp({"scores": {"skin_irritation": 0.4, "normal_appearance": 0.35}}))
    assert image_service.screen(b"x", "dog")["status"] == "uncertain"

    monkeypatch.setattr(requests, "post",
        lambda *a, **k: FakeResp({"scores": {"made_up_disease": 0.99}}))
    assert image_service.screen(b"x", "dog")["status"] == "unavailable"  # unknown class rejected

    assert image_service.screen(b"x", "dog", "The photo looks blurry.")["status"] == "unable_to_assess"


# ==========================================================================
# Routes (integration)
# ==========================================================================
def test_pages_and_api_need_login(client):
    assert client.get("/ai/assistant").status_code == 302
    assert client.post("/api/ai/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/ai/history").status_code == 401

def test_csrf_required(client):
    login(client, "a@x.com")
    assert client.post("/api/ai/chat", json={"message": "hi"}).status_code == 403

def test_chat_flow_ownership_and_history(client):
    tok = login(client, "a@x.com"); h = {"X-CSRF-Token": tok}
    r = client.post("/api/ai/chat", json={"message": "My dog has not eaten today"}, headers=h).get_json()
    cid = r["conversation_id"]; assert "24 hours" in r["reply"]
    assert client.post("/api/ai/chat", json={"message": ""}, headers=h).status_code == 400
    assert client.post("/api/ai/chat", json={"message": "hi", "pet_id": 999}, headers=h).status_code == 404
    assert client.post("/api/ai/chat", json={"message": "hi", "conversation_id": 999}, headers=h).status_code == 404
    em = client.post("/api/ai/chat", json={"message": "he is having a seizure", "conversation_id": cid}, headers=h).get_json()
    assert em["urgency"] == "emergency"
    # second user cannot touch the first user's conversation
    other = client.application.test_client(); t2 = login(other, "b@x.com")
    assert other.post("/api/ai/chat", json={"message": "hi", "conversation_id": cid}, headers={"X-CSRF-Token": t2}).status_code == 404
    assert other.delete(f"/api/ai/history/chat-{cid}", headers={"X-CSRF-Token": t2}).status_code == 404
    assert other.get("/api/ai/history", headers={"X-CSRF-Token": t2}).get_json()["conversations"] == []
    assert client.delete(f"/api/ai/history/chat-{cid}", headers=h).status_code == 200

def test_cannot_use_other_users_pet(client):
    t1 = login(client, "a@x.com"); add_pet(client)
    other = client.application.test_client(); t2 = login(other, "b@x.com")
    assert other.post("/api/ai/chat", json={"message": "hi", "pet_id": 1}, headers={"X-CSRF-Token": t2}).status_code == 404
    assert client.post("/api/ai/chat", json={"message": "grooming tips", "pet_id": 1}, headers={"X-CSRF-Token": t1}).status_code == 200

def test_chat_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "CHAT_RATE_PER_MIN", 2)
    tok = login(client, "a@x.com"); h = {"X-CSRF-Token": tok}
    codes = [client.post("/api/ai/chat", json={"message": "grooming"}, headers=h).status_code for _ in range(3)]
    assert codes == [200, 200, 429]

def post_image(c, tok, data, species="dog", **extra):
    form = {"species": species, "image": (io.BytesIO(data), "evil../name.php.jpg"), **extra}
    return c.post("/api/ai/image-screening", data=form, headers={"X-CSRF-Token": tok}, content_type="multipart/form-data")

def test_image_flow_with_local_model(client):
    """Local ONNX model is active; result should be uncertain or completed depending on model weights."""
    tok = login(client, "a@x.com")
    r = post_image(client, tok, make_img()); d = r.get_json()
    assert r.status_code == 200
    assert d["status"] in ("uncertain", "completed")  # depends on model weights
    assert d["model_version"] is not None  # any non-None version is valid (smoke-test or trained)

def test_image_flow_validation_errors(client):
    tok = login(client, "a@x.com")
    assert post_image(client, tok, b"junk").status_code == 400
    assert post_image(client, tok, make_img(), species="horse").status_code == 400
    assert post_image(client, tok, make_img(blur=True)).get_json()["status"] == "unable_to_assess"

def test_image_flow_emergency_signs(client):
    tok = login(client, "a@x.com")
    em = post_image(client, tok, make_img(), signs="seizure").get_json()
    assert em["emergency"] and "emergency" in em["emergency_message"].lower()

def test_image_flow_remote_model(client, monkeypatch):
    """When local model is absent, remote service is used."""
    from services import local_model
    monkeypatch.setattr(local_model, "model_available", lambda: False)
    monkeypatch.setattr(config, "IMAGE_INFERENCE_URL", "http://x")
    import requests
    monkeypatch.setattr(requests, "post",
        lambda *a, **k: FakeResp({"scores": {"wound_lesion": 0.8}, "model_version": "remote-v1"}))
    tok = login(client, "a@x.com")
    d = post_image(client, tok, make_img()).get_json()
    assert d["status"] == "completed" and d["analysis_id"]
    hist = client.get("/api/ai/history").get_json()["image_analyses"]
    assert hist
    assert client.delete(f"/api/ai/history/{hist[0]['id']}", headers={"X-CSRF-Token": tok}).status_code == 200

def test_oversize_upload_413(client, monkeypatch):
    tok = login(client, "a@x.com")
    monkeypatch.setitem(client.application.config,"MAX_CONTENT_LENGTH",1000)
    assert post_image(client, tok, make_img(size=(800, 800))).status_code == 413

def test_existing_pages_still_render(client):
    login(client, "a@x.com")
    for url in ("/dashboard", "/dogs", "/consult", "/shop", "/cart", "/requests", "/ai/assistant", "/ai/image-screening"):
        assert client.get(url).status_code == 200, url

def test_dashboard_has_ai_section(client):
    login(client, "a@x.com")
    html = client.get("/dashboard").get_data(as_text=True)
    assert "AI tools for your pet" in html
    assert "ai.assistant" in html or "/ai/assistant" in html
    assert "ai.image_screening" in html or "/ai/image-screening" in html

def test_assistant_page_shows_offline_badge(client):
    login(client, "a@x.com")
    html = client.get("/ai/assistant").get_data(as_text=True)
    # LLM not configured -> offline badge
    assert "Offline" in html
