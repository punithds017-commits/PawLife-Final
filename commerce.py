"""SQLite storefront. Integer INR amounts, cash on delivery and internal QR simulations."""
import datetime as dt
import io
import re
import time
import uuid
import os
import secrets
from pathlib import Path

import click
import qrcode
from flask import Response, send_file
from flask import abort, flash, g, redirect, render_template, request, session, url_for


def migrate(c, auto=False):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS delivery_addresses(
        id INTEGER PRIMARY KEY,uid INTEGER NOT NULL REFERENCES users(id),
        customer TEXT NOT NULL,mobile TEXT NOT NULL,house TEXT NOT NULL,
        street TEXT NOT NULL,landmark TEXT NOT NULL,city TEXT NOT NULL,
        state TEXT NOT NULL,pin TEXT NOT NULL,
        UNIQUE(uid,customer,mobile,house,street,landmark,city,state,pin));
    CREATE TABLE IF NOT EXISTS emergency_contacts(
        id INTEGER PRIMARY KEY,hospital INTEGER NOT NULL REFERENCES users(id),
        city TEXT NOT NULL,phone TEXT NOT NULL,hours TEXT NOT NULL,
        verified INTEGER NOT NULL DEFAULT 0,enabled INTEGER NOT NULL DEFAULT 0,
        reviewed_by INTEGER REFERENCES users(id),updated TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS emergency_city ON emergency_contacts(enabled,verified,city);
    CREATE TABLE IF NOT EXISTS simulations(
        oid INTEGER PRIMARY KEY REFERENCES orders(id), reference TEXT NOT NULL UNIQUE,
        token TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','completed','expired','failed','cancelled')),
        finished INTEGER);
    CREATE TABLE IF NOT EXISTS profile_drafts(uid INTEGER PRIMARY KEY, fields TEXT);
    CREATE TABLE IF NOT EXISTS reset_requests(uid INTEGER PRIMARY KEY, requested INTEGER);
    CREATE TABLE IF NOT EXISTS app_settings(name TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS basket(uid INTEGER,pid INTEGER,qty INTEGER DEFAULT 0,
        saved INTEGER DEFAULT 0,PRIMARY KEY(uid,pid));
    CREATE TABLE IF NOT EXISTS lines(oid INTEGER,pid INTEGER,name TEXT,price INTEGER,qty INTEGER,PRIMARY KEY(oid,pid));
    CREATE TABLE IF NOT EXISTS reviews(uid INTEGER,pid INTEGER,stars INTEGER,body TEXT,PRIMARY KEY(uid,pid));
    CREATE INDEX IF NOT EXISTS orders_uid ON orders(user_id,id);
    CREATE INDEX IF NOT EXISTS review_pid ON reviews(pid);
    CREATE INDEX IF NOT EXISTS line_pid ON lines(pid);
    """)
    c.execute("BEGIN IMMEDIATE")
    for table, columns in {
        "users": ["joined TEXT"],
        "products": ["brand TEXT DEFAULT 'Unbranded'", "pet TEXT", "pack TEXT", "stock INTEGER DEFAULT 10",
                     "mrp INTEGER", "sku TEXT", "photo_source TEXT", "licence TEXT", "photo_path TEXT"],
        "orders": ["transaction_id TEXT", "payment TEXT DEFAULT 'unverified'",
                   "refund TEXT", "checkout_key TEXT", "coupon TEXT"]
    }.items():
        existing = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for col in columns:
            if col.split()[0] not in existing:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    for table, key in [('products','sku'),('orders','transaction_id'),('orders','checkout_key')]:
        c.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS unique_{key} ON {table}({key})")
    if auto and c.execute("SELECT 1 FROM app_settings WHERE name='catalogue_v2'").fetchone():
        return
    for row in Path(__file__).with_name("catalogue.txt").read_text(encoding="utf-8-sig").splitlines():
        pet, category, entries = row.split('|')
        for entry in entries.split(';'):
            brand, name, pack, price = entry.split(':')
            sku = f"{brand}-{name}-{pack}"
            info = f"{brand} {name} · {pack}. {category} for {pet.lower() if pet!='All' else 'multiple'} households."
            c.execute("""INSERT INTO products(sku,name,brand,pet,category,pack,price,mrp,stock,info)
                SELECT ?,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM products WHERE name=?)
                ON CONFLICT(sku) DO NOTHING""",
                (sku,name,brand,pet,category,pack,int(price),int(price)*11//10,8+int(price)%27,info,name))


    c.execute("INSERT OR IGNORE INTO app_settings VALUES('catalogue_v2','1')")


def merge(c, uid):
    for pid, qty in session.pop("cart", {}).items():
        c.execute("""INSERT INTO basket(uid,pid,qty) SELECT ?,id,min(stock,?) FROM products WHERE id=?
            ON CONFLICT(uid,pid) DO UPDATE SET qty=min(basket.qty+excluded.qty,
            (SELECT stock FROM products WHERE id=excluded.pid))""", (uid,qty,pid))
    c.commit()


METHODS = ("Cash on Delivery", "UPI QR Code", "Google Pay", "PhonePe", "Paytm", "BHIM UPI")


def install(app, db, login):
    def sql(query,*args):
        return db().execute(query,args)

    def one(query,*args):
        return sql(query,*args).fetchone()

    @app.cli.command("photo-manifest")
    def manifest():
        import csv, sys
        out = csv.writer(sys.stdout,lineterminator="\n")
        out.writerow(["id","brand","name","pack","image","source","license","action"])
        for p in sql("SELECT * FROM products"):
            out.writerow([p[k] for k in ("id","brand","name","pack","photo_path","photo_source","licence")]+
                         ["approved" if p["photo_path"] and p["photo_source"] and p["licence"] else "upload required"])

    @app.cli.command("product-photo")
    @click.argument("pid",type=int)
    @click.argument("file",type=click.Path(exists=True,dir_okay=False))
    @click.option("--source",required=True)
    @click.option("--licence",required=True)
    def photo(pid,file,source,licence):
        from PIL import Image, ImageOps
        if not one("SELECT 1 FROM products WHERE id=?",pid) or not source.strip() or not licence.strip():
            raise click.ClickException("Supply a product ID, source and usage permission.")
        with Image.open(file,formats=["JPEG","PNG","WEBP"]) as img:
            if img.width*img.height>25000000:
                raise click.ClickException("Image exceeds 25 megapixels.")
            img.thumbnail((960,960))
            path=f"products/{pid}-{secrets.token_hex(6)}.webp"
            target=Path(app.static_folder)/path
            target.parent.mkdir(exist_ok=True)
            ImageOps.exif_transpose(img).convert("RGB").save(target,"WEBP",quality=86,exif=b"")
        sql("UPDATE products SET photo_path=?,photo_source=?,licence=? WHERE id=?",path,source,licence,pid)
        db().commit()

    @app.cli.command("dispatch")
    @click.argument("oid",type=int)
    @click.argument("state",type=click.Choice(["shipped","delivered"]))
    def dispatch(oid,state):
        previous = "shipped" if state=="delivered" else "confirmed"
        if not sql("""UPDATE orders SET status=? WHERE id=? AND status=?
                    AND payment IN ('paid','due')""",state,oid,previous).rowcount:
            raise click.ClickException("Order is not ready for this transition.")
        db().commit()

    @app.cli.command("seed-shop")
    def seed():
        migrate(db())
        db().commit()

    @app.context_processor
    def count():
        n = one("SELECT sum(qty) FROM basket WHERE uid=?",g.uid)[0] if g.get("uid") else sum(session.get("cart",{}).values())
        return dict(cart_count=n or 0)

    @app.get("/shop")
    def shop():
        a = request.args
        filters = {"category":"Category","brand":"Brand","pet":"Pet"}
        options = {k:[r[0] for r in sql(f"SELECT DISTINCT {k} FROM products WHERE {k} IS NOT NULL ORDER BY 1")] for k in filters}
        where = ["(p.name LIKE ? OR p.brand||' '||p.name LIKE ?)"]
        params = ["%"+a.get("q","")[:100]+"%"]*2
        for k in filters:
            value = a.get(k) or (a.get("cat") if k=="category" else None)
            if value:
                where.append(f"p.{k}=?")
                params.append(value)
        if a.get("saved"):
            where.append("b.saved=1")
        for key,op in [('min','>='),('max','<=')]:
            if a.get(key):
                where.append("p.price"+op+"?")
                params.append(a.get(key,type=int))
        sort = a.get("sort","Featured")
        sorts = {"Featured":"p.mrp-p.price DESC","New arrivals":"p.id DESC","Lowest price":"p.price","Highest price":"p.price DESC","Bestsellers":"sold DESC"}
        if sort=="Bestsellers":
            where.append("sold>0")
        page = max(1,min(10000,a.get("page",1,type=int)))
        items = sql("""SELECT p.*,b.saved,(SELECT round(avg(stars),1) FROM reviews WHERE pid=p.id) rating,
            (SELECT sum(qty) FROM lines JOIN orders ON oid=orders.id WHERE pid=p.id AND
             (payment='paid' OR (payment='due' AND status='delivered'))) sold
            FROM products p LEFT JOIN basket b ON b.pid=p.id AND b.uid=? WHERE """+" AND ".join(where)+
            " ORDER BY "+sorts.get(sort,"p.id")+",p.id LIMIT 13 OFFSET ?",g.uid,*params,(page-1)*12).fetchall()
        return render_template("shop.html",items=items,filters=filters,options=options,sorts=sorts,page=page,
            names=sql("SELECT name FROM products ORDER BY name LIMIT 300"),a=a)

    @app.route("/product/<int:pid>",methods=["GET","POST"])
    def product(pid):
        p = one("""SELECT p.*,b.saved,(SELECT round(avg(stars),1) FROM reviews WHERE pid=p.id) rating
            FROM products p LEFT JOIN basket b ON b.pid=p.id AND b.uid=? WHERE p.id=?""",g.uid,pid) or abort(404)
        if request.method=="POST":
            if not g.user:
                return redirect("/login")
            if not one("""SELECT 1 FROM lines JOIN orders ON oid=orders.id
                WHERE user_id=? AND pid=? AND (payment='paid' OR status='delivered')""",g.uid,pid):
                abort(403,"Reviews require a paid or delivered purchase.")
            stars = request.form.get("stars",type=int)
            body = request.form.get("body","").strip()
            if stars not in range(1,6) or not 1<=len(body)<=600:
                abort(400)
            sql("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?)",g.uid,pid,stars,body)
            db().commit()
            return redirect(request.path)
        recent = session.get("recent",[])
        session["recent"] = ([pid]+[i for i in recent if i!=pid])[:5]
        return render_template("product.html",p=p,reviews=sql("SELECT stars,body FROM reviews WHERE pid=?",pid),
            related=sql("SELECT * FROM products WHERE category=? AND id!=? LIMIT 4",p["category"],pid),
            recent=[one("SELECT * FROM products WHERE id=?",i) for i in session["recent"][1:]])

    @app.post("/cart/add/<int:pid>")
    def cart_add(pid):
        p = one("SELECT * FROM products WHERE id=?",pid) or abort(404)
        action = request.form.get("action","add")
        if action not in ("save","add","remove","set","increase","decrease"): abort(400)
        if action=="save":
            if not g.user:
                return redirect("/login")
            sql("""INSERT INTO basket(uid,pid,saved) VALUES(?,?,1)
                ON CONFLICT(uid,pid) DO UPDATE SET saved=1-saved""",g.uid,pid)
            db().commit()
            flash("Wishlist updated.")
            return redirect("/cart" if request.form.get("origin")=="cart" else "/shop?saved=1")
        guest = session.get("cart",{})
        row = one("SELECT qty FROM basket WHERE uid=? AND pid=?",g.uid,pid)
        qty = (row[0] if row else guest.get(str(pid),0))+1 if action=="add" else request.form.get("qty",type=int)
        if action in ("increase","decrease"):
            qty=(row[0] if row else guest.get(str(pid),0))+(1 if action=="increase" else -1)
        if action=="remove": qty=0
        if qty is None or not 0<=qty<=p["stock"]:
            abort(409,"Quantity exceeds available stock.")
        if g.user:
            sql("""INSERT INTO basket(uid,pid,qty) VALUES(?,?,?)
                ON CONFLICT(uid,pid) DO UPDATE SET qty=excluded.qty""",g.uid,pid,qty)
            db().commit()
        else:
            guest[str(pid)] = qty
            session["cart"] = guest
        flash("Cart updated.")
        return redirect("/cart" if action!="add" else "/shop")

    @app.route("/cart",methods=["GET","POST"])
    def cart():
        if g.user:
            rows = [(r,r["qty"]) for r in sql("SELECT p.*,qty,saved FROM basket JOIN products p ON p.id=pid WHERE uid=? AND qty>0",g.uid)]
        else:
            rows = [(p,q) for i,q in session.get("cart",{}).items() if q and (p:=one("SELECT * FROM products WHERE id=?",i))]
        total = sum(p["price"]*q for p,q in rows)
        if request.method=="GET":
            return render_template("cart.html",rows=rows,total=total,methods=METHODS[2:]+(METHODS[1],METHODS[0]),
                addresses=sql("SELECT * FROM delivery_addresses WHERE uid=? ORDER BY id DESC",g.uid).fetchall(),
                key=secrets.token_hex(16),
                last=one("SELECT address,city FROM orders WHERE user_id=? ORDER BY id DESC",g.uid))
        if not g.user:
            return redirect("/login")
        f = request.form
        key = str(g.uid)+"-"+f.get("key",secrets.token_hex(16))[:64]
        prior = one("SELECT id FROM orders WHERE checkout_key=?",key)
        if prior:
            return redirect(f"/orders/{prior[0]}")
        city,address = (f.get(k,"").strip() for k in ("city","address"))
        if "delivery_form" in f or "address_id" in f:
            fields=("customer","mobile","house","street","landmark","city","state","pin")
            if f.get("address_id"):
                delivery=one("SELECT * FROM delivery_addresses WHERE id=? AND uid=?",f["address_id"],g.uid) or abort(404)
            else:
                delivery={k:f.get(k,"").strip() for k in fields}
                if (any((k!="landmark" and not v) or len(v)>100 for k,v in delivery.items())
                        or not re.fullmatch(r"[0-9]{10}",delivery["mobile"])
                        or not re.fullmatch(r"[1-9][0-9]{5}",delivery["pin"])):
                    abort(400,"Enter a complete address, 10-digit mobile number and 6-digit PIN.")
                if f.get("save_address"):
                    sql("""INSERT OR IGNORE INTO delivery_addresses
                        (uid,customer,mobile,house,street,landmark,city,state,pin)
                        VALUES(?,?,?,?,?,?,?,?,?)""",g.uid,*(delivery[k] for k in fields))
            city=delivery["city"]
            address=", ".join(delivery[k] for k in fields if k!="city" and delivery[k])
        method = f.get("payment_method","Cash on Delivery")
        if method=="Scan UPI QR Code":
            method="UPI QR Code"
        simulate = method != METHODS[0]
        coupon = f.get("coupon","").strip().upper()
        if (not rows or total<=0 or not 1<=len(city)<=100 or not 1<=len(address)<=500 or
            coupon not in ("","PAW10") or method not in METHODS):
            abort(400,"Check delivery details, payment method and coupon.")
        if any(p["rx"] for p,q in rows):
            flash("Submit a medicine request for veterinary review.")
            return redirect("/consult")
        points = min(g.user["points"],total//5) if "use_points" in f else 0
        if simulate and points:
            abort(400,"Points are available on delivery orders only.")
        discount = points + (total//10 if coupon else 0)
        amount = total-discount
        oid = sql("""INSERT INTO orders(user_id,total,discount,address,city,payment_method,created,payment,checkout_key,coupon,status)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",g.uid,amount,discount,address,city,method,dt.datetime.now().isoformat(timespec="minutes"),
            "simulation" if simulate else "due",key,coupon,"awaiting simulation" if simulate else "confirmed").lastrowid
        for p,q in rows:
            if q>p["stock"]:
                abort(409,"Stock has changed. Update your cart.")
            sql("INSERT INTO lines VALUES(?,?,?,?,?)",oid,p["id"],p["name"],p["price"],q)
            if not simulate:
                sql("UPDATE products SET stock=stock-? WHERE id=?",q,p["id"])
        if simulate:
            sql("INSERT INTO simulations(oid,reference,token,expires,state) VALUES(?,?,?,?,'pending')",
                oid,"PL-"+uuid.uuid4().hex[:16].upper(),secrets.token_urlsafe(24),int(time.time())+300)
        sql("UPDATE users SET points=points-? WHERE id=?",points,g.uid)
        sql("UPDATE basket SET qty=0 WHERE uid=?",g.uid)
        db().commit()
        return redirect(f"/orders/{oid}")


    def owned(oid):
        return one("SELECT * FROM orders WHERE id=? AND user_id=?",oid,g.uid) or abort(404)

    def attempt(oid):
        return one("""SELECT *, CASE WHEN state='pending' AND expires<=? THEN 'expired'
                      ELSE state END current FROM simulations WHERE oid=?""",int(time.time()),oid)

    @app.get("/orders")
    @login
    def orders():
        return render_template("orders.html",orders=sql("""SELECT o.*,s.reference,
          CASE WHEN s.state='pending' AND s.expires<=? THEN 'expired' ELSE s.state END current
          FROM orders o LEFT JOIN simulations s ON s.oid=o.id WHERE o.user_id=? ORDER BY o.id DESC""",
          int(time.time()),g.uid))

    @app.get("/orders/<int:oid>")
    @login
    def receipt(oid):
        o = owned(oid)
        sim = attempt(oid)
        return render_template("orders.html",order=o,sim=sim,now=int(time.time()),
                               lines=sql("SELECT * FROM lines WHERE oid=?",oid))

    @app.get("/orders/<int:oid>/receipt")
    @login
    def download(oid):
        o = owned(oid)
        sim = attempt(oid)
        body = [f"PawLife | Order PL-{oid:06d}",o["created"],o["address"],o["city"]]
        for i in sql("SELECT * FROM lines WHERE oid=?",oid):
            body.append(f"{i['name']} x {i['qty']}   INR {i['price']*i['qty']}")
        body += [f"Discount INR {o['discount']}",f"Total INR {o['total']}",""]
        if sim:
            body += [f"Simulation {sim['reference']} | {sim['current']}", "No real payment will be collected.",
                     "This receipt is not proof of payment."]
        else:
            body += [o["payment_method"],o["status"],o["payment"]]
        return Response("\n".join(body),mimetype="text/plain",headers={
            "Content-Disposition":f"attachment; filename=PawLife-{oid}.txt","Cache-Control":"private,no-store"})

    @app.get("/orders/<int:oid>/qr.png")
    @login
    def qr(oid):
        owned(oid)
        sim = attempt(oid)
        if not sim or sim["current"]!="pending":
            abort(410)
        link = url_for("scan",oid=oid,token=sim["token"],_external=True)
        buf = io.BytesIO()
        qrcode.make(link).save(buf,format="PNG")
        buf.seek(0)
        response=send_file(buf,mimetype="image/png")
        response.headers["Cache-Control"]="private,no-store"
        return response

    @app.get("/orders/<int:oid>/scan/<token>")
    @login
    def scan(oid,token):
        o = owned(oid)
        sim = attempt(oid)
        if not sim or sim["current"]!="pending" or token!=sim["token"]:
            abort(410)
        return render_template("orders.html",order=o,sim=sim,scanning=True,now=int(time.time()),
                               lines=sql("SELECT * FROM lines WHERE oid=?",oid))

    @app.post("/orders/<int:oid>/simulate")
    @login
    def simulate(oid):
        # app.load_user starts BEGIN IMMEDIATE, serializing stock and state transitions.
        o = owned(oid)
        sim = attempt(oid)
        if not sim or sim["token"]!=request.form.get("token") or o["payment"]!="simulation":
            abort(409)
        action = request.form.get("action")
        dest = f"/orders/{oid}"
        if sim["state"] in ("completed","cancelled"):
            return redirect(dest)
        now=int(time.time())
        if action=="renew":
            sql("UPDATE simulations SET token=?,expires=?,state='pending',finished=NULL WHERE oid=?",
                secrets.token_urlsafe(24),now+300,oid)
            sql("UPDATE orders SET status='awaiting simulation' WHERE id=?",oid)
            db().commit()
            return redirect(dest)
        if action=="cancel":
            state="cancelled"
        elif sim["current"]=="expired":
            state="expired"
        elif sim["current"]!="pending" or action not in ("complete","fail"):
            abort(409)
        elif action=="fail":
            state="failed"
        else:
            items=sql("SELECT * FROM lines WHERE oid=?",oid).fetchall()
            if not items or sum(i["price"]*i["qty"] for i in items)-o["discount"]!=o["total"]:
                abort(409)
            state="completed" if all(one("SELECT 1 FROM products WHERE id=? AND stock>=?",i["pid"],i["qty"]) for i in items) else "failed"
            if state=="completed":
                for i in items:
                    sql("UPDATE products SET stock=stock-? WHERE id=?",i["qty"],i["pid"])
            else:
                flash("Stock changed. Check availability before trying again.")
        sql("UPDATE simulations SET state=?,finished=? WHERE oid=?",state,now,oid)
        sql("UPDATE orders SET status=? WHERE id=?", "simulation "+state,oid)
        db().commit()
        return redirect(dest)
