"""AI blueprint: pages, chat + image-screening APIs, and per-user history.
Wired into app.py with init_ai(); the existing modules are not touched."""
import secrets, sqlite3, time, hmac, datetime as dt
from collections import defaultdict, deque
from functools import wraps
from threading import Lock
from flask import Blueprint, g, jsonify, render_template, request, session, redirect, url_for, flash

import config
from ai import safety
from services import gemini, chat_service, image_service, storage_service

AI_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_conversations(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS ai_messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES ai_conversations(id),
  role TEXT NOT NULL CHECK(role IN ('user','assistant')), content TEXT NOT NULL, created_at TEXT);
CREATE TABLE IF NOT EXISTS ai_image_analyses(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), pet_id INTEGER,
  species TEXT, status TEXT, predicted_category TEXT, model_score REAL, uncertain INTEGER, model_version TEXT,
  created_at TEXT, image_reference TEXT);
CREATE INDEX IF NOT EXISTS idx_ai_conv_user ON ai_conversations(user_id);
CREATE INDEX IF NOT EXISTS idx_ai_msg_conv ON ai_messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_ai_img_user ON ai_image_analyses(user_id);
"""

_hits = defaultdict(deque)
_active = set()
_guard = Lock()


def single_request(view):
    """One simultaneous AI submission per account and tool in this worker."""
    @wraps(view)
    def guarded():
        key = (g.user["id"], view.__name__)
        with _guard:
            if key in _active:
                raise gemini.Failure("rate", 429)
            _active.add(key)
        try:
            return view()
        finally:
            with _guard:
                _active.discard(key)
    return guarded


def _rate_limited(key, limit):
    """In-memory sliding window (per process). Use Flask-Limiter + Redis if you deploy several workers."""
    now, q = time.time(), _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _err(message, status):
    return jsonify({"error": message}), status


def init_ai(app, db_path, get_db):
    con = sqlite3.connect(db_path)
    con.executescript(AI_SCHEMA)
    con.commit(); con.close()
    app.config["MAX_CONTENT_LENGTH"] = (config.MAX_IMAGE_MB + 1) * 1024 * 1024
    app.json.ensure_ascii = False
    bp = Blueprint("ai", __name__)

    @bp.context_processor
    def ai_settings():
        return {"gemini_ready": bool(config.GEMINI_API_KEY)}

    @bp.errorhandler(gemini.Failure)
    def gemini_error(exc):
        data = request.get_json(silent=True) or request.form
        if not hasattr(data, "get"):
            data = {}
        return _err(gemini.localized(exc.code, data.get("language", "auto"),
                                     str(data.get("message", ""))), exc.status)

    @app.context_processor
    def _csrf():
        session.setdefault("csrf", secrets.token_urlsafe(32))
        return {"csrf_token": session["csrf"]}

    @bp.app_errorhandler(413)
    def _too_big(_):
        if request.path.startswith("/api/ai/"):
            return _err(gemini.localized("image", request.headers.get("X-Language")), 413)
        return "Request too large", 413

    def api(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                return _err("Please log in again.", 401)
            if request.method != "GET":
                sent, real = request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")
                if not real or not hmac.compare_digest(sent, real):
                    return _err("Your session expired. Refresh the page and try again.", 403)
            return f(*a, **k)
        return w

    def page(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                flash("Please log in first."); return redirect(url_for("login"))
            return f(*a, **k)
        return w

    def owned_pet(pet_id):
        if pet_id in (None, "", 0):
            return None
        try:
            pid = int(pet_id)
        except (TypeError, ValueError):
            raise LookupError
        pet = get_db().execute("SELECT * FROM dogs WHERE archived=0 AND id=? AND user_id=?", (pid, g.user["id"])).fetchone()
        if not pet:
            raise LookupError
        return pet

    def my_pets():
        return get_db().execute("SELECT id,name,pet_type FROM dogs WHERE archived=0 AND user_id=? ORDER BY name", (g.user["id"],)).fetchall()

    # ---- pages ---------------------------------------------------------------
    @bp.get("/ai/assistant")
    @page
    def assistant():
        db = get_db()
        conversations = db.execute("""SELECT c.id,(SELECT content FROM ai_messages WHERE conversation_id=c.id
            AND role='user' ORDER BY id LIMIT 1) title FROM ai_conversations c WHERE user_id=?
            ORDER BY updated_at DESC,id DESC LIMIT 50""",(g.uid,)).fetchall()
        conv = conversations[0] if conversations else None
        if "chat" in request.args:
            conv=next((c for c in conversations if str(c["id"])==request.args["chat"]),None)
        msgs = []
        if conv:
            msgs = [dict(r) for r in db.execute(
                "SELECT role, content FROM ai_messages WHERE conversation_id=? ORDER BY id", (conv["id"],))]
        # ?prefill= comes from "Ask AI about this result" on the image screening page
        prefill = request.args.get("prefill", "")[:500]
        from ai.knowledge import ITEMS as _KB_ITEMS
        return render_template("ai_assistant.html", pets=my_pets(), conversation_id=conv["id"] if conv else None,
                               conversations=conversations, messages=msgs, max_chars=config.CHAT_MAX_CHARS,
                               llm_ready=chat_service.llm_configured(),
                               local_llm_ready=chat_service.local_llm_available(),
                               prefill=prefill, kb_size=len(_KB_ITEMS))

    @bp.get("/ai/image-screening")
    @page
    def image_screening():
        from services import local_model
        _model_ready = local_model.model_available() or bool(config.IMAGE_INFERENCE_URL)
        _model_is_demo = local_model.is_demo_model()
        return render_template("ai_image_screening.html", pets=my_pets(), signs=safety.EMERGENCY_SIGNS,
                               config_chars=config.CHAT_MAX_CHARS, max_mb=config.MAX_IMAGE_MB, store_images=config.STORE_IMAGES,
                               model_ready=_model_ready, model_is_demo=_model_is_demo)

    # ---- chat ----------------------------------------------------------------
    @bp.post("/api/ai/chat")
    @api
    @single_request
    def chat():
        if _rate_limited(("chat", g.user["id"]), config.CHAT_RATE_PER_MIN):
            raise gemini.Failure("rate", 429)
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return _err("Invalid request", 400)
        try:
            message = chat_service.clean_message(data.get("message"))
        except chat_service.ChatInputError as e:
            return _err(str(e), 400)
        try:
            pet = owned_pet(data.get("pet_id"))
        except LookupError:
            return _err("That pet was not found on your account.", 404)

        db, uid = get_db(), g.user["id"]
        conv_id = data.get("conversation_id")
        if conv_id:
            ok = db.execute("SELECT id FROM ai_conversations WHERE id=? AND user_id=?", (conv_id, uid)).fetchone() \
                if isinstance(conv_id, int) else None
            if not ok:
                return _err("Conversation not found.", 404)

        # History comes from the server, so the browser cannot forge assistant turns.
        history = [dict(r) for r in db.execute(
            "SELECT role, content FROM ai_messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
            (conv_id, config.CHAT_HISTORY_TURNS))][::-1]
        local = account_answer(db, uid, message) if not safety.is_emergency(message) else None
        if local:
            result = dict(reply="PawLife records: " + local, source="pawlife", disclaimer="", urgency="routine")
        elif config.GEMINI_API_KEY or "language" in data:
            history = [m for m in history if not m["content"].startswith("PawLife records: ")]
            lang = data.get("language", "auto")
            if lang not in ("auto", "kn", "en", "hi"):
                return _err("Invalid language", 400)
            reply = gemini.generate(message, lang, history, species=pet["pet_type"].lower() if pet else "")
            result = dict(reply=reply, source="gemini", disclaimer="",
                          urgency="emergency" if safety.is_emergency(message) else "routine")
        else:
            result = chat_service.answer(message, history, pet)
        if not conv_id:
            conv_id = db.execute("INSERT INTO ai_conversations(user_id,created_at,updated_at) VALUES(?,?,?)",
                                 (uid, _now(), _now())).lastrowid
        db.execute("INSERT INTO ai_messages(conversation_id,role,content,created_at) VALUES(?,?,?,?)", (conv_id, "user", message, _now()))
        db.execute("INSERT INTO ai_messages(conversation_id,role,content,created_at) VALUES(?,?,?,?)", (conv_id, "assistant", result["reply"], _now()))
        db.execute("UPDATE ai_conversations SET updated_at=? WHERE id=?", (_now(), conv_id))
        db.commit()
        return jsonify({"source": result.get("source"), "reply": result["reply"], "urgency": result["urgency"],
                        "disclaimer": result["disclaimer"], "conversation_id": conv_id,
                        "follow_up": result.get("follow_up", []),
                        "topic": result.get("topic", "")})

    # ---- image screening -----------------------------------------------------
    @bp.post("/api/ai/image-screening")
    @api
    @single_request
    def screening():
        if _rate_limited(("img", g.user["id"]), config.IMAGE_RATE_PER_MIN):
            raise gemini.Failure("rate", 429)
        species = (request.form.get("species") or "").lower()
        use_gemini = bool(config.GEMINI_API_KEY) or "language" in request.form
        lang = request.form.get("language", "auto")
        question = request.form.get("message", "").strip()
        if lang not in ("auto", "kn", "en", "hi") or len(question) > config.CHAT_MAX_CHARS:
            return _err("Invalid language or question length", 400)
        if species not in image_service.SPECIES and not (use_gemini and not species):
            return _err("Choose dog or cat. Other species are not supported yet.", 400)
        try:
            pet = owned_pet(request.form.get("pet_id"))
        except LookupError:
            return _err("That pet was not found on your account.", 404)
        f = request.files.get("image")
        if not f:
            raise gemini.Failure("image", 400)
        try:
            jpeg, issue = image_service.prepare_image(f.read(config.MAX_IMAGE_MB * 1024 * 1024 + 1))
        except image_service.ImageRejected as e:
            if use_gemini:
                raise gemini.Failure("image", 400)
            return _err(str(e), 400)
        signs = [s for s in request.form.getlist("signs") if s in safety.EMERGENCY_SIGNS]
        if use_gemini:
            if signs:
                question += "\nEmergency signs: " + ", ".join(safety.EMERGENCY_SIGNS[s] for s in signs)
            analysis = gemini.generate(question, lang, jpeg=jpeg, species=species)
            result = dict(status="Gemini", analysis=analysis, predicted_category=None,
                          model_score=None, uncertain=True, model_version=config.GEMINI_MODEL)
        else:
            result = image_service.screen(jpeg, species, issue)
        result["emergency"] = bool(signs)
        result["emergency_message"] = safety.EMERGENCY_REPLY if signs else None
        result["disclaimer"] = "AI-assisted image screening only. It is not a veterinary diagnosis."

        result["analysis_id"] = None
        if result["status"] != "unavailable":
            ref = storage_service.save_private(g.user["id"], jpeg) if config.STORE_IMAGES else None
            cur = get_db().execute(
                "INSERT INTO ai_image_analyses(user_id,pet_id,species,status,predicted_category,model_score,uncertain,model_version,created_at,image_reference) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (g.user["id"], pet["id"] if pet else None, species, result["status"], result["predicted_category"],
                 result["model_score"], int(result["uncertain"]), result["model_version"], _now(), ref))
            get_db().commit()
            result["analysis_id"] = cur.lastrowid
        return jsonify(result)

    # ---- history -------------------------------------------------------------
    @bp.delete("/api/ai/history")
    @api
    def clear_all_history():
        """Delete all image-screening records for the current user."""
        db, uid = get_db(), g.user["id"]
        rows = db.execute("SELECT image_reference FROM ai_image_analyses WHERE user_id=?", (uid,)).fetchall()
        for row in rows:
            storage_service.delete(row["image_reference"])
        db.execute("DELETE FROM ai_image_analyses WHERE user_id=?", (uid,))
        db.commit()
        return jsonify({"cleared": len(rows)})

    @bp.get("/api/ai/history")
    @api
    def history():
        db, uid = get_db(), g.user["id"]
        convs = [{"id": f"chat-{r['id']}", "updated_at": r["updated_at"], "preview": (r["preview"] or "")[:80]}
                 for r in db.execute(
                     "SELECT c.id, c.updated_at, (SELECT content FROM ai_messages m WHERE m.conversation_id=c.id AND m.role='user' ORDER BY m.id LIMIT 1) preview "
                     "FROM ai_conversations c WHERE c.user_id=? ORDER BY c.updated_at DESC LIMIT 50", (uid,))]
        imgs = [{"id": f"image-{r['id']}", "created_at": r["created_at"], "species": r["species"], "status": r["status"],
                 "predicted_category": r["predicted_category"], "model_score": r["model_score"]}
                for r in db.execute("SELECT * FROM ai_image_analyses WHERE user_id=? ORDER BY id DESC LIMIT 50", (uid,))]
        return jsonify({"conversations": convs, "image_analyses": imgs})

    @bp.delete("/api/ai/history/<item_id>")
    @api
    def delete_history(item_id):
        kind, _, raw = item_id.partition("-")
        if not raw.isdigit() or kind not in ("chat", "image"):
            return _err("Not found.", 404)
        db, uid, n = get_db(), g.user["id"], int(raw)
        if kind == "chat":
            if not db.execute("SELECT 1 FROM ai_conversations WHERE id=? AND user_id=?", (n, uid)).fetchone():
                return _err("Not found.", 404)           # same answer for "missing" and "someone else's"
            db.execute("DELETE FROM ai_messages WHERE conversation_id=?", (n,))
            db.execute("DELETE FROM ai_conversations WHERE id=?", (n,))
        else:
            row = db.execute("SELECT image_reference FROM ai_image_analyses WHERE id=? AND user_id=?", (n, uid)).fetchone()
            if not row:
                return _err("Not found.", 404)
            storage_service.delete(row["image_reference"])
            db.execute("DELETE FROM ai_image_analyses WHERE id=?", (n,))
        db.commit()
        return jsonify({"deleted": item_id})

    app.register_blueprint(bp)

def account_answer(db, uid, message):
    """Read only the signed-in owner's records. Never delegate database access."""
    text = message.lower()
    if any(q in text for q in ("my order", "order status", "track order")):
        rows = db.execute("SELECT id,total,status,payment FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,))
        return " | ".join(f"#{i} INR {amount}, {s}, payment {p}" for i,amount,s,p in rows) or "No orders found."
    if "my appointment" in text:
        rows = db.execute("""SELECT day,slot FROM appointments WHERE user_id=? AND cancelled=0
            AND day>=date('now','localtime') ORDER BY day,slot LIMIT 5""", (uid,))
        return " | ".join(f"{day} at {slot}" for day,slot in rows) or "No upcoming appointments found. Open Care & services."
    if "my pet" in text and ("vaccin" in text or "profile" in text):
        rows = db.execute("SELECT name,pet_type,due FROM dogs WHERE user_id=? AND archived=0", (uid,))
        return " | ".join(f"{name} ({kind}), next vaccination: {due or 'not recorded'}" for name,kind,due in rows) or "No active pets."
    if text.startswith(("shop ", "find products ", "recommend products ")):
        terms = [w for w in text.split() if w not in ("shop","find","recommend","products","for","my")]
        products = db.execute("SELECT * FROM products WHERE stock>0 AND rx=0 ORDER BY price")
        found = [f"{p['brand']} {p['name']} INR {p['price']} /product/{p['id']}" for p in products
                 if all(t in ' '.join(str(p[k]) for k in ('brand','name','category','pet')).lower() for t in terms)]
        return " | ".join(found[:4]) or "No matching products in stock."
