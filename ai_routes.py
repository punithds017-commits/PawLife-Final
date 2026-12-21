"""AI blueprint: pages, chat + image-screening APIs, and per-user history.
Wired into app.py with init_ai(); the existing modules are not touched."""

from threading import Lock
import json
import secrets, sqlite3, time, hmac, datetime as dt
from collections import defaultdict, deque
from functools import wraps
from flask import (
    Response,
    stream_with_context,
    Blueprint,
    g,
    jsonify,
    render_template,
    request,
    session,
    redirect,
    url_for,
    flash,
)

import config
from ai import safety
from services import gemini_service as gemini
from services import chat_service, image_service, storage_service

AI_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_conversations(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS ai_messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES ai_conversations(id),
  role TEXT NOT NULL CHECK(role IN ('user','assistant')), content TEXT NOT NULL, created_at TEXT);
CREATE TABLE IF NOT EXISTS ai_image_analyses(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), pet_id INTEGER,
  species TEXT, status TEXT, predicted_category TEXT, model_score REAL, uncertain INTEGER, model_version TEXT,
  created_at TEXT, image_reference TEXT);
CREATE TABLE IF NOT EXISTS ai_turns(
  message INTEGER PRIMARY KEY REFERENCES ai_messages(id) ON DELETE CASCADE,
  pet INTEGER REFERENCES dogs(id), kind TEXT, source TEXT, urgency TEXT, language TEXT);
CREATE INDEX IF NOT EXISTS idx_ai_conv_user ON ai_conversations(user_id);
CREATE INDEX IF NOT EXISTS idx_ai_msg_conv ON ai_messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_ai_img_user ON ai_image_analyses(user_id);
"""

_hits: defaultdict[tuple, deque[float]] = defaultdict(deque)
_rate_lock = Lock()


def _rate_limited(key, limit):
    """In-memory sliding window (per process). Use Flask-Limiter + Redis if you deploy several workers."""
    with _rate_lock:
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
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(AI_SCHEMA)
    con.commit()
    con.close()
    app.config["MAX_CONTENT_LENGTH"] = (config.MAX_IMAGE_MB + 1) * 1024 * 1024
    bp = Blueprint("ai", __name__)

    @app.context_processor
    def _csrf():
        session.setdefault("csrf", secrets.token_urlsafe(32))
        return {"csrf_token": session["csrf"]}

    @bp.app_errorhandler(413)
    def _too_big(_):
        if request.path.startswith("/api/ai/"):
            return _err(f"The photo is larger than {config.MAX_IMAGE_MB} MB.", 413)
        return "Request too large", 413

    @bp.after_request
    def private(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def api(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                return _err("Please log in again.", 401)
            if g.user["role"] != "owner" or g.user["state"] != "approved":
                return _err("Owner account required.", 403)
            if request.method != "GET":
                sent, real = (
                    request.headers.get("X-CSRF-Token", ""),
                    session.get("csrf", ""),
                )
                if (
                    not real
                    or not sent.isascii()
                    or not hmac.compare_digest(sent, real)
                ):
                    return _err(
                        "Your session expired. Refresh the page and try again.", 403
                    )
            return f(*a, **k)

        return w

    def page(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                flash("Please log in first.")
                return redirect(url_for("login"))
            return f(*a, **k)

        return w

    def owned_pet(pet_id):
        if pet_id in (None, "", 0):
            return None
        try:
            pid = int(pet_id)
            if not 0 < pid < 2**63:
                raise LookupError
        except (TypeError, ValueError):
            raise LookupError
        pet = (
            get_db()
            .execute(
                "SELECT * FROM dogs WHERE archived=0 AND id=? AND user_id=?",
                (pid, g.user["id"]),
            )
            .fetchone()
        )
        if not pet:
            raise LookupError
        return pet

    def my_pets():
        return (
            get_db()
            .execute(
                "SELECT id,name,pet_type FROM dogs WHERE archived=0 AND user_id=? ORDER BY name",
                (g.user["id"],),
            )
            .fetchall()
        )

    def messages_for(cid):
        return [
            dict(row)
            for row in get_db().execute(
                """
            SELECT m.role,m.content,t.urgency,t.source,t.kind,t.pet,t.language
            FROM ai_messages m LEFT JOIN ai_turns t ON t.message=m.id
            JOIN ai_conversations c ON m.conversation_id=c.id
            WHERE c.id=? AND c.user_id=? ORDER BY m.id""",
                (cid, g.uid),
            )
        ]

    @bp.get("/api/ai/history/chat-<int:cid>")
    @api
    def read_conversation(cid):
        if (
            cid >= 2**63
            or not get_db()
            .execute(
                "SELECT id FROM ai_conversations WHERE id=? AND user_id=?", (cid, g.uid)
            )
            .fetchone()
        ):
            return _err("Conversation not found.", 404)
        return jsonify(messages=messages_for(cid), conversation_id=cid)

    # ---- pages ---------------------------------------------------------------
    @bp.get("/ai/assistant")
    @page
    def assistant():
        db = get_db()
        conv = db.execute(
            "SELECT id FROM ai_conversations WHERE user_id=? ORDER BY updated_at DESC,id DESC LIMIT 1",
            (g.user["id"],),
        ).fetchone()
        if request.args.get("pet") or request.args.get("prefill"):
            conv = None
        msgs = messages_for(conv["id"]) if conv else []
        # ?prefill= comes from "Ask AI about this result" on the image screening page
        prefill = request.args.get("prefill", "")[:500]
        from ai.knowledge import ITEMS as _KB_ITEMS

        return render_template(
            "ai_assistant.html",
            pets=my_pets(),
            conversation_id=conv["id"] if conv else None,
            messages=msgs,
            max_chars=config.CHAT_MAX_CHARS,
            gemini_ready=bool(config.GEMINI_API_KEY),
            max_mb=config.MAX_IMAGE_MB,
            llm_ready=chat_service.llm_configured(),
            local_llm_ready=chat_service.local_llm_available(),
            prefill=prefill,
            kb_size=len(_KB_ITEMS),
        )

    @bp.get("/ai/image-screening")
    @page
    def image_screening():
        from services import local_model

        _model_ready = local_model.model_available() or bool(config.IMAGE_INFERENCE_URL)
        _model_is_demo = local_model.is_demo_model()
        return render_template(
            "ai_image_screening.html",
            pets=my_pets(),
            signs=safety.EMERGENCY_SIGNS,
            max_mb=config.MAX_IMAGE_MB,
            store_images=config.STORE_IMAGES,
            model_ready=_model_ready,
            model_is_demo=_model_is_demo,
        )

    # ---- chat ----------------------------------------------------------------
    @bp.post("/api/ai/chat", defaults={"kind": "chat"})
    @bp.post("/api/ai/analyze-image", defaults={"kind": "image"})
    @bp.post("/api/ai/analyze-screen", defaults={"kind": "screen"})
    @api
    def chat(kind):
        uid = g.uid
        data = (
            request.get_json(silent=True) if request.is_json else request.form.to_dict()
        )
        if not isinstance(data, dict):
            return _err("Invalid request.", 400)
        raw = data.get("message")
        if not raw and kind != "chat":
            raw = "Describe visible features, limitations and appropriate next steps."
        try:
            message = chat_service.clean_message(raw)
        except chat_service.ChatInputError as e:
            return _err(str(e), 400)
        choice = data.get("language", "auto")
        if choice not in ("auto", "en", "kn"):
            return _err("Choose Auto Detect, English or Kannada.", 400)
        lang = gemini.resolve_language(message, choice)
        try:
            pet = owned_pet(data.get("pet_id"))
        except LookupError:
            return _err("That pet was not found on your account.", 404)
        pet_id = pet["id"] if pet else None
        db = get_db()
        cid = data.get("conversation_id") or None
        history = []
        last_id = None
        if cid is not None:
            if not str(cid).isascii() or not str(cid).isdigit() or len(str(cid)) > 18:
                return _err("Invalid conversation.", 400)
            cid = int(cid)
            if not db.execute(
                "SELECT 1 FROM ai_conversations WHERE id=? AND user_id=?", (cid, uid)
            ).fetchone():
                return _err("Conversation not found.", 404)
            last_id = db.execute(
                "SELECT max(id) FROM ai_messages WHERE conversation_id=?", (cid,)
            ).fetchone()[0]
            history = [
                dict(r)
                for r in db.execute(
                    """
                SELECT m.role,m.content FROM ai_messages m LEFT JOIN ai_turns t ON t.message=m.id
                WHERE m.conversation_id=? AND t.pet IS ? ORDER BY m.id DESC LIMIT ?""",
                    (cid, pet_id, config.CHAT_HISTORY_TURNS),
                )
            ][::-1]

        guarded = gemini.guard(message, lang)
        if _rate_limited(("chat", uid), config.CHAT_RATE_PER_MIN):
            return _err(
                guarded["reply"]
                if guarded
                else "Too many messages. Try again in a minute.",
                429,
            )
        jpeg = None
        if not guarded and kind != "chat":
            if _rate_limited(("img", uid), config.IMAGE_RATE_PER_MIN):
                return _err("Too many uploads. Wait a minute.", 429)
            f = request.files.get("image")
            if not f:
                return _err("Choose an image first.", 400)
            try:
                jpeg, _ = image_service.prepare_image(
                    f.read(config.MAX_IMAGE_MB * 1024 * 1024 + 1), document=True
                )
            except image_service.ImageRejected as e:
                return _err(str(e), 400)
        if (
            not guarded
            and not config.GEMINI_API_KEY
            and (kind != "chat" or lang == "kn")
        ):
            if lang == "kn":
                return _err("ಕನ್ನಡದಲ್ಲಿ ಉತ್ತರ ಪಡೆಯಲು ಸರ್ವರ್‌ನಲ್ಲಿ Gemini API ಕೀ ಅಗತ್ಯವಿದೆ.", 503)
            return _err(
                "Gemini is not configured. English text chat is available.", 503
            )

        epoch = g.user["epoch"]

        def persist(result):
            db = get_db()
            # Never hold a SQLite writer lock across a network call.
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM users WHERE id=? AND epoch=? AND state='approved' AND role='owner'",
                (uid, epoch),
            ).fetchone():
                raise gemini.Failure("Please sign in again.", 401)
            if (
                pet_id
                and not db.execute(
                    "SELECT 1 FROM dogs WHERE id=? AND user_id=? AND NOT archived",
                    (pet_id, uid),
                ).fetchone()
            ):
                raise gemini.Failure("Pet no longer available.", 409)
            key = cid
            if key is None:
                key = db.execute(
                    "INSERT INTO ai_conversations(user_id,created_at,updated_at) VALUES(?,?,?)",
                    (uid, _now(), _now()),
                ).lastrowid
            else:
                current = db.execute(
                    """SELECT max(m.id) latest FROM ai_conversations c LEFT JOIN ai_messages m
                    ON c.id=m.conversation_id WHERE c.id=? AND c.user_id=? GROUP BY c.id""",
                    (key, uid),
                ).fetchone()
                if not current or current["latest"] != last_id:
                    raise gemini.Failure(
                        "The conversation changed. Reopen it before sending.", 409
                    )
            for role, body in (("user", message), ("assistant", result["reply"])):
                mid = db.execute(
                    "INSERT INTO ai_messages(conversation_id,role,content,created_at) VALUES(?,?,?,?)",
                    (key, role, body, _now()),
                ).lastrowid
                db.execute(
                    "INSERT INTO ai_turns(message,pet,kind,source,urgency,language) VALUES(?,?,?,?,?,?)",
                    (
                        mid,
                        pet_id,
                        kind,
                        result.get("source"),
                        result.get("urgency") if role == "assistant" else None,
                        lang,
                    ),
                )
            db.execute(
                "UPDATE ai_conversations SET updated_at=? WHERE id=?", (_now(), key)
            )
            db.commit()
            return {
                k: result[k]
                for k in (
                    "reply",
                    "urgency",
                    "disclaimer",
                    "source",
                    "analysis",
                    "topic",
                    "follow_up",
                )
                if k in result
            } | {"conversation_id": key, "kind": kind, "language": lang}

        def events():
            if guarded:
                result = guarded
            elif config.GEMINI_API_KEY:
                for attempt in range(2):
                    chunks = []
                    size = 0
                    for part in gemini.stream(message, history, pet, kind, jpeg, lang):
                        size += len(part)
                        if size > 32000:
                            raise gemini.Failure(
                                "Response too long. Ask a shorter question."
                            )
                        chunks.append(part)
                        # Unchecked clinical output must never reach the browser.
                        yield {"event": "progress"}
                    try:
                        result = gemini.parse("".join(chunks), kind, lang)
                        break
                    except gemini.WrongLanguage:
                        if attempt:
                            raise
                for section in result["reply"].split("\n\n"):
                    yield {"event": "section", "text": section}
            else:
                result = chat_service.answer(message, history, pet)
            yield {"event": "complete", **persist(result)}

        if request.accept_mimetypes.best == "application/x-ndjson":

            @stream_with_context
            def generate():
                try:
                    for event in events():
                        yield json.dumps(event, ensure_ascii=False) + "\n"
                except gemini.Failure as exc:
                    get_db().rollback()
                    yield json.dumps({"error": str(exc), "status": exc.status}) + "\n"

            return Response(
                generate(),
                content_type="application/x-ndjson; charset=utf-8",
                headers={"X-Accel-Buffering": "no"},
            )
        try:
            for event in events():
                if event["event"] == "complete":
                    return jsonify(event)
        except gemini.Failure as exc:
            get_db().rollback()
            return _err(str(exc), exc.status)

    # ---- image screening -----------------------------------------------------
    @bp.post("/api/ai/image-screening")
    @api
    def screening():
        if _rate_limited(("img", g.user["id"]), config.IMAGE_RATE_PER_MIN):
            return _err("Too many uploads. Wait a minute and try again.", 429)
        species = (request.form.get("species") or "").lower()
        if species not in image_service.SPECIES:
            return _err("Choose dog or cat. Other species are not supported yet.", 400)
        try:
            pet = owned_pet(request.form.get("pet_id"))
        except LookupError:
            return _err("That pet was not found on your account.", 404)
        f = request.files.get("image")
        if not f:
            return _err("Choose a photo to upload.", 400)
        try:
            jpeg, issue = image_service.prepare_image(
                f.read(config.MAX_IMAGE_MB * 1024 * 1024 + 1)
            )
        except image_service.ImageRejected as e:
            return _err(str(e), 400)

        result = image_service.screen(jpeg, species, issue)
        signs = [
            s for s in request.form.getlist("signs") if s in safety.EMERGENCY_SIGNS
        ]
        result["emergency"] = bool(signs)
        result["emergency_message"] = safety.EMERGENCY_REPLY if signs else None
        result["disclaimer"] = (
            "AI-assisted image screening only. It is not a veterinary diagnosis."
        )

        result["analysis_id"] = None
        if result["status"] != "unavailable":
            ref = (
                storage_service.save_private(g.user["id"], jpeg)
                if config.STORE_IMAGES
                else None
            )
            cur = get_db().execute(
                "INSERT INTO ai_image_analyses(user_id,pet_id,species,status,predicted_category,model_score,uncertain,model_version,created_at,image_reference) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    g.user["id"],
                    pet["id"] if pet else None,
                    species,
                    result["status"],
                    result["predicted_category"],
                    result["model_score"],
                    int(result["uncertain"]),
                    result["model_version"],
                    _now(),
                    ref,
                ),
            )
            get_db().commit()
            result["analysis_id"] = cur.lastrowid
        return jsonify(result)

    # ---- history -------------------------------------------------------------
    @bp.delete("/api/ai/history")
    @api
    def clear_all_history():
        """Delete all image-screening records for the current user."""
        db, uid = get_db(), g.user["id"]
        rows = db.execute(
            "SELECT image_reference FROM ai_image_analyses WHERE user_id=?", (uid,)
        ).fetchall()
        for row in rows:
            storage_service.delete(row["image_reference"])
        db.execute("DELETE FROM ai_image_analyses WHERE user_id=?", (uid,))
        db.commit()
        return jsonify({"cleared": len(rows)})

    @bp.get("/api/ai/history")
    @api
    def history():
        db, uid = get_db(), g.user["id"]
        convs = [
            {
                "id": f"chat-{r['id']}",
                "updated_at": r["updated_at"],
                "preview": (r["preview"] or "")[:80],
            }
            for r in db.execute(
                "SELECT c.id, c.updated_at, (SELECT content FROM ai_messages m WHERE m.conversation_id=c.id AND m.role='user' ORDER BY m.id LIMIT 1) preview "
                "FROM ai_conversations c WHERE c.user_id=? ORDER BY c.updated_at DESC,c.id DESC LIMIT 50",
                (uid,),
            )
        ]
        imgs = [
            {
                "id": f"image-{r['id']}",
                "created_at": r["created_at"],
                "species": r["species"],
                "status": r["status"],
                "predicted_category": r["predicted_category"],
                "model_score": r["model_score"],
            }
            for r in db.execute(
                "SELECT * FROM ai_image_analyses WHERE user_id=? ORDER BY id DESC LIMIT 50",
                (uid,),
            )
        ]
        return jsonify({"conversations": convs, "image_analyses": imgs})

    @bp.delete("/api/ai/history/<item_id>")
    @api
    def delete_history(item_id):
        kind, _, raw = item_id.partition("-")
        if (
            not raw.isascii()
            or not raw.isdigit()
            or len(raw) > 18
            or kind not in ("chat", "image")
        ):
            return _err("Not found.", 404)
        db, uid, n = get_db(), g.user["id"], int(raw)
        db.execute("BEGIN IMMEDIATE")
        if kind == "chat":
            if not db.execute(
                "SELECT 1 FROM ai_conversations WHERE id=? AND user_id=?", (n, uid)
            ).fetchone():
                return _err(
                    "Not found.", 404
                )  # same answer for "missing" and "someone else's"
            db.execute("DELETE FROM ai_messages WHERE conversation_id=?", (n,))
            db.execute("DELETE FROM ai_conversations WHERE id=?", (n,))
        else:
            row = db.execute(
                "SELECT image_reference FROM ai_image_analyses WHERE id=? AND user_id=?",
                (n, uid),
            ).fetchone()
            if not row:
                return _err("Not found.", 404)
            storage_service.delete(row["image_reference"])
            db.execute("DELETE FROM ai_image_analyses WHERE id=?", (n,))
        db.commit()
        return jsonify({"deleted": item_id})

    app.register_blueprint(bp)
