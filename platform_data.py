"""Additive platform schema. Runs in the network migration transaction."""

import json
from pathlib import Path

CATALOGUE = json.loads(
    Path(__file__).with_name("catalogue.json").read_text(encoding="utf8")
)
RETAIL = {k[3:]: v for k, v in CATALOGUE.items() if not k.endswith(" Vaccines")}

GROUPS = {
    "Companion": "Dog|Cat",
    "Bird": "Parrot|Budgerigar|Cockatiel|Lovebird|Finch|Canary|Pigeon|Macaw|Cockatoo|Other bird",
    "Small mammal": "Rabbit|Hamster|Guinea pig|Gerbil|Chinchilla|Rat|Mouse|Ferret|Hedgehog|Sugar glider",
    "Aquatic": "Freshwater fish|Marine fish|Goldfish|Betta fish|Guppy|Molly|Tetra|Angelfish|Koi fish|Aquarium shrimp|Aquarium snail|Other aquatic animal",
    "Reptile": "Turtle|Tortoise|Snake|Lizard|Gecko|Iguana|Bearded dragon|Chameleon",
    "Amphibian": "Frog|Salamander|Newt|Other amphibian",
    "Equine": "Horse|Pony|Donkey",
    "Poultry": "Chicken|Duck|Goose|Turkey|Quail",
    "Farm": "Cattle|Buffalo|Goat|Sheep|Pig",
    "Other": "Exotic animal|Other domestic animal",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS demo_payments(ref TEXT PRIMARY KEY,owner INTEGER REFERENCES users,token TEXT,
 amount INTEGER NOT NULL,txn TEXT UNIQUE,state TEXT DEFAULT 'DEMO_PENDING',expires INTEGER,
 created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(owner,token));
CREATE TABLE IF NOT EXISTS demo_history(ref TEXT REFERENCES demo_payments,state TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS qr_once ON orders(qr_id);
CREATE TABLE IF NOT EXISTS coupons(code TEXT PRIMARY KEY,amount INTEGER NOT NULL CHECK(amount>0),
 minimum INTEGER NOT NULL CHECK(minimum>=amount),expires TEXT NOT NULL,active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS product_reviews(owner INTEGER REFERENCES users,product INTEGER REFERENCES products,
 rating INTEGER CHECK(rating BETWEEN 1 AND 5),review TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(owner,product));
CREATE TABLE IF NOT EXISTS recovery(id INTEGER PRIMARY KEY,account INTEGER REFERENCES users,expires INTEGER,created INTEGER,epoch INTEGER,used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS addresses(id INTEGER PRIMARY KEY,owner INTEGER REFERENCES users,phone TEXT,address TEXT,city TEXT,region TEXT,pin TEXT,preferred INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS species(name TEXT PRIMARY KEY COLLATE NOCASE, family TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS breeds(species TEXT REFERENCES species, name TEXT COLLATE NOCASE, active INTEGER DEFAULT 1, PRIMARY KEY(species,name));
CREATE TABLE IF NOT EXISTS suitability(product INTEGER REFERENCES products, species TEXT REFERENCES species, PRIMARY KEY(product,species));
CREATE TABLE IF NOT EXISTS baskets(owner INTEGER REFERENCES users, product INTEGER REFERENCES products, qty INTEGER CHECK(qty BETWEEN 1 AND 99), PRIMARY KEY(owner,product));
CREATE TABLE IF NOT EXISTS favorites(owner INTEGER REFERENCES users, product INTEGER REFERENCES products, PRIMARY KEY(owner,product));
CREATE TABLE IF NOT EXISTS order_items(purchase INTEGER REFERENCES orders, product INTEGER REFERENCES products, name TEXT, price INTEGER, qty INTEGER, PRIMARY KEY(purchase, product));
CREATE TABLE IF NOT EXISTS order_history(id INTEGER PRIMARY KEY, purchase INTEGER REFERENCES orders, state TEXT, actor INTEGER REFERENCES users, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS payment_events(event_id TEXT PRIMARY KEY, purchase INTEGER REFERENCES orders, kind TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY,name TEXT COLLATE NOCASE UNIQUE,contact TEXT);
CREATE TABLE IF NOT EXISTS supply_orders(id INTEGER PRIMARY KEY,supplier INTEGER REFERENCES suppliers,product INTEGER REFERENCES products,
 qty INTEGER CHECK(qty>0),cost INTEGER CHECK(cost>=0),author INTEGER REFERENCES users,created TEXT DEFAULT CURRENT_TIMESTAMP,received TEXT);
CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY,product INTEGER REFERENCES products,actor INTEGER REFERENCES users,
 before_qty INTEGER,after_qty INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS blood_units(id INTEGER PRIMARY KEY,hospital INTEGER REFERENCES users,unit TEXT,
 species TEXT,blood TEXT,component TEXT,collected TEXT,expires TEXT,state TEXT DEFAULT 'Quarantine',
 ticket INTEGER REFERENCES cases,UNIQUE(hospital,unit));
CREATE TABLE IF NOT EXISTS blood_activity(id INTEGER PRIMARY KEY,unit INTEGER REFERENCES blood_units,
 actor INTEGER REFERENCES users,state TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS equipment(id INTEGER PRIMARY KEY,hospital INTEGER REFERENCES users,name TEXT,serial TEXT,service_due TEXT,
 state TEXT DEFAULT 'Available',UNIQUE(hospital,serial));
CREATE TABLE IF NOT EXISTS placements(id INTEGER PRIMARY KEY,pet INTEGER REFERENCES dogs,owner INTEGER REFERENCES users,
 description TEXT,state TEXT DEFAULT 'Review',created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS placement_once ON placements(pet) WHERE state IN ('Review','Published');
CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY,placement INTEGER REFERENCES placements,
 applicant INTEGER REFERENCES users,message TEXT,state TEXT DEFAULT 'Applied',UNIQUE(placement,applicant));
CREATE TABLE IF NOT EXISTS vaccinations(id INTEGER PRIMARY KEY, pet INTEGER REFERENCES dogs, hospital INTEGER REFERENCES users, vaccine TEXT, batch TEXT, given TEXT, due TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS immunization ON vaccinations(pet,vaccine,given,batch);
CREATE TABLE IF NOT EXISTS lab_tests(id INTEGER PRIMARY KEY, ticket INTEGER REFERENCES cases, hospital INTEGER REFERENCES users,
    test TEXT, specimen TEXT, report TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, reported TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS refund_once ON orders(refund_id);
CREATE UNIQUE INDEX IF NOT EXISTS provider_order ON orders(gateway_order);
CREATE UNIQUE INDEX IF NOT EXISTS provider_payment ON orders(payment_id);
CREATE UNIQUE INDEX IF NOT EXISTS checkout_retry ON orders(user_id,token);
CREATE INDEX IF NOT EXISTS purchases ON orders(user_id,id);
CREATE INDEX IF NOT EXISTS product_species ON suitability(species,product);
"""


def migrate(c):
    for table, fields in {
        "staff": ["species TEXT"],
        "dogs": [
            f"{name} TEXT"
            for name in (
                "colour",
                "length_cm",
                "marks",
                "microchip",
                "band",
                "ear_tag",
                "emergency_contact",
                "diet",
                "deworming",
                "medication",
                "reproductive",
                "habitat",
            )
        ],
        "products": [
            "stock INTEGER",
            "active INTEGER DEFAULT 1",
            "expires TEXT",
            "brand TEXT",
            "variant TEXT",
            "batch TEXT",
        ],
        "orders": [
            "delivery INTEGER DEFAULT 0",
            "gst_paise INTEGER",
            "gst_bps INTEGER",
            "environment TEXT DEFAULT 'legacy'",
            "instrument TEXT DEFAULT 'unknown'",
            "currency TEXT DEFAULT 'INR'",
            "qr_id TEXT",
            "qr_url TEXT",
            "paid_at TEXT",
            "verified INTEGER DEFAULT 0",
            "failure TEXT",
            "updated TEXT",
            "coupon TEXT",
            "saving INTEGER DEFAULT 0",
            "refund_id TEXT",
            "token TEXT",
            "gateway_order TEXT",
            "payment_id TEXT",
            "payment_state TEXT DEFAULT 'Unverified'",
            "reserved_until TEXT",
            "phone TEXT",
            "pin TEXT",
            "region TEXT",
        ],
    }.items():
        columns = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for spec in fields:
            if spec.split()[0] not in columns:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {spec}")
    c.execute("""CREATE TRIGGER IF NOT EXISTS stock_movement AFTER UPDATE OF stock ON products
        WHEN OLD.stock IS NOT NEW.stock BEGIN
        INSERT INTO movements(product,before_qty,after_qty) VALUES(NEW.id,OLD.stock,NEW.stock);
        END""")
    first = not c.execute("SELECT 1 FROM sqlite_master WHERE name='species'").fetchone()
    for statement in SCHEMA.split(";"):
        if statement.strip():
            c.execute(statement)
    if first:
        for group, names in GROUPS.items():
            c.executemany(
                "INSERT INTO species(name,family) VALUES(?,?)",
                [(s, group) for s in names.split("|")],
            )
        c.execute("""INSERT OR IGNORE INTO species(name,family)
                     SELECT DISTINCT pet_type,'Other' FROM dogs WHERE length(trim(pet_type))>0""")
        c.execute("""INSERT INTO suitability SELECT p.id,s.name FROM products p JOIN species s
                     ON p.category LIKE s.name||' %'""")
