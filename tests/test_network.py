import io
import sqlite3
from datetime import datetime, timedelta

import pytest
from PIL import Image

PASSWORD = "testing-12345"
PLACE = dict(lat="12", lon="77", area="Central")
PET = dict(
    pet_type="Cat",
    name="Pip",
    age=4,
    weight=5,
    breed="Mix",
    blood="A",
    history="confidential",
    vaccinated="on",
    healthy="on",
)


def post(c, path, expected=302, **data):
    with c.session_transaction() as sess:
        data["csrf"] = sess["csrf"]
    res = c.post(path, data=data)
    assert res.status_code == expected, (path, res.status_code)
    return res


def image():
    b = io.BytesIO()
    Image.new("RGB", (20, 20)).save(b, "PNG")
    b.seek(0)
    return b, "doc.png"


def login(c, name):
    c.get("/login")
    post(c, "/login", email=name + "@x.test", password=PASSWORD)
    c.get("/dashboard", follow_redirects=True)


@pytest.fixture
def network(tmp_path, monkeypatch):
    import app

    path = str(tmp_path / "legacy.db")
    monkeypatch.setattr(app, "DB", path)
    app.app.config.update(TESTING=True)
    con = sqlite3.connect(path)
    con.executescript(app.SCHEMA)
    con.execute("INSERT INTO users(name,email,points) VALUES('Original','original@test',123)")
    con.commit()
    app.init_db()
    app.init_db()
    assert con.execute("SELECT points FROM users").fetchone() == (123,)
    runner = app.app.test_cli_runner()
    assert runner.invoke(args=["create-admin", "admin@x.test", "--password", PASSWORD]).exit_code == 0
    admin = app.app.test_client()
    login(admin, "admin")

    def new(name, role="owner", approve=True):
        c = app.app.test_client()
        c.get("/register")
        post(c, "/register", name=name, role=role, email=name + "@x.test", password=PASSWORD, **PLACE)
        assert c.get("/profile").status_code == 200
        if role != "owner":
            assert c.get("/dogs").status_code == 403
            post(
                c,
                "/profile",
                name=name,
                credentials="proof",
                phone="555",
                proof=image(),
                emergency="on",
                **PLACE,
            )
            with c.session_transaction() as sess:
                uid = sess["uid"]
            if approve:
                post(admin, f"/verify/{uid}", state="approved")
                login(c, name)
        assert c.get("/care").status_code == 200
        return c

    owner = new("owner")
    post(owner, "/dogs", **PET)
    yield new, owner, admin, con
    con.close()


def test_registry(network):
    new, o, a, db = network
    assert o.post("/new").status_code == 403
    h = new("hospital", "hospital", False)
    assert not db.execute("SELECT * FROM registry").fetchall()
    post(a, "/verify/4", state="approved")
    login(h, "hospital")
    assert b"confidential" not in h.get("/pet/1").data
    post(h, "/pet/1", 403, notes="Forbidden")
    post(o, "/dogs/1/edit", sharing="on", **PET)
    assert b"confidential" in h.get("/pet/1").data
    post(h, "/pet/1", notes="Visit")
    new("second", "hospital")
    assert db.execute("SELECT count(*) FROM registry").fetchone() == (2,)
    post(o, "/profile", name="owner", lat=13, lon=77)
    assert h.get("/pet/1").status_code == 404
    post(o, "/profile", name="owner", **PLACE)
    post(a, "/verify/4", state="suspended")
    assert h.get("/pet/1").status_code == 302
    assert db.execute("SELECT count(*) FROM registry").fetchone() == (1,)
    post(o, "/dogs/1/delete")
    assert db.execute("SELECT archived FROM dogs").fetchone() == (1,)


def test_hospital(network):
    new, o, a, db = network
    h = new("clinic", "hospital")
    h2 = new("clinic2", "hospital")
    post(o, "/new", category="Emergency", pet=1, details="urgent", contact="111")
    assert h.get("/case/1").status_code == 200
    post(h, "/case/1", action="accept")
    post(h2, "/case/1", 404, action="accept")
    post(h, "/new", category="Equipment", parent=1, validated="yes", details="help")
    post(h2, "/case/2", action="message", note="available")
    assert b"available" in h.get("/case/2").data
    post(h, "/case/2", action="complete")
    post(h, "/staff", name="Doctor", specialty="General", hours="AM")
    start = (datetime.now() + timedelta(days=2)).isoformat(timespec="minutes")
    post(h, "/staff", doctor=1, start=start)
    post(h, "/staff", 409, doctor=1, start=start)
    post(h, "/case/1", action="schedule", doctor=1, start=start)
    assert b"Doctor" in o.get("/dashboard").data
    post(h, "/case/1", action="finish", note="done")
    post(
        o,
        "/new",
        category="Medicine",
        pet=1,
        details="Request",
        medicine="Rx",
        quantity="1",
        attachment=image(),
    )
    post(h, "/case/3", action="accept")
    post(h, "/case/3", 400, action="finish", doctor=1, note="missing authorization")
    post(h, "/case/3", action="finish", doctor=1, note="approved", authorized="yes")


def test_market(network):
    new, o, a, db = network
    p = new("trainer", "professional")
    q = new("second", "professional")
    start = (datetime.now() + timedelta(days=2)).isoformat(timespec="minutes")
    for c in [p, q]:
        post(
            c,
            "/listing",
            category="Training",
            species="Cat",
            description="home",
            price=90,
            minutes=60,
            enabled="yes",
        )
    for key in [1, 2]:
        post(o, "/new", category="Training", pet=1, details="home", start=start)
        post(p, f"/case/{key}", action="offer", start=start, price=95)
    post(q, "/case/1", action="offer", start=start, price=100)
    assert o.get("/case/1").status_code == 200
    post(o, "/case/1", action="choose", provider=4)
    post(o, "/case/2", 409, action="choose", provider=4)
    assert q.get("/case/1").status_code == 404
    post(o, "/case/1", 409, action="review", rating=5, note="early")
    post(p, "/case/1", action="start")
    post(p, "/case/1", action="finish", note="done")
    post(o, "/case/1", action="complete")
    post(o, "/case/1", action="review", rating=5, note="excellent")
    post(o, "/case/1", 409, action="review", rating=1, note="duplicate")
    assert b"excellent" in p.get("/care").data


def test_donor(network):
    new, o, a, db = network
    h = new("clinic", "hospital")
    d = new("donor")
    post(d, "/dogs", available="on", vet_cleared="on", **PET)
    post(o, "/new", category="Blood", pet=1, details="private", blood="A")
    assert b"private" not in d.get("/requests").data
    post(h, "/case/1", action="accept")
    post(d, "/requests/1/offer", dog_id=2)
    post(o, "/responses/1/confirm")
    assert db.execute("SELECT points FROM users WHERE id=5").fetchone() == (0,)
    post(h, "/stock", species="Cat", blood="A", availability="Awaiting supply")
    assert b"Awaiting supply" in h.get("/care").data
    post(h, "/invite/1")
    assert b"Donation enquiry" in d.get("/dashboard").data
    post(h, "/screen/1", checked="yes")
    for _ in range(2):
        post(o, "/responses/1/confirm")
    assert db.execute("SELECT points FROM users WHERE id=5").fetchone() == (50,)


def test_calendar_and_direct_matching(network):
    new, o, a, db = network
    p = new("walker", "professional")
    start = (datetime.now() + timedelta(days=3)).isoformat(timespec="minutes")
    post(
        p,
        "/listing",
        category="Walking",
        species="Cat",
        description="local",
        price=100,
        minutes=60,
        enabled="yes",
    )
    post(p, "/availability", day=start[:10])
    data = dict(category="Walking", pet=1, details="local", target=4, start=start)
    post(o, "/new", **data)
    assert db.execute("SELECT count(*) FROM cases").fetchone() == (0,)
    post(p, "/availability", day=start[:10])
    post(o, "/new", **data)
    post(p, "/case/1", action="accept")
    post(o, "/case/1", action="choose", provider=4)
    post(p, "/availability", 409, day=start[:10])
    assert db.execute("SELECT price FROM inbox").fetchone() == (100,)


def test_security_and_routing(network):
    new, o, admin, db = network
    post(o, "/new", category="General", pet=1, details="General")
    assert b"No providers received" in o.get("/case/1").data
    h = new("hospital", "hospital")
    post(o, "/case/1", action="reroute")
    assert h.get("/case/1").status_code == 200
    assert o.get("/image/proof/4").status_code == 403
    assert admin.get("/image/proof/4").status_code == 200
    assert o.get("/care?category=General").status_code == 200
    post(o, "/verify/4", 403, state="suspended")
    post(o, "/profile", current=PASSWORD, password="replacement-pass")
    assert o.get("/dashboard").status_code == 302
    post(h, "/profile", name="hospital", credentials="proof", phone="555", lat=18, lon=77)
    assert h.get("/pet/1").status_code == 403
    assert not db.execute("SELECT * FROM registry").fetchall()
