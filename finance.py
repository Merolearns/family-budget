"""Money computations for the family budget app.

All amounts are integer cents. Every function takes a sqlite connection
and a household id; `today` is injectable so tests can pin the date.
"""
import calendar
from datetime import date, timedelta


def _month_key(d):
    return d.strftime("%Y-%m")


def _month_start(d):
    return d.replace(day=1)


def _month_end(d):
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def _add_months(d, n):
    y, m = d.year, d.month + n
    while m > 12:
        m -= 12
        y += 1
    while m < 1:
        m += 12
        y -= 1
    return date(y, m, 1)


def balance_cents(conn, household_id):
    row = conn.execute(
        "SELECT opening_balance_cents FROM households WHERE id = ?",
        (household_id,)).fetchone()
    opening = row[0] if row else 0
    net = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN type = 'income' THEN amount_cents"
        " ELSE -amount_cents END), 0) FROM transactions"
        " WHERE household_id = ?", (household_id,)).fetchone()[0]
    return opening + net


def monthly_in_out(conn, household_id, today, months=12):
    """[(label, in_cents, out_cents)] for the last `months` months."""
    rows = conn.execute(
        "SELECT strftime('%Y-%m', date) AS ym,"
        " SUM(CASE WHEN type = 'income' THEN amount_cents ELSE 0 END),"
        " SUM(CASE WHEN type = 'expense' THEN amount_cents ELSE 0 END)"
        " FROM transactions WHERE household_id = ? GROUP BY ym",
        (household_id,)).fetchall()
    by_month = {r[0]: (r[1], r[2]) for r in rows}
    out = []
    first = _add_months(_month_start(today), -(months - 1))
    for i in range(months):
        d = _add_months(first, i)
        key = _month_key(d)
        inc, exp = by_month.get(key, (0, 0))
        out.append((d.strftime("%b"), key, inc or 0, exp or 0))
    return out


def _recurring(conn, household_id, kind):
    return conn.execute(
        "SELECT name, amount_cents, due_day FROM recurring"
        " WHERE household_id = ? AND kind = ? AND active = 1"
        " ORDER BY due_day", (household_id, kind)).fetchall()


def next_payday(conn, household_id, today):
    """Next recurring-income date strictly after today, or None."""
    incomes = _recurring(conn, household_id, "income")
    if not incomes:
        return None
    candidates = []
    for _name, _amount, due_day in incomes:
        for base in (_month_start(today), _add_months(_month_start(today), 1)):
            d = base.replace(
                day=min(due_day, calendar.monthrange(base.year, base.month)[1]))
            if d > today:
                candidates.append(d)
    return min(candidates) if candidates else None


def bills_due_between(conn, household_id, start_exclusive, end_inclusive):
    """Recurring bills due in (start, end]. Returns (total_cents, [rows])."""
    bills = _recurring(conn, household_id, "bill")
    due = []
    cursor = _month_start(start_exclusive)
    while cursor <= end_inclusive:
        for name, amount, due_day in bills:
            d = cursor.replace(
                day=min(due_day,
                        calendar.monthrange(cursor.year, cursor.month)[1]))
            if start_exclusive < d <= end_inclusive:
                due.append((name, amount, d))
        cursor = _add_months(cursor, 1)
    return sum(a for _n, a, _d in due), due


def safe_to_spend(conn, household_id, today):
    """Balance minus bills before payday minus unspent budget reserves.

    Spending inside a budget leaves this unchanged (balance and reserve
    fall together); spending outside any budget reduces it.
    """
    payday = next_payday(conn, household_id, today)
    horizon = payday or _month_end(today)
    bills_total, bills = bills_due_between(conn, household_id, today, horizon)
    reserves = sum(max(0, b["left_cents"])
                   for b in budget_progress(conn, household_id, today))
    return {
        "amount_cents": balance_cents(conn, household_id) - bills_total
        - reserves,
        "payday": payday,
        "bills_before_payday": bills,
        "bills_before_payday_cents": bills_total,
        "budget_reserves_cents": reserves,
    }


def bills_still_due(conn, household_id, today):
    total, bills = bills_due_between(conn, household_id, today,
                                     _month_end(today))
    return {"total_cents": total, "bills": bills}


def balance_forecast(conn, household_id, today):
    """Daily balance for the current month: actual to today, then forecast.

    Forecast applies recurring bills/income on their due days after today.
    Returns dict with labels, actual (None after today), forecast
    (None before today), and marker lists for paydays and bills.
    """
    start, end = _month_start(today), _month_end(today)
    # Balance at the start of the month.
    opening = conn.execute(
        "SELECT opening_balance_cents FROM households WHERE id = ?",
        (household_id,)).fetchone()[0]
    before = conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN type = 'income' THEN amount_cents"
        " ELSE -amount_cents END), 0) FROM transactions"
        " WHERE household_id = ? AND date < ?",
        (household_id, start.isoformat())).fetchone()[0]
    running = opening + before

    daily = {}
    for r in conn.execute(
            "SELECT date, SUM(CASE WHEN type = 'income' THEN amount_cents"
            " ELSE -amount_cents END) FROM transactions"
            " WHERE household_id = ? AND date >= ? AND date <= ?"
            " GROUP BY date",
            (household_id, start.isoformat(), end.isoformat())):
        daily[r[0]] = r[1]

    bills = _recurring(conn, household_id, "bill")
    incomes = _recurring(conn, household_id, "income")

    labels, actual, forecast = [], [], []
    payday_marks, bill_marks = [], []
    d = start
    while d <= end:
        labels.append(d.day)
        if d <= today:
            running += daily.get(d.isoformat(), 0)
            actual.append(running)
            forecast.append(running if d == today else None)
        else:
            for name, amount, due_day in incomes:
                if d.day == min(due_day, end.day):
                    running += amount
                    payday_marks.append({"day": d.day, "label": name})
            for name, amount, due_day in bills:
                if d.day == min(due_day, end.day):
                    running -= amount
                    bill_marks.append({"day": d.day, "label": name})
            actual.append(None)
            forecast.append(running)
        d += timedelta(days=1)
    return {"labels": labels, "actual": actual, "forecast": forecast,
            "paydays": payday_marks, "bills": bill_marks}


def card_spent_cents(conn, card_id, today):
    return conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM transactions"
        " WHERE card_id = ? AND type = 'expense'"
        " AND strftime('%Y-%m', date) = ?",
        (card_id, _month_key(today))).fetchone()[0]


def budget_progress(conn, household_id, today):
    rows = conn.execute(
        "SELECT b.id, c.name, c.color, b.monthly_limit_cents,"
        " COALESCE((SELECT SUM(t.amount_cents) FROM transactions t"
        "  WHERE t.category_id = c.id AND t.type = 'expense'"
        "  AND strftime('%Y-%m', t.date) = ?), 0)"
        " FROM budgets b JOIN categories c ON c.id = b.category_id"
        " WHERE b.household_id = ? ORDER BY c.name",
        (_month_key(today), household_id)).fetchall()
    out = []
    for bid, name, color, limit, spent in rows:
        pct = round(100 * spent / limit) if limit else 0
        out.append({"id": bid, "category": name, "color": color,
                    "limit_cents": limit, "spent_cents": spent,
                    "left_cents": limit - spent, "pct": pct,
                    "alert": "over" if pct >= 100 else
                             ("near" if pct >= 80 else None)})
    return out


def spending_by_category(conn, household_id, today):
    cur, prev = _month_key(today), _month_key(_add_months(today, -1))
    rows = conn.execute(
        "SELECT c.name, c.color, c.need_want,"
        " COALESCE(SUM(CASE WHEN strftime('%Y-%m', t.date) = ?"
        "   THEN t.amount_cents END), 0),"
        " COALESCE(SUM(CASE WHEN strftime('%Y-%m', t.date) = ?"
        "   THEN t.amount_cents END), 0)"
        " FROM categories c LEFT JOIN transactions t"
        "   ON t.category_id = c.id AND t.type = 'expense'"
        " WHERE c.household_id = ? AND c.kind = 'expense'"
        " GROUP BY c.id ORDER BY 4 DESC",
        (cur, prev, household_id)).fetchall()
    return [{"name": r[0], "color": r[1], "need_want": r[2],
             "current_cents": r[3], "prior_cents": r[4]}
            for r in rows if r[3] or r[4]]


def needs_vs_wants(conn, household_id, today):
    rows = conn.execute(
        "SELECT COALESCE(c.need_want, 'want'), SUM(t.amount_cents)"
        " FROM transactions t JOIN categories c ON c.id = t.category_id"
        " WHERE t.household_id = ? AND t.type = 'expense'"
        " AND strftime('%Y-%m', t.date) = ? GROUP BY 1",
        (household_id, _month_key(today))).fetchall()
    split = {"need": 0, "want": 0}
    for nw, total in rows:
        split[nw] = total or 0
    total = split["need"] + split["want"]
    split["need_pct"] = round(100 * split["need"] / total) if total else 0
    return split


def who_spent(conn, household_id, today):
    rows = conn.execute(
        "SELECT m.display_name, COALESCE(SUM(t.amount_cents), 0)"
        " FROM members m LEFT JOIN transactions t"
        "   ON t.member_id = m.id AND t.type = 'expense'"
        "   AND strftime('%Y-%m', t.date) = ?"
        " WHERE m.household_id = ? GROUP BY m.id ORDER BY 2 DESC",
        (_month_key(today), household_id)).fetchall()
    return [{"member": r[0], "spent_cents": r[1]} for r in rows]


def insights_summary(conn, household_id, today):
    series = monthly_in_out(conn, household_id, today, 12)
    ins = [s[2] for s in series]
    outs = [s[3] for s in series]
    kept = [i - o for i, o in zip(ins, outs)]
    n = len(series)
    total_in, total_out = sum(ins), sum(outs)
    best_idx = max(range(n), key=lambda i: kept[i])
    month_end_balances = []
    running = balance_cents(conn, household_id) - sum(kept)
    for k in kept:
        running += k
        month_end_balances.append(running)
    return {
        "avg_in_cents": total_in // n,
        "avg_out_cents": total_out // n,
        "kept_pct": round(100 * (total_in - total_out) / total_in)
        if total_in else 0,
        "best_month": series[best_idx][0],
        "best_kept_cents": kept[best_idx],
        "in_series": ins, "out_series": outs, "kept_series": kept,
        "labels": [s[0] for s in series],
        "balance_series": month_end_balances,
    }
