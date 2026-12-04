"""SQLite storage for the family budget app.

Money is stored as integer cents everywhere to avoid float drift.
"""
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get(
    "FAMILY_BUDGET_DB", Path(__file__).with_name("family_budget.db")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS households (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    invite_code TEXT NOT NULL UNIQUE,
    opening_balance_cents INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    user_id INTEGER REFERENCES users(id),
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    UNIQUE (household_id, user_id)
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
    need_want TEXT CHECK (need_want IN ('need', 'want')),
    color TEXT NOT NULL DEFAULT '#3ee6a8',
    UNIQUE (household_id, name)
);

CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    label TEXT NOT NULL,
    last4 TEXT NOT NULL,
    frozen INTEGER NOT NULL DEFAULT 0,
    online INTEGER NOT NULL DEFAULT 1,
    abroad INTEGER NOT NULL DEFAULT 0,
    contactless INTEGER NOT NULL DEFAULT 1,
    monthly_limit_cents INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    card_id INTEGER REFERENCES cards(id),
    category_id INTEGER NOT NULL REFERENCES categories(id),
    type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    note TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    category_id INTEGER NOT NULL REFERENCES categories(id),
    monthly_limit_cents INTEGER NOT NULL CHECK (monthly_limit_cents > 0),
    UNIQUE (household_id, category_id)
);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    name TEXT NOT NULL,
    target_cents INTEGER NOT NULL CHECK (target_cents > 0),
    saved_cents INTEGER NOT NULL DEFAULT 0,
    target_date TEXT,
    icon TEXT NOT NULL DEFAULT '🎯',
    color TEXT NOT NULL DEFAULT '#3ee6a8'
);

CREATE TABLE IF NOT EXISTS recurring (
    id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('bill', 'income')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    category_id INTEGER REFERENCES categories(id),
    active INTEGER NOT NULL DEFAULT 1
);
"""


def get_db(path=None):
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path=None):
    conn = get_db(path)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
