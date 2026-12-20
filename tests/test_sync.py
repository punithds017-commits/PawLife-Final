from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

from test_network import network, login, post, PET


def race(*actions):
    gate = Barrier(len(actions))
    def run(action):
        client, path, values = action
        with client.session_transaction() as sess:
            token = sess["csrf"]
        gate.wait(timeout=10)
        return client.post(path, data=dict(csrf=token, **values)).status_code
    with ThreadPoolExecutor(len(actions)) as pool:
        return sorted(pool.map(run, actions))


def later(hours):
    return (datetime.now() + timedelta(hours=hours)).isoformat(timespec="minutes")


def test_races_and_recovery(network):
    import app
    new, owner, _, db = network
    a = new("a", "hospital")
    b = new("b", "hospital")
    second = app.app.test_client()
    login(second, "owner")
    data = dict(category="General", pet=1, details="consult", submission="retry")
    assert race((owner, "/new", data), (second, "/new", data)) == [302, 302]
    assert db.execute("SELECT count(*) FROM cases").fetchone() == (1,)
    assert race(*[(c, "/case/1", dict(action="accept")) for c in (a,b)]) == [302, 404]
    assert db.execute("SELECT previous_status,new_status FROM events ORDER BY id DESC LIMIT 1").fetchone() == ("pending","accepted")
    assert db.execute("SELECT count(*) FROM inbox WHERE status='closed'").fetchone() == (1,)
    app.init_db()
    assert b"accepted" in second.get("/case/1").data
    post(owner, "/notices/read", through=9999)
    assert db.execute("SELECT count(*) FROM notices WHERE account=3 AND read_at IS NULL").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM notices WHERE account=4 AND read_at IS NULL").fetchone()[0]
    assert b"0 unread" in second.get("/dashboard").data
    assert app.app.test_client().get("/care").status_code == 302


def test_booking_conflict_reschedule_and_release(network):
    import app
    new, owner, _, db = network
    h = new("hospital", "hospital")
    h2 = app.app.test_client()
    login(h2, "hospital")
    post(h, "/staff", name="Doc", specialty="Cats", hours="day")
    first, other = later(4), later(6)
    for time in (first, other):
        post(h, "/staff", doctor=1, start=time)
    for key in (1, 2):
        post(owner, "/new", category="General", target=4, pet=1, start=first, details=str(key))
        post(h, f"/case/{key}", action="accept")
    booking = dict(action="schedule", doctor=1, start=first)
    assert race((h, "/case/1", booking), (h2, "/case/2", booking)) == [302, 409]
    key = db.execute("SELECT ticket FROM slots WHERE start=?", (first,)).fetchone()[0]
    app.app.test_cli_runner().invoke(args=["reminders"])
    assert db.execute("SELECT count(*) FROM notices WHERE kind='reminder'").fetchone() == (2,)
    post(h, f"/case/{key}", action="schedule", doctor=1, start=other)
    assert db.execute("SELECT ticket FROM slots WHERE start=?", (first,)).fetchone() == (None,)
    post(owner, f"/case/{key}", action="cancel")
    assert db.execute("SELECT count(*) FROM appointments WHERE cancelled=0").fetchone() == (0,)
    assert db.execute("SELECT count(ticket) FROM slots").fetchone() == (0,)


def test_offers_and_time_change(network):
    new, owner, _, db = network
    providers = [new(n, "professional") for n in ("one", "two")]
    for p in providers:
        post(p, "/listing", category="Daycare", species="Cat", description="care",
             price=50, minutes=60, enabled="on")
    start, other = later(48), later(50)
    post(owner, "/new", category="Daycare", pet=1, details="care", start=start)
    assert race(*[(p, "/case/1", dict(action="accept")) for p in providers]) == [302, 302]
    post(owner, "/case/1", action="choose", provider=4)
    post(providers[0], "/case/1", action="propose", start=other)
    post(owner, "/case/1", 409, action="reschedule", start=start)
    post(owner, "/case/1", action="reschedule", start=other)
    assert other.encode() in owner.get("/case/1").data
    assert other.encode() in providers[0].get("/care").data
    assert providers[1].get("/case/1").status_code == 404
    post(owner, "/case/1", action="cancel")


def test_coordination_and_coverage(network):
    new, owner, _, db = network
    a, b, c = [new(n, "hospital") for n in ("a","b","c")]
    db.execute("UPDATE users SET emergency=0 WHERE id=6")
    db.commit()
    post(owner, "/new", category="Emergency", pet=1, contact="123", details="help")
    assert c.get("/case/1").status_code == 404
    post(b, "/case/1", action="decline", note="full")
    post(a, "/case/1", action="accept")
    post(a, "/new", category="Equipment", parent=1, validated="yes", details="equipment")
    assert c.get("/case/2").status_code == 200
    post(b, "/case/2", action="message", note="private reply")
    assert b"private reply" in a.get("/case/2").data
    assert b"private reply" not in c.get("/case/2").data
    assert b"Another hospital responded" in owner.get("/case/1").data
    assert owner.get("/case/2").status_code == 404


def test_location_and_species(network):
    new, owner, _, db = network
    new("pending", "professional", False)
    p = new("remote", "professional")
    post(p, "/listing", category="Cleaning", species="Dog", description="clean",
         price=60, minutes=20, enabled="on")
    data = dict(category="Cleaning", pet=1, details="clean", start=later(72))
    post(owner, "/new", **data)
    assert p.get("/case/1").status_code == 404
    post(p, "/listing", category="Cleaning", species="Cat", description="clean",
         price=60, minutes=20, enabled="on")
    post(owner, "/new", lat=0, lon=0, **data)
    assert p.get("/case/2").status_code == 404
    post(owner, "/profile", name="owner")
    post(owner, "/new", **data)
    assert b"Add coordinates" in owner.get("/care").data
    another = new("another")
    post(another, "/new", 404, **data)
    assert another.get("/pet/1").status_code == 404


def test_screened_donation_after_finish(network):
    new, owner, _, db = network
    h = new("clinic","hospital")
    donor = new("donor")
    post(donor, "/dogs", available="on", vet_cleared="on", **PET)
    for _ in range(2):
        post(owner, "/new", category="Blood", pet=1, details="blood", blood="A")
    assert db.execute("SELECT count(*) FROM requests").fetchone() == (1,)
    post(h, "/case/1", action="accept")
    post(donor, "/requests/1/offer", dog_id=2)
    assert b"km from hospital" in h.get("/case/1").data
    post(h, "/screen/1", checked="yes")
    post(h, "/case/1", action="finish", note="awaiting confirmation")
    post(owner, "/case/1", 409, action="complete")
    for _ in range(2):
        post(owner, "/responses/1/confirm")
    assert db.execute("SELECT points FROM users WHERE id=5").fetchone() == (50,)
    assert db.execute("SELECT status FROM cases").fetchone() == ("completed",)
    assert b"Paw Points awarded" in donor.get("/dashboard").data

    assert donor.get("/shop").status_code == 200
    post(donor, "/cart/add/1")
    assert donor.get("/cart").status_code == 200
    post(donor, "/cart", city="Central", address="Test road", use_points="on")
    assert db.execute("SELECT discount FROM orders WHERE user_id=5").fetchone() == (50,)
    assert db.execute("SELECT points FROM users WHERE id=5").fetchone() == (0,)


def test_fresh_process(network):
    import os
    import subprocess
    import sys
    import app

    new, owner, _, db = network
    new("clinic", "hospital")
    post(owner, "/new", category="General", pet=1, details="persisted")
    program = """
import app
c = app.app.test_client()
c.get('/login')
with c.session_transaction() as session:
    token = session['csrf']
c.post('/login', data=dict(email='clinic@x.test', password='testing-12345', csrf=token))
assert b'General - Submitted' in c.get('/care').data
assert b'persisted' in c.get('/case/1').data
"""
    subprocess.run([sys.executable, "-c", program], check=True, timeout=60,
                   env=dict(os.environ, PAWLIFE_DB=app.DB, LOCAL_LLM_ENABLED="0"))
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
