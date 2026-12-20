"""Single-use, short-lived password recovery through configured SMTP."""

import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
)
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

import network as net

bp = Blueprint("recovery", __name__)


def enabled():
    return os.getenv("PAWLIFE_URL", "").startswith("https://") and all(
        os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
    )


def serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="pawlife-account-reset")


def deliver(address, token):
    message = EmailMessage()
    message["Subject"] = "Reset your PawLife password"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = address
    link = os.environ["PAWLIFE_URL"].rstrip("/") + "/reset#" + token
    message.set_content(
        "Open this link within 15 minutes to reset your password. "
        "If you did not request a reset, ignore this message.\n" + link
    )
    with smtplib.SMTP_SSL(
        os.environ["SMTP_HOST"],
        int(os.getenv("SMTP_PORT", "465")),
        timeout=8,
        context=ssl.create_default_context(),
    ) as server:
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        server.send_message(message)


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "GET":
        return render_template("recovery.html", enabled=enabled())
    net.require(enabled(), 503)
    now = int(time.time())
    user = net.one(
        "SELECT id,epoch,email FROM users WHERE email=? AND state!='suspended'",
        net.field("email", True).lower(),
    )
    if user and not net.one(
        "SELECT 1 FROM recovery WHERE account=? AND created>?", user["id"], now - 120
    ):
        row = net.sql(
            "INSERT INTO recovery(account,expires,created,epoch) VALUES(?,?,?,?)",
            user["id"],
            now + 900,
            now,
            user["epoch"],
        )
        token = serializer().dumps([row.lastrowid, user["id"], secrets.token_hex(16)])
        net.db().commit()
        try:
            deliver(user["email"], token)
        except (OSError, ValueError, smtplib.SMTPException):
            current_app.logger.warning("Password reset delivery failed")
    flash("If that account is eligible, check its email for a reset link.")
    return redirect("/login")


@bp.route("/reset", methods=["GET", "POST"])
def reset():
    if request.method == "GET":
        return render_template("recovery.html", reset=True)
    try:
        key, uid, _ = serializer().loads(net.field("token", True), max_age=900)
    except (BadData, ValueError):
        return net.require(False)
    password = request.form.get("password", "")
    net.require(10 <= len(password) <= 256)
    row = net.one(
        """SELECT r.id FROM recovery r JOIN users u ON r.account=u.id
        WHERE r.id=? AND r.account=? AND NOT r.used AND r.epoch=u.epoch AND r.expires>?
        AND u.state!='suspended'""",
        key,
        uid,
        int(time.time()),
    )
    net.require(row, 400)
    net.sql("UPDATE recovery SET used=1 WHERE account=?", uid)
    net.sql(
        "UPDATE users SET pw=?,epoch=epoch+1 WHERE id=?",
        generate_password_hash(password),
        uid,
    )
    session.clear()
    flash("Password updated. Sign in again.")
    return net.save("/login")
