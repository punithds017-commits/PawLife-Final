"""PawLife shared registry and care workflows."""

import math
import io
import sqlite3
from datetime import datetime, date, timedelta
import click
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
)
from PIL import Image, ImageOps
from werkzeug.security import check_password_hash, generate_password_hash

bp = Blueprint("network", __name__)
MEDICAL = "Emergency|Blood|Medicine|General|Specialist|Checkup|Vaccination|Follow-up|Diagnostics|Surgery|Other medical"
SERVICES = (
    "Breeding|Caring|Grooming|Cleaning|Training|Walking|Daycare|Boarding|Transportation|Feeding|Other service"
)
RESOURCES = "Blood availability|Donor assistance|Emergency treatment|Medicines|Equipment|Specialist referral|Diagnostics support|Referral|Other resource"


def migrate(c, radius):
    c.row_factory = sqlite3.Row
    c.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS blood_stock(
      hospital INTEGER REFERENCES users, species TEXT COLLATE NOCASE, blood TEXT COLLATE NOCASE,
      availability TEXT, reported TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(hospital,species,blood));
    CREATE TABLE IF NOT EXISTS unavailable(
      provider INTEGER REFERENCES users, day TEXT, PRIMARY KEY(provider,day));
    CREATE TABLE IF NOT EXISTS registry(
      pet INTEGER REFERENCES dogs, hospital INTEGER REFERENCES users, km REAL, PRIMARY KEY(pet,hospital));
    CREATE TABLE IF NOT EXISTS categories(name TEXT PRIMARY KEY, kind TEXT);
    CREATE TABLE IF NOT EXISTS cases(
      id INTEGER PRIMARY KEY, author INTEGER REFERENCES users, pet INTEGER REFERENCES dogs,
      category TEXT REFERENCES categories, parent INTEGER REFERENCES cases, details TEXT, area TEXT,
      urgency TEXT, preferred TEXT, assigned INTEGER REFERENCES users, status TEXT DEFAULT 'pending',
      created TEXT DEFAULT CURRENT_TIMESTAMP, attachment BLOB, donation INTEGER REFERENCES requests,
      rating INTEGER, review TEXT, contact TEXT, lat REAL, lon REAL);
    CREATE TABLE IF NOT EXISTS inbox(
      ticket INTEGER REFERENCES cases, recipient INTEGER REFERENCES users, status TEXT DEFAULT 'pending',
      price INTEGER, start TEXT, minutes INTEGER, PRIMARY KEY(ticket,recipient));
    CREATE TABLE IF NOT EXISTS events(
      id INTEGER PRIMARY KEY, ticket INTEGER REFERENCES cases, actor INTEGER REFERENCES users,
      message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, account INTEGER REFERENCES users,
      ticket INTEGER REFERENCES cases, message TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS listings(
      account INTEGER REFERENCES users, category TEXT REFERENCES categories, description TEXT,
      species TEXT, price INTEGER, minutes INTEGER, enabled INTEGER, PRIMARY KEY(account,category));
    CREATE TABLE IF NOT EXISTS staff(id INTEGER PRIMARY KEY, hospital INTEGER REFERENCES users,
      name TEXT, specialty TEXT, hours TEXT, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS slots(doctor INTEGER REFERENCES staff, start TEXT,
      ticket INTEGER UNIQUE REFERENCES cases, PRIMARY KEY(doctor,start));
    CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, pet INTEGER REFERENCES dogs,
      hospital INTEGER REFERENCES users, notes TEXT, due TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS by_provider ON inbox(recipient);
    CREATE INDEX IF NOT EXISTS by_author ON cases(author);
    """)
    for table, spec in {
        "users": """verified INTEGER DEFAULT 0,role TEXT DEFAULT 'owner',state TEXT DEFAULT 'approved',epoch INTEGER DEFAULT 0,
        lat REAL,lon REAL,area TEXT,phone TEXT,address TEXT,radius REAL,credentials TEXT,
        description TEXT,hours TEXT,emergency INTEGER DEFAULT 0,photo BLOB,proof BLOB,portfolio BLOB""",
        "dogs": """archived INTEGER DEFAULT 0,lat REAL,lon REAL,area TEXT,gender TEXT,born TEXT,
        history TEXT,allergies TEXT,conditions TEXT,vaccines TEXT,due TEXT,registered TEXT,
        sharing INTEGER DEFAULT 0,contact INTEGER DEFAULT 0,photo BLOB,available INTEGER DEFAULT 0""",
        "events": "previous_status TEXT,new_status TEXT",
        "notices": "read_at TEXT,kind TEXT DEFAULT 'case',pet INTEGER REFERENCES dogs,dedupe TEXT",
        "cases": "submission TEXT,proposal TEXT",
        "appointments": "ticket INTEGER REFERENCES cases,cancelled INTEGER DEFAULT 0",
        "responses": "verified_by INTEGER REFERENCES users",
    }.items():
        cols = {r["name"] for r in c.execute(f"pragma table_info({table})")}
        for definition in spec.split(","):
            if definition.split()[0] not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")
    c.execute("CREATE INDEX IF NOT EXISTS notice_feed ON notices(account,read_at,id)")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS reminder ON notices(account,dedupe)")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS retry ON cases(author,submission)")
    c.execute("CREATE INDEX IF NOT EXISTS history ON events(ticket,id)")
    c.execute("""UPDATE inbox SET start=(SELECT start FROM slots WHERE ticket=inbox.ticket), minutes=1
                 WHERE start IS NULL AND EXISTS(SELECT 1 FROM slots s JOIN cases t ON s.ticket=t.id
                 WHERE t.id=inbox.ticket AND t.assigned=inbox.recipient)""")
    c.execute("""UPDATE appointments AS a SET ticket=(
        SELECT s.ticket FROM slots s JOIN cases t ON s.ticket=t.id JOIN staff v ON v.id=s.doctor
        WHERE t.pet=a.dog_id AND t.author=a.user_id AND s.start=a.day||'T'||a.slot AND v.name=a.vet)
        WHERE ticket IS NULL""")
    for kind, names in [("medical", MEDICAL), ("service", SERVICES), ("resource", RESOURCES)]:
        c.executemany(
            "INSERT OR IGNORE INTO categories VALUES(?,?)", [(n, kind) for n in names.split("|")]
        )
    c.execute("""INSERT INTO cases(author,category,details,area,urgency,created,donation)
        SELECT user_id,'Blood',pet_type||' '||blood,city,urgency,created,id FROM requests r
        WHERE status='open' AND EXISTS(SELECT 1 FROM users WHERE id=r.user_id)
        AND NOT EXISTS(SELECT 1 FROM cases WHERE donation=r.id)""")
    rebuild(c, radius)


def distance(a, b, x, y):
    delta = math.radians
    h = (
        math.sin(delta(a - x) / 2) ** 2
        + math.cos(delta(a)) * math.cos(delta(x)) * math.sin(delta(b - y) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(min(1, h)))


def rebuild(c, radius):
    hospitals = list(
        c.execute(
            "SELECT id,lat,lon,radius FROM users WHERE role='hospital' AND verified AND state='approved' AND lat IS NOT NULL AND lon IS NOT NULL"
        )
    )
    old = {(r[0], r[1]) for r in c.execute("SELECT pet,hospital FROM registry")}
    current = set()
    for p in c.execute(
        """SELECT d.id,coalesce(d.lat,u.lat) lat,coalesce(d.lon,u.lon) lon
                          FROM dogs d JOIN users u ON u.id=d.user_id WHERE archived=0 AND u.state='approved'"""
    ):
        if p["lat"] is None or p["lon"] is None:
            continue
        for h in hospitals:
            km = distance(p["lat"], p["lon"], h["lat"], h["lon"])
            if km <= (h["radius"] or radius):
                pair = (p["id"], h["id"])
                current.add(pair)
                c.execute("""INSERT INTO registry VALUES(?,?,?) ON CONFLICT(pet,hospital)
                             DO UPDATE SET km=excluded.km WHERE km!=excluded.km""", (*pair, km))
    c.executemany("DELETE FROM registry WHERE pet=? AND hospital=?", old - current)
    for pet, hospital in sorted(old ^ current):
        owner = c.execute("SELECT user_id FROM dogs WHERE id=?", (pet,)).fetchone()[0]
        action = "linked" if (pet, hospital) in current else "unlinked"
        for account in (owner, hospital):
            c.execute("""INSERT INTO notices(account,pet,kind,message) VALUES(?,?,'registry',?)""",
                      (account, pet, f"Pet #{pet} {action} to hospital #{hospital}"))


def sync():
    rebuild(db(), current_app.config["RADIUS_KM"])


def install(app, connection):
    global db
    db = connection
    app.register_blueprint(bp)

    @app.cli.command("reminders")
    def reminders():
        db().execute("BEGIN IMMEDIATE")
        send_reminders()
        db().commit()

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.password_option()
    def create_admin(email, password):
        if len(password) < 12 or "@" not in email:
            raise click.ClickException("Enter a valid email and at least 12 password characters.")
        db().execute(
            "INSERT INTO users(name,email,pw,role) VALUES('Administrator',?,?,'admin')",
            (email.lower(), generate_password_hash(password)),
        )
        db().commit()


def sql(query, *values):
    return db().execute(query, values)


def one(query, *values):
    return sql(query, *values).fetchone()


def rows(query, *values):
    return sql(query, *values).fetchall()


def require(ok, code=400):
    if not ok:
        abort(code)


def role(*allowed):
    require(g.user["role"] in allowed and g.user["state"] == "approved", 403)


def field(key, required=False):
    value = request.form.get(key, "").strip()
    require((value or not required) and len(value) <= 3000)
    return value


def number(key, low=1, high=2147483647):
    val = request.form.get(key, type=int)
    require(val is not None and low <= val <= high)
    return val


def location(default=None):
    if not field("lat") and not field("lon"):
        return (default["lat"], default["lon"]) if default else (None, None)
    x, y = (request.form.get(k, type=float) for k in ("lat", "lon"))
    require(x is not None and y is not None and -90 <= x <= 90 and -180 <= y <= 180)
    return x, y


def upload(key):
    f = request.files.get(key)
    if not f:
        return None
    try:
        with Image.open(f) as pic:
            require(pic.format in ("JPEG", "PNG", "WEBP") and pic.width * pic.height <= 16000000)
            pic.thumbnail((1800, 1800))
            buf = io.BytesIO()
            ImageOps.exif_transpose(pic).convert("RGB").save(buf, "JPEG", quality=88)
            return buf.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400)


def save(url="/care"):
    db().commit()
    return redirect(url)


@bp.before_request
def authenticated():
    if not g.user:
        return redirect("/login")
    unverified = g.user["role"] in ("hospital", "professional") and not g.user["verified"]
    if (g.user["state"] != "approved" or unverified) and request.endpoint not in (
        "network.account",
        "network.center",
        "network.image",
    ):
        abort(403)


def profile(uid, kind):
    lat, lon = location()
    if kind != "owner" and request.endpoint == "network.account":
        require(lat is not None and field("phone", True) and field("credentials", True))
    sql(
        """UPDATE users SET name=?,area=?,lat=?,lon=?,phone=?,address=?,credentials=?,description=?,
           hours=?,radius=?,emergency=?,photo=coalesce(?,photo),proof=coalesce(?,proof),
           portfolio=coalesce(?,portfolio) WHERE id=?""",
        field("name", True),
        field("area"),
        lat,
        lon,
        field("phone"),
        field("address"),
        field("credentials"),
        field("description"),
        field("hours"),
        number("radius", 1, 500) if field("radius") else None,
        "emergency" in request.form,
        upload("photo"),
        upload("proof"),
        upload("portfolio"),
        uid,
    )
    sync()


@bp.route("/profile", methods=["GET", "POST"])
def account():
    u = g.user
    import json
    if request.method == "POST":
        if request.form.get("draft") and u["role"]!="admin":
            fields={k:request.form[k][:1200] for k in ("name","phone","address","area","lat","lon","hours","credentials","radius","description") if k in request.form}
            sql("INSERT OR REPLACE INTO profile_drafts VALUES(?,?)",g.uid,json.dumps(fields))
            return save("/profile")
        if field("password"):
            require(
                check_password_hash(u["pw"], field("current", True)) and len(field("password")) >= 10
            )
            sql(
                "UPDATE users SET pw=?,epoch=epoch+1 WHERE id=?",
                generate_password_hash(field("password")),
                g.uid,
            )
            session.clear()
            return save("/login")
        role_name = u["role"]
        require(role_name != "admin", 403)
        if role_name == "owner" and field("name") != u["name"]:
            sql("UPDATE users SET verified=0 WHERE id=?", g.uid)
        if role_name != "owner" and (
            field("credentials") != u["credentials"]
            or field("name") != u["name"]
            or request.files.get("proof")
            or u["state"] == "rejected"
            or (
                role_name == "hospital"
                and (
                    location() != (u["lat"], u["lon"])
                    or (field("radius") or "") != str(int(u["radius"]) if u["radius"] else "")
                )
            )
        ):
            sql("UPDATE users SET state='pending',verified=0 WHERE id=?", g.uid)
        profile(g.uid, role_name)
        sql("DELETE FROM profile_drafts WHERE uid=?",g.uid)
        return save("/profile")
    draft=one("SELECT fields FROM profile_drafts WHERE uid=?",g.uid)
    return render_template("profile.html",item={**dict(u),**(json.loads(draft[0]) if draft else {})},draft=draft)


@bp.post("/verify/<int:uid>")
def verify(uid):
    role("admin")
    state = field("state")
    require(state in ("approved", "suspended", "pending", "rejected"))
    u = one("SELECT * FROM users WHERE id=? AND role!='admin'", uid)
    require(u and (u["role"] != "owner" or state in ("approved", "suspended")))
    if state == "approved" and u["role"] != "owner":
        require(u["credentials"] and u["proof"] and u["lat"] is not None and u["phone"])
    sql("UPDATE users SET state=?,verified=?,epoch=epoch+? WHERE id=?", state, state == "approved", int(state=="suspended"), uid)
    sync()
    return save()


def pet_info(pid):
    lat, lon = location()
    born, due = field("born"), field("due")
    try:
        require(not born or date.fromisoformat(born) <= date.today())
        if due:
            date.fromisoformat(due)
    except ValueError:
        abort(400)
    sql(
        """UPDATE dogs SET lat=?,lon=?,area=?,gender=?,born=?,history=?,allergies=?,conditions=?,
        vaccines=?,due=?,sharing=?,contact=?,available=?,photo=coalesce(?,photo),
        registered=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE registered END WHERE id=?""",
        lat,
        lon,
        field("area"),
        field("gender"),
        born,
        field("history"),
        field("allergies"),
        field("conditions"),
        field("vaccines"),
        due,
        "sharing" in request.form,
        "contact" in request.form,
        "available" in request.form,
        upload("photo"),
        request.endpoint == "dogs",
        pid,
    )
    sync()
    if request.endpoint == "dogs":
        sql("INSERT INTO notices(account,pet,kind,message) VALUES(?,?,'pet',?)",
            g.uid, pid, f"Pet #{pid} registered")
    if not one("SELECT 1 FROM registry WHERE pet=?", pid):
        flash("No verified hospitals nearby." if lat is not None or g.user["lat"] is not None
              else "Add coordinates to the pet or owner profile to find hospitals.")


def permitted(pid):
    role("owner", "hospital")
    p = one(
        """SELECT d.*,u.phone,u.name owner,u.area locality FROM dogs d JOIN users u ON d.user_id=u.id
             WHERE d.id=? AND archived=0""",
        pid,
    )
    require(
        p
        and (
            p["user_id"] == g.uid
            or one("SELECT 1 FROM registry WHERE pet=? AND hospital=?", pid, g.uid)
        ),
        404,
    )
    return p


@bp.route("/pet/<int:pid>", methods=["GET", "POST"])
def card(pid):
    p = permitted(pid)
    own = p["user_id"] == g.uid
    if request.method == "POST":
        require(not own and p["sharing"], 403)
        due = field("due")
        try:
            if due:
                date.fromisoformat(due)
        except ValueError:
            abort(400)
        sql(
            "INSERT INTO records(pet,hospital,notes,due) VALUES(?,?,?,?)",
            pid,
            g.uid,
            field("notes", True),
            due,
        )
        if due:
            sql("UPDATE dogs SET due=? WHERE id=?", due, pid)
        sql("INSERT INTO notices(account,pet,kind,message) VALUES(?,?,'record',?)", p["user_id"], pid, f"New veterinary record for pet #{pid}")
        return save(request.path)
    return render_template(
        "identity.html",
        p=p,
        own=own,
        records=(
            rows("SELECT r.*,u.name FROM records r JOIN users u ON u.id=r.hospital WHERE pet=?", pid)
            if own or p["sharing"]
            else []
        ),
        donations=(
            rows("SELECT status,request_id FROM responses WHERE dog_id=?", pid)
            if own or p["available"]
            else []
        ),
    )


@bp.get("/image/<kind>/<int:key>")
def image(kind, key):
    if kind == "pet":
        data = permitted(key)["photo"]
    elif kind == "case":
        data = ticket(key)["attachment"]
    else:
        require(kind in ("proof", "photo", "portfolio"), 404)
        u = one("SELECT * FROM users WHERE id=?", key)
        require(
            u
            and (
                (key == g.uid and kind != "proof")
                or g.user["role"] == "admin"
                or (
                    kind != "proof"
                    and u["role"] in ("professional", "hospital")
                    and u["state"] == "approved"
                )
            ),
            403,
        )
        data = u[kind]
    require(data, 404)
    response = send_file(io.BytesIO(data), mimetype="image/jpeg")
    response.headers["Cache-Control"] = "private, no-store"
    return response


def overview():
    uid = g.user["id"]
    return dict(
        links=rows(
            """SELECT d.id pet_id,d.name pet,u.name,u.id,u.phone,r.km FROM registry r JOIN dogs d ON d.id=r.pet
        JOIN users u ON u.id=r.hospital WHERE d.user_id=? ORDER BY km""",
            uid,
        ),
        counts=one(
            """SELECT count(*) FILTER(WHERE kind='medical') medical,
        count(*) FILTER(WHERE category='Emergency') urgent,count(*) FILTER(WHERE kind='service') jobs
        FROM cases JOIN categories ON name=category WHERE author=? AND status NOT IN ('completed','cancelled','declined')""",
            uid,
        ),
        alerts=notifications(uid),
    )


def send_reminders():
    now = datetime.now()
    for r in rows("""SELECT c.id,c.author,c.assigned,i.start FROM cases c
            JOIN inbox i ON i.ticket=c.id AND i.recipient=c.assigned
            WHERE c.status='scheduled' AND i.start BETWEEN ? AND ?""",
            now.isoformat(timespec="minutes"), (now + timedelta(days=1)).isoformat(timespec="minutes")):
        for uid in (r["author"], r["assigned"]):
            sql("""INSERT OR IGNORE INTO notices(account,ticket,kind,message,dedupe)
                    VALUES(?,?,'reminder',?,?)""", uid, r["id"], "Appointment at " + r["start"],
                str(r["id"]) + "/" + r["start"])


def notifications(uid):
    g.unread = one("SELECT count(*) FROM notices WHERE account=? AND read_at IS NULL", uid)[0]
    return rows("SELECT * FROM notices WHERE account=? ORDER BY id DESC LIMIT ?", uid, -1 if request.args.get("updates")=="all" else 8)


@bp.post("/notices/read")
def mark_read():
    sql("UPDATE notices SET read_at=CURRENT_TIMESTAMP WHERE account=? AND id<=? AND read_at IS NULL",
        g.uid, number("through"))
    return save("/dashboard" if g.user["role"] == "owner" else "/care")


def notify(uid, key, message, kind="case"):
    sql("INSERT INTO notices(account,ticket,message,kind) VALUES(?,?,?,?)", uid, key, message, kind)


def log(key, message, previous=None):
    c = one("SELECT * FROM cases WHERE id=?", key)
    sql("INSERT INTO events(ticket,actor,message,previous_status,new_status) VALUES(?,?,?,?,?)",
        key, g.uid, message, previous or c["status"], c["status"])
    recipients = {c["author"]}
    if c["assigned"]:
        recipients.add(c["assigned"])
    else:
        recipients.update(
            r[0] for r in sql("SELECT recipient FROM inbox WHERE ticket=? AND status!='declined'", key)
        )
    for uid in recipients - {g.uid}:
        notify(
            uid,
            key,
            (
                c["category"] + " - " + message[:100]
                if uid == c["author"] or c["assigned"] or message == "Submitted"
                else c["category"] + " update"
            ),
            c["category"] + "/" + message.split(" ")[0].lower(),
        )


def ticket(key):
    role("owner", "hospital", "professional")
    c = one(
        """SELECT c.*,cat.kind,d.name pet_name,d.pet_type,d.breed,d.age,u.name provider,u.phone phone
        FROM cases c JOIN categories cat ON cat.name=c.category LEFT JOIN dogs d ON d.id=c.pet
        LEFT JOIN users u ON u.id=c.assigned WHERE c.id=?""",
        key,
    )
    require(
        c
        and (
            c["author"] == g.uid
            or c["assigned"] == g.uid
            or (
                not c["assigned"]
                and one(
                    "SELECT 1 FROM inbox WHERE ticket=? AND recipient=? AND status!='declined'",
                    key,
                    g.uid,
                )
            )
        ),
        404,
    )
    return c


def future():
    value = field("start", True)
    try:
        moment = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        abort(400)
    require(moment > datetime.now() and moment.year < 9999)
    return moment.isoformat(timespec="minutes")


def providers(kind, category, pet, x, y, target):
    typ = "professional" if kind == "service" else "hospital"
    for u in rows(
        """SELECT id,lat,lon,radius,emergency FROM users
                  WHERE role=? AND verified AND state='approved' AND (? != 'resource' OR id!=?) AND lat IS NOT NULL AND lon IS NOT NULL""",
        typ,
        kind, g.uid,
    ):
        uid = u["id"]
        if target and target != uid:
            continue
        if category == "Emergency" and not u["emergency"]:
            continue
        if kind != "resource" and distance(x, y, u["lat"], u["lon"]) > (
            u["radius"] or current_app.config["RADIUS_KM"]
        ):
            continue
        if kind == "service":
            item = one(
                "SELECT * FROM listings WHERE account=? AND category=? AND enabled=1", uid, category
            )
            if not item or pet["pet_type"].casefold() not in [
                s.strip().casefold() for s in item["species"].split(",")
            ]:
                continue
        yield uid


@bp.post("/new")
def create():
    submission = field("submission") or request.headers.get("Idempotency-Key") or None
    if submission:
        require(len(submission) <= 128)
        existing = one("SELECT id FROM cases WHERE author=? AND submission=?", g.uid, submission)
        if existing:
            return redirect(f"/case/{existing[0]}")
    name = field("category", True)
    cat = one("SELECT kind FROM categories WHERE name=?", name)
    require(cat)
    kind = cat[0]
    parent = pid = pet = donation = None
    details = field("details", True)
    area = field("area") or g.user["area"]
    contact = field("contact")
    urgency = field("urgency") or "Routine"
    if kind == "resource":
        role("hospital")
        x, y = location(g.user)
        if field("parent"):
            parent = number("parent")
            c = ticket(parent)
            require(
                c["kind"] == "medical"
                and c["assigned"] == g.uid
                and c["status"] in ("accepted", "scheduled", "ongoing")
                and field("validated"),
                403,
            )
    else:
        role("owner")
        pid = number("pet")
        pet = permitted(pid)
        x, y = location(pet if pet["lat"] is not None else g.user)
        area = field("area") or pet["area"] or g.user["area"]
        if x is None:
            flash("Add coordinates to your profile, pet or request first.")
            return redirect("/care")
    start = future() if kind == "service" or field("start") else None
    if name == "Emergency":
        require(contact)
        urgency = "Emergency"
    if name == "Breeding":
        require(
            pet["breed"]
            and pet["healthy"]
            and pet["vaccinated"]
            and field("clearance", True)
            and field("welfare")
        )
        details += " | Owner-reported veterinary clearance: " + field("clearance")
    if name == "Medicine":
        require(request.files.get("attachment"))
        details = field("medicine", True) + " / " + field("quantity", True) + " - " + details
    if name == "Blood":
        blood = field("blood", True)
        require(
            current_app.config["VALID_BLOOD"](pet["pet_type"], blood)
            and blood.lower() != "unknown"
            and area
        )
        donation = sql(
            """INSERT INTO requests(user_id,pet_type,blood,urgency,city,clinic,note,created)
             VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
            g.uid,
            pet["pet_type"],
            blood,
            urgency,
            area,
            field("clinic") or "Awaiting hospital",
            "",
        ).lastrowid
        details = blood + " " + field("quantity") + " - " + details
    target = number("target") if field("target") else None
    matches = list(providers(kind, name, pet, x, y, target))
    if kind == "medical" and start and target:
        if not one("""SELECT 1 FROM slots s JOIN staff v ON v.id=s.doctor
                WHERE v.active AND v.hospital=? AND s.start=? AND s.ticket IS NULL""", target, start):
            flash("Choose an open clinician slot for this hospital.")
            return redirect("/care")
    if kind == "service":
        matches = [uid for uid in matches if service_available(uid, name, start)]
    if not submission:
        # Legacy clients have no request token. Coalesce an immediate repeat
        # only while no participant has responded.
        retry = one("""SELECT id FROM cases WHERE author=? AND pet IS ? AND parent IS ?
            AND category=? AND details=? AND preferred IS ? AND area IS ? AND urgency=?
            AND contact=? AND lat IS ? AND lon IS ? AND status='pending'
            AND created>=datetime('now','-10 seconds')
            AND (SELECT count(*) FROM events WHERE ticket=cases.id)=1
            ORDER BY id DESC LIMIT 1""", g.uid, pid, parent, name, details, start, area,
            urgency, contact, x, y)
        if retry and donation and not one("""SELECT 1 FROM cases c JOIN requests r ON r.id=c.donation
                WHERE c.id=? AND r.clinic=?""", retry[0], field("clinic") or "Awaiting hospital"):
            retry = None
        if retry and not request.files.get("attachment") and set(matches) == {
            r[0] for r in rows("SELECT recipient FROM inbox WHERE ticket=?", retry[0])
        }:
            db().rollback()
            return redirect(f"/case/{retry[0]}")
    if target and not matches:
        flash("Provider unavailable for that category, species or location.")
        return redirect("/care")
    key = sql(
        """INSERT INTO cases(author,pet,category,parent,details,area,urgency,preferred,attachment,
        donation,contact,lat,lon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        g.uid,
        pid,
        name,
        parent,
        details,
        area,
        urgency,
        start,
        upload("attachment"),
        donation,
        contact,
        x,
        y,
    ).lastrowid
    sql("UPDATE cases SET submission=? WHERE id=?", submission, key)
    for uid in matches:
        sql("INSERT INTO inbox(ticket,recipient) VALUES(?,?)", key, uid)
    log(key, "Submitted")
    if parent:
        log(parent, "Hospital coordination started")
    return save(f"/case/{key}")


def release_booking(key):
    sql("UPDATE slots SET ticket=NULL WHERE ticket=?", key)
    sql("UPDATE appointments SET cancelled=1 WHERE ticket=?", key)


def check_booking(c, provider, start, minutes):
    end = start + timedelta(minutes=minutes)
    for r in sql("""SELECT i.start,i.minutes FROM inbox i JOIN cases c ON c.id=i.ticket
            WHERE i.recipient=c.assigned AND c.id!=? AND i.start IS NOT NULL
            AND (assigned=? OR pet=?) AND c.status IN ('scheduled','ongoing','performed')""",
            c["id"], provider, c["pet"]):
        other = datetime.fromisoformat(r["start"])
        require(other >= end or other + timedelta(minutes=r["minutes"] or 1) <= start, 409)
    for r in sql("""SELECT day,slot FROM appointments WHERE dog_id=? AND cancelled=0
                    AND ticket IS NOT ?""", c["pet"], c["id"]):
        other = datetime.fromisoformat(r["day"] + "T" + r["slot"])
        require(not start <= other < end, 409)


def schedule(c):
    key = c["id"]
    doctor = number("doctor")
    start = future()
    vet = one("SELECT * FROM staff WHERE id=? AND active=1 AND hospital=?", doctor, g.uid)
    require(vet, 403)
    check_booking(c, None, datetime.fromisoformat(start), 1)
    release_booking(key)
    require(
        sql(
            "UPDATE slots SET ticket=? WHERE doctor=? AND start=? AND ticket IS NULL",
            key,
            doctor,
            start,
        ).rowcount,
        409,
    )
    day, time = start.split("T")
    require(
        not one("SELECT 1 FROM appointments WHERE cancelled=0 AND dog_id=? AND day=? AND slot=?", c["pet"], day, time),
        409,
    )
    sql(
        """INSERT INTO appointments(ticket,user_id,dog_id,vet,day,slot,symptoms) VALUES(?,?,?,?,?,?,?)""",
        key, c["author"],
        c["pet"],
        vet["name"],
        day,
        time,
        c["category"],
    )
    sql("UPDATE inbox SET start=?,minutes=1 WHERE ticket=? AND recipient=?", start, key, g.uid)
    return vet["name"] + " " + start


def service_available(uid, category, value):
    minutes = one("SELECT minutes FROM listings WHERE account=? AND category=?", uid, category)[0]
    start = datetime.fromisoformat(value)
    end = start + timedelta(minutes=minutes)
    if blocked(uid, start, minutes):
        return False
    return not one("""SELECT 1 FROM inbox i JOIN cases c ON i.ticket=c.id
        WHERE c.assigned=i.recipient AND i.recipient=? AND c.status IN ('scheduled','ongoing','performed')
        AND i.start<? AND datetime(i.start,'+'||i.minutes||' minutes')>datetime(?)""",
        uid, end.isoformat(timespec="minutes"), value)


def blocked(provider, start, minutes):
    last = (start + timedelta(minutes=minutes) - timedelta(seconds=1)).date()
    return one("SELECT 1 FROM unavailable WHERE provider=? AND day BETWEEN ? AND ?",
               provider, start.date().isoformat(), last.isoformat())


def check_days(provider, start, minutes):
    require(not blocked(provider, start, minutes), 409)


@bp.post("/availability")
def availability():
    role("professional")
    try:
        day = date.fromisoformat(field("day", True))
    except ValueError:
        abort(400)
    require(day >= date.today())
    if not sql("DELETE FROM unavailable WHERE provider=? AND day=?", g.uid, day.isoformat()).rowcount:
        for r in sql(
            """SELECT i.start,i.minutes FROM inbox i JOIN cases c ON c.id=i.ticket
            WHERE i.recipient=c.assigned AND assigned=? AND c.status IN ('scheduled','ongoing')""",
            g.uid,
        ):
            start = datetime.fromisoformat(r["start"])
            require(
                not start.date()
                <= day
                <= (start + timedelta(minutes=r["minutes"]) - timedelta(seconds=1)).date(),
                409,
            )
        sql("INSERT INTO unavailable VALUES(?,?)", g.uid, day.isoformat())
    return save()


def choose(c):
    key = c["id"]
    uid = number("provider")
    offer = one(
        """SELECT i.* FROM inbox i JOIN users u ON i.recipient=u.id
        WHERE ticket=? AND recipient=? AND i.status='offered' AND u.state='approved'""",
        key,
        uid,
    )
    require(
        offer
        and one(
            "SELECT 1 FROM listings WHERE account=? AND category=? AND enabled=1", uid, c["category"]
        ),
        409,
    )
    start = datetime.fromisoformat(offer["start"])
    check_days(uid, start, offer["minutes"])
    require(start > datetime.now(), 409)
    require(uid in providers("service", c["category"], c, c["lat"], c["lon"], uid), 409)
    check_booking(c, uid, start, offer["minutes"])
    for r in sql("SELECT recipient FROM inbox WHERE ticket=? AND recipient!=? AND status!='declined'", key, uid):
        notify(r[0], key, "Request closed")
    sql(
        "UPDATE inbox SET status=CASE WHEN recipient=? THEN 'confirmed' ELSE 'closed' END WHERE ticket=? AND status!='declined'",
        uid,
        key,
    )
    sql("UPDATE cases SET assigned=? WHERE id=?", uid, key)
    return offer["start"] + " / INR " + str(offer["price"])


@bp.post("/case/<int:key>")
def update(key):
    c = ticket(key)
    own = c["author"] == g.uid
    primary = c["assigned"] == g.uid
    service = c["kind"] == "service"
    state = c["status"]
    action = field("action", True)
    note = field("note")
    require(
        state not in ("completed", "cancelled", "declined")
        or action == "review"
        or (state == "declined" and action == "reroute"),
        409,
    )
    if action == "reroute" and own and state in ("pending", "declined") and not service:
        x, y = location(c if c["lat"] is not None else g.user)
        require(x is not None)
        sent = 0
        for uid in providers(c["kind"], c["category"], None, x, y, None):
            sent += sql("INSERT OR IGNORE INTO inbox(ticket,recipient) VALUES(?,?)", key, uid).rowcount
        flash(f"Sent to {sent} additional hospitals.")
        if sent:
            state = "pending"
    elif action == "message":
        require(note)
        if not own and c["kind"] == "resource":
            sql("UPDATE inbox SET status='responded' WHERE ticket=? AND recipient=?", key, g.uid)
        if not own and c["parent"]:
            log(c["parent"], "Another hospital responded to the coordination request")
        if not own and c["category"] == "Medicine" and field("reply"):
            require(
                field("reply") in ("Available", "Unavailable", "Prescription clarification", "Referral")
            )
            estimate = f" / estimated INR {number('estimate',0)}" if field("estimate") else ""
            note = field("reply") + estimate + " - " + note
    elif service and state == "scheduled" and primary and action == "propose":
        note = future()
        minutes = one("SELECT minutes FROM inbox WHERE ticket=? AND recipient=?", key, g.uid)[0]
        check_days(g.uid, datetime.fromisoformat(note), minutes)
        check_booking(c, g.uid, datetime.fromisoformat(note), minutes)
        sql("UPDATE cases SET proposal=? WHERE id=?", note, key)
    elif service and state == "scheduled" and own and action == "reschedule":
        note = future()
        require(c["proposal"] == note, 409)
        uid = c["assigned"]
        require(one("SELECT 1 FROM users WHERE id=? AND verified AND state='approved'", uid), 409)
        minutes = one("SELECT minutes FROM inbox WHERE ticket=? AND recipient=?", key, uid)[0]
        check_days(uid, datetime.fromisoformat(note), minutes)
        check_booking(c, uid, datetime.fromisoformat(note), minutes)
        sql("UPDATE inbox SET start=? WHERE ticket=? AND recipient=?", note, key, uid)
        sql("UPDATE cases SET proposal=NULL WHERE id=?", key)
    elif (own or primary) and action == "cancel" and (
        state in ("pending", "accepted", "scheduled") or (own and c["donation"] and state == "performed")
    ):
        release_booking(key)
        state = "cancelled"
        if c["donation"]:
            sql("UPDATE requests SET status='cancelled' WHERE id=? AND status='open'", c["donation"])
    elif not own and state == "pending" and action == "decline":
        require(note)
        sql("UPDATE inbox SET status='declined' WHERE ticket=? AND recipient=?", key, g.uid)
        if not one("SELECT 1 FROM inbox WHERE ticket=? AND status!='declined'", key):
            state = "declined"
    elif not own and service and state == "pending" and action in ("offer", "accept"):
        item = one(
            "SELECT * FROM listings WHERE account=? AND category=? AND enabled=1", g.uid, c["category"]
        )
        require(item, 409)
        start = c["preferred"] if action == "accept" else future()
        price = item["price"] if action == "accept" else number("price", 0)
        require(start and start > datetime.now().isoformat(), 409)
        require(service_available(g.uid, c["category"], start), 409)
        require(g.uid in providers("service", c["category"], c, c["lat"], c["lon"], g.uid), 409)
        note = f"{start} / INR {price} " + note
        sql(
            "UPDATE inbox SET status='offered',price=?,start=?,minutes=? WHERE ticket=? AND recipient=?",
            price,
            start,
            item["minutes"],
            key,
            g.uid,
        )
    elif own and service and state == "pending" and action == "choose":
        note = choose(c)
        state = "scheduled"
    elif not own and c["kind"] == "medical" and state == "pending" and action == "accept":
        for other in rows("SELECT recipient FROM inbox WHERE ticket=? AND recipient!=? AND status='pending'", key, g.uid):
            notify(other[0], key, "Another hospital accepted this case")
        if c["category"] == "Emergency":
            require(g.user["emergency"], 409)
        sql("UPDATE cases SET assigned=? WHERE id=?", g.uid, key)
        sql(
            "UPDATE inbox SET status=CASE WHEN recipient=? THEN 'accepted' ELSE 'closed' END WHERE ticket=? AND status!='declined'",
            g.uid,
            key,
        )
        state = "accepted"
    elif primary and not service and action == "schedule" and state in ("accepted", "scheduled"):
        note = schedule(c)
        state = "scheduled"
    elif primary and action == "start" and state in ("accepted", "scheduled"):
        state = "ongoing"
    elif primary and action == "finish" and state in ("accepted", "scheduled", "ongoing"):
        require(note and (not service or state == "ongoing"))
        if c["category"] == "Medicine":
            vet = one(
                "SELECT name FROM staff WHERE active=1 AND hospital=? AND id=?", g.uid, number("doctor")
            )
            require(vet and field("authorized") and c["attachment"])
            note += " | Veterinary authorization recorded by hospital for " + vet[0]
        state = "performed" if service else "completed"
        if c["donation"]:
            if one("SELECT 1 FROM responses WHERE request_id=? AND verified_by=? AND status='offered'",
                   c["donation"], g.uid):
                state = "performed"
            else:
                sql("UPDATE requests SET status='fulfilled' WHERE id=?", c["donation"])
    elif own and action == "complete" and ((state == "performed" and service) or c["kind"] == "resource"):
        state = "completed"
        if c["parent"]:
            log(c["parent"], "Hospital coordination completed")
    elif own and action == "review" and service and state == "completed" and c["rating"] is None:
        sql(
            "UPDATE cases SET rating=?,review=? WHERE id=?",
            number("rating", 1, 5),
            field("note", True),
            key,
        )
    else:
        abort(409)
    sql("UPDATE cases SET status=? WHERE id=?", state, key)
    log(key, action + " - " + state + " " + note, c["status"])
    if action in ("choose", "schedule", "reschedule"):
        send_reminders()
    return save("/care" if action == "decline" else request.path)


@bp.get("/case/<int:key>")
def detail(key):
    c = ticket(key)
    own = c["author"] == g.uid
    return render_template(
        "case.html",
        c=c,
        own=own,
        primary=c["assigned"] == g.uid,
        people=rows(
            """SELECT i.*,u.name,u.description,u.credentials,u.state,u.hours,u.phone FROM inbox i
            JOIN users u ON u.id=i.recipient WHERE ticket=? AND (? OR recipient=?)""",
            key,
            own,
            g.uid,
        ),
        events=rows(
            """SELECT e.*,u.name FROM events e JOIN users u ON u.id=e.actor
            WHERE ticket=? AND (? OR actor IN (?,?)) ORDER BY e.id""",
            key,
            own,
            g.uid,
            c["author"],
        ),
        doctors=rows("SELECT * FROM staff WHERE hospital=? AND active=1", g.uid),
        slots=rows(
            """SELECT s.*,v.name FROM slots s JOIN staff v ON v.id=s.doctor
            WHERE hospital=? AND active=1 AND ticket IS NULL AND start>? ORDER BY start""",
            g.uid,
            datetime.now().isoformat(),
        ),
        resources=rows("SELECT name FROM categories WHERE kind='resource'"),
        offers=(
            rows(
                """SELECT r.*,d.blood,d.pet_type,d.name,reg.km FROM responses r JOIN dogs d ON d.id=r.dog_id
                JOIN requests b ON b.id=r.request_id JOIN users u ON u.id=d.user_id
                LEFT JOIN registry reg ON reg.pet=d.id AND reg.hospital=?
                WHERE r.request_id=? AND d.available AND d.vet_cleared AND NOT d.archived
                AND u.state='approved' AND lower(d.blood)=lower(b.blood) AND lower(d.pet_type)=lower(b.pet_type)
                ORDER BY reg.km IS NULL,reg.km""",
                g.uid, c["donation"],
            )
            if c["assigned"] == g.uid
            else []
        ),
    )


@bp.post("/listing")
def listing():
    role("professional")
    category = field("category")
    require(one("SELECT 1 FROM categories WHERE kind='service' AND name=?", category))
    sql(
        """INSERT OR REPLACE INTO listings VALUES(?,?,?,?,?,?,?)""",
        g.uid,
        category,
        field("description", True),
        field("species", True),
        number("price", 0),
        number("minutes", 1, 1440),
        "enabled" in request.form,
    )
    return save()


@bp.post("/staff")
def staff():
    role("hospital")
    if field("doctor"):
        doctor = number("doctor")
        require(one("SELECT 1 FROM staff WHERE id=? AND hospital=?", doctor, g.uid), 403)
        if field("name"):
            sql(
                "UPDATE staff SET name=?,specialty=?,hours=? WHERE id=?",
                field("name", True),
                field("specialty", True),
                field("hours", True),
                doctor,
            )
        elif field("start"):
            require(one("SELECT active FROM staff WHERE id=?", doctor)[0])
            require(
                sql("INSERT OR IGNORE INTO slots(doctor,start) VALUES(?,?)", doctor, future()).rowcount,
                409,
            )
        else:
            sql("UPDATE staff SET active=1-active WHERE id=?", doctor)
    else:
        sql(
            "INSERT INTO staff(hospital,name,specialty,hours) VALUES(?,?,?,?)",
            g.uid,
            field("name", True),
            field("specialty", True),
            field("hours", True),
        )
    return save()


@bp.get("/care")
def center():
    uid = g.user["id"]
    kind = g.user["role"]
    if kind == "admin":
        return render_template(
            "admin.html",
            users=rows("""SELECT id,name,email,phone,role,joined,state,verified,credentials,description,
                area,address,radius,hours,photo IS NOT NULL photo,proof IS NOT NULL proof,portfolio IS NOT NULL portfolio
                FROM users WHERE role!='admin' ORDER BY state='pending' DESC,id DESC"""),
            stats=one("""SELECT (SELECT count(*) FROM dogs WHERE archived=0) pets,
                (SELECT count(*) FROM requests WHERE status='open') blood,
                (SELECT count(*) FROM products WHERE stock<=5) low,
                (SELECT count(*) FROM users) accounts"""),
            products=rows("SELECT * FROM products ORDER BY stock,id"),
            orders=rows("""SELECT o.*,u.name,s.reference,CASE WHEN s.state='pending' AND s.expires<=unixepoch()
                THEN 'expired' ELSE s.state END sim FROM orders o JOIN users u ON o.user_id=u.id
                LEFT JOIN simulations s ON s.oid=o.id ORDER BY o.id DESC"""),
            reviews=rows("SELECT p.name,r.body,r.stars FROM reviews r JOIN products p ON p.id=r.pid"),
        )
    if g.user["state"] != "approved" or (kind != "owner" and not g.user["verified"]):
        return render_template("pending.html")
    queue = rows(
        """SELECT c.id,c.author,c.category,c.created,c.assigned,c.preferred,
        CASE WHEN assigned=i.recipient OR c.author=? THEN c.rating END rating,
        CASE WHEN assigned=i.recipient OR c.author=? THEN c.review END review,
        CASE WHEN i.status IN ('declined','closed','offered','responded') AND c.status='pending' THEN i.status
             WHEN i.status IN ('closed','declined') THEN i.status ELSE c.status END status,
        i.price,coalesce(i.start,booked.start) start,cat.kind,d.name pet FROM cases c JOIN categories cat ON cat.name=c.category
        LEFT JOIN inbox booked ON booked.ticket=c.id AND booked.recipient=c.assigned AND c.author=?
        LEFT JOIN inbox i ON i.ticket=c.id AND i.recipient=? LEFT JOIN dogs d ON d.id=c.pet
        WHERE author=? OR i.recipient=? ORDER BY c.category='Emergency' DESC,c.id DESC""",
        uid, uid, uid, uid, uid, uid,
    )
    directory = rows(
        """SELECT d.id,d.name,d.breed,d.age,d.pet_type,d.registered,d.available,d.vet_cleared,
        CASE WHEN d.available OR d.sharing THEN d.blood END blood,d.user_id,coalesce(nullif(d.area,''),u.area) area,
        EXISTS(SELECT 1 FROM records WHERE hospital=? AND pet=d.id) patient
        FROM registry r JOIN dogs d ON d.id=r.pet JOIN users u ON u.id=d.user_id WHERE r.hospital=?""",
        uid,
        uid,
    )
    filtered = [
        p
        for p in directory
        if all(
            request.args.get(k, "").lower() in str(p[k] or "").lower()
            for k in ("name", "breed", "age", "pet_type", "blood", "area")
        )
        and (not request.args.get("donors") or p["available"] and p["vet_cleared"])
    ]
    return render_template(
        "consult.html",
        stock=(
            rows("""SELECT b.*,u.name,u.phone FROM blood_stock b JOIN users u ON u.id=b.hospital
            WHERE u.state='approved' AND u.role='hospital' ORDER BY b.reported DESC""")
            if kind == "hospital"
            else []
        ),
        clinics=rows(
            """SELECT DISTINCT u.name,u.phone,u.address,u.description,u.hours,u.emergency,u.id,
               u.photo IS NOT NULL photo FROM users u JOIN registry r ON r.hospital=u.id
               JOIN dogs d ON d.id=r.pet WHERE d.user_id=?""",
            uid,
        ),
        visits=rows(
            """SELECT v.name,v.specialty,s.start,v.hospital FROM staff v LEFT JOIN slots s
            ON v.id=s.doctor AND s.ticket IS NULL AND s.start>? WHERE v.active AND v.hospital IN
            (SELECT hospital FROM registry r JOIN dogs d ON d.id=r.pet WHERE d.user_id=?) ORDER BY s.start""",
            datetime.now().isoformat(),
            uid,
        ),
        unavailable=rows(
            "SELECT day FROM unavailable WHERE provider=? AND day>=? ORDER BY day",
            uid,
            date.today().isoformat(),
        ),
        now=datetime.now().isoformat(timespec="minutes"),
        queue=queue,
        alerts=notifications(uid),
        directory=directory,
        filtered=filtered,
        categories=rows("SELECT * FROM categories"),
        today=date.today().isoformat(),
        dogs=rows("SELECT id,name FROM dogs WHERE user_id=? AND archived=0", uid),
        doctors=rows("SELECT * FROM staff WHERE hospital=?", uid),
        slots=rows(
            "SELECT s.*,v.name FROM slots s JOIN staff v ON v.id=s.doctor WHERE hospital=? ORDER BY start",
            uid,
        ),
        appts=rows(
            "SELECT a.*,d.name dog FROM appointments a JOIN dogs d ON d.id=a.dog_id WHERE a.cancelled=0 AND a.user_id=? ORDER BY day,slot",
            uid,
        ),
        listings=rows(
            """SELECT l.*,u.name,u.credentials,u.description bio,u.hours,u.area,u.photo IS NOT NULL photo,
            u.portfolio IS NOT NULL portfolio,(SELECT avg(rating) FROM cases WHERE assigned=u.id) score
            FROM listings l JOIN users u ON l.account=u.id WHERE (u.state='approved' AND u.verified AND enabled AND ?='owner') OR u.id=?""",
            kind,
            uid,
        ),
    )


@bp.post("/stock")
def stock():
    role("hospital")
    species, blood = field("species", True), field("blood", True)
    require(current_app.config["VALID_BLOOD"](species, blood) and blood.lower() != "unknown")
    sql(
        """INSERT OR REPLACE INTO blood_stock(hospital,species,blood,availability)
        VALUES(?,?,?,?)""",
        g.uid,
        species,
        blood,
        field("availability", True),
    )
    return save("/care#stock")


@bp.post("/invite/<int:response>")
def invite(response):
    role("hospital")
    r = one(
        """SELECT c.id,d.name,d.user_id FROM responses r JOIN dogs d ON d.id=r.dog_id
        JOIN requests b ON b.id=r.request_id JOIN cases c ON c.donation=b.id
        WHERE r.id=? AND c.assigned=? AND r.status='offered' AND b.status='open'
        AND EXISTS(SELECT 1 FROM users WHERE id=d.user_id AND state='approved')
        AND d.available AND d.vet_cleared AND NOT d.archived
        AND lower(d.pet_type)=lower(b.pet_type) AND lower(d.blood)=lower(b.blood)""",
        response,
        g.uid,
    )
    require(r, 403)
    if one("SELECT 1 FROM notices WHERE account=? AND dedupe=?", r["user_id"], f"invite/{response}"):
        return save(f"/case/{r['id']}")
    notify(
        r["user_id"],
        r["id"],
        f"Donation enquiry for {r['name']}. Please call {g.user['name']} at {g.user['phone']} for screening.",
    )
    sql("UPDATE notices SET kind='donation',dedupe=? WHERE id=last_insert_rowid()", f"invite/{response}")
    log(r["id"], "Donor invited to contact the hospital")
    return save("/case/" + str(r["id"]))


@bp.post("/screen/<int:response>")
def screen(response):
    role("hospital")
    r = one(
        """SELECT c.id,d.available,d.vet_cleared,d.archived,d.pet_type,d.blood,
        b.pet_type species,b.blood needed FROM responses r JOIN dogs d ON d.id=r.dog_id
        JOIN requests b ON b.id=r.request_id JOIN cases c ON c.donation=b.id
        WHERE r.id=? AND c.assigned=? AND r.status='offered' AND b.status='open'
        AND EXISTS(SELECT 1 FROM users WHERE id=d.user_id AND state='approved')""",
        response,
        g.uid,
    )
    require(
        r
        and field("checked")
        and r["available"]
        and not r["archived"]
        and r["vet_cleared"]
        and r["pet_type"].casefold() == r["species"].casefold()
        and r["blood"].casefold() == r["needed"].casefold(),
        403,
    )
    require(sql("UPDATE responses SET verified_by=? WHERE id=? AND verified_by IS NULL", g.uid, response).rowcount, 409)
    log(r["id"], "Veterinary compatibility verification recorded")
    return save("/case/" + str(r["id"]))

@bp.post("/manage/product/<int:pid>")
def manage_product(pid):
    role("admin")
    if pid:
        require(one("SELECT 1 FROM products WHERE id=?",pid),404)
    price=number("price")
    mrp=number("mrp") if field("mrp") else price
    require(mrp>=price)
    values=(field("name",True),field("brand",True),field("category",True),field("pet"),
            field("pack"),field("info"),price,mrp,number("stock",0))
    if not pid:
        pid=sql("INSERT INTO products(name) VALUES(?)",values[0]).lastrowid
    sql("""UPDATE products SET name=?,brand=?,category=?,pet=?,pack=?,info=?,price=?,mrp=?,stock=?
           WHERE id=?""",*values,pid)
    photo=upload("product")
    if photo:
        import secrets
        from pathlib import Path
        from flask import current_app
        source,licence=field("source",True),field("licence",True)
        path=f"products/{pid}-{secrets.token_hex(8)}.jpg"
        target=Path(current_app.static_folder)/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(photo)
        sql("UPDATE products SET photo_path=?,photo_source=?,licence=? WHERE id=?",path,source,licence,pid)
    return save("/care#products")


@bp.post("/manage/dispatch/<int:oid>")
def manage_dispatch(oid):
    role("admin")
    require(sql("""UPDATE orders SET status=CASE WHEN status='confirmed' THEN 'shipped' ELSE 'delivered' END
        WHERE id=? AND payment IN ('paid','due') AND status IN ('confirmed','shipped') AND status=?""",
        oid,field("current",True)).rowcount,409)
    return save("/care#orders")

def emergency_directory():
    """Only opted-in approved hospitals and independently verified numbers."""
    import re
    result=[]
    for item in rows("""SELECT u.id,u.name,u.area,u.address,u.lat,u.lon,u.photo IS NOT NULL photo,
                u.portfolio IS NOT NULL portfolio,e.city,e.hours,e.phone
                FROM users u LEFT JOIN emergency_contacts e ON e.hospital=u.id AND e.enabled AND e.verified
                WHERE u.role='hospital' AND u.state='approved' AND u.verified AND u.emergency
                ORDER BY u.name"""):
        h=dict(item)
        if not re.fullmatch(r"\+?[0-9]{7,15}",h["phone"] or ""):
            h["phone"]=None
        coords=(g.user["lat"],g.user["lon"],h["lat"],h["lon"])
        h["km"]=distance(*coords) if None not in coords else None
        h["destination"]=f"{h['lat']},{h['lon']}" if h["lat"] is not None and h["lon"] is not None else h["name"]+" "+(h["address"] or h["area"] or "")
        result.append(h)
    area=(g.user["area"] or "").strip().casefold()
    result.sort(key=lambda h:(not (area and area==(h["city"] or "").strip().casefold()),
                              h["km"] if h["km"] is not None else float("inf")))
    return result


@bp.app_context_processor
def emergency_context():
    if not g.get("user"):
        return {}
    if g.user["role"]=="owner":
        if not hasattr(g,"directory"):
            g.directory=emergency_directory()
        return dict(emergency_directory=g.directory,
                    hotline=next((h for h in g.directory if h["phone"]),None))
    if g.user["role"]=="admin" and request.endpoint=="network.center":
        return dict(contacts=rows("""SELECT e.*,u.name FROM emergency_contacts e JOIN users u
             ON u.id=e.hospital ORDER BY e.city,u.name"""),
             hospitals=rows("SELECT id,name,emergency FROM users WHERE role='hospital' AND state='approved' AND verified"))
    return {}


@bp.get("/emergency")
def emergency_page():
    role("owner")
    return render_template("emergency.html")


@bp.post("/manage/emergency")
def manage_emergency():
    import re
    role("admin")
    hospital=number("hospital")
    require(one("SELECT 1 FROM users WHERE id=? AND role='hospital' AND state='approved' AND verified",hospital))
    phone=re.sub(r"[ ()-]","",field("phone",True))
    require(re.fullmatch(r"\+?[0-9]{7,15}",phone))
    values=(hospital,field("city",True),phone,field("hours"),"verified" in request.form,
            "enabled" in request.form,g.uid)
    if field("contact_id"):
        require(sql("""UPDATE emergency_contacts SET hospital=?,city=?,phone=?,hours=?,verified=?,
            enabled=?,reviewed_by=?,updated=CURRENT_TIMESTAMP WHERE id=?""",*values,number("contact_id")).rowcount,404)
    else:
        sql("""INSERT INTO emergency_contacts(hospital,city,phone,hours,verified,enabled,reviewed_by)
               VALUES(?,?,?,?,?,?,?)""",*values)
    return save("/care#emergencyContacts")
