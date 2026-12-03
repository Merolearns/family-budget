"""Seed a realistic demo household so the app demos beautifully on first run.

Everything here is fictional demo data. Seeding only happens when the
database has no users yet, so real signups are never overwritten.
"""
import calendar
import random
from datetime import date

from werkzeug.security import generate_password_hash

DEMO_EMAIL = "amr@demo.familybudget.app"
DEMO_PASSWORD = "demo1234"

CATEGORIES = [
    # name, kind, need_want, color
    ("Salary", "income", None, "#3ee6a8"),
    ("Freelance", "income", None, "#7be0c3"),
    ("Rent", "expense", "need", "#f5b14c"),
    ("Groceries", "expense", "need", "#3ee6a8"),
    ("Utilities", "expense", "need", "#5ec8e6"),
    ("Insurance", "expense", "need", "#8fa3e6"),
    ("Transport", "expense", "need", "#b48fe6"),
    ("Health", "expense", "need", "#e68fb4"),
    ("Kids & school", "expense", "need", "#e6d48f"),
    ("Dining out", "expense", "want", "#e68f5e"),
    ("Subscriptions", "expense", "want", "#9be65e"),
    ("Shopping", "expense", "want", "#e65e7a"),
    ("Travel", "expense", "want", "#5ee6d4"),
    ("Other", "expense", "want", "#9aa7a0"),
]


def _d(year, month, day):
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last)).isoformat()


def _months_back(today, count):
    """Yield (year, month) for the last `count` months, oldest first."""
    y, m = today.year, today.month
    out = []
    for _ in range(count):
        out.append((y, m))
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return list(reversed(out))


def seed_demo(conn):
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        return False

    rng = random.Random(42)
    today = date.today()
    pw = generate_password_hash(DEMO_PASSWORD, method="pbkdf2:sha256")

    cur = conn.execute(
        "INSERT INTO households (name, invite_code, opening_balance_cents)"
        " VALUES (?, ?, ?)",
        ("The Mahmoud household", "MAHMOUD-DEMO", 290000))
    hid = cur.lastrowid

    def add_user(email, name):
        return conn.execute(
            "INSERT INTO users (email, name, password_hash) VALUES (?, ?, ?)",
            (email, name, pw)).lastrowid

    def add_member(user_id, name, role):
        return conn.execute(
            "INSERT INTO members (household_id, user_id, display_name, role)"
            " VALUES (?, ?, ?, ?)", (hid, user_id, name, role)).lastrowid

    amr = add_member(add_user(DEMO_EMAIL, "Amr Mahmoud"), "Amr", "owner")
    sara = add_member(add_user("sara@demo.familybudget.app", "Sara Mahmoud"),
                      "Sara", "member")
    yusuf = add_member(None, "Yusuf", "kid")

    cat = {}
    for name, kind, nw, color in CATEGORIES:
        cat[name] = conn.execute(
            "INSERT INTO categories (household_id, name, kind, need_want, color)"
            " VALUES (?, ?, ?, ?, ?)", (hid, name, kind, nw, color)).lastrowid

    def add_card(member, label, last4, limit, online=1, abroad=0, contactless=1):
        return conn.execute(
            "INSERT INTO cards (household_id, member_id, label, last4, online,"
            " abroad, contactless, monthly_limit_cents)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (hid, member, label, last4, online, abroad, contactless,
             limit)).lastrowid

    card_amr = add_card(amr, "Amr · Everyday", "4821", 400000, abroad=1)
    card_sara = add_card(sara, "Sara · Everyday", "7730", 250000)
    card_yusuf = add_card(yusuf, "Yusuf · Pocket money", "1094", 30000,
                          online=0)

    def tx(member, card, category, type_, dollars, when, note=""):
        conn.execute(
            "INSERT INTO transactions (household_id, member_id, card_id,"
            " category_id, type, amount_cents, note, date)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (hid, member, card, cat[category], type_,
             int(round(dollars * 100)), note, when))

    months = _months_back(today, 12)
    for i, (y, m) in enumerate(months):
        is_current = (y, m) == (today.year, today.month)
        last_day = today.day if is_current else calendar.monthrange(y, m)[1]

        def ok(day):
            return day <= last_day

        # Income
        if ok(15):
            tx(sara, None, "Salary", "income", 3400, _d(y, m, 15),
               "Sara — monthly salary")
        if ok(28):
            tx(amr, None, "Salary", "income", 5900, _d(y, m, 28),
               "Amr — monthly salary")
        if i % 3 == 1 and ok(20):
            tx(amr, None, "Freelance", "income", rng.choice([450, 620, 780]),
               _d(y, m, 20), "Freelance dashboard project")

        # Fixed bills
        if ok(1):
            tx(amr, None, "Rent", "expense", 3150, _d(y, m, 1),
               "Mortgage payment")
        if ok(8):
            tx(amr, card_amr, "Subscriptions", "expense", 45, _d(y, m, 8),
               "Gym membership")
        if ok(12):
            tx(amr, None, "Utilities", "expense",
               rng.randint(118, 192), _d(y, m, 12), "Electric bill")
        if ok(18):
            tx(amr, None, "Utilities", "expense", 79, _d(y, m, 18),
               "Internet")
        if ok(20):
            tx(amr, None, "Transport", "expense", 520, _d(y, m, 20),
               "Car payment")
        if ok(22):
            tx(sara, None, "Utilities", "expense", 95, _d(y, m, 22),
               "Family phone plan")
        if ok(25):
            tx(amr, None, "Insurance", "expense", 240, _d(y, m, 25),
               "Car + home insurance")

        # Groceries — weekly shops, mostly Sara
        for day in (3, 10, 17, 24):
            if ok(day):
                tx(sara, card_sara, "Groceries", "expense",
                   rng.randint(165, 315), _d(y, m, day),
                   rng.choice(["Weekly shop", "Groceries — market",
                               "Groceries — big shop"]))
        # Transport
        for day in (5, 14, 23):
            if ok(day):
                tx(amr, card_amr, "Transport", "expense",
                   rng.randint(52, 84), _d(y, m, day), "Fuel")
        if ok(2):
            tx(sara, card_sara, "Transport", "expense", 80, _d(y, m, 2),
               "Transit pass")
        # Dining out
        for _ in range(rng.randint(2, 4)):
            day = rng.randint(2, 27)
            if ok(day):
                who = rng.choice([(amr, card_amr), (sara, card_sara)])
                tx(who[0], who[1], "Dining out", "expense",
                   rng.randint(34, 96), _d(y, m, day),
                   rng.choice(["Family dinner", "Coffee + brunch",
                               "Pizza night", "Sushi takeaway"]))
        # Subscriptions
        if ok(6):
            tx(amr, card_amr, "Subscriptions", "expense", 15.99, _d(y, m, 6),
               "Streaming")
        if ok(9):
            tx(sara, card_sara, "Subscriptions", "expense", 11.99,
               _d(y, m, 9), "Music")
        # Health
        if ok(16):
            tx(sara, card_sara, "Health", "expense", rng.randint(24, 58),
               _d(y, m, 16), "Pharmacy")
        if i == 4 and ok(19):
            tx(amr, card_amr, "Health", "expense", 180, _d(y, m, 19),
               "Dentist — checkup")
        # Kids & school — childcare is the big one
        if ok(11):
            tx(sara, None, "Kids & school", "expense", 850,
               _d(y, m, 11), "Childcare")
        if ok(13):
            tx(yusuf, card_yusuf, "Kids & school", "expense",
               rng.randint(8, 24), _d(y, m, 13), "Snacks + bus fare")
        if ok(19):
            tx(sara, card_sara, "Kids & school", "expense",
               rng.randint(40, 110), _d(y, m, 19),
               rng.choice(["School supplies", "Football club fees",
                           "Books + stationery"]))
        # Shopping
        for _ in range(rng.randint(1, 3)):
            day = rng.randint(2, 27)
            if ok(day):
                who = rng.choice([(amr, card_amr), (sara, card_sara)])
                tx(who[0], who[1], "Shopping", "expense",
                   rng.randint(38, 176), _d(y, m, day),
                   rng.choice(["Clothes", "Home bits", "Gift",
                               "Kitchen upgrade"]))
        # Travel — two trips in the year
        if i == 5 and ok(21):
            tx(amr, card_amr, "Travel", "expense", 340, _d(y, m, 21),
               "Weekend in San Diego")
        if i == 9 and ok(21):
            tx(amr, card_amr, "Travel", "expense", 620, _d(y, m, 21),
               "Flights — family trip deposit")

    # Budgets
    for name, limit in [("Groceries", 100000), ("Dining out", 30000),
                        ("Transport", 90000), ("Shopping", 25000),
                        ("Subscriptions", 12000)]:
        conn.execute(
            "INSERT INTO budgets (household_id, category_id,"
            " monthly_limit_cents) VALUES (?, ?, ?)", (hid, cat[name], limit))

    # Goals
    goals = [
        ("Emergency fund", 1000000, 640000, "2027-06-01", "🛟"),
        ("Family trip to Istanbul", 450000, 185000, "2027-03-15", "✈️"),
        ("New laptop", 160000, 160000, "2026-11-30", "💻"),
    ]
    for name, target, saved, when, icon in goals:
        conn.execute(
            "INSERT INTO goals (household_id, name, target_cents, saved_cents,"
            " target_date, icon) VALUES (?, ?, ?, ?, ?, ?)",
            (hid, name, target, saved, when, icon))

    # Recurring bills + income (drives safe-to-spend + forecast)
    recurring = [
        ("Mortgage payment", "bill", 315000, 1, "Rent"),
        ("Gym membership", "bill", 4500, 8, "Subscriptions"),
        ("Electric bill", "bill", 15000, 12, "Utilities"),
        ("Internet", "bill", 7900, 18, "Utilities"),
        ("Car payment", "bill", 52000, 20, "Transport"),
        ("Family phone plan", "bill", 9500, 22, "Utilities"),
        ("Car + home insurance", "bill", 24000, 25, "Insurance"),
        ("Sara — salary", "income", 340000, 15, "Salary"),
        ("Amr — salary", "income", 590000, 28, "Salary"),
    ]
    for name, kind, amount, day, category in recurring:
        conn.execute(
            "INSERT INTO recurring (household_id, name, kind, amount_cents,"
            " due_day, category_id) VALUES (?, ?, ?, ?, ?, ?)",
            (hid, name, kind, amount, day, cat[category]))

    conn.commit()
    return True


if __name__ == "__main__":
    from db import get_db, init_db
    init_db()
    conn = get_db()
    print("seeded" if seed_demo(conn) else "already has users — skipped")
    conn.close()
