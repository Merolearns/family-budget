"""Tests for the family budget app: auth, isolation, money rules, import."""
import io
import re
import tempfile
from datetime import date
from pathlib import Path

import pytest

import finance
from app import create_app
from db import get_db, init_db
from seed import DEMO_EMAIL, DEMO_PASSWORD, seed_demo

TMP_ROOT = Path.home() / "workspace" / ".tmp"
TMP_ROOT.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(TMP_ROOT)


@pytest.fixture()
def app(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    conn = get_db(db_path)
    seed_demo(conn)
    conn.close()
    return create_app(db_path=db_path, testing=True)


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client):
    html = client.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={
        "csrf_token": csrf(client), "email": email, "password": password})


def demo_conn(app):
    return get_db(app.config["DB_PATH"])


def household_id(conn):
    return conn.execute("SELECT id FROM households LIMIT 1").fetchone()[0]


# -- auth -----------------------------------------------------------------

def test_login_and_logout(client):
    r = login(client)
    assert r.status_code == 302 and "/overview" in r.headers["Location"]
    assert client.get("/overview").status_code == 200
    r = client.post("/logout", data={"csrf_token": csrf(client)})
    assert client.get("/overview").status_code == 302


def test_wrong_password_rejected(client):
    login(client, password="not-the-password")
    assert client.get("/overview").status_code == 302


def test_signup_creates_household(client, app):
    r = client.post("/signup", data={
        "csrf_token": csrf(client), "name": "Test Person",
        "email": "test@example.com", "password": "password123",
        "household_name": "Test household", "invite_code": ""})
    assert r.status_code == 302
    assert client.get("/overview").status_code == 200
    conn = demo_conn(app)
    names = [r[0] for r in conn.execute("SELECT name FROM households")]
    assert "Test household" in names
    conn.close()


def test_post_without_csrf_rejected(client):
    assert client.post("/login", data={
        "email": DEMO_EMAIL, "password": DEMO_PASSWORD}).status_code == 400


# -- household isolation ----------------------------------------------------

def test_household_isolation(client, app):
    login(client)
    assert "Mortgage payment" in client.get(
        "/payments").get_data(as_text=True)
    client.post("/logout", data={"csrf_token": csrf(client)})
    client.post("/signup", data={
        "csrf_token": csrf(client), "name": "Other Person",
        "email": "other@example.com", "password": "password123",
        "household_name": "Other household", "invite_code": ""})
    body = client.get("/payments").get_data(as_text=True)
    assert "Mortgage payment" not in body
    assert "No transactions match" in body
    results = client.get("/api/search?q=Mortgage").get_json()
    assert results == []


# -- transactions -----------------------------------------------------------

def test_add_and_delete_transaction(client, app):
    login(client)
    conn = demo_conn(app)
    cat = conn.execute(
        "SELECT id FROM categories WHERE name = 'Groceries'").fetchone()[0]
    member = conn.execute(
        "SELECT id FROM members WHERE display_name = 'Amr'").fetchone()[0]
    conn.close()
    client.post("/payments/add", data={
        "csrf_token": csrf(client), "type": "expense", "amount": "33.25",
        "category_id": cat, "member_id": member, "card_id": "",
        "date": date.today().isoformat(), "note": "Test apples"})
    body = client.get("/payments?q=apples").get_data(as_text=True)
    assert "Test apples" in body and "$33.25" in body
    conn = demo_conn(app)
    tx_id = conn.execute(
        "SELECT id FROM transactions WHERE note = 'Test apples'"
    ).fetchone()[0]
    conn.close()
    client.post(f"/payments/{tx_id}/delete", data={"csrf_token": csrf(client)})
    assert "Test apples" not in client.get(
        "/payments?q=apples").get_data(as_text=True)


def _card(conn, last4):
    return conn.execute(
        "SELECT * FROM cards WHERE last4 = ?", (last4,)).fetchone()


def test_frozen_card_blocks_spending(client, app):
    login(client)
    conn = demo_conn(app)
    card = _card(conn, "4821")
    cat = conn.execute(
        "SELECT id FROM categories WHERE name = 'Shopping'").fetchone()[0]
    member = conn.execute(
        "SELECT id FROM members WHERE display_name = 'Amr'").fetchone()[0]
    conn.close()
    client.post(f"/cards/{card['id']}/toggle", data={
        "csrf_token": csrf(client), "field": "frozen"})
    client.post("/payments/add", data={
        "csrf_token": csrf(client), "type": "expense", "amount": "20",
        "category_id": cat, "member_id": member, "card_id": card["id"],
        "date": date.today().isoformat(), "note": "Frozen attempt"})
    assert "Frozen attempt" not in client.get(
        "/payments?q=Frozen").get_data(as_text=True)


def test_card_limit_enforced(client, app):
    login(client)
    conn = demo_conn(app)
    card = _card(conn, "1094")  # Yusuf's card, $300 limit
    cat = conn.execute(
        "SELECT id FROM categories WHERE name = 'Shopping'").fetchone()[0]
    member = conn.execute(
        "SELECT id FROM members WHERE display_name = 'Yusuf'").fetchone()[0]
    conn.close()
    client.post("/payments/add", data={
        "csrf_token": csrf(client), "type": "expense", "amount": "9999",
        "category_id": cat, "member_id": member, "card_id": card["id"],
        "date": date.today().isoformat(), "note": "Over limit attempt"})
    assert "Over limit attempt" not in client.get(
        "/payments?q=Over").get_data(as_text=True)


# -- budgets, goals ---------------------------------------------------------

def test_budget_progress_and_alerts(app):
    conn = demo_conn(app)
    hid = household_id(conn)
    today = date.today()
    progress = {b["category"]: b
                for b in finance.budget_progress(conn, hid, today)}
    assert "Groceries" in progress
    g = progress["Groceries"]
    assert g["limit_cents"] == 100000
    assert 0 <= g["pct"] <= 200
    # Spend past the limit and confirm the over alert fires.
    cat = conn.execute(
        "SELECT id FROM categories WHERE name = 'Dining out'").fetchone()[0]
    member = conn.execute("SELECT id FROM members LIMIT 1").fetchone()[0]
    conn.execute(
        "INSERT INTO transactions (household_id, member_id, category_id,"
        " type, amount_cents, note, date) VALUES (?, ?, ?, 'expense', ?,"
        " 'Big dinner', ?)", (hid, member, cat, 99900, today.isoformat()))
    conn.commit()
    progress = {b["category"]: b
                for b in finance.budget_progress(conn, hid, today)}
    assert progress["Dining out"]["alert"] == "over"
    conn.close()


def test_goal_contribute(client, app):
    login(client)
    conn = demo_conn(app)
    goal = conn.execute(
        "SELECT * FROM goals WHERE name = 'Emergency fund'").fetchone()
    before = goal["saved_cents"]
    conn.close()
    client.post(f"/goals/{goal['id']}/contribute", data={
        "csrf_token": csrf(client), "amount": "250"})
    conn = demo_conn(app)
    after = conn.execute("SELECT saved_cents FROM goals WHERE id = ?",
                         (goal["id"],)).fetchone()[0]
    conn.close()
    assert after == before + 25000


# -- money computations -----------------------------------------------------

def test_safe_to_spend_math(app):
    conn = demo_conn(app)
    hid = household_id(conn)
    today = date.today()
    result = finance.safe_to_spend(conn, hid, today)
    expected = (finance.balance_cents(conn, hid)
                - result["bills_before_payday_cents"]
                - result["budget_reserves_cents"])
    assert result["amount_cents"] == expected
    assert result["payday"] is not None and result["payday"] > today
    conn.close()


def test_forecast_shape(app):
    conn = demo_conn(app)
    hid = household_id(conn)
    today = date.today()
    fc = finance.balance_forecast(conn, hid, today)
    assert len(fc["labels"]) == len(fc["actual"]) == len(fc["forecast"])
    # Actuals stop at today; forecast continues to month end.
    assert fc["actual"][today.day - 1] is not None
    if today.day < len(fc["labels"]):
        assert fc["actual"][today.day] is None
        assert fc["forecast"][-1] is not None
    conn.close()


def test_monthly_series_covers_twelve_months(app):
    conn = demo_conn(app)
    series = finance.monthly_in_out(conn, household_id(conn), date.today())
    assert len(series) == 12
    # Every complete month has salary income; the current partial month
    # may not have hit a payday yet.
    assert all(s[2] > 0 for s in series[:-1])
    conn.close()


# -- CSV import ---------------------------------------------------------------

def _upload_csv(client, text):
    return client.post("/payments/import", data={
        "csrf_token": csrf(client),
        "file": (io.BytesIO(text.encode()), "statement.csv")},
        content_type="multipart/form-data")


def test_csv_import_signed_amount(client, app):
    login(client)
    csv_text = ("Date,Description,Amount\n"
                "2026-11-02,Coffee shop,-6.50\n"
                "2026-11-03,Paycheck,1200.00\n"
                "bad-row,Nope,xyz\n")
    r = _upload_csv(client, csv_text)
    assert r.status_code == 200
    conn = demo_conn(app)
    other = conn.execute(
        "SELECT id FROM categories WHERE name = 'Other'").fetchone()[0]
    conn.close()
    r = client.post("/payments/import", data={
        "csrf_token": csrf(client), "confirm": "1", "date_col": 0,
        "note_col": 1, "amount_col": 2, "debit_col": "", "credit_col": "",
        "category_id": other})
    assert r.status_code == 302
    body = client.get("/payments?q=Coffee").get_data(as_text=True)
    assert "Coffee shop" in body and "$6.50" in body
    body = client.get("/payments?q=Paycheck").get_data(as_text=True)
    assert "Paycheck" in body and "$1,200.00" in body


def test_csv_import_debit_credit(client, app):
    login(client)
    csv_text = ("Date,Memo,Debit,Credit\n"
                "11/04/2026,Groceries run,84.20,\n"
                "11/05/2026,Refund,,25.00\n")
    _upload_csv(client, csv_text)
    conn = demo_conn(app)
    groceries = conn.execute(
        "SELECT id FROM categories WHERE name = 'Groceries'").fetchone()[0]
    conn.close()
    client.post("/payments/import", data={
        "csrf_token": csrf(client), "confirm": "1", "date_col": 0,
        "note_col": 1, "amount_col": "", "debit_col": 2, "credit_col": 3,
        "category_id": groceries})
    assert "Groceries run" in client.get(
        "/payments?q=Groceries+run").get_data(as_text=True)
    assert "Refund" in client.get(
        "/payments?q=Refund").get_data(as_text=True)


# -- roles, search, export ----------------------------------------------------

def test_kid_role_is_read_only(client, app):
    login(client)
    conn = demo_conn(app)
    # Make the demo user a kid and confirm writes are blocked.
    conn.execute("UPDATE members SET role = 'kid'"
                 " WHERE display_name = 'Amr'")
    conn.commit()
    cat = conn.execute(
        "SELECT id FROM categories WHERE name = 'Other'").fetchone()[0]
    member = conn.execute(
        "SELECT id FROM members WHERE display_name = 'Amr'").fetchone()[0]
    conn.close()
    client.post("/payments/add", data={
        "csrf_token": csrf(client), "type": "expense", "amount": "5",
        "category_id": cat, "member_id": member, "card_id": "",
        "date": date.today().isoformat(), "note": "Kid attempt"})
    assert "Kid attempt" not in client.get(
        "/payments?q=Kid").get_data(as_text=True)


def test_search_api(client):
    login(client)
    results = client.get("/api/search?q=Weekly").get_json()
    assert any(r["kind"] == "transaction" for r in results)
    results = client.get("/api/search?q=Budgets").get_json()
    assert any(r["kind"] == "page" for r in results)


def test_export_csv(client):
    login(client)
    r = client.get("/export.csv")
    assert r.status_code == 200
    text = r.get_data(as_text=True)
    assert text.startswith("date,type,category,person,note,amount")
    assert "Mortgage payment" in text


def test_all_pages_render(client):
    login(client)
    for path in ("/overview", "/cards", "/payments", "/payments/import",
                 "/insights", "/budgets", "/goals", "/household",
                 "/settings"):
        assert client.get(path).status_code == 200, path
