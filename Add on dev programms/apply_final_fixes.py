README = "# Reaper's Journal\nA centralized trading journal for disciplined forex traders: log executions, refine strategies, and monitor portfolio growth without emotion.\n\n## Stack\nReact + Vite (built and served by nginx) · FastAPI (Python 3.12) · Postgres 16 · price worker · Docker Compose. Live prices come from TwelveData (set `TWELVEDATA_API_KEY`).\n\n## Run\n```bash\ndocker compose up -d --build      # app, worker, db, nginx\n```\nMigrations in `db/migrations/` are applied automatically on startup by `migrate.py` (table `schema_migrations`). Never edit a migration that has been applied; add a new one.\n\n## Deploy (Portainer)\nStack -> **Pull and redeploy**. The nginx image builds the frontend with `npm ci`, so `frontend/package-lock.json` must be committed and up to date (run `npm install` locally after any dependency change).\n\n## Tests\nTests run only against a throw-away Postgres database whose name ends in `_test`:\n```bash\ndocker compose --profile test run --rm tests\n```\nThe suite refuses to run if `TEST_DATABASE_URL` is missing or equals the live `DATABASE_URL`.\n\n## Backup / restore\nPer-user ZIP from Settings -> Backup; restore with the account password. After upgrades, take a backup first.\n\n## Upgrade checklist\n1. Backup. 2. Pull and redeploy. 3. Check `docker compose logs backend` for migration errors. 4. Open the app, check Master Log and Trades load.\n\nSee `CHANGELOG.md` for what changed.\n"
CHANGELOG = '# Changelog\n\n## Unreleased\n- Block instrument change on trades that already have exits (bug 105).\n- Ignore `*.rej`/`*.orig`; removed committed `.rej` files (bug 104).\n- README: stack, deploy, tests, backup, upgrade checklist; CHANGELOG added (bug 106).\n\n## Audit round 9\n- Audit user id set inside the request transaction (31, 96).\n- FX rate frozen per exit execution, `rate_source` column, stale rates logged (72, 88, 102).\n- Alerts: `superseded` flag and re-arm after recovery (83, 87, 94, 103).\n- Postgres-only guarded test suite, compose `test` profile (90, 95, 101).\n- Lockfile + single `npm ci` in nginx image (99, 100); `price_cache` model matches DB (98).\n'
TEST = '# ---------------- 105: instrument locked once exits exist ----------------\ndef test_instrument_change_blocked_after_partial_exit(client, db, test_user_data):\n    d = test_user_data\n    set_price(db, d["jpy_conversion_symbol"], 150.0)\n    tid = _create(client, d, "jpy_instrument_id", "long", 150.00, size=1.0)\n    ex = client.post(f"/api/trades/{tid}/executions", headers=d["headers"],\n                     json={"execution_type": "exit", "price": 151.0, "size": 0.5})\n    assert ex.status_code == 200, ex.text\n    res = client.put(f"/api/trades/{tid}", headers=d["headers"],\n                     json={"direction": "long", "instrument_id": d["instrument_id"]})\n    assert res.status_code == 400, res.text\n    assert "partial exits" in res.json()["detail"]\n'
#!/usr/bin/env python3
"""Applies fixes for bugs 104, 105, 106. Run from the repo root: python3 apply_final_fixes.py
Safe to run twice (it skips anything already done) and tolerant of CRLF line endings."""
import os, sys

def rd(p):
    with open(p, newline="") as f: s = f.read()
    return s, ("\r\n" if "\r\n" in s else "\n")

def wr(p, s, nl):
    with open(p, "w", newline="") as f: f.write(s.replace("\r\n", "\n").replace("\n", nl))

# ---- 104: remove .rej files, ignore them ----
for root, dirs, files in os.walk("."):
    dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
    for fn in files:
        if fn.endswith(".rej"):
            os.remove(os.path.join(root, fn)); print("deleted", os.path.join(root, fn))
s, nl = rd(".gitignore")
if "*.rej" not in s:
    wr(".gitignore", s.rstrip("\n\r") + "\n\n# Patch leftovers\n*.rej\n*.orig\n", nl); print(".gitignore updated")

# ---- 105: block instrument change after exits ----
p = "backend/app/services/trade_service.py"
s, nl = rd(p); s = s.replace("\r\n", "\n")
if "BUG 105" not in s:
    anchor = "    total_exited = sum(Decimal(str(e.size)) for e in exits)\n    current_open_size = Decimal(str(trade.size)) - total_exited\n"
    start = s.index("def update_trade")
    i = s.index(anchor, start)
    new = anchor + """
    # FIX FOR BUG 105: exits freeze FX rates for the original pair, so the instrument
    # cannot change once any exit exists (it would mix two pairs in realised P&L).
    if ('instrument_id' in update_data and update_data['instrument_id'] != trade.instrument_id
            and exits):
        db.rollback()
        raise HTTPException(status_code=400, detail="Cannot change the instrument after partial exits exist.")
"""
    s = s[:i] + new + s[i + len(anchor):]
    wr(p, s, nl); print("trade_service.py updated")
else: print("trade_service.py already has 105")

p = "backend/app/tests/test_regressions.py"
s, nl = rd(p)
if "test_instrument_change_blocked_after_partial_exit" not in s:
    wr(p, s.rstrip("\n\r") + "\n\n\n" + TEST, nl); print("test added")

# ---- 106: README + CHANGELOG ----
wr("README.md", README, nl)
if not os.path.exists("CHANGELOG.md"): wr("CHANGELOG.md", CHANGELOG, nl)
print("README/CHANGELOG written. Done.")
