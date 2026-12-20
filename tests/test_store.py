import hashlib
import hmac
import json
import secrets
from unittest.mock import Mock

import pytest

import test_network
from test_network import post, login, PET

network = test_network.network

DELIVERY = dict(
    phone="9876543210",
    pin="560001",
    region="Karnataka",
    city="Bengaluru",
    address="Test Lane",
    token="one",
    payment_method="Razorpay",
)


@pytest.fixture
def gateway(monkeypatch):
    import razorpay
    import storefront

    key = secrets.token_hex()
    hook = secrets.token_hex()
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_fixture")
    monkeypatch.setenv("RAZORPAY_MODE", "test")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", key)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", hook)
    sdk = razorpay.Client(auth=("rzp_test_fixture", key))
    sdk.order.create = Mock(
        side_effect=lambda data, **kw: dict(data, id="order_fixture")
    )
    sdk.payment.fetch = Mock()
    monkeypatch.setattr(storefront, "client", lambda: sdk)
    return sdk, key, hook


def sign(key, data):
    return hmac.new(key.encode(), data, hashlib.sha256).hexdigest()


def send(client, hook, payment):
    payload = json.dumps(
        dict(
            event="payment." + payment["status"],
            payload={"payment": {"entity": payment}},
        )
    ).encode()
    return client.post(
        "/payments/webhook",
        data=payload,
        content_type="application/json",
        headers={"X-Razorpay-Signature": sign(hook, payload)},
    ).status_code


def test_verified_callback_and_webhook(network, gateway):
    new, owner, admin, db = network
    sdk, key, hook = gateway
    post(admin, "/manage", action="stock", stock=2, price=125, product=1, active="on")
    post(owner, "/cart/add/1")
    post(owner, "/cart", **DELIVERY)
    post(owner, "/cart", **DELIVERY)
    assert sdk.order.create.call_count == 1
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (1,)
    assert db.execute("SELECT total,payment_state FROM orders").fetchall() == [
        (125, "Pending")
    ]
    html = owner.get("/orders/1").data
    assert (
        key.encode() not in html
        and hook.encode() not in html
        and b"checkout.razorpay.com" in html
    )
    assert new("other").get("/orders/1").status_code == 404
    payment = dict(
        id="pay_fixture",
        order_id="order_fixture",
        amount=12500,
        currency="INR",
        status="captured",
        captured=True,
    )
    assert send(owner, "incorrect", payment) == 400
    assert send(owner, hook, dict(payment, amount=100)) == 400
    assert send(owner, hook, dict(payment, currency="USD")) == 400
    values = dict(
        razorpay_payment_id="pay_fixture",
        razorpay_order_id="order_fixture",
        razorpay_signature="wrong",
    )
    post(owner, "/orders/1/verify", 400, **values)
    values["razorpay_signature"] = sign(key, b"order_fixture|pay_fixture")
    sdk.payment.fetch.return_value = dict(payment, captured=False, status="authorized")
    post(owner, "/orders/1/verify", **values)
    assert db.execute("SELECT qty FROM baskets").fetchone() == (1,)
    sdk.payment.fetch.return_value = payment
    post(owner, "/orders/1/verify", **values)
    assert send(owner, hook, payment) == 204
    assert send(owner, hook, payment) == 204
    assert send(owner, hook, dict(payment, status="failed", captured=False)) == 204
    assert db.execute("SELECT payment_state FROM orders").fetchone() == ("Paid",)
    assert db.execute("SELECT count(*) FROM baskets").fetchone() == (0,)
    assert db.execute(
        "SELECT count(*) FROM order_history WHERE state='Confirmed'"
    ).fetchone() == (1,)
    post(owner, "/manage/orders/1", 403, next="Packed")
    post(admin, "/manage/orders/1", next="Packed")
    assert b"Packed" in owner.get("/orders/1").data


@pytest.mark.parametrize("failure", ["failed", "timeout", "expire", "cancel"])
def test_release(network, gateway, failure):
    import app

    _, owner, admin, db = network
    sdk, _, hook = gateway
    post(admin, "/manage", action="stock", stock=1, price=25, product=1, active="on")
    post(owner, "/cart/add/1")
    if failure == "timeout":
        sdk.order.create.side_effect = TimeoutError
    post(owner, "/cart", **DELIVERY)
    payment = dict(
        id="pay_fixture",
        order_id="order_fixture",
        amount=2500,
        currency="INR",
        status="failed",
        captured=False,
    )
    if failure == "failed":
        assert send(owner, hook, payment) == 204
        assert send(owner, hook, payment) == 204
    if failure == "expire":
        db.execute("UPDATE orders SET reserved_until='2000'")
        db.commit()
        assert app.app.test_cli_runner().invoke(args=["store", "expire"]).exit_code == 0
        assert send(owner, hook, dict(payment, status="captured", captured=True)) == 204
    if failure == "cancel":
        post(owner, "/orders/1/cancel")
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (1,)
    assert db.execute("SELECT qty FROM baskets").fetchone() == (1,)
    assert db.execute("SELECT payment_state FROM orders").fetchone()[0] != "Paid"


def test_guest_and_persistent_cart(network, monkeypatch):
    import app

    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    _, owner, admin, db = network
    guest = app.app.test_client()
    assert guest.get("/").status_code == 200
    post(admin, "/manage", action="stock", stock=2, price=80, product=1, active="on")
    post(owner, "/cart/add/1")
    post(guest, "/cart/add/1")
    login(guest, "owner")
    post(guest, "/cart/add/1")
    assert db.execute("SELECT qty FROM baskets").fetchone() == (2,)
    assert b"Razorpay" not in guest.get("/cart").data
    post(guest, "/cart", 400, **DELIVERY)
    post(guest, "/cart/add/1", action="minus")
    post(guest, "/cart/add/1", action="save")
    assert b"1299" not in guest.get("/shop?saved=1").data
    post(owner, "/cart/add/1")
    post(
        owner,
        "/cart",
        **dict(DELIVERY, payment_method="Cash on Delivery", subtotal="1"),
    )
    assert not db.execute("SELECT * FROM orders").fetchall()
    post(
        owner,
        "/cart",
        **dict(DELIVERY, payment_method="Cash on Delivery", subtotal="80"),
    )
    assert db.execute("SELECT total,payment_state FROM orders").fetchone() == (
        80,
        "Due on delivery",
    )
    assert owner.get("/orders").status_code == 200
    assert admin.get("/manage").status_code == 200


def test_species_and_stock(network):
    _, owner, admin, db = network
    post(owner, "/manage", 403, action="species", name="Bad")
    post(
        admin,
        "/manage",
        action="species",
        name="Axolotl",
        family="Amphibian",
        active="on",
    )
    post(
        admin, "/manage", action="breed", name="Golden", species="Axolotl", active="on"
    )
    for (animal,) in db.execute("SELECT name FROM species"):
        post(
            owner,
            "/dogs",
            **dict(PET, pet_type=animal, blood="Unknown", weight="0.001"),
        )
    assert (
        db.execute("SELECT count(*) FROM dogs").fetchone()[0]
        == 1 + db.execute("SELECT count(*) FROM species").fetchone()[0]
    )
    post(
        admin,
        "/manage",
        400,
        action="product",
        name="Aquatic supplies",
        category="Habitat",
        price=40,
        stock=2,
        species=["Axolotl", "Goldfish"],
    )
    post(
        admin,
        "/manage",
        action="product",
        name="Farm brush",
        category="Grooming",
        price=40,
        stock=2,
        species=["Cow", "Buffalo"],
        variant="Small",
    )
    for animal in ("Cow", "Cattle", "Buffalo"):
        assert b"Farm brush" in owner.get("/shop?species=" + animal).data
    assert b"Farm brush" not in owner.get("/shop?species=Horse").data
    pid = db.execute("SELECT max(id) FROM products").fetchone()[0]
    assert owner.get(f"/products/{pid}").status_code == 200
    db.execute("UPDATE products SET expires='2000-01-01' WHERE id=?", (pid,))
    db.commit()
    post(owner, f"/cart/add/{pid}")
    assert db.execute("SELECT count(*) FROM baskets").fetchone() == (0,)


def test_clinical_privacy(network):
    from datetime import date, timedelta
    import app

    new, owner, admin, db = network
    h = new("hospital", "hospital")
    second = new("second", "hospital")
    today = date.today()
    entry = dict(
        notes="entry",
        given=today.isoformat(),
        due=(today + timedelta(days=5)).isoformat(),
        vaccine="Example record",
        batch="sample",
    )
    post(h, "/pet/1", 403, **entry)
    post(owner, "/dogs/1/edit", sharing="on", microchip="private-id", **PET)
    post(h, "/pet/1", **entry)
    post(h, "/pet/1", 409, **entry)
    assert b"Example record" in owner.get("/pet/1").data
    assert b"private-id" not in h.get("/pet/1").data
    result = app.app.test_cli_runner().invoke(args=["reminders"])
    assert result.exit_code == 0
    assert db.execute(
        "SELECT count(*) FROM notices WHERE kind='vaccination'"
    ).fetchone() == (1,)
    post(owner, "/new", category="Diagnostics", pet=1, details="Request")
    post(h, "/case/1", action="accept")
    post(h, "/case/1", action="lab", test="Sample", specimen="T1")
    post(h, "/case/1", action="report", lab=1, report="Confidential result")
    assert b"Confidential result" in owner.get("/case/1").data
    assert second.get("/case/1").status_code == 404
    post(h, "/equipment", name="Scanner", serial="test", due=today.isoformat())
    post(second, "/equipment", 404, asset=1, state="Retired", due=today.isoformat())
    assert b"Scanner" in h.get("/care").data


def test_adoption_moderation(network):
    new, owner, admin, db = network
    applicant = new("candidate")
    post(
        owner,
        "/adoption",
        pet=1,
        action="submit",
        description="Available cat",
        consent="on",
    )
    assert b"Available cat" not in applicant.get("/adoption").data
    post(applicant, "/adoption", 403, placement=1, action="Published")
    post(admin, "/adoption", placement=1, action="Published")
    assert b"Available cat" in applicant.get("/adoption").data
    post(
        applicant,
        "/adoption",
        action="apply",
        placement=1,
        message="Private application",
    )
    assert b"Private application" in owner.get("/adoption").data
    assert b"Private application" not in new("stranger").get("/adoption").data
    post(owner, "/adoption", action="select", placement=1, application=1)
    assert b"Selected" in applicant.get("/adoption").data
    assert applicant.get("/pet/1").status_code == 404


def test_purchase_order(network):
    _, owner, admin, db = network
    post(admin, "/manage", action="stock", stock=0, price=100, product=1, active="on")
    post(admin, "/manage", action="supplier", name="Test supplier", contact="Test")
    post(admin, "/manage", action="purchase", supplier=1, product=1, qty=7, cost=300)
    post(admin, "/manage", action="receive", po=1)
    post(admin, "/manage", 409, action="receive", po=1)
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (7,)
    assert b"Test supplier" in admin.get("/manage").data


def test_reconcile_refund_and_export(network, gateway):
    _, owner, admin, db = network
    sdk, _, hook = gateway
    post(admin, "/manage", action="stock", stock=1, price=100, product=1, active="on")
    post(owner, "/cart/add/1")
    post(owner, "/cart", **DELIVERY)
    sdk.order.payments = Mock(
        return_value={
            "items": [
                dict(
                    id="pay_fixture",
                    order_id="order_fixture",
                    amount=10000,
                    currency="INR",
                    status="captured",
                    captured=True,
                )
            ]
        }
    )
    post(owner, "/orders/1/check")
    post(owner, "/orders/1/cancel")
    refund = dict(
        id="rfnd_fixture",
        payment_id="pay_fixture",
        amount=10000,
        currency="INR",
        status="pending",
    )
    sdk.payment.refund = Mock(return_value=refund)
    post(admin, "/manage/orders/1", next="Refund")
    post(admin, "/manage/orders/1", 409, next="Refund")
    assert sdk.payment.refund.call_count == 1
    assert db.execute("SELECT payment_state FROM orders").fetchone() == ("Paid",)
    payload = json.dumps(
        dict(
            event="refund.processed",
            payload={"refund": {"entity": dict(refund, status="processed")}},
        )
    ).encode()
    for _ in range(2):
        assert (
            owner.post(
                "/payments/webhook",
                data=payload,
                content_type="application/json",
                headers={"X-Razorpay-Signature": sign(hook, payload)},
            ).status_code
            == 204
        )
    assert db.execute("SELECT payment_state FROM orders").fetchone() == ("Refunded",)
    assert owner.get("/manage?export=orders").status_code == 403
    assert b"Refunded" in admin.get("/manage?export=orders").data


def test_recovery_and_addresses(network, monkeypatch):
    import app
    import recovery

    new, owner, _, db = network
    other = new("another")
    data = {k: DELIVERY[k] for k in ("address", "phone", "region", "city", "pin")}
    post(owner, "/addresses", **data, preferred="on")
    assert b"Test Lane" in owner.get("/addresses").data
    assert b"Test Lane" not in other.get("/addresses").data
    post(other, "/addresses", 404, id=1, **data)
    assert other.get("/cart?address=1").status_code == 404
    client = app.app.test_client()
    monkeypatch.setattr(recovery, "enabled", lambda: True)
    delivery = Mock()
    monkeypatch.setattr(recovery, "deliver", delivery)
    assert client.get("/forgot").status_code == 200
    post(client, "/forgot", email="owner@x.test")
    token = delivery.call_args.args[1]
    post(client, "/reset", 400, token="invalid", password="replacement-1234")
    post(client, "/reset", token=token, password="replacement-1234")
    assert owner.get("/dashboard").status_code == 302
    client.get("/login")
    post(client, "/reset", 400, token=token, password="replacement-5678")
    post(client, "/login", email="owner@x.test", password="replacement-1234")
    assert client.get("/dashboard").status_code == 200


def test_coupon_document_and_verified_review(network):
    new, owner, admin, db = network
    post(
        admin,
        "/manage",
        action="coupon",
        code="TEST",
        amount=25,
        minimum=50,
        expires="2099-12-01",
        active="on",
    )
    post(owner, "/cart/add/1")
    assert b"TEST saves INR 25" in owner.get("/cart?coupon=test").data
    checkout = dict(
        DELIVERY, payment_method="Cash on Delivery", coupon="test", saving=999
    )
    post(owner, "/cart", **checkout)
    assert not db.execute("SELECT * FROM orders").fetchall()
    checkout["saving"] = 25
    post(owner, "/cart", **checkout)
    assert (
        db.execute("SELECT total FROM orders").fetchone()[0]
        == db.execute("SELECT price-25 FROM products WHERE id=1").fetchone()[0]
    )
    assert b"Coupon discount INR 25" in owner.get("/orders/1/document").data
    assert new("stranger").get("/orders/1/document").status_code == 404
    post(owner, "/products/1/review", 403, rating=5, review="Too early")
    for state in ("Packed", "Shipped", "Delivered"):
        post(admin, "/manage/orders/1", next=state, collected="yes")
    post(owner, "/products/1/review", rating=5, review="Good fit")
    assert b"Good fit" in owner.get("/products/1").data


def test_blood_unit_and_clinician_scope(network):
    from datetime import date, timedelta, datetime

    new, owner, admin, db = network
    hospital = new("clinic", "hospital")
    second = new("other", "hospital")
    today = date.today()
    post(
        hospital,
        "/blood-units",
        unit="1",
        species="Cat",
        blood="A",
        component="test",
        collected=today.isoformat(),
        expires=(today + timedelta(days=1)).isoformat(),
    )
    post(second, "/blood-units", 404, id=1, state="Screened", checked="on")
    post(hospital, "/blood-units", id=1, state="Screened", checked="on")
    post(owner, "/new", pet=1, category="Blood", details="Help", blood="A")
    post(hospital, "/case/1", action="accept")
    post(hospital, "/blood-units", 409, id=1, state="Issued", ticket=1)
    post(hospital, "/blood-units", id=1, state="Issued", ticket=1, checked="on")
    post(hospital, "/blood-units", 409, id=1, state="Issued", ticket=1, checked="on")
    post(
        hospital, "/staff", name="Vet", hours="AM", specialty="General", species="Horse"
    )
    start = (datetime.now() + timedelta(days=1)).isoformat(timespec="minutes")
    post(hospital, "/staff", doctor=1, start=start)
    post(hospital, "/case/1", 409, action="schedule", doctor=1, start=start)
    assert b"Issued" in hospital.get("/care").data


def test_store_range(network):
    import app
    from shop_catalogue import ITEMS

    _, owner, _, db = network
    app.init_db()
    html = owner.get("/shop").get_data(as_text=True)
    assert "Goldfish" not in html and "Parrot" not in html
    for label, items in ITEMS.items():
        assert f">{label}</option>" in html
        result = owner.get("/shop", query_string={"species": label}).get_data(
            as_text=True
        )
        for name, *_ in items:
            assert name in result
            assert db.execute(
                "SELECT count(*) FROM products WHERE name=?", (name,)
            ).fetchone() == (1,)
    pid = db.execute(
        "INSERT INTO products(name,category,price) VALUES('Parrot perch','Bird supplies',99)"
    ).lastrowid
    db.execute("INSERT INTO suitability VALUES(?,'Parrot')", (pid,))
    db.commit()
    assert b"Parrot perch" not in owner.get("/shop?species=Parrot").data
    assert b"Bird supplies" not in owner.get("/shop").data
    assert owner.get(f"/products/{pid}").status_code == 404
    post(owner, f"/cart/add/{pid}", 404)
    assert b"Parrot" in owner.get("/dogs").data
