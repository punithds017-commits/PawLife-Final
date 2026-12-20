"""The retail range is narrower than the clinical species registry."""

# Customer-facing label -> existing registration name
ANIMALS = {
    "Dog": "Dog",
    "Cat": "Cat",
    "Cow": "Cattle",
    "Buffalo": "Buffalo",
    "Donkey": "Donkey",
    "Horse": "Horse",
    "Pig": "Pig",
    "Other domestic animals": "Other domestic animal",
}

# Demo prices in whole INR. No commercial availability is assumed.
ITEMS = {
    "Dog": [
        (
            "Reflective dog leash",
            "Walking",
            395,
            "1.5 m",
            "Reflective stitching and a padded hand loop.",
        ),
        (
            "Dog travel bowl",
            "Feeding",
            245,
            "600 ml",
            "Collapsible bowl with a clip for day trips.",
        ),
        (
            "Dog grooming mitt",
            "Grooming",
            275,
            "One pair",
            "Textured palm with an adjustable wrist strap.",
        ),
    ],
    "Cat": [
        (
            "Cat scratching pad",
            "Enrichment",
            345,
            "40 cm",
            "Double-sided corrugated cardboard with a flat base.",
        ),
        (
            "Cat litter scoop",
            "Hygiene",
            145,
            "28 cm",
            "Slotted scoop with a hanging loop.",
        ),
        (
            "Cat window mat",
            "Bedding",
            495,
            "50 x 30 cm",
            "Soft washable mat for a wide windowsill.",
        ),
    ],
    "Cow": [
        (
            "Cow grooming brush",
            "Grooming",
            425,
            "22 cm",
            "Contoured wooden handle and rounded bristles.",
        ),
        ("Cow feed pan", "Feeding", 580, "12 L", "Wide shallow pan with a rolled rim."),
        (
            "Cow stall mat",
            "Bedding",
            1890,
            "120 x 90 cm",
            "Textured rubber mat for a level stall floor.",
        ),
    ],
    "Buffalo": [
        (
            "Buffalo wash brush",
            "Grooming",
            490,
            "Long handle",
            "Detachable brush head and a textured grip.",
        ),
        (
            "Buffalo water tub",
            "Feeding",
            1150,
            "45 L",
            "Heavy-duty water container with moulded handles.",
        ),
        (
            "Buffalo feed bucket",
            "Feeding",
            680,
            "18 L",
            "Deep bucket with a reinforced rim and carry handle.",
        ),
    ],
    "Donkey": [
        (
            "Donkey headcollar",
            "Handling",
            825,
            "Adjustable",
            "Padded noseband with adjustable cheek straps. Check fit before use.",
        ),
        (
            "Donkey coat brush",
            "Grooming",
            360,
            "18 cm",
            "Oval brush with a wide hand strap.",
        ),
        (
            "Donkey feed bowl",
            "Feeding",
            515,
            "8 L",
            "Low-profile bowl with a broad base.",
        ),
    ],
    "Horse": [
        (
            "Horse lead rope",
            "Handling",
            645,
            "2.5 m",
            "Braided rope with a swivel snap.",
        ),
        (
            "Horse curry comb",
            "Grooming",
            295,
            "Medium",
            "Flexible rubber comb with a palm strap.",
        ),
        (
            "Horse saddle pad",
            "Riding",
            1450,
            "Full size",
            "Quilted pad with reinforced edges and billet loops.",
        ),
    ],
    "Pig": [
        (
            "Pig feed trough",
            "Feeding",
            950,
            "60 cm",
            "Rounded trough with mounting points.",
        ),
        (
            "Pig scratching panel",
            "Enrichment",
            775,
            "35 cm",
            "Textured panel for mounting on a pen wall.",
        ),
        (
            "Pig pen brush",
            "Hygiene",
            395,
            "30 cm",
            "Stiff floor brush for cleaning empty pens.",
        ),
    ],
    "Other domestic animals": [
        (
            "Utility feed scoop",
            "Feeding",
            180,
            "1 L",
            "Graduated scoop with a flat bottom for dry feed.",
        ),
        (
            "Washable floor mat",
            "Bedding",
            595,
            "80 x 50 cm",
            "Water-resistant backing and washable top layer.",
        ),
        (
            "Animal care organiser",
            "Storage",
            750,
            "12 L",
            "Lidded storage box with a removable grooming tray.",
        ),
    ],
}


def install(con, demo):
    # A view keeps the same restriction on search, detail, cart and recommendations.
    con.execute("""CREATE VIEW IF NOT EXISTS retail_matches AS
        SELECT x.product, s.name AS species FROM suitability x
        JOIN species s ON s.name=x.species
        WHERE s.active AND s.name IN
        ('Dog','Cat','Cattle','Buffalo','Donkey','Horse','Pig','Other domestic animal')""")
    con.execute("""CREATE VIEW IF NOT EXISTS retail_products AS
        SELECT * FROM products WHERE active AND NOT rx
        AND id IN (SELECT product FROM retail_matches)""")
    # Interleave species so the first page is varied on fresh installs.
    for index in range(max(map(len, ITEMS.values()))):
        for animal, items in ITEMS.items():
            if index >= len(items):
                continue
            name, category, price, variant, info = items[index]
            existing = con.execute(
                "SELECT id FROM products WHERE name=?", (name,)
            ).fetchone()
            if not demo:
                con.execute(
                    "UPDATE products SET active=0 WHERE name=? AND stock IS NULL",
                    (name,),
                )
            elif existing is None:
                pid = con.execute(
                    """INSERT INTO products(name, category, price, variant, info)
                    VALUES(?,?,?,?,?)""",
                    (name, category, price, variant, info),
                ).lastrowid
                con.execute(
                    "INSERT INTO suitability VALUES(?,?)", (pid, ANIMALS[animal])
                )
