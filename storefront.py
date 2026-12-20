"""Retail and account routes on the existing PawLife connection and session."""

import csv
import io
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from flask import (
    Response,
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
)
import network as net
from platform_data import RETAIL
from network import field, number, one, rows, sql, require, save

bp = Blueprint("store", __name__)
COD = "Cash on Delivery"
ONLINE = "Razorpay"


def species():
    return [
        r[0] for r in rows("SELECT name FROM species WHERE active ORDER BY family,name")
    ]


def allowed_species(name):
    if not name or len(name) > 60:
        return False
    row = one("SELECT active FROM species WHERE name=?", name)
    return not row or row[0]  # Custom free-text species remain supported.


def landing():
    return render_template(
        "home.html",
        open_count=one("SELECT count(*) FROM requests WHERE status='open'")[0],
        animals=[
            r[0]
            for r in rows("""SELECT DISTINCT s.name FROM species s JOIN suitability x
            ON x.species=s.name JOIN products p ON p.id=x.product WHERE s.active AND p.active AND NOT p.rx
            ORDER BY s.name""")
        ],
        items=rows(
            "SELECT * FROM products WHERE active AND NOT rx ORDER BY id DESC LIMIT 4"
        ),
    )


def context():
    count = (
        one("SELECT coalesce(sum(qty),0) FROM baskets WHERE owner=?", g.uid)[0]
        if g.get("uid")
        else sum(session.get("cart", {}).values())
    )
    return dict(
        cart_count=count,
        support=os.getenv("PAWLIFE_SUPPORT_EMAIL"),
        today_store=date.today().isoformat(),
    )


def shop():
    args = request.args
    filters, values = ["p.active", "NOT p.rx"], []
    for key, expr in {
        "cat": "p.category=?",
        "brand": "p.brand=?",
        "species": "EXISTS(SELECT 1 FROM suitability x JOIN species s ON s.name=x.species WHERE x.product=p.id AND s.active AND s.name=?)",
        "q": "(p.name||' '||p.category||' '||coalesce(p.brand,'')||' '||coalesce(p.info,'')) LIKE ?",
    }.items():
        val = args.get(key, "").strip()[:100]
        if val:
            filters.append(expr)
            values.append("%" + val + "%" if key == "q" else val)
    if args.get("saved"):
        if not g.uid:
            return redirect("/login")
        filters.append("EXISTS(SELECT 1 FROM favorites WHERE owner=? AND product=p.id)")
        values.append(g.uid)
    if args.get("available"):
        filters.append("(stock IS NULL OR stock>0) AND (expires IS NULL OR expires>?)")
        values.append(date.today().isoformat())
    if args.get("max", type=int) is not None:
        filters.append("price<=?")
        values.append(min(100000000, max(0, args.get("max", type=int))))
    sort = {
        "low": "price",
        "high": "price DESC",
        "popular": """(SELECT sum(qty) FROM order_items i
        JOIN orders o ON o.id=i.purchase WHERE i.product=p.id AND o.status='Delivered') DESC""",
    }.get(args.get("sort"), "p.id DESC")
    page = min(100000, max(1, args.get("page", 1, type=int)))
    items = rows(
        "SELECT p.* FROM products p WHERE "
        + " AND ".join(filters)
        + " ORDER BY "
        + sort
        + ",p.id LIMIT 13 OFFSET ?",
        *values,
        (page - 1) * 12,
    )
    return render_template(
        "shop.html",
        items=items[:12],
        more=len(items) > 12,
        page=page,
        filters={
            k: v
            for k, v in args.items()
            if k
            in ("cat", "brand", "species", "q", "saved", "max", "sort", "available")
        },
        animals=species(),
        cats=rows("SELECT DISTINCT category FROM products WHERE active AND NOT rx"),
        pets=rows(
            "SELECT name,pet_type FROM dogs WHERE user_id=? AND NOT archived", g.uid
        ),
    )


@bp.get("/products/<int:pid>")
def product(pid):
    p = one("SELECT * FROM products WHERE id=? AND active AND NOT rx", pid)
    require(p, 404)
    return render_template(
        "product.html",
        p=p,
        feedback=rows(
            "SELECT rating,review FROM product_reviews WHERE product=? ORDER BY created DESC",
            pid,
        ),
        can_review=eligible_review(pid),
        animals=rows("SELECT species FROM suitability WHERE product=?", pid),
        items=rows(
            """SELECT DISTINCT p.* FROM products p JOIN suitability a ON a.product=p.id
             JOIN suitability b ON a.species=b.species WHERE b.product=? AND p.id!=? AND p.active AND NOT p.rx LIMIT 4""",
            pid,
            pid,
        ),
    )


def available(p, qty):
    return (
        p
        and p["active"]
        and not p["rx"]
        and p["price"] > 0
        and 1 <= qty <= 99
        and (p["stock"] is None or qty <= p["stock"])
        and (not p["expires"] or p["expires"] > date.today().isoformat())
    )


def basket():
    if g.uid:
        return [
            (p, p["qty"])
            for p in rows(
                """SELECT p.*,b.qty FROM baskets b JOIN products p ON p.id=b.product
                   WHERE b.owner=? ORDER BY p.id""",
                g.uid,
            )
        ]
    return [
        (p, q)
        for k, q in session.get("cart", {}).items()
        if (p := one("SELECT * FROM products WHERE id=?", k))
    ]


def merge(uid):
    for key, qty in session.get("cart", {}).items():
        p = one("SELECT * FROM products WHERE id=?", key)
        if not p or not available(p, 1):
            continue
        old = one("SELECT qty FROM baskets WHERE owner=? AND product=?", uid, key)
        total = min(99, p["stock"] or 99, qty + (old[0] if old else 0))
        sql("INSERT OR REPLACE INTO baskets VALUES(?,?,?)", uid, key, total)


def change(pid, qty):
    if g.uid:
        if qty:
            sql("INSERT OR REPLACE INTO baskets VALUES(?,?,?)", g.uid, pid, qty)
        else:
            sql("DELETE FROM baskets WHERE owner=? AND product=?", g.uid, pid)
    else:
        items = session.get("cart", {})
        if qty:
            items[str(pid)] = qty
        else:
            items.pop(str(pid), None)
        session["cart"] = items


def add(pid):
    p = one("SELECT * FROM products WHERE id=?", pid)
    require(p, 404)
    qty = next((q for item, q in basket() if item["id"] == pid), 0)
    action = field("action") or "add"
    if action in ("save", "favorite"):
        if not g.uid:
            return redirect("/login")
        if (
            action == "favorite"
            and sql(
                "DELETE FROM favorites WHERE owner=? AND product=?", g.uid, pid
            ).rowcount
        ):
            return save("/shop?saved=1")
        sql("INSERT OR IGNORE INTO favorites VALUES(?,?)", g.uid, pid)
        if action == "save":
            change(pid, 0)
        return save("/shop?saved=1")
    require(action in ("add", "buy", "minus", "remove", "plus"))
    new = 0 if action == "remove" else qty + (-1 if action == "minus" else 1)
    require(new >= 0)
    if new > qty and not available(p, new):
        flash("Unavailable, expired, prescription-only or quantity limit reached.")
        return redirect("/cart")
    change(pid, new)
    flash("Cart updated.")
    return save("/shop" if action == "add" else "/cart")


def configured():
    mode = os.getenv("RAZORPAY_MODE", "test")
    return (
        (mode != "live" or os.getenv("PAWLIFE_ALLOW_LIVE") == "1")
        and mode in ("test", "live")
        and os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_" + mode + "_")
        and all(os.getenv("RAZORPAY_" + k) for k in ("KEY_SECRET", "WEBHOOK_SECRET"))
    )


def client():
    require(configured(), 503)
    import razorpay

    return razorpay.Client(
        auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"])
    )


def record(oid, state):
    order = one("SELECT * FROM orders WHERE id=?", oid)
    sql("UPDATE orders SET status=? WHERE id=?", state, oid)
    sql(
        "INSERT INTO order_history(purchase,state,actor) VALUES(?,?,?)",
        oid,
        state,
        g.get("uid"),
    )
    sql(
        "INSERT INTO notices(account,kind,message) VALUES(?,'order',?)",
        order["user_id"],
        f"Order #{oid} - {state}",
    )


def clear_items(order):
    for line in rows("SELECT * FROM order_items WHERE purchase=?", order["id"]):
        args = (order["user_id"], line["product"])
        sql(
            "DELETE FROM baskets WHERE owner=? AND product=? AND qty<=?",
            *args,
            line["qty"],
        )
        sql(
            "UPDATE baskets SET qty=qty-? WHERE owner=? AND product=?",
            line["qty"],
            *args,
        )


def release(order, state):
    for line in rows("SELECT * FROM order_items WHERE purchase=?", order["id"]):
        sql(
            "UPDATE products SET stock=stock+? WHERE id=?", line["qty"], line["product"]
        )
    sql(
        "UPDATE users SET points=points+? WHERE id=?",
        order["discount"],
        order["user_id"],
    )
    sql("UPDATE orders SET payment_state=? WHERE id=?", state, order["id"])
    record(order["id"], state)


def now():
    return datetime.now(timezone.utc).isoformat()


def expire():
    for o in rows(
        "SELECT * FROM orders WHERE status='Pending' AND reserved_until<=?", now()
    ):
        release(o, "Expired")


@bp.cli.command("expire")
def expire_command():
    sql("BEGIN IMMEDIATE")
    expire()
    net.db().commit()


def eligible_review(pid):
    return g.uid and one(
        """SELECT 1 FROM order_items i JOIN orders o ON o.id=i.purchase
        WHERE o.user_id=? AND i.product=? AND o.status='Delivered'
        AND NOT EXISTS(SELECT 1 FROM product_reviews r WHERE r.owner=o.user_id AND r.product=i.product)""",
        g.uid,
        pid,
    )


@bp.post("/products/<int:pid>/review")
def review(pid):
    require(eligible_review(pid), 403)
    sql(
        "INSERT INTO product_reviews(owner,product,rating,review) VALUES(?,?,?,?)",
        g.uid,
        pid,
        number("rating", 1, 5),
        field("review", True),
    )
    return save(f"/products/{pid}")


def cart():
    items = basket()
    total = sum(p["price"] * q for p, q in items)
    code = (
        (request.args.get("coupon", "") if request.method == "GET" else field("coupon"))
        .strip()
        .upper()
    )
    coupon = (
        one(
            "SELECT * FROM coupons WHERE code=? AND active AND minimum<=? AND expires>=?",
            code,
            total,
            date.today().isoformat(),
        )
        if code
        else None
    )
    saving = coupon["amount"] if coupon else 0
    if request.method == "GET":
        if code and not coupon:
            flash("Coupon unavailable or minimum spend not met.")
        return render_template(
            "cart.html",
            rows=items,
            total=total - saving,
            subtotal=total,
            coupon=coupon,
            saving=saving,
            online=configured() and all(p["stock"] is not None for p, q in items),
            token=secrets.token_hex(18),
            last=delivery_address(),
        )
    if not g.uid:
        return redirect("/login")
    expire()
    token = field("token") or secrets.token_hex(18)
    old = one("SELECT id FROM orders WHERE user_id=? AND token=?", g.uid, token)
    if old:
        return save(f"/orders/{old[0]}")
    pending = one("SELECT id FROM orders WHERE user_id=? AND status='Pending'", g.uid)
    if pending:
        flash("Finish or cancel the pending checkout first.")
        return save(f"/orders/{pending[0]}")
    require(items)
    if os.getenv("PAWLIFE_DEMO", "1") != "1" or os.getenv("RAZORPAY_MODE") == "live":
        require(
            field("token")
            and field("subtotal")
            and all(p["stock"] is not None for p, q in items)
        )
    if code and (not coupon or str(saving) != field("saving")):
        flash("Coupon changed. Review the order again.")
        return save("/cart")
    if not all(available(p, q) for p, q in items) or (
        field("subtotal") and field("subtotal") != str(total)
    ):
        flash("Stock or prices changed. Check your cart before continuing.")
        return save("/cart")
    address, city = field("address", True), field("city", True)
    method = field("payment_method") or COD
    require(method == COD or (method == ONLINE and configured()))
    pin, phone, region = field("pin"), field("phone"), field("region")
    if method == ONLINE:
        require(all(p["stock"] is not None for p, q in items), 409)
    if (
        method == ONLINE
        or field("token")
        or pin
        or phone
        or region
        or os.getenv("PAWLIFE_DEMO", "1") != "1"
        or os.getenv("RAZORPAY_MODE") == "live"
    ):
        require(
            re.fullmatch("[1-9][0-9]{5}", pin)
            and re.fullmatch("[6-9][0-9]{9}", phone)
            and region
        )
    total -= saving
    discount = (
        min(one("SELECT points FROM users WHERE id=?", g.uid)[0], total // 5)
        if field("use_points")
        else 0
    )
    amount = total - discount
    require(amount > 0)
    online = method == ONLINE
    until = datetime.now(timezone.utc) + timedelta(
        minutes=int(os.getenv("RESERVATION_MINUTES", "20"))
    )
    oid = sql(
        """INSERT INTO orders(user_id,total,discount,address,city,payment_method,created,token,phone,pin,region,payment_state,reserved_until)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        g.uid,
        amount,
        discount,
        address,
        city,
        method,
        now(),
        token,
        phone,
        pin,
        region,
        "Pending" if online else "Due on delivery",
        until.isoformat() if online else None,
    ).lastrowid
    if coupon:
        sql("UPDATE orders SET coupon=?,saving=? WHERE id=?", code, saving, oid)
    for p, q in items:
        sql(
            "INSERT INTO order_items VALUES(?,?,?,?,?)",
            oid,
            p["id"],
            p["name"] + " " + (p["variant"] or ""),
            p["price"],
            q,
        )
        sql("UPDATE products SET stock=stock-? WHERE id=?", q, p["id"])
    sql("UPDATE users SET points=points-? WHERE id=?", discount, g.uid)
    order = one("SELECT * FROM orders WHERE id=?", oid)
    record(oid, "Pending" if online else "Confirmed")
    if not online:
        clear_items(order)
        return save(f"/orders/{oid}")
    net.db().commit()
    try:
        remote = client().order.create(
            {"amount": amount * 100, "currency": "INR", "receipt": f"paw-{oid}"},
            timeout=10,
        )
        if (
            remote["amount"] != amount * 100
            or remote["currency"] != "INR"
            or not remote["id"]
        ):
            raise ValueError()
    except Exception:
        sql("BEGIN IMMEDIATE")
        if one("SELECT status FROM orders WHERE id=?", oid)[0] == "Pending":
            release(order, "Failed")
        flash("Payment setup failed. Your cart is still available.")
    else:
        sql(
            "UPDATE orders SET gateway_order=? WHERE id=? AND status='Pending'",
            remote["id"],
            oid,
        )
    return save(f"/orders/{oid}")


@bp.get("/orders")
def orders():
    return (
        render_template(
            "orders.html",
            purchases=rows(
                "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", g.uid
            ),
        )
        if g.uid
        else redirect("/login")
    )


def owned(oid):
    order = one("SELECT * FROM orders WHERE id=? AND user_id=?", oid, g.uid)
    require(order, 404)
    return order


@bp.get("/orders/<int:oid>")
def details(oid):
    o = owned(oid)
    can_pay = (
        configured()
        and o["gateway_order"]
        and o["status"] == "Pending"
        and o["reserved_until"] > now()
    )
    return render_template(
        "orders.html",
        o=o,
        key=os.getenv("RAZORPAY_KEY_ID") if can_pay else None,
        lines=rows("SELECT * FROM order_items WHERE purchase=?", oid),
        history=rows("SELECT * FROM order_history WHERE purchase=? ORDER BY id", oid),
    )


@bp.post("/orders/<int:oid>/cancel")
def cancel(oid):
    o = owned(oid)
    require(o["token"] and o["status"] in ("Pending", "Confirmed", "Delivered"), 409)
    if o["payment_state"] == "Paid" or o["status"] == "Delivered":
        record(
            oid,
            "Refund requested" if o["payment_state"] == "Paid" else "Return requested",
        )
    else:
        release(o, "Cancelled")
    return save(f"/orders/{oid}")


def reconcile(order, payment, event=None):
    require(
        payment.get("order_id") == order["gateway_order"]
        and order["gateway_order"]
        and payment.get("currency") == "INR"
        and payment.get("amount") == order["total"] * 100
        and payment.get("id"),
        400,
    )
    oid = order["id"]
    status = payment.get("status")
    if (
        event
        and not sql(
            "INSERT OR IGNORE INTO payment_events VALUES(?,?,?,CURRENT_TIMESTAMP)",
            event,
            oid,
            status,
        ).rowcount
    ):
        return
    if order["payment_id"]:
        require(order["payment_id"] == payment["id"] or status == "failed", 409)
        return
    if status == "captured" and payment.get("captured") is True:
        if order["status"] != "Pending" or order["reserved_until"] <= now():
            if order["status"] == "Pending":
                release(order, "Expired")
            sql(
                "UPDATE orders SET payment_id=?,payment_state='Capture under review' WHERE id=?",
                payment["id"],
                oid,
            )
            record(oid, "Review required")
            return
        sql(
            "UPDATE orders SET payment_id=?,payment_state='Paid' WHERE id=?",
            payment["id"],
            oid,
        )
        record(oid, "Confirmed")
        clear_items(order)
    elif status == "failed" and order["status"] == "Pending":
        release(order, "Failed")


@bp.post("/orders/<int:oid>/verify")
def verify_payment(oid):
    o = owned(oid)
    require(
        o["gateway_order"] and o["gateway_order"] == field("razorpay_order_id", True)
    )
    pid = field("razorpay_payment_id", True)
    require(re.fullmatch(r"pay_[a-zA-Z0-9]+", pid))
    gateway = client()
    signature = field("razorpay_signature", True)
    try:
        gateway.utility.verify_payment_signature(
            dict(
                razorpay_order_id=o["gateway_order"],
                razorpay_payment_id=pid,
                razorpay_signature=signature,
            )
        )
    except Exception:
        abort(400)
    net.db().commit()
    try:
        payment = gateway.payment.fetch(pid, timeout=10)
    except Exception:
        flash("Verification unavailable. Check order status before retrying.")
        return redirect(f"/orders/{oid}")
    require(payment.get("id") == pid)
    sql("BEGIN IMMEDIATE")
    reconcile(owned(oid), payment)
    return save(f"/orders/{oid}")


@bp.post("/payments/webhook")
def webhook():
    gateway = client()
    require(
        request.content_length is not None and request.content_length <= 262144, 413
    )
    try:
        gateway.utility.verify_webhook_signature(
            request.get_data().decode("utf8"),
            request.headers.get("X-Razorpay-Signature", ""),
            os.environ["RAZORPAY_WEBHOOK_SECRET"],
        )
    except Exception:
        abort(400)
    data = request.get_json()
    if data.get("event") in ("refund.processed", "refund.failed"):
        refund = data.get("payload", {}).get("refund", {}).get("entity", {})
        require(data["event"] == "refund." + str(refund.get("status")))
        sql("BEGIN IMMEDIATE")
        o = one("SELECT * FROM orders WHERE payment_id=?", refund.get("payment_id"))
        require(o, 404)
        apply_refund(o, refund)
        net.db().commit()
        return "", 204
    if data.get("event") not in ("payment.captured", "payment.failed"):
        return "", 204
    payment = data.get("payload", {}).get("payment", {}).get("entity", {})
    require(data["event"] == "payment." + str(payment.get("status")))
    sql("BEGIN IMMEDIATE")
    order = one("SELECT * FROM orders WHERE gateway_order=?", payment.get("order_id"))
    require(order, 404)
    reconcile(order, payment, data["event"] + "/" + str(payment.get("id")))
    net.db().commit()
    return "", 204


FLOW = {"Confirmed": "Packed", "Packed": "Shipped", "Shipped": "Delivered"}


@bp.post("/manage/orders/<int:oid>")
def fulfill(oid):
    require(g.uid, 403)
    net.role("admin")
    o = one("SELECT * FROM orders WHERE id=?", oid)
    if field("next") == "Refund":
        require(
            o
            and o["status"] == "Refund requested"
            and o["payment_state"] == "Paid"
            and o["payment_id"]
            and not o["refund_id"],
            409,
        )
        gateway = client()
        record(oid, "Refund pending")
        net.db().commit()
        try:
            result = gateway.payment.refund(
                o["payment_id"],
                {"amount": o["total"] * 100, "speed": "normal"},
                timeout=10,
            )
        except Exception:
            flash(
                "Refund response unavailable. Check the gateway before taking further action."
            )
            return redirect("/manage")
        sql("BEGIN IMMEDIATE")
        apply_refund(one("SELECT * FROM orders WHERE id=?", oid), result)
        return save("/manage")
    require(
        o
        and o["status"] in FLOW
        and field("next") == FLOW[o["status"]]
        and o["payment_state"] in ("Paid", "Due on delivery"),
        409,
    )
    if FLOW[o["status"]] == "Delivered" and o["payment_state"] == "Due on delivery":
        require(field("collected"))
        sql("UPDATE orders SET payment_state='Collected on delivery' WHERE id=?", oid)
    record(oid, FLOW[o["status"]])
    return save("/manage")


@bp.route("/manage", methods=["GET", "POST"])
def manage():
    require(g.uid, 403)
    net.role("admin")
    if request.args.get("export") == "orders" and request.method == "GET":
        report = io.StringIO()
        writer = csv.writer(report)
        writer.writerow(
            ["Order ID", "Created", "Total INR", "Paw Points", "Status", "Payment"]
        )
        for r in sql(
            "SELECT id,created,total,discount,status,payment_state FROM orders ORDER BY id DESC"
        ):
            writer.writerow(
                [
                    "'" + str(v)
                    if str(v).lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in r
                ]
            )
        return Response(
            report.getvalue(),
            mimetype="text/csv",
            headers={
                "Content-Disposition": "attachment; filename=orders.csv",
                "Cache-Control": "private, no-store",
            },
        )
    if request.method == "POST":
        action = field("action", True)
        if action == "coupon":
            code = field("code", True).upper()
            require(re.fullmatch("[A-Z0-9_-]{2,32}", code))
            amount = number("amount")
            try:
                coupon_expiry = date.fromisoformat(field("expires", True))
            except ValueError:
                abort(400)
            sql(
                "INSERT OR REPLACE INTO coupons VALUES(?,?,?,?,?)",
                code,
                amount,
                number("minimum", amount + 1),
                coupon_expiry.isoformat(),
                int("active" in request.form),
            )
        elif action == "supplier":
            require(
                sql(
                    "INSERT OR IGNORE INTO suppliers(name,contact) VALUES(?,?)",
                    field("name", True),
                    field("contact", True),
                ).rowcount,
                409,
            )
        elif action == "purchase":
            supplier, product = number("supplier"), number("product")
            require(
                one("SELECT 1 FROM suppliers WHERE id=?", supplier)
                and one(
                    "SELECT 1 FROM products WHERE id=? AND stock IS NOT NULL", product
                )
            )
            sql(
                "INSERT INTO supply_orders(supplier,product,qty,cost,author) VALUES(?,?,?,?,?)",
                supplier,
                product,
                number("qty"),
                number("cost", 0),
                g.uid,
            )
        elif action == "receive":
            po = one(
                "SELECT * FROM supply_orders WHERE id=? AND received IS NULL",
                number("po"),
            )
            require(po, 409)
            sql(
                "UPDATE supply_orders SET received=CURRENT_TIMESTAMP WHERE id=?",
                po["id"],
            )
            sql(
                "UPDATE products SET stock=stock+? WHERE id=?", po["qty"], po["product"]
            )
        elif action == "species":
            name = field("name", True)
            require(len(name) <= 60)
            sql(
                """INSERT INTO species(name,family,active) VALUES(?,?,?)
                ON CONFLICT(name) DO UPDATE SET family=excluded.family,active=excluded.active""",
                name,
                field("family", True),
                int("active" in request.form),
            )
        elif action == "breed":
            require(field("species") in species())
            sql(
                "INSERT OR REPLACE INTO breeds VALUES(?,?,?)",
                field("species"),
                field("name", True),
                int("active" in request.form),
            )
        elif action == "stock":
            pid = number("product")
            require(one("SELECT 1 FROM products WHERE id=?", pid), 404)
            require(
                not one(
                    """SELECT 1 FROM orders o JOIN order_items i ON i.purchase=o.id
                    WHERE i.product=? AND o.status='Pending'""",
                    pid,
                ),
                409,
            )
            sql(
                "UPDATE products SET stock=?,price=?,active=? WHERE id=?",
                number("stock", 0),
                number("price"),
                int("active" in request.form),
                pid,
            )
        elif action == "product":
            kinds = set(request.form.getlist("species"))
            require(kinds and kinds.issubset(species()))
            expiry = field("expires") or None
            try:
                require(not expiry or date.fromisoformat(expiry) > date.today())
            except ValueError:
                abort(400)
            url = field("image")
            require(not url or url.startswith("https://"))
            pid = sql(
                """INSERT INTO products(name,category,price,stock,brand,variant,batch,expires,image,info)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                field("name", True),
                field("category", True),
                number("price"),
                number("stock", 0),
                field("brand"),
                field("variant"),
                field("batch"),
                expiry,
                url,
                field("info"),
            ).lastrowid
            for animal in kinds:
                sql("INSERT INTO suitability VALUES(?,?)", pid, animal)
        else:
            abort(400)
        return save("/manage")
    return render_template(
        "manage.html",
        coupons=rows("SELECT * FROM coupons"),
        retail=RETAIL,
        suppliers=rows("SELECT * FROM suppliers"),
        supply=rows("""SELECT po.*,s.name supplier_name,p.name product_name FROM supply_orders po
            JOIN suppliers s ON s.id=po.supplier JOIN products p ON p.id=po.product ORDER BY po.id DESC"""),
        totals=rows(
            "SELECT pet_type,count(*) n FROM dogs WHERE archived=0 GROUP BY pet_type ORDER BY n DESC"
        ),
        animals=rows("SELECT * FROM species ORDER BY family,name"),
        products=rows("SELECT * FROM products ORDER BY id DESC"),
        order_lines=rows("SELECT * FROM order_items"),
        purchases=rows("SELECT * FROM orders ORDER BY id DESC"),
        flow=FLOW,
        sales=one(
            "SELECT coalesce(sum(total),0) FROM orders WHERE payment_state='Paid'"
        )[0],
    )


def apply_refund(order, refund):
    require(
        order["status"] in ("Refund pending", "Refund failed", "Refunded")
        and refund.get("payment_id") == order["payment_id"]
        and refund.get("amount") == order["total"] * 100
        and refund.get("currency") == "INR"
        and refund.get("id")
        and order["refund_id"] in (None, refund["id"]),
        409,
    )
    if order["status"] == "Refunded":
        return
    oid = order["id"]
    sql("UPDATE orders SET refund_id=? WHERE id=?", refund["id"], oid)
    if refund["status"] == "processed":
        sql("UPDATE orders SET payment_state='Refunded' WHERE id=?", oid)
        sql(
            "UPDATE users SET points=points+? WHERE id=?",
            order["discount"],
            order["user_id"],
        )
        record(oid, "Refunded")
    elif refund["status"] == "failed" and order["status"] != "Refund failed":
        record(oid, "Refund failed")


@bp.post("/orders/<int:oid>/check")
def check_order(oid):
    o = owned(oid)
    require(o["status"] == "Pending" and o["gateway_order"], 409)
    net.db().commit()
    gateway = client()
    try:
        payments = gateway.order.payments(o["gateway_order"], timeout=10)["items"]
    except Exception:
        flash("Unable to check the payment provider. Try again later.")
        return redirect(f"/orders/{oid}")
    sql("BEGIN IMMEDIATE")
    captured = next((p for p in payments if p.get("status") == "captured"), None)
    if captured:
        reconcile(owned(oid), captured)
    else:
        expire()
    return save(f"/orders/{oid}")


def delivery_address():
    if request.args.get("address"):
        address = one(
            "SELECT * FROM addresses WHERE owner=? AND id=?",
            g.uid,
            request.args["address"],
        )
        require(address, 404)
        return address
    return one(
        "SELECT * FROM addresses WHERE owner=? ORDER BY preferred DESC,id DESC LIMIT 1",
        g.uid,
    ) or one("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 1", g.uid)


@bp.route("/addresses", methods=["GET", "POST"])
def addresses():
    if not g.uid:
        return redirect("/login")
    if request.method == "POST":
        values = [field(k, True) for k in ("phone", "address", "city", "region", "pin")]
        require(
            re.fullmatch("[6-9][0-9]{9}", values[0])
            and re.fullmatch("[1-9][0-9]{5}", values[-1])
        )
        default = "preferred" in request.form
        if default:
            sql("UPDATE addresses SET preferred=0 WHERE owner=?", g.uid)
        if field("id"):
            require(
                sql(
                    "UPDATE addresses SET phone=?,address=?,city=?,region=?,pin=?,preferred=? WHERE owner=? AND id=?",
                    *values,
                    default,
                    g.uid,
                    number("id"),
                ).rowcount,
                404,
            )
        else:
            sql(
                "INSERT INTO addresses(phone,address,city,region,pin,preferred,owner) VALUES(?,?,?,?,?,?,?)",
                *values,
                default,
                g.uid,
            )
        return save("/addresses")
    return render_template(
        "addresses.html",
        addresses=rows("SELECT * FROM addresses WHERE owner=?", g.uid),
        item=one(
            "SELECT * FROM addresses WHERE owner=? AND id=?",
            g.uid,
            request.args.get("edit"),
        ),
    )


@bp.get("/orders/<int:oid>/document")
def document(oid):
    o = owned(oid)
    require(
        o["token"]
        and o["payment_state"]
        in ("Paid", "Collected on delivery", "Due on delivery", "Refunded"),
        409,
    )
    response = Response(
        render_template(
            "document.html",
            o=o,
            lines=rows("SELECT * FROM order_items WHERE purchase=?", oid),
            seller=os.getenv("PAWLIFE_SELLER"),
            office=os.getenv("PAWLIFE_SELLER_ADDRESS"),
        ),
        mimetype="text/html",
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="PawLife-{oid}.html"'
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'"
    )
    return response
