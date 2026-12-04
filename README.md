# Family Budget

A household budgeting web app that makes shared money feel human: one joint
balance, per-person cards with controls that actually work, budgets with
near-limit alerts, savings goals, and a safe-to-spend figure computed from
your real bills and paydays — not typed in.

Built with Flask + SQLite. Multi-user from the start: sign up, create a
household, invite family with a code, and give kids a read-only view.

**Live demo:** https://family-budget.40.160.149.104.nip.io — click
**Try the demo household** to explore the seeded household, no sign-up needed.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5005 and click **Try the demo household** — no
sign-up needed. The demo seeds itself on first run (a fictional household
with a year of realistic transactions). To start fresh, delete
`family_budget.db` and restart.

## What's inside

- **Overview** — greeting with payday context ("paid in 12 days, 2 bills go
  out before then"), joint balance with count-up animation, a
  balance-vs-forecast chart (actuals to today, forecast to month end with
  payday and bill markers), and 12 months of money in/out as paired bars
  with In / Out / Kept totals.
- **Cards** — gradient bank cards with spent/left this month and working
  controls: freeze blocks new spending, monthly limits are enforced when
  you add a transaction, online/abroad/contactless toggles persist.
- **Payments** — the full transaction list with search and person/category
  filters, add-transaction form, CSV bank-statement import (upload, map
  columns, import — signed amounts or debit/credit columns), and a CSV
  statement export.
- **Insights** — average in/out per month, kept %, best month (with
  sparklines), spending by category against last month, needs-vs-wants
  donut, and who-spent-it per person.
- **Budgets** — per-category monthly limits with progress bars and
  near-limit/over-budget alerts, plus recurring bills that feed the
  safe-to-spend calculation.
- **Goals** — savings goals with target dates and progress bars; add money
  with one tap.
- **Household** — members and roles (owner / member / kid view), invite
  code for family to join.
- **Search palette** — Ctrl+K jumps to any transaction or page.
- Light and dark themes, fully responsive down to phone width.

## How safe-to-spend works

Safe-to-spend = current balance − bills due before the next payday −
unspent budget reserves. Spending inside a budget leaves it unchanged
(balance and reserve fall together); spending outside any budget reduces
it. Paydays and bills come from your recurring entries, so the number is
always computed from real commitments.

## The demo household

The seeded demo ("The Mahmoud household") is fictional data created by
`seed.py`: two salaries, a mortgage, childcare, weekly groceries, three
cards, five budgets, and three savings goals across 12 months. It exists
so the app demos beautifully on first run; delete the database to start
with your own household.

## Tests

```bash
python -m pytest tests/ -q
```

The suite covers auth, household isolation, transaction CRUD, card
freeze/limit enforcement, budget alerts, goal contributions, CSV import
(both amount styles), safe-to-spend math, and the forecast shape.

## Stack

Flask + SQLite (integer cents everywhere — no float drift), Chart.js for
charts (served locally), PBKDF2 password hashing, session auth with CSRF
protection on every form.
