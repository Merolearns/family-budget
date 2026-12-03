# family-budget — Family Budgeting Money App

## Source
- Threads video by @_code_and_chill_ (4,774 followers), posted Nov 10, 2026. 1.1M views, 1.3K likes.
- Post: https://www.threads.com/@_code_and_chill_/post/DfkOgJDieL3
- Mero sent it Nov 11, 2026 (share link BAWdtHtPZH).

## His bar (Nov 11, 2026, his words)
"I will not settle for anything less than what the video shows... I want it to be even better."

## What the video shows (6.4s looping desktop screen recording, music only)
A fictional household budgeting web app (the author's demo brand is Verdelo; the household is the Okafor-Lindqvist home with three members). It is a paid template the author sells — we build our own original app inspired by the design, we do NOT buy or copy the template.

Screens shown, in order:
1. **Overview (dashboard)** — sidebar nav (Overview, Cards, Payments, Insights, Budgets, Goals, Household, Settings, Help); greeting header with payday/bills context ("paid in 3 days, four bills go out before then"); a card-stack panel with a green gradient debit card; joint balance with count-up numbers and a balance-vs-forecast area chart (payday/bill markers, forecast to month end); money in/out paired monthly bars for 12 months with In/Out/Kept totals. Sidebar footer: safe-to-spend-today figure and bills-still-due figure.
2. **Cards** — three cards on one joint account fanning/flipping in a stack; per-card panel with spent-this-month and left-this-month; controls: freeze, online payments, payments abroad, contactless toggles, monthly-limit slider, hold-to-see-PIN.
3. **Insights, In & out tab** — average in/out per month, kept-per-month %, best month, all with sparklines; larger money in/out chart with hover tooltip; balance-over-time line with payday spikes.
4. **Insights, Spending tab** — spending by category (horizontal bars with fainter prior-month comparison behind each); needs-vs-wants donut (85% needs); who-spent-it per person; spending-by-day chart.

Never shown: Budgets, Goals, Household, Payments pages (sidebar only), Merchants tab, any transaction list, adding an expense, editing a budget or goal, or any toggle actually being switched.

## Design language (the bar to match)
- Desktop dark mode: near-black green-tinted background, soft green glows, glassy panels, thin low-contrast borders.
- One mint-green accent (nav, buttons, "in" bars, chart lines, toggles, card gradient); grey for outgoings; amber only for bill markers.
- Bold rounded geometric sans; very large bold tabular numerals for balances; small muted labels.
- Fixed narrow sidebar (~240px), top search bar with keyboard hint, two-column card grid, 16-20px corner radii, pill buttons and selectors.
- Motion everywhere: numbers count up on entry, charts draw in, blur-smear page transitions, card fan/flip, ripple on clicked nav item, seamless loop.
- Money made human: named household, greeting + payday context, safe-to-spend-today, per-person spending, needs-vs-wants framing, "kept each month" instead of raw totals.

## How we beat it (real function the video only fakes)
1. Add transactions for real (income/expense, category, person, receipt note) — the video never adds anything.
2. Budgets that actually work: per-category limits, progress bars, alerts near the limit — the video never opens Budgets.
3. Goals with real progress (savings goals, target dates) — never opened in the video.
4. A real Payments list (transactions, search, filter by person/category) — never shown.
5. Card controls that do something (freeze blocks, toggles persist, limit enforced) — the video shows them but never switches one.
6. Working search palette (keyboard shortcut) — visible but unused in the video.
7. Light mode + dark mode — video is dark-only.
8. Mobile responsive — video is desktop-only.
9. Real data in: CSV bank-statement import; recurring bills with due dates so safe-to-spend is computed, not typed.
10. Household member management (invite, roles) — multi-user is the flagship bar.
11. Statement export that actually downloads.

## System (stack + data)
- Flask + SQLite (same as DataWatch/anomaly-watch pattern), pytest, screenshot-verified UI.
- Auth (PBKDF2, per-user data, like DataWatch) + household membership with roles (owner/member/kid view).
- Data model: users, households, members, accounts, cards, transactions, categories, budgets, goals, recurring bills.
- Charts: lightweight SVG + small JS (count-up, draw-in animations) — no heavy framework, keeps it fast and testable.
- Bigger-build bar: auth + database + multi-user, LIVE deployment (not localhost-only), visual-first + beauty bar. Product name TBD before launch (NOT Verdelo — that is the template author's brand).

## Build phases (one bigger build, a week+)
- Phase 1 — Core: auth + household + accounts/cards + transactions CRUD + Overview dashboard with animated charts (match the video's Overview).
- Phase 2 — Cards page (fan/flip, working controls) + Insights (In & out, Spending, Merchants).
- Phase 3 — Budgets, Goals, Payments list, Household management, search palette, statement export.
- Phase 4 — Polish + ship: animations pass, light mode, mobile, live deployment, LinkedIn video walkthrough (same 40s standard, voice clone v1).

## Status
- Nov 11, 2026: spec written from the video. Queue: pending #5 in flagship-queue.md.
- Build starts when he picks it. Agent-platform + DataWatch live deployment are ahead of it.
- Money rule: no template purchase, no paid anything, without his explicit word.
