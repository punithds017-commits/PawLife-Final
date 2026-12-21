
import commerce
from test_network import network, post


def test_shop(network):
    new, c, _, db = network
    assert db.execute("SELECT count(*) FROM products WHERE sku IS NOT NULL").fetchone()[0] == 64
    assert b"Pedigree" in c.get("/shop?q=Pedigree&pet=Dog&max=800").data
    assert c.get("/product/1").status_code == 200
    post(c, "/cart/add/1", action="save")
    assert b"Chicken &amp; Veg" in c.get("/shop?saved=1").data
    post(c, "/cart/add/1", 409, action="set", qty=300)
    post(c, "/cart/add/1", action="set", qty=2)
    post(c, "/cart", 400, coupon="bad", city="City", address="Road")
    for _ in range(2):
        post(c, "/cart", city="City", address="Road", key="same", total=1, coupon="PAW10")
    assert db.execute("SELECT total FROM orders").fetchall()==[(2339,)]
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone()==(8,)
    assert c.get("/orders/1").status_code==200
    assert new("other").get("/orders/1").status_code==404
    import app
    runner = app.app.test_cli_runner()
    for state in ("shipped","delivered"):
        assert runner.invoke(args=["dispatch","1",state]).exit_code==0
    post(c,"/product/1",stars=5,body="Good")
    assert b"Good" in c.get("/product/1").data
    import ai_routes
    db.executescript(ai_routes.AI_SCHEMA)
    with c.session_transaction() as s:
        token=s["csrf"]
    r=c.post("/api/ai/chat",json={"message":"my orders"},headers={"X-CSRF-Token":token})
    assert "2339" in r.json["reply"]



def test_qr(network):
    new,c,admin,db=network
    post(c,"/cart/add/1")
    for _ in range(2):
        post(c,"/cart",city="City",address="Street",key="abc",payment_method="PhonePe",total=1)
    assert db.execute("SELECT payment,total,transaction_id FROM orders").fetchall()==[("simulation",1299,None)]
    def attempt():
        return db.execute("SELECT token,state FROM simulations").fetchone()
    def submit(token,action,expected=302):
        post(c,"/orders/1/simulate",expected,token=token,action=action)
    assert c.get("/orders/1/qr.png").data.startswith(b"\x89PNG")
    token,_=attempt()
    assert c.get("/orders/1/scan/"+token).status_code==200
    other=new("other")
    assert other.get("/orders/1/scan/"+token).status_code==404
    db.execute("UPDATE simulations SET expires=0")
    db.commit()
    assert c.get("/orders/1/qr.png").status_code==410
    submit(token,"complete")
    assert attempt()[1]=="expired"
    submit(token,"renew")
    submit(token,"complete",409)
    token,_=attempt()
    submit(token,"fail")
    assert attempt()[1]=="failed"
    submit(token,"renew")
    token,_=attempt()
    submit(token,"complete")
    submit(token,"complete")
    assert attempt()[1]=="completed"
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone()==(9,)
    assert b"No real payment" in c.get("/orders/1/receipt").data
    assert b"No funds collected" in admin.get("/care").data
    post(admin,"/manage/dispatch/1",409,current="confirmed")
    post(c,"/cart/add/1")
    post(c,"/cart",city="City",address="Road",payment_method="UPI QR Code")
    token=db.execute("SELECT token FROM simulations WHERE oid=2").fetchone()[0]
    for action in ("cancel","complete"):
        post(c,"/orders/2/simulate",token=token,action=action)
    assert db.execute("SELECT state FROM simulations WHERE oid=2").fetchone()[0]=="cancelled"
    assert db.execute("SELECT stock FROM products WHERE id=1").fetchone()==(9,)


def test_remember(network):
    import app
    from test_network import PASSWORD
    new,owner,admin,db=network
    for name in ("professional","hospital"):
        c=new(name,name)
        post(c,"/logout")
        c.get("/login")
        post(c,"/login",email=name+"@x.test",password=PASSWORD,remember="yes")
        cookie=c.get_cookie("session")
        assert cookie.expires and cookie.http_only
        app.init_db()
        fresh=app.app.test_client()
        fresh.set_cookie("session",cookie.value)
        assert fresh.get("/profile").status_code==200
        assert fresh.get("/care").status_code==200
        assert db.execute("SELECT state,verified FROM users WHERE role=?",(name,)).fetchone()==("approved",1)
        post(fresh,"/logout")
        assert c.get("/profile").status_code==302

def test_profile_draft_and_reset(network):
    import app
    new,c,admin,db=network
    h=new("clinic","hospital")
    post(h,"/profile",draft="1",name="Partially edited",phone="789")
    assert b"Partially edited" in h.get("/profile").data
    assert db.execute("SELECT name,state FROM users WHERE role='hospital'").fetchone()==("clinic","approved")
    guest=app.app.test_client()
    guest.get("/forgot")
    post(guest,"/forgot",email="owner@x.test")
    runner=app.app.test_cli_runner()
    args=["reset-password","owner@x.test","--password","new-test-pass123"]
    assert runner.invoke(args=args).exit_code==0
    assert runner.invoke(args=args).exit_code!=0
    assert c.get("/profile").status_code==302
    guest.get("/login")
    post(guest,"/login",email="owner@x.test",password="new-test-pass123")
    assert guest.get("/profile").status_code==200


def test_inventory_admin(network):
    import app
    from test_network import image
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    new,c,admin,db=network
    form=dict(name="Cat toy",category="Cat toys",price=300,stock=8,brand="Sample")
    post(c,"/manage/product/0",403,**form)
    with TemporaryDirectory() as folder, patch.object(app.app,"_static_folder",folder):
        post(admin,"/manage/product/0",product=image(),source="Test fixture",licence="Fixture only",**form)
        pid,path=db.execute("SELECT id,photo_path FROM products WHERE name='Cat toy'").fetchone()
        assert path.startswith("products/")
        with c.get("/static/"+path) as response:
            assert response.mimetype=="image/jpeg"
        post(admin,f"/manage/product/{pid}",**dict(form,stock=2))
        assert db.execute("SELECT stock FROM products WHERE id=?",(pid,)).fetchone()==(2,)
        assert b"Upload required" in admin.get("/care").data

def test_emergency_management(network):
    new,owner,admin,db=network
    clinic=new("ER","hospital")
    with clinic.session_transaction() as s:
        hospital=s["uid"]
    form=dict(hospital=hospital,city="Central",phone="+12025550123",hours="09-18",enabled="1")
    post(owner,"/manage/emergency",403,**form)
    post(admin,"/manage/emergency",**form)
    assert b"tel:+12025550123" not in owner.get("/emergency").data
    post(admin,"/manage/emergency",contact_id=1,verified="1",**form)
    for path in ("/emergency","/dashboard","/care"):
        assert b"tel:+12025550123" in owner.get(path).data
    form.pop("enabled")
    post(admin,"/manage/emergency",contact_id=1,verified="1",**form)
    assert b"tel:+12025550123" not in owner.get("/dashboard").data


def test_saved_checkout(network):
    new,c,admin,db=network
    other=new("another")
    post(c,"/cart/add/1")
    post(c,"/cart/add/1",action="increase")
    post(c,"/cart/add/1",action="decrease")
    form=dict(delivery_form="1",customer="Customer",mobile="9000000000",house="3A",street="Example",
              city="Bengaluru",state="Karnataka",save_address="on")
    post(c,"/cart",400,pin="0",**form)
    post(c,"/cart",pin="560001",**form)
    post(other,"/cart/add/1")
    post(other,"/cart",404,address_id=1)
    for method in ("Google Pay","PhonePe","Paytm","BHIM UPI","Scan UPI QR Code"):
        post(c,"/cart/add/1")
        post(c,"/cart",address_id=1,payment_method=method)
    assert db.execute("SELECT count(*) FROM simulations").fetchone()[0]==5
    assert db.execute("SELECT count(*) FROM delivery_addresses").fetchone()[0]==1
    assert db.execute("SELECT count(*) FROM orders WHERE address LIKE '%560001%'").fetchone()[0]==6
