import json
from unittest.mock import Mock
import pytest
import test_store
from test_store import DELIVERY, post, sign

network = test_store.network
gateway = test_store.gateway


def local(monkeypatch):
    import app

    monkeypatch.setitem(app.app.config, "LOCAL_SIMULATOR", True)
    monkeypatch.setenv("PAWLIFE_ENV", "development")
    monkeypatch.setenv("PAWLIFE_SIMULATOR", "1")
    monkeypatch.setenv("RAZORPAY_MODE", "test")
    monkeypatch.setenv("PAWLIFE_DEMO", "1")


@pytest.mark.parametrize("state", ["DEMO_SUCCESS", "DEMO_FAILED", "DEMO_CANCELLED"])
def test_simulator(network, monkeypatch, state):
    new, owner, admin, db = network
    local(monkeypatch)
    post(admin, "/manage", action="stock", stock=2, price=275, product=1, active="on")
    post(owner, "/cart/add/1")
    data = dict(DELIVERY, payment_method="demo")
    url = post(owner, "/cart", **data).location
    assert post(owner, "/cart", **data).location == url
    assert b"No real payment" in owner.get(url).data
    assert owner.get(url + "/image").data.startswith(b"\x89PNG")
    assert new("stranger").get(url).status_code == 404
    post(owner, url, action="DEMO_PENDING")
    post(owner, url, action=state)
    assert owner.get(url + "/status").json["status"] == state
    post(owner, url, 409, action="DEMO_SUCCESS")
    if state != "DEMO_SUCCESS":
        retry = post(owner, url, action="retry").location
        assert retry != url
        assert owner.get(retry + "/image").data.startswith(b"\x89PNG")
    assert db.execute("SELECT count(*) FROM orders").fetchone() == (0,)
    assert db.execute("SELECT qty FROM baskets").fetchone() == (1,)
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (2,)
    assert db.execute("SELECT amount FROM demo_payments LIMIT 1").fetchone() == (275,)
    monkeypatch.setenv("PAWLIFE_ENV", "production")
    assert owner.get(url).status_code == 404
    post(owner, "/cart", 400, **data)


def test_demo_expiry(network, monkeypatch):
    _, owner, _, db = network
    local(monkeypatch)
    post(owner, "/cart/add/1")
    url = post(owner, "/cart", **dict(DELIVERY, payment_method="demo")).location
    db.execute("UPDATE demo_payments SET expires=0")
    db.commit()
    post(owner, url, 409, action="DEMO_SUCCESS")
    assert b"DEMO_EXPIRED" in owner.get(url).data
    assert post(owner, url, action="retry").location != url


def qr_setup(network, gateway, monkeypatch):
    new, owner, admin, db = network
    sdk, key, hook = gateway
    monkeypatch.setenv("RAZORPAY_QR_ENABLED", "1")
    monkeypatch.setenv("RAZORPAY_METHODS", "upi,card,netbanking,wallet")
    sdk.qrcode.create = Mock(
        side_effect=lambda data, **kw: dict(
            data, id="qr_fixture", status="active", image_url="https://rzp.io/i/fixture"
        )
    )
    post(admin, "/manage", action="stock", stock=2, price=299, product=1, active="on")
    post(owner, "/cart/add/1")
    html = owner.get("/cart").data
    for method in ["qr", "upi", "card", "netbanking", "wallet"]:
        assert f'value="{method}"'.encode() in html
    post(owner, "/cart", **dict(DELIVERY, payment_method="qr"))
    args = sdk.qrcode.create.call_args.args[0]
    assert (
        args["payment_amount"] == 29900
        and args["usage"] == "single_use"
        and args["fixed_amount"]
    )
    assert args["notes"]["pawlife_order"] == "1"
    assert not sdk.order.create.called
    assert b"https://rzp.io/i/fixture" in owner.get("/orders/1").data
    assert not owner.get("/orders/1/status").json["verified"]
    assert new("outsider").get("/orders/1/status").status_code == 404
    return dict(
        id="pay_qr1",
        amount=29900,
        currency="INR",
        captured=True,
        status="captured",
        method="upi",
    )


def test_qr_webhook(network, gateway, monkeypatch):
    _, owner, admin, db = network
    payment = qr_setup(network, gateway, monkeypatch)

    def event(p, qrid="qr_fixture", secret=gateway[2]):
        body = json.dumps(
            dict(
                event="qr_code.credited",
                payload={"qr_code": {"entity": {"id": qrid}}, "payment": {"entity": p}},
            )
        ).encode()
        return owner.post(
            "/payments/webhook",
            data=body,
            content_type="application/json",
            headers={"X-Razorpay-Signature": sign(secret, body)},
        ).status_code

    assert event(payment, secret="wrong") == 400
    assert event(payment, "qr_other") == 404
    assert event(dict(payment, amount=1)) == 400
    assert event(dict(payment, captured=False)) == 400
    assert event(payment) == event(payment) == 204
    assert owner.get("/orders/1/status").json["verified"]
    assert b"Payment successful" in owner.get("/orders/1").data
    assert db.execute("SELECT count(*) FROM baskets").fetchone() == (0,)
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (1,)
    assert b"pay_qr1" in admin.get("/manage/payments?environment=test&method=upi").data
    assert b"pay_qr1" not in admin.get("/manage/payments?environment=live").data
    assert owner.get("/manage/payments").status_code == 403
    assert admin.get("/orders/1/document").status_code == 200


def test_qr_check(network, gateway, monkeypatch):
    _, owner, _, db = network
    payment = qr_setup(network, gateway, monkeypatch)
    gateway[0].qrcode.fetch_all_payments = Mock(return_value={"items": [payment]})
    post(owner, "/orders/1/check")
    assert db.execute("SELECT payment_state FROM orders").fetchone() == ("Paid",)


def test_qr_cancel(network, gateway, monkeypatch):
    _, owner, _, db = network
    qr_setup(network, gateway, monkeypatch)
    gateway[0].qrcode.close = Mock(
        return_value={
            "id": "qr_fixture",
            "status": "closed",
            "payments_count_received": 0,
        }
    )
    post(owner, "/orders/1/cancel")
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (2,)
    assert db.execute("SELECT qty FROM baskets").fetchone() == (1,)
    assert post(owner, "/orders/1/retry").location.startswith("/cart")


def test_qr_expiry(network, gateway, monkeypatch):
    _, owner, _, db = network
    qr_setup(network, gateway, monkeypatch)
    db.execute("UPDATE orders SET reserved_until='2000'")
    db.commit()
    assert b"Payment expired" in owner.get("/orders/1").data
    assert post(owner, "/orders/1/retry").location.startswith("/cart")
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone() == (2,)


def test_fee_snapshot(network, monkeypatch):
    _, owner, admin, db = network
    post(admin, "/manage", action="stock", stock=1, price=100, product=1, active="on")
    post(owner, "/cart/add/1")
    monkeypatch.setenv("PAWLIFE_DELIVERY_INR", "10")
    monkeypatch.setenv("PAWLIFE_INCLUDED_GST_BPS", "1000")
    data = dict(
        DELIVERY,
        payment_method="Cash on Delivery",
        subtotal="100",
        delivery="0",
        rate="1000",
    )
    post(owner, "/cart", **data)
    assert not db.execute("SELECT id FROM orders").fetchall()
    post(owner, "/cart", **dict(data, delivery="10"))
    assert db.execute("SELECT total,gst_paise,delivery FROM orders").fetchone() == (
        110,
        1000,
        10,
    )
    assert b"10.00" in owner.get("/orders/1/document").data


@pytest.mark.parametrize("method", ["upi", "card", "netbanking", "wallet"])
def test_checkout_choice(network, gateway, monkeypatch, method):
    _, owner, admin, db = network
    monkeypatch.setenv("RAZORPAY_METHODS", method)
    post(admin, "/manage", action="stock", stock=2, price=97, product=1, active="on")
    post(owner, "/cart/add/1")
    post(owner, "/cart", 400, **dict(DELIVERY, payment_method="qr"))
    post(owner, "/cart", **dict(DELIVERY, payment_method=method))
    assert db.execute("SELECT environment,instrument FROM orders").fetchone() == (
        "test",
        method,
    )
    assert b"checkout.razorpay.com" in owner.get("/orders/1").data
