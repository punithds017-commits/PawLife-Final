"""Payment presentation and isolated, non-monetary development sessions."""

import io
import os
import secrets
import time
from datetime import datetime
from urllib.parse import urlsplit

from flask import Blueprint, current_app, g, render_template, request, send_file
from network import field, one, require, rows, save, sql

bp = Blueprint("merchant", __name__)
METHODS = {
    "upi": ("UPI apps", "Google Pay, PhonePe, Paytm, BHIM and other supported apps"),
    "qr": ("Scan & pay", "Single-use merchant UPI QR"),
    "card": ("Credit or debit card", "RuPay, Visa and Mastercard"),
    "netbanking": ("Net banking", "Choose your bank at checkout"),
    "wallet": ("Digital wallet", "Choose an available wallet"),
    "Razorpay": ("Secure online payment", "See available methods at Razorpay"),
    "demo": ("Demo QR simulator", "Development only. No money or stock moves."),
    "Cash on Delivery": ("Cash on Delivery", "Pay when your order arrives"),
}


def mode():
    return os.getenv("RAZORPAY_MODE", "test")


def simulator():
    return (
        current_app.config.get("LOCAL_SIMULATOR", False)
        and os.getenv("PAWLIFE_ENV", "development") == "development"
        and os.getenv("PAWLIFE_SIMULATOR", "1") == "1"
        and os.getenv("PAWLIFE_DEMO", "1") == "1"
        and mode() == "test"
        and request.remote_addr in ("127.0.0.1", "::1")
        and request.host.split(":")[0] in ("127.0.0.1", "localhost")
    )


def options(online):
    keys: list[str] = []
    if online:
        enabled = {s.strip() for s in os.getenv("RAZORPAY_METHODS", "").split(",")}
        keys = [k for k in ("upi", "card", "netbanking", "wallet") if k in enabled]
        if not keys:
            keys.append("Razorpay")
        if os.getenv("RAZORPAY_QR_ENABLED") == "1":
            keys.insert(0, "qr")
    if simulator() and "qr" not in keys:
        keys.append("demo")
    keys.append("Cash on Delivery")
    return {k: METHODS[k] for k in keys}


def create_qr(api, order):
    expiry = int(datetime.fromisoformat(order["reserved_until"]).timestamp())
    if not 125 <= expiry - time.time() <= 7200:
        raise ValueError("Invalid QR lifetime")
    amount = order["total"] * 100
    data = api.qrcode.create(
        {
            "name": "PawLife",
            "type": "upi_qr",
            "usage": "single_use",
            "fixed_amount": True,
            "payment_amount": amount,
            "close_by": expiry,
            "description": f"PawLife order {order['id']}",
            "notes": {"pawlife_order": str(order["id"])},
        },
        timeout=10,
    )
    if not (
        data["id"].startswith("qr_")
        and data["status"] == "active"
        and data["type"] == "upi_qr"
        and data["usage"] == "single_use"
        and data["fixed_amount"] is True
        and data["payment_amount"] == amount
        and data["close_by"] == expiry
        and urlsplit(data["image_url"]).scheme == "https"
    ):
        raise ValueError("Unexpected provider QR")
    return data


def new_demo(token, amount):
    require(simulator(), 404)
    ref = secrets.token_hex(10)
    sql(
        """INSERT OR IGNORE INTO demo_payments(ref,owner,token,amount,expires,txn)
        VALUES(?,?,?,?,?,?)""",
        ref,
        g.uid,
        token,
        amount,
        int(time.time()) + 300,
        "DEMO-" + secrets.token_hex(8),
    )
    demo = one("SELECT ref FROM demo_payments WHERE owner=? AND token=?", g.uid, token)
    return save("/demo-pay/" + demo[0])


def demo_record(ref):
    require(simulator() and g.uid, 404)
    d = one("SELECT * FROM demo_payments WHERE owner=? AND ref=?", g.uid, ref)
    require(d, 404)
    info = dict(d)
    if info["state"] == "DEMO_PENDING" and info["expires"] <= time.time():
        info["state"] = "DEMO_EXPIRED"
    return info


@bp.route("/demo-pay/<ref>", methods=["GET", "POST"])
def simulate(ref):
    d = demo_record(ref)
    if request.method == "POST":
        action = field("action", True)
        if action == "retry":
            require(
                d["state"] in ("DEMO_EXPIRED", "DEMO_FAILED", "DEMO_CANCELLED"), 409
            )
            return new_demo("retry-" + ref, d["amount"])
        require(d["state"] == "DEMO_PENDING", 409)
        require(
            action in ("DEMO_SUCCESS", "DEMO_FAILED", "DEMO_PENDING", "DEMO_CANCELLED")
        )
        sql(
            "UPDATE demo_payments SET state=?,updated=CURRENT_TIMESTAMP WHERE ref=?",
            action,
            ref,
        )
        sql("INSERT INTO demo_history(ref,state) VALUES(?,?)", ref, action)
        if action == "DEMO_PENDING":
            from flask import flash

            flash("Pending simulation saved. No payment has been received.")
        return save(request.path)
    return render_template("demo_pay.html", d=d)


@bp.get("/demo-pay/<ref>/image")
def demo_image(ref):
    import qrcode

    d = demo_record(ref)
    require(d["state"] == "DEMO_PENDING", 409)
    buf = io.BytesIO()
    # Plain text deliberately carries no URL, account, UPI address or authorization.
    qrcode.make(
        f"PAWLIFE DEMO ONLY | NO PAYMENT | {ref} | INR {d['amount']}.00 | {d['txn']}"
    ).save(buf, format="PNG")
    buf.seek(0)
    response = send_file(buf, mimetype="image/png")
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/demo-pay/<ref>/status")
def demo_status(ref):
    return (
        {"status": demo_record(ref)["state"]},
        200,
        {"Cache-Control": "private, no-store"},
    )


@bp.get("/manage/payments")
def dashboard():
    require(g.uid and g.user["role"] == "admin" and g.user["state"] == "approved", 403)
    where = ["1"]
    args = []
    for key, expr in (
        ("environment", "environment=?"),
        ("method", "instrument=?"),
        ("state", "payment_state=?"),
        ("from", "date(created)>=date(?)"),
        ("to", "date(created)<=date(?)"),
    ):
        if request.args.get(key):
            where.append(expr)
            args.append(request.args[key])
    if request.args.get("q"):
        where.append(
            "(CAST(id AS TEXT)=? OR payment_id=? OR gateway_order=? OR qr_id=?)"
        )
        args.extend([request.args["q"].strip()] * 4)
    clause = " AND ".join(where)
    result = rows(
        "SELECT * FROM orders WHERE " + clause + " ORDER BY id DESC LIMIT 200", *args
    )
    totals = one(
        """SELECT count(*) transactions,
        count(*) FILTER(WHERE payment_state IN ('Paid','Collected on delivery')) successful,
        count(*) FILTER(WHERE payment_state='Failed') failed,
        count(*) FILTER(WHERE payment_state IN ('Pending','Due on delivery')) pending,
        count(*) FILTER(WHERE instrument IN ('upi','qr')) upi,
        count(*) FILTER(WHERE instrument='card') card,
        count(*) FILTER(WHERE payment_method='Cash on Delivery') cod,
        count(*) FILTER(WHERE payment_state='Refunded') refunds
        FROM orders WHERE """
        + clause,
        *args,
    )
    revenue = one("""SELECT coalesce(sum(total) FILTER(WHERE date(paid_at)=date('now')),0) daily,
        coalesce(sum(total),0) monthly FROM orders WHERE environment='live'
        AND payment_state IN ('Paid','Collected on delivery')
        AND strftime('%Y-%m',paid_at)=strftime('%Y-%m','now')""")
    return render_template(
        "payments.html",
        result=result,
        totals=totals,
        revenue=revenue,
        demos=rows("SELECT * FROM demo_payments ORDER BY created DESC LIMIT 30")
        if simulator()
        else [],
        states=rows("SELECT DISTINCT payment_state FROM orders"),
        methods=rows("SELECT DISTINCT instrument FROM orders"),
    )


def fees():
    # Catalogue and delivery prices are gross INR. No tax rules are inferred.
    try:
        delivery = int(os.getenv("PAWLIFE_DELIVERY_INR", "0"))
        value = os.getenv("PAWLIFE_INCLUDED_GST_BPS", "")
        rate = int(value) if value else None
    except ValueError:
        return require(False, 503)
    require(0 <= delivery <= 100000 and (rate is None or 0 <= rate <= 10000), 503)
    return delivery, rate


def included_tax(amount, rate):
    if rate is None:
        return None
    # Round half up to the nearest paise using integer arithmetic.
    denominator = 10000 + rate
    return (amount * 100 * rate + denominator // 2) // denominator
