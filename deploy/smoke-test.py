"""End-to-end smoke test for a deployed family-budget.

Logs in with the seeded demo account and checks the key pages render.
Usage: smoke-test.py <base-url>
"""
import re
import sys
import urllib.request
import urllib.parse
import http.cookiejar
from pathlib import Path

BASE = sys.argv[1].rstrip("/")
# Fictional demo credentials, parsed from seed.py as text (importing seed
# would pull in werkzeug, which the deploy host does not have installed).
_seed_text = (Path(__file__).resolve().parent.parent / "seed.py").read_text()
DEMO_EMAIL = re.search(r'DEMO_EMAIL\s*=\s*"([^"]+)"', _seed_text).group(1)
DEMO_PASSWORD = re.search(r'DEMO_PASSWORD\s*=\s*"([^"]+)"', _seed_text).group(1)

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def get(path):
    with opener.open(BASE + path, timeout=15) as r:
        return r.status, r.read().decode("utf-8", "replace")


def post(path, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    with opener.open(req, timeout=15) as r:
        return r.status, r.read().decode("utf-8", "replace")


status, html = get("/login")
assert status == 200, f"login page {status}"
m = re.search(r'name="csrf_token" value="([^"]+)"', html)
assert m, "no csrf token on login page"

status, html = post("/login", {
    "csrf_token": m.group(1), "email": DEMO_EMAIL, "password": DEMO_PASSWORD})
assert status == 200 and "Joint balance" in html or "JOINT BALANCE" in html, \
    "overview did not render after demo login"
print("smoke: demo login + overview ok")

for path, needle in [("/budgets", "Groceries"), ("/insights", "Kept"),
                     ("/cards", "Freeze"), ("/payments", "Groceries"),
                     ("/goals", "goal")]:
    status, html = get(path)
    assert status == 200, f"{path} -> {status}"
    assert needle.lower() in html.lower(), f"{path} missing '{needle}'"
    print(f"smoke: {path} ok")

print("SMOKE PASS")
