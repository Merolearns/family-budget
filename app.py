"""Family Budget — a household money app.

Flask + SQLite. Auth with PBKDF2 password hashing, per-household data
isolation, CSRF-protected forms. Run: python app.py
"""
import csv
import io
import os
import secrets
import string
from datetime import date, datetime
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as dbmod
import finance
from seed import DEMO_EMAIL, seed_demo

DEFAULT_CATEGORIES = [
    ("Salary", "income", None, "#3ee6a8"),
    ("Other income", "income", None, "#7be0c3"),
    ("Rent", "expense", "need", "#f5b14c"),
    ("Groceries", "expense", "need", "#3ee6a8"),
    ("Utilities", "expense", "need", "#5ec8e6"),
    ("Transport", "expense", "need", "#b48fe6"),
    ("Health", "expense", "need", "#e68fb4"),
    ("Dining out", "expense", "want", "#e68f5e"),
    ("Subscriptions", "expense", "want", "#9be65e"),
    ("Shopping", "expense", "want", "#e65e7a"),
    ("Other", "expense", "want", "#9aa7a0"),
]

PAGES = [
    ("Overview", "/overview"), ("Cards", "/cards"), ("Payments", "/payments"),
    ("Insights", "/insights"), ("Budgets", "/budgets"), ("Goals", "/goals"),
    ("Household", "/household"), ("Settings", "/settings"),
]


def money(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def money_short(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    if cents >= 100000:
        return f"{sign}${cents / 100000:,.1f}k"
    return f"{sign}${cents // 100:,}"


def parse_money(text):
    """'12.50' / '$1,200' -> cents (int). Raises ValueError."""
    cleaned = str(text).strip().replace("$", "").replace(",", "")
    if not cleaned:
        raise ValueError("empty amount")
    value = float(cleaned)
    return int(round(value * 100))


def create_app(db_path=None, testing=False):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get(
        "FAMILY_BUDGET_SECRET", "dev-secret-change-me")
    app.config["DB_PATH"] = str(db_path or dbmod.DB_PATH)
    app.config["TESTING"] = testing
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["money_short"] = money_short

    dbmod.init_db(app.config["DB_PATH"])
    if not testing:
        conn = dbmod.get_db(app.config["DB_PATH"])
        seed_demo(conn)
        conn.close()

    @app.route("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.route("/favicon.ico")
    def favicon():
        return app.send_static_file("favicon.png")

    @app.errorhandler(404)
    def page_not_found(_err):
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("404.html"), 500

    # -- request plumbing -------------------------------------------------
    @app.before_request
    def load_user():
        g.conn = dbmod.get_db(app.config["DB_PATH"])
        g.user = None
        g.member = None
        uid = session.get("user_id")
        if uid:
            g.user = g.conn.execute(
                "SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            if g.user:
                g.member = g.conn.execute(
                    "SELECT * FROM members WHERE user_id = ?",
                    (uid,)).fetchone()
        if request.method == "POST":
            token = session.get("csrf_token", "")
            sent = request.form.get("csrf_token", "")
            if not token or not secrets.compare_digest(token, sent):
                abort(400, "Bad CSRF token — reload the page and retry.")

    @app.teardown_request
    def close_db(_exc):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    @app.context_processor
    def inject():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        ctx = {"csrf_token": session["csrf_token"], "user": g.user,
               "member": g.member, "today": date.today()}
        if g.member:
            hid = g.member["household_id"]
            ctx["household"] = g.conn.execute(
                "SELECT * FROM households WHERE id = ?", (hid,)).fetchone()
            ctx["sidebar_safe"] = finance.safe_to_spend(
                g.conn, hid, date.today())["amount_cents"]
            ctx["sidebar_bills"] = finance.bills_still_due(
                g.conn, hid, date.today())["total_cents"]
        return ctx

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def writer_required(view):
        """Kid-view members are read-only."""
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.member and g.member["role"] == "kid":
                flash("Kid view is read-only — ask a grown-up to make "
                      "changes.", "error")
                return redirect(request.referrer or url_for("overview"))
            return view(*args, **kwargs)
        return wrapped

    def hid():
        return g.member["household_id"]

    def members():
        return g.conn.execute(
            "SELECT * FROM members WHERE household_id = ? ORDER BY id",
            (hid(),)).fetchall()

    def categories(kind=None):
        if kind:
            return g.conn.execute(
                "SELECT * FROM categories WHERE household_id = ? AND kind = ?"
                " ORDER BY name", (hid(), kind)).fetchall()
        return g.conn.execute(
            "SELECT * FROM categories WHERE household_id = ? ORDER BY kind,"
            " name", (hid(),)).fetchall()

    def cards():
        rows = g.conn.execute(
            "SELECT c.*, m.display_name AS owner FROM cards c"
            " JOIN members m ON m.id = c.member_id"
            " WHERE c.household_id = ? ORDER BY c.id", (hid(),)).fetchall()
        out = []
        for r in rows:
            spent = finance.card_spent_cents(g.conn, r["id"], date.today())
            out.append({**dict(r), "spent_cents": spent,
                        "left_cents": r["monthly_limit_cents"] - spent})
        return out

    # -- auth -------------------------------------------------------------
    @app.route("/")
    def index():
        return redirect(url_for("overview" if g.user else "login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = g.conn.execute(
                "SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session["user_id"] = user["id"]
                return redirect(url_for("overview"))
            flash("Email or password didn't match. Try again.", "error")
        return render_template("login.html")

    @app.route("/demo", methods=["POST"])
    def demo_login():
        user = g.conn.execute(
            "SELECT * FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone()
        if not user:
            flash("Demo data isn't seeded on this install.", "error")
            return redirect(url_for("login"))
        session["user_id"] = user["id"]
        return redirect(url_for("overview"))

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            invite = request.form.get("invite_code", "").strip().upper()
            household_name = request.form.get("household_name", "").strip()
            if not name or not email or len(password) < 8:
                flash("Name, email, and a password of 8+ characters are "
                      "required.", "error")
                return render_template("signup.html")
            if g.conn.execute("SELECT 1 FROM users WHERE email = ?",
                              (email,)).fetchone():
                flash("That email already has an account — log in instead.",
                      "error")
                return render_template("signup.html")
            uid = g.conn.execute(
                "INSERT INTO users (email, name, password_hash)"
                " VALUES (?, ?, ?)",
                (email, name,
                 generate_password_hash(password, method="pbkdf2:sha256"))
            ).lastrowid
            if invite:
                house = g.conn.execute(
                    "SELECT * FROM households WHERE invite_code = ?",
                    (invite,)).fetchone()
                if not house:
                    flash("That invite code didn't match a household.",
                          "error")
                    g.conn.rollback()
                    return render_template("signup.html")
                g.conn.execute(
                    "INSERT INTO members (household_id, user_id,"
                    " display_name, role) VALUES (?, ?, ?, 'member')",
                    (house["id"], uid, name.split()[0]))
            else:
                code = "".join(secrets.choice(
                    string.ascii_uppercase + string.digits) for _ in range(8))
                house_id = g.conn.execute(
                    "INSERT INTO households (name, invite_code) VALUES (?, ?)",
                    (household_name or f"{name.split()[0]}'s household", code)
                ).lastrowid
                g.conn.execute(
                    "INSERT INTO members (household_id, user_id,"
                    " display_name, role) VALUES (?, ?, ?, 'owner')",
                    (house_id, uid, name.split()[0]))
                for cname, kind, nw, color in DEFAULT_CATEGORIES:
                    g.conn.execute(
                        "INSERT INTO categories (household_id, name, kind,"
                        " need_want, color) VALUES (?, ?, ?, ?, ?)",
                        (house_id, cname, kind, nw, color))
            g.conn.commit()
            session["user_id"] = uid
            return redirect(url_for("overview"))
        return render_template("signup.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.pop("user_id", None)
        return redirect(url_for("login"))

    # -- pages ------------------------------------------------------------
    @app.route("/overview")
    @login_required
    def overview():
        today = date.today()
        hour = datetime.now().hour
        greeting = ("morning" if hour < 12 else
                    "afternoon" if hour < 18 else "evening")
        series = finance.monthly_in_out(g.conn, hid(), today, 12)
        total_in = sum(s[2] for s in series)
        total_out = sum(s[3] for s in series)
        safe = finance.safe_to_spend(g.conn, hid(), today)
        due = finance.bills_still_due(g.conn, hid(), today)
        recent = g.conn.execute(
            "SELECT t.*, c.name AS category, c.color AS cat_color,"
            " m.display_name AS person"
            " FROM transactions t JOIN categories c ON c.id = t.category_id"
            " JOIN members m ON m.id = t.member_id"
            " WHERE t.household_id = ? ORDER BY t.date DESC, t.id DESC"
            " LIMIT 6", (hid(),)).fetchall()
        return render_template(
            "overview.html", greeting=greeting,
            balance=finance.balance_cents(g.conn, hid()),
            forecast=finance.balance_forecast(g.conn, hid(), today),
            series=series, total_in=total_in, total_out=total_out,
            kept=total_in - total_out, safe=safe, due=due,
            cards=cards(), recent=recent,
            budgets=finance.budget_progress(g.conn, hid(), today)[:3])

    @app.route("/cards")
    @login_required
    def cards_page():
        return render_template("cards.html", cards=cards())

    @app.route("/cards/<int:card_id>/toggle", methods=["POST"])
    @login_required
    @writer_required
    def card_toggle(card_id):
        field = request.form.get("field", "")
        if field not in ("frozen", "online", "abroad", "contactless"):
            abort(400)
        card = g.conn.execute(
            "SELECT * FROM cards WHERE id = ? AND household_id = ?",
            (card_id, hid())).fetchone()
        if not card:
            abort(404)
        g.conn.execute(
            f"UPDATE cards SET {field} = ? WHERE id = ?",
            (0 if card[field] else 1, card_id))
        g.conn.commit()
        flash(f"{card['label']}: {field} "
              f"{'off' if card[field] else 'on'}.", "ok")
        return redirect(url_for("cards_page"))

    @app.route("/cards/<int:card_id>/limit", methods=["POST"])
    @login_required
    @writer_required
    def card_limit(card_id):
        try:
            limit = parse_money(request.form.get("limit", ""))
            if limit < 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid monthly limit.", "error")
            return redirect(url_for("cards_page"))
        g.conn.execute(
            "UPDATE cards SET monthly_limit_cents = ?"
            " WHERE id = ? AND household_id = ?", (limit, card_id, hid()))
        g.conn.commit()
        flash("Monthly limit updated.", "ok")
        return redirect(url_for("cards_page"))

    @app.route("/payments")
    @login_required
    def payments():
        q = request.args.get("q", "").strip()
        person = request.args.get("person", "")
        category = request.args.get("category", "")
        sql = ("SELECT t.*, c.name AS category, c.color AS cat_color,"
               " m.display_name AS person, cd.last4 AS card_last4"
               " FROM transactions t JOIN categories c ON c.id = t.category_id"
               " JOIN members m ON m.id = t.member_id"
               " LEFT JOIN cards cd ON cd.id = t.card_id"
               " WHERE t.household_id = ?")
        args = [hid()]
        if q:
            sql += " AND (t.note LIKE ? OR c.name LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        if person:
            sql += " AND t.member_id = ?"
            args.append(person)
        if category:
            sql += " AND t.category_id = ?"
            args.append(category)
        sql += " ORDER BY t.date DESC, t.id DESC LIMIT 200"
        rows = g.conn.execute(sql, args).fetchall()
        return render_template(
            "payments.html", transactions=rows, members=members(),
            categories=categories(), cards=cards(),
            q=q, person=person, category=category)

    @app.route("/payments/add", methods=["POST"])
    @login_required
    @writer_required
    def add_transaction():
        try:
            amount = parse_money(request.form.get("amount", ""))
            if amount <= 0:
                raise ValueError
            when = date.fromisoformat(request.form.get("date", ""))
        except ValueError:
            flash("Enter a valid amount and date.", "error")
            return redirect(url_for("payments"))
        type_ = request.form.get("type", "expense")
        member_id = int(request.form.get("member_id", g.member["id"]))
        category_id = int(request.form.get("category_id", 0))
        card_id = request.form.get("card_id") or None
        note = request.form.get("note", "").strip()
        if card_id:
            card = g.conn.execute(
                "SELECT * FROM cards WHERE id = ? AND household_id = ?",
                (card_id, hid())).fetchone()
            if not card:
                abort(400)
            if type_ == "expense" and card["frozen"]:
                flash(f"{card['label']} is frozen — unfreeze it to spend.",
                      "error")
                return redirect(url_for("payments"))
            if type_ == "expense" and card["monthly_limit_cents"]:
                spent = finance.card_spent_cents(
                    g.conn, card["id"], date.today())
                if spent + amount > card["monthly_limit_cents"]:
                    flash(f"That would pass {card['label']}'s monthly "
                          f"limit ({money(card['monthly_limit_cents'])}).",
                          "error")
                    return redirect(url_for("payments"))
        g.conn.execute(
            "INSERT INTO transactions (household_id, member_id, card_id,"
            " category_id, type, amount_cents, note, date)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (hid(), member_id, card_id, category_id, type_, amount, note,
             when.isoformat()))
        g.conn.commit()
        flash("Transaction added.", "ok")
        return redirect(url_for("payments"))

    @app.route("/payments/<int:tx_id>/delete", methods=["POST"])
    @login_required
    @writer_required
    def delete_transaction(tx_id):
        g.conn.execute(
            "DELETE FROM transactions WHERE id = ? AND household_id = ?",
            (tx_id, hid()))
        g.conn.commit()
        flash("Transaction deleted.", "ok")
        return redirect(url_for("payments"))

    # -- CSV import -------------------------------------------------------
    def _parse_date(text):
        text = str(text).strip()
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d",
                    "%b %d, %Y", "%d %b %Y", "%m-%d-%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    @app.route("/payments/import", methods=["GET", "POST"])
    @login_required
    @writer_required
    def import_csv():
        if request.method == "POST" and "file" in request.files:
            f = request.files["file"]
            raw = f.read().decode("utf-8-sig", errors="replace")
            reader = csv.reader(io.StringIO(raw))
            rows = [r for r in reader if any(c.strip() for c in r)]
            if len(rows) < 2:
                flash("That CSV looks empty.", "error")
                return redirect(url_for("import_csv"))
            headers = [h.strip() for h in rows[0]]
            token = secrets.token_hex(8)
            tmp = Path(app.instance_path) / f"import-{token}.csv"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(raw)
            session["import_token"] = token
            session["import_headers"] = headers
            guess = {}
            lowered = [h.lower() for h in headers]
            for key, words in [("date", ["date"]), ("note", ["desc", "note",
                               "memo", "payee", "name"]),
                               ("amount", ["amount", "value"]),
                               ("debit", ["debit", "withdraw", "out"]),
                               ("credit", ["credit", "deposit", "in"])]:
                for i, h in enumerate(lowered):
                    if any(w in h for w in words):
                        guess[key] = i
                        break
            return render_template(
                "import.html", stage="map", headers=headers,
                preview=rows[1:6], guess=guess, categories=categories())
        if request.method == "POST" and request.form.get("confirm"):
            token = session.pop("import_token", "")
            tmp = Path(app.instance_path) / f"import-{token}.csv"
            if not tmp.exists():
                flash("Upload expired — pick the file again.", "error")
                return redirect(url_for("import_csv"))
            rows = list(csv.reader(io.StringIO(tmp.read_text())))
            tmp.unlink()
            date_i = int(request.form["date_col"])
            note_i = int(request.form["note_col"])
            amount_i = request.form.get("amount_col", "")
            debit_i = request.form.get("debit_col", "")
            credit_i = request.form.get("credit_col", "")
            category_id = int(request.form["category_id"])
            other_id = g.conn.execute(
                "SELECT id FROM categories WHERE household_id = ?"
                " AND name = 'Other'", (hid(),)).fetchone()[0]
            imported = skipped = 0
            for row in rows[1:]:
                try:
                    when = _parse_date(row[date_i])
                    if when is None:
                        raise ValueError
                    if amount_i != "":
                        cents = parse_money(row[int(amount_i)])
                        type_ = "income" if cents >= 0 else "expense"
                        cents = abs(cents)
                    else:
                        debit = parse_money(row[int(debit_i)]) \
                            if debit_i != "" and row[int(debit_i)].strip() \
                            else 0
                        credit = parse_money(row[int(credit_i)]) \
                            if credit_i != "" and row[int(credit_i)].strip() \
                            else 0
                        if credit:
                            type_, cents = "income", credit
                        elif debit:
                            type_, cents = "expense", debit
                        else:
                            raise ValueError
                    if cents <= 0:
                        raise ValueError
                except (ValueError, IndexError):
                    skipped += 1
                    continue
                cat_id = category_id if type_ == "expense" else g.conn.execute(
                    "SELECT id FROM categories WHERE household_id = ?"
                    " AND kind = 'income' ORDER BY id LIMIT 1",
                    (hid(),)).fetchone()[0]
                g.conn.execute(
                    "INSERT INTO transactions (household_id, member_id,"
                    " category_id, type, amount_cents, note, date)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (hid(), g.member["id"], cat_id or other_id, type_, cents,
                     row[note_i].strip()[:120], when.isoformat()))
                imported += 1
            g.conn.commit()
            flash(f"Imported {imported} transactions"
                  + (f", skipped {skipped} unreadable rows." if skipped
                     else "."), "ok")
            return redirect(url_for("payments"))
        return render_template("import.html", stage="upload")

    @app.route("/insights")
    @login_required
    def insights():
        today = date.today()
        return render_template(
            "insights.html",
            summary=finance.insights_summary(g.conn, hid(), today),
            by_category=finance.spending_by_category(g.conn, hid(), today),
            split=finance.needs_vs_wants(g.conn, hid(), today),
            who=finance.who_spent(g.conn, hid(), today))

    @app.route("/budgets")
    @login_required
    def budgets():
        today = date.today()
        bills = g.conn.execute(
            "SELECT * FROM recurring WHERE household_id = ? AND kind = 'bill'"
            " AND active = 1 ORDER BY due_day", (hid(),)).fetchall()
        return render_template(
            "budgets.html",
            budgets=finance.budget_progress(g.conn, hid(), today),
            categories=categories("expense"), bills=bills)

    @app.route("/budgets/set", methods=["POST"])
    @login_required
    @writer_required
    def set_budget():
        try:
            limit = parse_money(request.form.get("limit", ""))
            if limit <= 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid budget limit.", "error")
            return redirect(url_for("budgets"))
        g.conn.execute(
            "INSERT INTO budgets (household_id, category_id,"
            " monthly_limit_cents) VALUES (?, ?, ?)"
            " ON CONFLICT (household_id, category_id)"
            " DO UPDATE SET monthly_limit_cents = excluded.monthly_limit_cents",
            (hid(), int(request.form["category_id"]), limit))
        g.conn.commit()
        flash("Budget saved.", "ok")
        return redirect(url_for("budgets"))

    @app.route("/budgets/bills/add", methods=["POST"])
    @login_required
    @writer_required
    def add_bill():
        try:
            amount = parse_money(request.form.get("amount", ""))
            due_day = int(request.form.get("due_day", ""))
            if amount <= 0 or not 1 <= due_day <= 31:
                raise ValueError
        except ValueError:
            flash("Enter a valid bill amount and due day (1–31).", "error")
            return redirect(url_for("budgets"))
        g.conn.execute(
            "INSERT INTO recurring (household_id, name, kind, amount_cents,"
            " due_day) VALUES (?, ?, 'bill', ?, ?)",
            (hid(), request.form.get("name", "").strip() or "Bill",
             amount, due_day))
        g.conn.commit()
        flash("Bill added — safe-to-spend updated.", "ok")
        return redirect(url_for("budgets"))

    @app.route("/goals")
    @login_required
    def goals():
        rows = g.conn.execute(
            "SELECT * FROM goals WHERE household_id = ? ORDER BY id",
            (hid(),)).fetchall()
        out = []
        for r in rows:
            pct = min(100, round(100 * r["saved_cents"] / r["target_cents"]))
            out.append({**dict(r), "pct": pct,
                        "left_cents": r["target_cents"] - r["saved_cents"]})
        return render_template("goals.html", goals=out)

    @app.route("/goals/add", methods=["POST"])
    @login_required
    @writer_required
    def add_goal():
        try:
            target = parse_money(request.form.get("target", ""))
            if target <= 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid goal target.", "error")
            return redirect(url_for("goals"))
        g.conn.execute(
            "INSERT INTO goals (household_id, name, target_cents,"
            " target_date, icon) VALUES (?, ?, ?, ?, ?)",
            (hid(), request.form.get("name", "").strip() or "Goal", target,
             request.form.get("target_date") or None,
             request.form.get("icon", "🎯")[:4]))
        g.conn.commit()
        flash("Goal created.", "ok")
        return redirect(url_for("goals"))

    @app.route("/goals/<int:goal_id>/contribute", methods=["POST"])
    @login_required
    @writer_required
    def contribute_goal(goal_id):
        try:
            amount = parse_money(request.form.get("amount", ""))
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid amount.", "error")
            return redirect(url_for("goals"))
        g.conn.execute(
            "UPDATE goals SET saved_cents = saved_cents + ?"
            " WHERE id = ? AND household_id = ?", (amount, goal_id, hid()))
        g.conn.commit()
        flash("Added to goal. Nice.", "ok")
        return redirect(url_for("goals"))

    @app.route("/household")
    @login_required
    def household():
        return render_template("household.html", members=members())

    @app.route("/household/role", methods=["POST"])
    @login_required
    def set_role():
        if g.member["role"] != "owner":
            flash("Only the household owner can change roles.", "error")
            return redirect(url_for("household"))
        role = request.form.get("role", "")
        if role not in ("owner", "member", "kid"):
            abort(400)
        g.conn.execute(
            "UPDATE members SET role = ? WHERE id = ? AND household_id = ?",
            (role, int(request.form["member_id"]), hid()))
        g.conn.commit()
        flash("Role updated.", "ok")
        return redirect(url_for("household"))

    @app.route("/settings")
    @login_required
    def settings():
        return render_template("settings.html")

    @app.route("/settings/name", methods=["POST"])
    @login_required
    def settings_name():
        name = request.form.get("name", "").strip()
        if name:
            g.conn.execute("UPDATE users SET name = ? WHERE id = ?",
                           (name, g.user["id"]))
            g.conn.commit()
            flash("Name updated.", "ok")
        return redirect(url_for("settings"))

    @app.route("/export.csv")
    @login_required
    def export_csv():
        rows = g.conn.execute(
            "SELECT t.date, t.type, c.name, m.display_name, t.note,"
            " t.amount_cents FROM transactions t"
            " JOIN categories c ON c.id = t.category_id"
            " JOIN members m ON m.id = t.member_id"
            " WHERE t.household_id = ? ORDER BY t.date, t.id",
            (hid(),)).fetchall()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["date", "type", "category", "person", "note", "amount"])
        for r in rows:
            w.writerow([r[0], r[1], r[2], r[3], r[4],
                        f"{r[5] / 100:.2f}"])
        return app.response_class(
            buf.getvalue(), mimetype="text/csv",
            headers={"Content-Disposition":
                     "attachment; filename=family-budget-statement.csv"})

    @app.route("/api/search")
    @login_required
    def api_search():
        q = request.args.get("q", "").strip()
        results = []
        if q:
            for name, path in PAGES:
                if q.lower() in name.lower():
                    results.append({"kind": "page", "title": name,
                                    "sub": "Go to page", "url": path})
            rows = g.conn.execute(
                "SELECT t.id, t.note, t.amount_cents, t.type, t.date,"
                " c.name AS category FROM transactions t"
                " JOIN categories c ON c.id = t.category_id"
                " WHERE t.household_id = ? AND (t.note LIKE ?"
                " OR c.name LIKE ?) ORDER BY t.date DESC LIMIT 8",
                (hid(), f"%{q}%", f"%{q}%")).fetchall()
            for r in rows:
                results.append({
                    "kind": "transaction",
                    "title": r["note"] or r["category"],
                    "sub": f"{r['category']} · {r['date']} · "
                           f"{money(r['amount_cents'])}",
                    "url": f"/payments?q={q}"})
        return jsonify(results)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5005, debug=False)
