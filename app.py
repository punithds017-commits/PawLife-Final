import os, sqlite3, datetime as dt
from functools import wraps
from flask import Flask, g, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

import secrets
import click
import config
import commerce
import network as net
from flask import abort

app = Flask(__name__)
app.config.update(PERMANENT_SESSION_LIFETIME=dt.timedelta(days=30), SESSION_REFRESH_EACH_REQUEST=False, SESSION_COOKIE_HTTPONLY=True)
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("HTTPS_ONLY")=="1",
                  RADIUS_KM=float(os.getenv("HOSPITAL_RADIUS_KM","10")))
DB = os.path.abspath(os.path.join(app.root_path, os.getenv("PAWLIFE_DB") or "pawlife.db"))
PET_TYPES = ["Dog", "Cat", "Horse", "Cattle", "Sheep", "Goat", "Pig", "Rabbit", "Chicken", "Duck", "Other domestic animal"]
CANINE_BLOOD_TYPES = ["DEA 1.1 negative", "DEA 1.1 positive", "Unknown"]
FELINE_BLOOD_TYPES = ["A", "B", "AB", "Unknown"]
POINTS_PER_DONATION = 50

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw TEXT, points INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS dogs(id INTEGER PRIMARY KEY, user_id INTEGER, pet_type TEXT DEFAULT 'Dog', name TEXT, breed TEXT, age INTEGER, weight REAL,
  blood TEXT, vaccinated INTEGER, healthy INTEGER, last_donation TEXT, donor INTEGER DEFAULT 1, vet_cleared INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, user_id INTEGER, blood TEXT, urgency TEXT, city TEXT, clinic TEXT,
  note TEXT, status TEXT DEFAULT 'open', created TEXT, pet_type TEXT DEFAULT 'Dog');
CREATE TABLE IF NOT EXISTS responses(id INTEGER PRIMARY KEY, request_id INTEGER, dog_id INTEGER, status TEXT DEFAULT 'offered');
CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY, user_id INTEGER, dog_id INTEGER, vet TEXT, day TEXT, slot TEXT, symptoms TEXT, appointment_type TEXT DEFAULT 'vet');
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price INTEGER, info TEXT, rx INTEGER DEFAULT 0, image TEXT);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER, total INTEGER, discount INTEGER, address TEXT, city TEXT, payment_method TEXT DEFAULT 'Cash on Delivery', status TEXT DEFAULT 'pending', created TEXT);
"""
SEED = [("Chicken & Veg Adult Dog Food 5kg", "Dog Food", 1299, "Balanced daily nutrition for active adults", 0, "https://images.unsplash.com/photo-1589927986089-35812388d1f4?auto=format&fit=crop&w=900&q=80"),
        ("Salmon Puppy Kibble 3kg", "Dog Food", 1099, "Protein-rich meals for growing pups", 0, "https://images.unsplash.com/photo-1511690743698-d9d85f2fbf38?auto=format&fit=crop&w=900&q=80"),
        ("Sensitive Stomach Grain-Free Mix", "Dog Food", 1399, "Gentle on digestion and allergies", 0, "https://images.unsplash.com/photo-1542838132-92c53300491e?auto=format&fit=crop&w=900&q=80"),
        ("Paw & Skin Care Lotion", "Dog Care", 549, "Soothes paws and dry skin", 0, "https://images.unsplash.com/photo-1571781926291-c477ebfd024b?auto=format&fit=crop&w=900&q=80"),
        ("Tick Shield Collar", "Dog Care", 699, "Long-lasting protection for walks", 0, "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?auto=format&fit=crop&w=900&q=80"),
        ("Dental Care Chews", "Dog Care", 599, "Helps clean teeth and freshen breath", 0, "https://images.unsplash.com/photo-1556228578-8c89e6adf883?auto=format&fit=crop&w=900&q=80"),
        ("Rubber Bone Chew", "Dog Toys", 399, "Tough chew for strong teething dogs", 0, "https://images.unsplash.com/photo-1611078489935-0c2f3f1a4b3a?auto=format&fit=crop&w=900&q=80"),
        ("Squeaky Plush Bunny", "Dog Toys", 449, "Soft, fun, and perfect for fetch", 0, "https://images.unsplash.com/photo-1601758228041-f3b2795255f1?auto=format&fit=crop&w=900&q=80"),
        ("Tug Rope Set", "Dog Toys", 529, "Great for exercise and bonding", 0, "https://images.unsplash.com/photo-1543466835-00a7907e9de1?auto=format&fit=crop&w=900&q=80"),
        ("Fetch Ball Pack", "Dog Toys", 459, "Bright, durable, and easy to grab", 0, "https://images.unsplash.com/photo-1517849845537-4d257902454a?auto=format&fit=crop&w=900&q=80"),
        ("Puzzle Treat Dispenser", "Dog Toys", 699, "Keeps clever dogs busy indoors", 0, "https://images.unsplash.com/photo-1578301978693-85fa9c0320b9?auto=format&fit=crop&w=900&q=80"),
        ("Grooming Brush", "Dog Care", 499, "Removes loose fur with ease", 0, "https://images.unsplash.com/photo-1522335789203-aabd1fc54bc9?auto=format&fit=crop&w=900&q=80"),
        ("Ocean Fish Cat Food 2kg", "Cat Food", 1199, "Premium seafood recipe for active cats", 0, "https://images.unsplash.com/photo-1558788353-f76d92427f16?auto=format&fit=crop&w=900&q=80"),
        ("Chicken & Liver Cat Feast", "Cat Food", 1099, "High-protein servings for healthy growth", 0, "https://images.unsplash.com/photo-1532635241-17e820acc59f?auto=format&fit=crop&w=900&q=80"),
        ("Kitten Growth Dry Mix", "Cat Food", 1299, "Balanced nutrition for curious kittens", 0, "https://images.unsplash.com/photo-1543852786-1cf6624b9987?auto=format&fit=crop&w=900&q=80"),
        ("Calming Cat Shampoo", "Cat Care", 649, "Gently cleans and softens coat", 0, "https://images.unsplash.com/photo-1556228578-8c89e6adf883?auto=format&fit=crop&w=900&q=80"),
        ("Feline Dental Gel", "Cat Care", 589, "Supports fresher breath and healthy gums", 0, "https://images.unsplash.com/photo-1596462502278-27bfdc403348?auto=format&fit=crop&w=900&q=80"),
        ("Silky Coat Brush", "Cat Care", 479, "Smooths fur and reduces shedding", 0, "https://images.unsplash.com/photo-1528740561666-dc2479dc08ab?auto=format&fit=crop&w=900&q=80"),
        ("Feather Wand Toy", "Cat Toys", 349, "Interactive play for curious cats", 0, "https://images.unsplash.com/photo-1578301978693-85fa9c0320b9?auto=format&fit=crop&w=900&q=80"),
        ("Crinkle Tunnel Toy", "Cat Toys", 499, "Soft hide-and-seek play tunnel", 0, "https://images.unsplash.com/photo-1582719478250-c89cae4dc85b?auto=format&fit=crop&w=900&q=90"),
        ("Mouse Chase Ball Set", "Cat Toys", 429, "Lightweight balls for chasing and pouncing", 0, "https://images.unsplash.com/photo-1517849845537-4d257902454a?auto=format&fit=crop&w=900&q=80")]

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=15); g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d: d.close()

def init_db():
    con = sqlite3.connect(DB, timeout=15)
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone() and not any(
        row[1] == "read_at" for row in con.execute("PRAGMA table_info(notices)")
    ):
        backup = sqlite3.connect(f"{DB}.{secrets.token_hex(8)}.bak")
        try:
            con.backup(backup)
        finally:
            backup.close()
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    try:
        con.execute("ALTER TABLE products ADD COLUMN image TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        con.execute("ALTER TABLE dogs ADD COLUMN pet_type TEXT DEFAULT 'Dog'")
    except sqlite3.OperationalError:
        pass
    for table, column, definition in [
        ("dogs", "vet_cleared", "INTEGER DEFAULT 0"),
        ("requests", "pet_type", "TEXT DEFAULT 'Dog'"),
    ]:
        try:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        except sqlite3.OperationalError:
            pass
    for col in ["address", "city", "payment_method", "status"]:
        try:
            con.execute(f"ALTER TABLE orders ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass
    try:
        con.execute("ALTER TABLE appointments ADD COLUMN appointment_type TEXT DEFAULT 'vet'")
    except sqlite3.OperationalError:
        pass
    con.executescript(SCHEMA)
    net.migrate(con, app.config["RADIUS_KM"])
    con.commit()
    con.execute("CREATE TABLE IF NOT EXISTS app_settings(name TEXT PRIMARY KEY,value TEXT)")
    con.execute("BEGIN IMMEDIATE")
    if not con.execute("SELECT 1 FROM app_settings WHERE name='catalogue_v2'").fetchone():
        existing = {row[0] for row in con.execute("SELECT name FROM products")}
        for product in SEED:
            if product[0] not in existing:
                con.execute("INSERT INTO products(name,category,price,info,rx) VALUES(?,?,?,?,?)", product[:5])
    con.commit()
    commerce.migrate(con, auto=True)
    if config.SECRET_KEY and config.SECRET_KEY!="change-me-in-production":
        app.secret_key=config.SECRET_KEY
    else:
        con.execute("INSERT OR IGNORE INTO app_settings VALUES('session_secret',?)",(secrets.token_hex(32),))
        app.secret_key=con.execute("SELECT value FROM app_settings WHERE name='session_secret'").fetchone()[0]
    con.execute("""CREATE TRIGGER IF NOT EXISTS registration_date AFTER INSERT ON users
                   WHEN NEW.joined IS NULL BEGIN UPDATE users SET joined=CURRENT_TIMESTAMP WHERE id=NEW.id; END""")
    con.commit(); con.close()

@app.after_request
def private_pages(response):
    response.headers["X-PawLife-UI"]="checkout-v3"
    response.headers.setdefault("X-Content-Type-Options","nosniff")
    response.headers.setdefault("Referrer-Policy","same-origin")
    response.headers.setdefault("X-Frame-Options","SAMEORIGIN")
    if response.mimetype == "text/html":
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.before_request
def load_user():
    if request.method == "POST" and request.blueprint != "ai":
        if not session.get("csrf") or request.form.get("csrf") != session["csrf"]:
            abort(403)
        db().execute("BEGIN IMMEDIATE")
    if request.endpoint=="static": return
    uid = session.get("uid")
    g.user = db().execute("""SELECT id,name,email,pw,points,role,state,verified,epoch,area,lat,lon,
        phone,address,hours,radius,credentials,description,emergency,photo IS NOT NULL photo,
        portfolio IS NOT NULL portfolio,proof IS NOT NULL proof FROM users WHERE id=?""",(uid,)).fetchone() if uid else None

    if g.user and (g.user["state"]=="suspended" or g.user["epoch"] != session.get("epoch",0)):
        session.clear()
        g.user = None
    g.uid = g.user["id"] if g.user else None
    if g.user and g.user["role"]!="owner" and request.blueprint!="network" and request.endpoint not in (
            "dashboard","static","logout","home","login"):
        abort(403)

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            flash("Please log in first."); return redirect(url_for("login"))
        return f(*a, **k)
    return w

def eligibility(d):
    return [("Available for donation", bool(d["available"])), ("Veterinary clearance recorded (owner-reported)", bool(d["vet_cleared"]))]

def potential_donor(d): return all(ok for _, ok in eligibility(d))

def valid_blood_type(pet_type, blood):
    normalized_type = pet_type.strip().casefold()
    normalized_blood = blood.strip().casefold()
    if normalized_type == "dog":
        return normalized_blood in {value.casefold() for value in CANINE_BLOOD_TYPES}
    if normalized_type == "cat":
        return normalized_blood in {value.casefold() for value in FELINE_BLOOD_TYPES}
    return bool(normalized_blood) and normalized_blood != "unknown"

def blood_matches(donor, request_row):
    donor_type, request_type = donor["pet_type"].strip().casefold(), request_row["pet_type"].strip().casefold()
    donor_blood, request_blood = donor["blood"].strip().casefold(), request_row["blood"].strip().casefold()
    return donor_type == request_type and donor_blood != "unknown" and donor_blood == request_blood

@app.route("/")
def home():
    if g.user:
        return redirect(url_for("dashboard"))
    return redirect(url_for("landing"))

@app.route("/landing")
def landing():
    reqs = db().execute("SELECT * FROM requests WHERE status='open' ORDER BY id DESC").fetchall()
    return render_template("home.html", reqs=reqs)

@app.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"]!="owner": return redirect("/care")
    mydogs = db().execute("SELECT * FROM dogs WHERE archived=0 AND user_id=? ORDER BY id DESC", (g.user["id"],)).fetchall()
    open_reqs = db().execute("SELECT * FROM requests WHERE status='open' ORDER BY id DESC").fetchall()
    appts = db().execute("SELECT appointments.*, dogs.name dog FROM appointments JOIN dogs ON dogs.id=dog_id WHERE cancelled=0 AND appointments.user_id=? AND day||'T'||slot>=strftime('%Y-%m-%dT%H:%M','now','localtime') ORDER BY day,slot", (g.user["id"],)).fetchall()
    # Last AI screening per pet for dashboard health cards
    last_screenings = {}
    try:
        rows = db().execute(
            "SELECT pet_id, status, predicted_category, model_score, created_at "
            "FROM ai_image_analyses WHERE user_id=? AND pet_id IS NOT NULL ORDER BY id DESC",
            (g.user["id"],)).fetchall()
        for row in rows:
            if int(row["pet_id"]) not in last_screenings:
                last_screenings[int(row["pet_id"])] = dict(row)
    except Exception:
        pass
    return render_template("dashboard.html", dogs=mydogs, reqs=open_reqs, appts=appts,
                           recent_orders=db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 3",(g.uid,)).fetchall(),
                           order_count=db().execute("SELECT count(*) FROM orders WHERE user_id=?",(g.uid,)).fetchone()[0],
                           picks=db().execute("SELECT * FROM products WHERE pet IN (SELECT pet_type FROM dogs WHERE user_id=? AND archived=0) AND stock>0 AND rx=0 ORDER BY id DESC LIMIT 3",(g.uid,)).fetchall(),
                           last_screenings=last_screenings, **net.overview())

@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user: return redirect("/dashboard")
    if request.method == "POST":
        f = request.form
        try:
            role = f.get("role","owner")
            if role not in ("owner","hospital","professional") or not f["name"].strip() or "@" not in f["email"] or len(f["password"])<10:
                abort(400)
            uid = db().execute("INSERT INTO users(name,email,pw,role,state) VALUES(?,?,?,?,?)",
                (f["name"].strip(),f["email"].strip().lower(),generate_password_hash(f["password"]),role,
                 "approved" if role=="owner" else "pending")).lastrowid
            net.profile(uid,role)
            db().commit()
            if role=="owner": commerce.merge(db(),uid)
            session.clear()
            session["uid"] = uid
            return redirect(url_for("dashboard"))
        except sqlite3.IntegrityError:
            flash("That email is already registered. Log in instead.")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE email=?", (request.form["email"].strip().lower(),)).fetchone()
        if u and check_password_hash(u["pw"], request.form["password"]):
            if u["state"]=="suspended": abort(403)
            if u["role"]=="owner": commerce.merge(db(),u["id"])
            session.clear()
            session.permanent = "remember" in request.form
            session.update(epoch=u["epoch"])
            session["uid"] = u["id"]; return redirect(url_for("dashboard"))
        flash("Email or password is wrong.")
    return render_template("auth.html", mode="login")

@app.post("/logout")
def logout():
    if g.user:
        db().execute("UPDATE users SET epoch=epoch+1 WHERE id=?",(g.uid,))
        db().commit()
    session.clear(); return redirect(url_for("home"))

@app.route("/dogs", methods=["GET", "POST"])
@login_required
def dogs():
    if request.method == "POST":
        f = request.form
        pet_type = (f.get("pet_type") or "").strip()[:60]
        name, breed, blood = f.get("name", "").strip(), f.get("breed", "").strip(), f.get("blood", "").strip()[:100]
        try:
            age, weight = int(f["age"]), float(f["weight"])
            if not pet_type or not name or not breed or not 0 <= age <= 200 or not 0 < weight < 100000 or not valid_blood_type(pet_type, blood):
                raise ValueError
            donation_date = f.get("last_donation") or None
            if donation_date:
                dt.date.fromisoformat(donation_date)
        except (KeyError, TypeError, ValueError):
            flash("Check the pet details. Dogs and cats need a listed blood type; other species need a veterinarian-recorded type.")
            return redirect(url_for("dogs"))
        pet_id = db().execute("INSERT INTO dogs(user_id,pet_type,name,breed,age,weight,blood,vaccinated,healthy,last_donation,vet_cleared) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (g.user["id"], pet_type, name, breed, age, weight, blood,
                      int("vaccinated" in f), int("healthy" in f), donation_date, int("vet_cleared" in f)))
        net.pet_info(pet_id.lastrowid)
        db().commit(); flash(f"{pet_type} added."); return redirect(url_for("dogs"))
    rows = db().execute("SELECT * FROM dogs WHERE archived=0 AND user_id=?", (g.user["id"],)).fetchall()
    return render_template("dogs.html", dogs=[(d, eligibility(d), potential_donor(d)) for d in rows],
                           pet_types=PET_TYPES, canine_blood=CANINE_BLOOD_TYPES, feline_blood=FELINE_BLOOD_TYPES)

@app.post("/dogs/<int:pet_id>/delete")
@login_required
def delete_pet(pet_id):
    pet = db().execute("SELECT * FROM dogs WHERE archived=0 AND id=? AND user_id=?", (pet_id, g.user["id"])).fetchone()
    if not pet:
        flash("Pet not found."); return redirect(url_for("dogs"))
    if net.one("SELECT 1 FROM cases WHERE pet=? AND status NOT IN ('completed','declined','cancelled')",pet_id):
        flash("Close active care requests before archiving.")
        return redirect("/dogs")
    db().execute("UPDATE dogs SET archived=1 WHERE id=?", (pet_id,))
    net.sync()
    db().commit()
    flash(f"{pet['name']} has been removed.")
    return redirect(url_for("dogs"))


@app.route("/dogs/<int:pet_id>/edit", methods=["GET", "POST"])
@login_required
def edit_pet(pet_id):
    pet = db().execute("SELECT * FROM dogs WHERE archived=0 AND id=? AND user_id=?", (pet_id, g.user["id"])).fetchone()
    if not pet:
        flash("Pet not found."); return redirect(url_for("dogs"))
    if request.method == "POST":
        f = request.form
        pet_type = (f.get("pet_type") or pet["pet_type"]).strip()[:60]
        name = f.get("name", pet["name"]).strip()
        breed = f.get("breed", pet["breed"]).strip()
        try:
            age = int(f.get("age", pet["age"]))
            weight = float(f.get("weight", pet["weight"]))
            blood = f.get("blood", pet["blood"]).strip()[:100]
            if not pet_type or not name or not breed or not 0 <= age <= 200 or not 0 < weight < 100000 or not valid_blood_type(pet_type, blood):
                raise ValueError
            donation_date = f.get("last_donation") or None
            if donation_date:
                dt.date.fromisoformat(donation_date)
        except (KeyError, TypeError, ValueError):
            flash("Check the pet details. Dogs and cats need a listed blood type.")
            return redirect(url_for("edit_pet", pet_id=pet_id))
        db().execute(
            "UPDATE dogs SET pet_type=?,name=?,breed=?,age=?,weight=?,blood=?,vaccinated=?,healthy=?,last_donation=?,vet_cleared=? WHERE id=?",
            (pet_type, name, breed, age, weight, blood,
             int("vaccinated" in f), int("healthy" in f), donation_date, int("vet_cleared" in f), pet_id))
        db().execute("UPDATE responses SET verified_by=NULL WHERE dog_id=? AND status='offered'", (pet_id,))
        net.pet_info(pet_id)
        db().commit(); flash(f"{name} updated."); return redirect(url_for("dogs"))
    return render_template("dogs.html", dogs=[(d, eligibility(d), potential_donor(d))
                                              for d in db().execute("SELECT * FROM dogs WHERE archived=0 AND user_id=?", (g.user["id"],)).fetchall()],
                           pet_types=PET_TYPES, canine_blood=CANINE_BLOOD_TYPES, feline_blood=FELINE_BLOOD_TYPES,
                           edit_pet=dict(pet))


@app.route("/requests", methods=["GET", "POST"])
def blood_requests():
    if request.method == "POST":
        return redirect("/care?category=Blood")
    mine = db().execute("SELECT * FROM dogs WHERE archived=0 AND user_id=?", (g.user["id"],)).fetchall() if g.user else []
    out = []
    for r in db().execute("SELECT * FROM requests ORDER BY status='open' DESC, urgency='Urgent' DESC, id DESC").fetchall():
        matches = [d for d in mine if d["user_id"]!=r["user_id"] and potential_donor(d) and blood_matches(d, r)]
        resp = db().execute("SELECT responses.*, dogs.name dog, dogs.user_id owner FROM responses JOIN dogs ON dogs.id=dog_id WHERE request_id=?", (r["id"],)).fetchall()
        out.append((r, matches, resp))
    return render_template("requests.html", items=out, pet_types=PET_TYPES,
                           canine_blood=CANINE_BLOOD_TYPES, feline_blood=FELINE_BLOOD_TYPES)

@app.post("/requests/<int:rid>/offer")
@login_required
def offer(rid):
    try:
        dog_id = int(request.form["dog_id"])
    except (KeyError, TypeError, ValueError):
        flash("Choose a valid pet before offering to donate.")
        return redirect(url_for("blood_requests"))
    d = db().execute("SELECT * FROM dogs WHERE archived=0 AND id=? AND user_id=?", (dog_id, g.user["id"])).fetchone()
    blood_request = db().execute("SELECT * FROM requests WHERE id=? AND status='open'", (rid,)).fetchone()
    if d and blood_request and blood_request["user_id"]!=g.user["id"] and not db().execute("SELECT 1 FROM responses WHERE request_id=? AND dog_id=?", (rid,dog_id)).fetchone() and potential_donor(d) and blood_matches(d, blood_request):
        db().execute("INSERT INTO responses(request_id,dog_id) VALUES(?,?)", (rid, d["id"]))
        case = net.one("SELECT * FROM cases WHERE donation=?", rid)
        if case:
            for uid in (case["author"],case["assigned"]):
                if uid: net.notify(uid,case["id"],"Potential donor offered")
        db().commit()
        flash("Thank you. Veterinary review is required.")
    else:
        flash("This pet is not cleared or does not match the open request's species and blood type.")
    return redirect(url_for("blood_requests"))

@app.post("/responses/<int:resp_id>/confirm")
@login_required
def confirm(resp_id):
    r = db().execute(
        "SELECT responses.*, requests.user_id req_owner, requests.status request_status, "
        "requests.pet_type request_type, requests.blood request_blood, dogs.pet_type dog_type, "
        "dogs.blood dog_blood, dogs.vet_cleared, dogs.available, dogs.archived, dogs.user_id donor_owner "
        "FROM responses JOIN requests ON requests.id=request_id "
        "JOIN dogs ON dogs.id=responses.dog_id WHERE responses.id=?", (resp_id,)
    ).fetchone()
    compatible = r and r["dog_type"].strip().casefold() == r["request_type"].strip().casefold() \
        and r["dog_blood"].strip().casefold() != "unknown" \
        and r["dog_blood"].strip().casefold() == r["request_blood"].strip().casefold()
    if r and not r["archived"] and net.one("SELECT 1 FROM users WHERE id=? AND state='approved'", r["donor_owner"]) and r["verified_by"] and net.one("SELECT 1 FROM users WHERE id=? AND state='approved'",r["verified_by"]) and r["donor_owner"] != g.user["id"] and r["req_owner"] == g.user["id"] and r["status"] == "offered" \
            and r["request_status"] == "open" and potential_donor(r) and compatible:
        dog = db().execute("SELECT * FROM dogs WHERE id=?", (r["dog_id"],)).fetchone()
        db().execute("UPDATE responses SET status='donated' WHERE id=?", (resp_id,))
        db().execute("UPDATE requests SET status='fulfilled' WHERE id=?", (r["request_id"],))
        db().execute("UPDATE dogs SET last_donation=? WHERE id=?", (dt.date.today().isoformat(), dog["id"]))
        db().execute("UPDATE users SET points=points+? WHERE id=?", (POINTS_PER_DONATION, dog["user_id"]))
        case = net.one("SELECT id,status FROM cases WHERE donation=?",r["request_id"])
        if case:
            net.sql("UPDATE cases SET status='completed' WHERE id=?",case["id"])
            net.log(case["id"], "Donation confirmed", case["status"])
            net.notify(dog["user_id"], case["id"], "Donation confirmed, 50 Paw Points awarded", "donation")
        db().commit(); flash("Donation confirmed and paw points awarded.")
    return redirect(url_for("blood_requests"))

@app.route("/consult", methods=["GET", "POST"])
@login_required
def consult():
    mydogs = db().execute("SELECT * FROM dogs WHERE archived=0 AND user_id=?", (g.user["id"],)).fetchall()
    return net.center()

@app.route("/forgot", methods=["GET","POST"])
def forgot():
    if request.method=="POST":
        db().execute("""INSERT OR REPLACE INTO reset_requests SELECT id,unixepoch()
                        FROM users WHERE email=?""",(request.form.get("email","").strip().lower(),))
        db().commit()
        flash("If your email is registered, contact your PawLife operator to verify your identity.")
        return redirect("/login")
    return render_template("auth.html",mode="forgot")


@app.cli.command("reset-password")
@click.argument("email")
@click.password_option()
def reset_password(email,password):
    """Operator only. Verify identity independently before resetting."""
    if len(password)<12:
        raise click.ClickException("Use at least 12 characters.")
    if not db().execute("""UPDATE users SET pw=?,epoch=epoch+1 WHERE email=? AND
        id IN (SELECT uid FROM reset_requests WHERE requested>unixepoch()-1800)""",
        (generate_password_hash(password),email.lower())).rowcount:
        raise click.ClickException("No active reset request.")
    db().execute("DELETE FROM reset_requests WHERE uid=(SELECT id FROM users WHERE email=?)",(email.lower(),))
    db().commit()


commerce.install(app, db, login_required)

app.config["VALID_BLOOD"] = valid_blood_type
net.install(app,db)
init_db()
from ai_routes import init_ai
init_ai(app, DB, db)   # AI assistant + image screening (see ai_routes.py)
if __name__ == "__main__":
    print(f"Serving PawLife checkout from {app.root_path} | database: {DB}")
    app.run(debug=False)
