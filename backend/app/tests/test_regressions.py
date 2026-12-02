"""Regression tests for the final tracker items: 72, 88, 96/31, 98, 102, 103."""
import pytest
from sqlalchemy import text
from app.services import alert_service
from app.jobs import check_alerts
from app.tests.helpers import set_price


def _create(client, d, inst_key, direction, entry, size=1.0, **extra):
    payload = {"strategy_id": d["strategy_id"], "instrument_id": d[inst_key],
               "direction": direction, "entry_price": entry, "size": size, **extra}
    r = client.post("/api/trades/", json=payload, headers=d["headers"])
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _close(client, d, trade_id, direction, exit_price):
    return client.put(f"/api/trades/{trade_id}", headers=d["headers"],
                      json={"direction": direction, "status": "closed", "exit_price": exit_price})


# ---------------- 72 / 98: FX history is locked, JPY precision ----------------
def test_jpy_pnl_is_locked_and_precise(client, db, test_user_data):
    d = test_user_data
    set_price(db, d["jpy_conversion_symbol"], 150.0)           # USDJPY = 150
    tid = _create(client, d, "jpy_instrument_id", "long", 150.00)
    res = _close(client, d, tid, "long", 151.00)
    assert res.status_code == 200, res.text
    # +1.00 JPY * 100000 units = 100000 JPY -> / 150 = 666.67 USD
    assert res.json()["pnl_realized"] == pytest.approx(666.67, abs=0.01)

    set_price(db, d["jpy_conversion_symbol"], 140.0)            # rate moves
    edit = client.put(f"/api/trades/{tid}", headers=d["headers"], json={"direction": "long", "notes": "later edit"})
    assert edit.status_code == 200, edit.text
    assert edit.json()["pnl_realized"] == res.json()["pnl_realized"]   # unchanged by the new rate

    rate = db.execute(text("SELECT exchange_rate::text FROM trade_executions WHERE trade_id=:t AND execution_type='exit'"),
                      {"t": tid}).scalar()
    assert rate.startswith("0.0066666667")                      # 10 decimals, not 0.00667


def test_pre_migration_trade_keeps_recorded_pnl(client, db, test_user_data):
    d = test_user_data
    set_price(db, d["jpy_conversion_symbol"], 150.0)
    tid = _create(client, d, "jpy_instrument_id", "long", 150.00)
    before = _close(client, d, tid, "long", 151.00).json()["pnl_realized"]

    # simulate a trade saved before migration 015: no stored rate
    db.execute(text("UPDATE trade_executions SET exchange_rate = NULL, rate_source = NULL WHERE trade_id=:t"), {"t": tid})
    db.commit()
    set_price(db, d["jpy_conversion_symbol"], 100.0)            # today's rate would give 1000.00

    edit = client.put(f"/api/trades/{tid}", headers=d["headers"], json={"direction": "long", "notes": "legacy edit"})
    assert edit.status_code == 200, edit.text
    assert edit.json()["pnl_realized"] == before                # NOT re-priced at 100
    src = db.execute(text("SELECT rate_source FROM trade_executions WHERE trade_id=:t AND execution_type='exit'"),
                     {"t": tid}).scalar()
    assert src == "implied"


# ---------------- 88 / 102: stale rate fallback is allowed and logged ----------------
def test_close_with_stale_rate_is_logged(client, db, test_user_data):
    d = test_user_data
    set_price(db, d["jpy_conversion_symbol"], 150.0, age_seconds=3 * 86400)   # 3 days old
    tid = _create(client, d, "jpy_instrument_id", "long", 150.00)
    res = _close(client, d, tid, "long", 151.00)
    assert res.status_code == 200, res.text
    assert res.json()["pnl_realized"] == pytest.approx(666.67, abs=0.01)
    assert db.execute(text("SELECT rate_source FROM trade_executions WHERE trade_id=:t AND execution_type='exit'"),
                      {"t": tid}).scalar() == "stale"
    warn = db.execute(text("SELECT count(*) FROM app_logs WHERE action='fx.stale_rate_used' AND entity_id=:t"),
                      {"t": tid}).scalar()
    assert warn == 1


def test_close_without_any_rate_is_400_not_500(client, db, test_user_data):
    d = test_user_data
    db.execute(text("DELETE FROM price_cache WHERE provider_symbol=:s"), {"s": d["jpy_conversion_symbol"]})
    db.commit()
    tid = _create(client, d, "jpy_instrument_id", "long", 150.00)
    res = _close(client, d, tid, "long", 151.00)
    assert res.status_code == 400
    assert "rate" in res.json()["detail"].lower()


# ---------------- 96 / 31: audit rows carry the user id on the FIRST write ----------------
def test_audit_log_has_user_id(client, db, test_user_data):
    d = test_user_data
    tid = _create(client, d, "instrument_id", "long", 1.10)
    uid = db.execute(text("""SELECT user_id FROM app_logs
                             WHERE source='db_trigger' AND entity_type='trades' AND entity_id=:t
                             ORDER BY id ASC LIMIT 1"""), {"t": tid}).scalar()
    assert uid == d["user_id"]


# ---------------- 87 / 94 / 83 / 103: alerts ----------------
def test_alert_dedupe_ignores_price_and_rearms(client, db, test_user_data):
    d = test_user_data
    tid = _create(client, d, "instrument_id", "long", 1.1000, stop_loss=1.0950)
    uid = d["user_id"]

    assert alert_service.create_alert(db, uid, "sl_hit", "Stop Loss (1.095) hit for X at 1.0949", tid) is True
    assert alert_service.create_alert(db, uid, "sl_hit", "Stop Loss (1.095) hit for X at 1.0948", tid) is False
    assert alert_service.create_alert(db, uid, "sl_hit", "Stop Loss (1.095) hit for X at 1.0947", tid) is False
    db.commit()
    count = lambda: db.execute(text("SELECT count(*) FROM alerts WHERE trade_id=:t AND kind='sl_hit'"), {"t": tid}).scalar()
    assert count() == 1

    alert_service.rearm(db, tid, "sl_hit"); db.commit()          # price came back inside
    assert alert_service.create_alert(db, uid, "sl_hit", "Stop Loss (1.095) hit for X at 1.0940", tid) is True
    db.commit()
    assert count() == 2


def test_check_alerts_job_alerts_once_then_rearms(client, db, test_user_data):
    d = test_user_data
    sym = f"T{d['strategy_id']}CHK"
    inst_id = db.execute(text("""INSERT INTO instruments (market_code, symbol, provider_symbol, pip_size, contract_size, quote_ccy)
                                 VALUES ('FOREX', :s, :p, 0.0001, 100000, 'USD') RETURNING id"""),
                         {"s": sym, "p": sym + "=X"}).scalar()
    db.commit()
    tid = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": inst_id, "direction": "long",
        "entry_price": 1.1000, "size": 1.0, "stop_loss": 1.0950}).json()["id"]
    n = lambda: db.execute(text("SELECT count(*) FROM alerts WHERE trade_id=:t"), {"t": tid}).scalar()

    for price in (1.0949, 1.0948, 1.0947):                       # three cycles beyond SL, price moving
        set_price(db, sym + "=X", price); check_alerts.run()
    assert n() == 1

    set_price(db, sym + "=X", 1.1000); check_alerts.run()        # back inside by more than a pip
    set_price(db, sym + "=X", 1.0940); check_alerts.run()        # breach again
    assert n() == 2

    db.execute(text("DELETE FROM trades WHERE id=:t"), {"t": tid})
    db.execute(text("DELETE FROM instruments WHERE id=:i"), {"i": inst_id}); db.commit()


# ---------------- 98: model and table agree ----------------
def test_price_cache_columns_match_model(db):
    row = db.execute(text("""SELECT numeric_precision, numeric_scale, is_nullable FROM information_schema.columns
                             WHERE table_name='price_cache' AND column_name='price'""")).one()
    assert (row.numeric_precision, row.numeric_scale, row.is_nullable) == (20, 10, "NO")


def test_unknown_or_unused_setting_rejected(client, db):
    # admin-only endpoint; a normal user must not be able to write settings at all
    r = client.put("/api/settings/global/price_refresh_secs", json={"value": 5})
    assert r.status_code in (401, 403)


# ---------------- 105: instrument locked once exits exist ----------------
def test_instrument_change_blocked_after_partial_exit(client, db, test_user_data):
    d = test_user_data
    set_price(db, d["jpy_conversion_symbol"], 150.0)
    tid = _create(client, d, "jpy_instrument_id", "long", 150.00, size=1.0)
    ex = client.post(f"/api/trades/{tid}/executions", headers=d["headers"],
                     json={"execution_type": "exit", "price": 151.0, "size": 0.5})
    assert ex.status_code == 200, ex.text
    res = client.put(f"/api/trades/{tid}", headers=d["headers"],
                     json={"direction": "long", "instrument_id": d["instrument_id"]})
    assert res.status_code == 400, res.text
    assert "partial exits" in res.json()["detail"]


# ---------------- Manual instruments: delete / archive / reactivate ----------------
def test_instrument_delete_archive_and_reactivate(client, db, test_user_data):
    import uuid
    from app.models.user import User
    from app.utils.security import get_password_hash, create_access_token

    d = test_user_data
    tag = uuid.uuid4().hex[:6].upper()
    admin = User(
        username=f"adm_{tag.lower()}",
        email=f"adm_{tag.lower()}@example.com",
        password_hash=get_password_hash("adminpass"),
        role="admin"
    )
    db.add(admin)
    db.commit()
    admin_headers = {"Authorization": f"Bearer {create_access_token({'sub': admin.username, 'role': 'admin'})}"}

    try:
        # 1. Admin creates a fresh pair; non-admin cannot delete it
        sym_unused = f"U{tag}/USD"
        r1 = client.post("/api/instruments/", headers=admin_headers, json={
            "symbol": sym_unused, "provider_symbol": f"U{tag}USD=X",
            "market_code": "FOREX", "pip_size": 0.0001, "contract_size": 100000, "quote_ccy": "USD"
        })
        assert r1.status_code == 200, r1.text
        unused_id = r1.json()["id"]

        r_forbid = client.delete(f"/api/instruments/{unused_id}", headers=d["headers"])
        assert r_forbid.status_code == 403

        # 2. Unused pair is hard-deleted
        r_del = client.delete(f"/api/instruments/{unused_id}", headers=admin_headers)
        assert r_del.status_code == 200 and r_del.json()["action"] == "deleted"
        assert db.execute(text("SELECT count(*) FROM instruments WHERE id=:i"), {"i": unused_id}).scalar() == 0

        # 3. Pair referenced by a trade is soft-archived, hidden by default, visible with include_inactive=true
        sym_used = f"A{tag}/USD"
        r2 = client.post("/api/instruments/", headers=admin_headers, json={
            "symbol": sym_used, "provider_symbol": f"A{tag}USD=X",
            "market_code": "FOREX", "pip_size": 0.0001, "contract_size": 100000, "quote_ccy": "USD"
        })
        used_id = r2.json()["id"]

        t = client.post("/api/trades/", headers=d["headers"], json={
            "strategy_id": d["strategy_id"], "instrument_id": used_id,
            "direction": "long", "entry_price": 1.1000, "size": 1.0
        })
        assert t.status_code == 200, t.text
        tid = t.json()["id"]

        r_arch = client.delete(f"/api/instruments/{used_id}", headers=admin_headers)
        assert r_arch.status_code == 200 and r_arch.json()["action"] == "archived"

        active_ids = [i["id"] for i in client.get("/api/instruments/", headers=d["headers"]).json()]
        all_ids = [i["id"] for i in client.get("/api/instruments/?include_inactive=true", headers=d["headers"]).json()]
        assert used_id not in active_ids
        assert used_id in all_ids

        # 4. New trades against archived instrument are blocked
        t_blocked = client.post("/api/trades/", headers=d["headers"], json={
            "strategy_id": d["strategy_id"], "instrument_id": used_id,
            "direction": "long", "entry_price": 1.1000, "size": 1.0
        })
        assert t_blocked.status_code == 400

        # 5. Re-adding the same symbol reactivates it cleanly
        r_readd = client.post("/api/instruments/", headers=admin_headers, json={
            "symbol": sym_used, "provider_symbol": f"A{tag}USD=X",
            "market_code": "FOREX", "pip_size": 0.0001, "contract_size": 100000, "quote_ccy": "USD"
        })
        assert r_readd.status_code == 200 and r_readd.json()["id"] == used_id and r_readd.json()["is_active"] is True

        db.execute(text("DELETE FROM trades WHERE id=:t"), {"t": tid})
        db.execute(text("DELETE FROM instruments WHERE id=:i"), {"i": used_id})
        db.commit()
    finally:
        db.rollback()
        db.execute(text("DELETE FROM users WHERE id=:u"), {"u": admin.id})
        db.commit()


# ---------------- Ultimate Analytics & Data Science Export Bundle ----------------
def test_analytics_export_bundle_all_and_single_strategy(client, db, test_user_data):
    import csv
    import io
    import json
    import zipfile
    from openpyxl import load_workbook

    d = test_user_data
    iid = d["instrument_id"]

    # Create an isolated strategy so earlier module-scoped test trades don't affect prior_streak
    strat_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Analytics Export Test Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic"
    })
    assert strat_res.status_code == 200, strat_res.text
    sid = strat_res.json()["id"]

    # 1. Seed a deposit, a custom rule, a winning trade with comma/newline notes + SL alert, and a break-even (0 P&L) trade
    dep_res = client.post(f"/api/strategies/{sid}/deposits", headers=d["headers"], json={
        "kind": "deposit", "amount": 10000.0, "date": "2026-01-01", "note": "Initial capital"
    })
    assert dep_res.status_code in (200, 201), dep_res.text

    rule_res = client.post(f"/api/strategies/{sid}/rules", headers=d["headers"], json={
        "rule_type": "entry", "label": "HTF Trend Aligned", "is_required": True, "params": {}
    })
    assert rule_res.status_code in (200, 201), rule_res.text
    rule_id = rule_res.json()["id"]

    t1 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "take_profit": 1.1100,
        "size": 1.0, "emotion": "calm", "tags": ["breakout", "london"],
        "notes": "Clean breakout, strong volume\nHeld to target.",
        "condition_checks": [{"rule_id": rule_id, "passed": True, "note": "Daily bullish"}]
    })
    assert t1.status_code == 200, t1.text
    t1_id = t1.json()["id"]

    alert_service.create_alert(db, d["user_id"], "sl_hit", "Stop Loss (1.095) hit for TEST at 1.0949", t1_id)
    db.commit()

    # Partial exit 0.5 + final exit 0.5
    e1 = client.post(f"/api/trades/{t1_id}/executions", headers=d["headers"], json={
        "execution_type": "exit", "price": 1.1050, "size": 0.5, "note": "Scale out 1"
    })
    assert e1.status_code == 200, e1.text
    e2 = client.post(f"/api/trades/{t1_id}/executions", headers=d["headers"], json={
        "execution_type": "exit", "price": 1.1100, "size": 0.5, "note": "Final target"
    })
    assert e2.status_code == 200, e2.text

    # Break-even trade (0 P&L, 0 R) to ensure numeric 0 is never dropped
    t2 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.2000, "stop_loss": 1.1950, "size": 1.0,
        "condition_checks": [{"rule_id": rule_id, "passed": False}]
    })
    assert t2.status_code == 200, t2.text
    t2_id = t2.json()["id"]
    e3 = client.post(f"/api/trades/{t2_id}/executions", headers=d["headers"], json={
        "execution_type": "exit", "price": 1.2000, "size": 1.0, "note": "Scratched at BE"
    })
    assert e3.status_code == 200, e3.text

    # 2. Download All-Strategies Bundle
    res_all = client.get("/api/export/analytics", headers=d["headers"])
    assert res_all.status_code == 200, res_all.text
    assert "application/zip" in res_all.headers.get("content-type", "")

    with zipfile.ZipFile(io.BytesIO(res_all.content), "r") as zf:
        names = set(zf.namelist())
        expected_files = {
            "00_reapers_report.xlsx",
            "data_dictionary.json",
            "csv/01_trades_enriched.csv",
            "csv/02_trade_executions.csv",
            "csv/03_trade_condition_checks.csv",
            "csv/04_trade_rule_violations.csv",
            "csv/05_trade_tags.csv",
            "csv/06_strategy_funding.csv",
            "csv/07_strategies_and_rules.csv",
            "csv/08_instruments.csv",
            "csv/09_alerts.csv",
            "csv/10_news_events.csv",
        }
        assert expected_files.issubset(names), f"Missing files: {expected_files - names}"

        dd = json.loads(zf.read("data_dictionary.json").decode("utf-8"))
        assert dd["account_currency"] == "USD"
        assert dd["files"]["csv/01_trades_enriched.csv"]["row_count"] >= 2

        # Verify trades CSV rows, partial-exit flag, alert touch count, multiline note, and preserved 0 on break-even
        trades_rows = list(csv.DictReader(io.StringIO(zf.read("csv/01_trades_enriched.csv").decode("utf-8"))))
        by_id = {int(r["trade_id"]): r for r in trades_rows}
        assert by_id[t1_id]["is_partial_exit"] == "true"
        assert by_id[t1_id]["outcome"] == "win"
        assert by_id[t1_id]["sl_alert_touches"] == "1"
        assert "strong volume\nHeld to target." in by_id[t1_id]["notes"]
        assert by_id[t2_id]["outcome"] == "breakeven"
        assert float(by_id[t2_id]["net_pnl_usd"]) == 0.0
        assert by_id[t2_id]["prior_streak"] == "1"

        alert_rows = list(csv.DictReader(io.StringIO(zf.read("csv/09_alerts.csv").decode("utf-8"))))
        assert any(int(r["trade_id"]) == t1_id and r["alert_type"] == "sl_hit" for r in alert_rows)

        # Verify Excel 5 tabs & Grand Total balance reconciliation
        wb_all = load_workbook(io.BytesIO(zf.read("00_reapers_report.xlsx")))
        assert wb_all.sheetnames == [
            "Transaction Summary", "Trades", "Executions", "Funding Transactions", "Rule Checks"
        ]
        ws_sum = wb_all["Transaction Summary"]
        last_row = [ws_sum.cell(ws_sum.max_row, c).value for c in range(1, ws_sum.max_column + 1)]
        assert last_row[0] == "GRAND TOTAL"
        net_funding = last_row[5]
        net_pnl = last_row[19]
        curr_bal = last_row[20]
        assert round(net_funding + net_pnl, 2) == round(curr_bal, 2)

    # 3. Download Single-Strategy Bundle -> verify dynamic rule column appears on Excel Trades sheet
    res_one = client.get(f"/api/export/analytics?strategy_id={sid}", headers=d["headers"])
    assert res_one.status_code == 200, res_one.text
    with zipfile.ZipFile(io.BytesIO(res_one.content), "r") as zf:
        wb_one = load_workbook(io.BytesIO(zf.read("00_reapers_report.xlsx")))
        ws_trades = wb_one["Trades"]
        headers = [ws_trades.cell(1, c).value for c in range(1, ws_trades.max_column + 1)]
        assert "Rule: HTF Trend Aligned" in headers

    # 4. Non-existent / unauthorized strategy returns 404
    res_404 = client.get("/api/export/analytics?strategy_id=9999999", headers=d["headers"])
    assert res_404.status_code == 404


# ---------------- Strategy Risk & Psychology Guardrails ($ and %) ----------------
def test_strategy_risk_guardrails_dual_units_warn_and_block(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]  # pip_size=0.0001, contract_size=100000, quote_ccy=USD

    # 1. Create strategy with initial $10,000 deposit
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Guardrails Test Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 10000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    # 2. Configure risk guardrails in WARN mode
    cfg_res = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        "capital_base": "current_balance",
        "enforcement_mode": "warn",
        "requires_sl": True,
        "max_risk_pct_per_trade": 1.0,      # $100 on $10,000
        "max_risk_usd_per_trade": 150.0,    # 1.5% on $10,000
        "max_open_risk_pct": 2.0,           # $200 on $10,000
        "max_trades_per_day": 2,
        "max_daily_loss_usd": 200.0,
        "max_daily_loss_pct": 2.0,
        "max_consecutive_losses": 2,
    })
    assert cfg_res.status_code == 200, cfg_res.text

    # 3. Preview a trade risking $250 (2.50%) -> verify both $ and % returned + suggested max lots
    # 0.0050 (50 pips) * 100000 * 0.50 lots = $250 risk; max $100 risk => 0.20 lots
    prev = client.get(
        f"/api/strategies/{sid}/risk-status",
        headers=d["headers"],
        params={
            "instrument_id": iid, "direction": "long",
            "entry_price": 1.1000, "stop_loss": 1.0950, "take_profit": 1.1100, "size": 0.50
        },
    )
    assert prev.status_code == 200, prev.text
    pdata = prev.json()
    assert pdata["capital"]["capital_base_usd"] == 10000.0
    assert pdata["proposed"]["risk_usd"] == 250.0
    assert pdata["proposed"]["risk_pct"] == 2.5
    assert pdata["proposed"]["suggested_max_lots"] == 0.2
    assert pdata["limits_resolved"]["max_risk_per_trade"]["effective_usd"] == 100.0
    assert pdata["limits_resolved"]["max_risk_per_trade"]["effective_pct"] == 1.0
    assert "guard_max_risk_pct" in pdata["violations"]
    assert "$250.00 (2.50%)" in pdata["violations"]["guard_max_risk_pct"]

    # 4. In WARN mode, trade still saves and records the $ + % violation
    t_warn = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 0.50
    })
    assert t_warn.status_code == 200, t_warn.text
    assert "guard_max_risk_pct" in t_warn.json()["rule_violations"]
    t_warn_id = t_warn.json()["id"]

    # 5. Switch to HARD BLOCK mode
    cfg_block = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        **cfg_res.json()["risk_config"],
        "enforcement_mode": "block",
    })
    assert cfg_block.status_code == 200, cfg_block.text

    # 6. Oversized trade is now blocked (400) by both per-trade risk and open market exposure
    t_blk = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 0.30
    })
    assert t_blk.status_code == 400, t_blk.text
    assert "blocked by strategy risk guardrails" in t_blk.json()["detail"].lower()

    # 7. Close t_warn at a $250 loss -> triggers max daily loss ($200 / 2%) and blocks even a tiny 0.05 lot trade
    c_res = client.put(f"/api/trades/{t_warn_id}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.0950
    })
    assert c_res.status_code == 200, c_res.text

    t_daily_blk = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0990, "size": 0.05
    })
    assert t_daily_blk.status_code == 400, t_daily_blk.text
    assert "daily loss" in t_daily_blk.json()["detail"].lower()


def test_withdrawal_does_not_create_fake_drawdown(client, db, test_user_data):
    from datetime import date

    d = test_user_data
    iid = d["instrument_id"]
    today_str = date.today().isoformat()

    # 1. Create strategy with $10,000 deposit and a strict 10% hard-block drawdown cap
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Withdrawal Drawdown Isolation Test",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 10000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    cfg_res = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        "capital_base": "current_balance",
        "enforcement_mode": "block",
        "max_drawdown_pct": 10.0,
        "max_drawdown_usd": 1500.0,
    })
    assert cfg_res.status_code == 200, cfg_res.text

    # 2. Win +$2,000 (balance = $12,000) -> 0% drawdown
    t1 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0900, "size": 1.0
    })
    assert t1.status_code == 200, t1.text
    c1 = client.put(f"/api/trades/{t1.json()['id']}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.1200
    })
    assert c1.status_code == 200, c1.text

    # 3. Withdraw $3,000 (balance drops $12,000 -> $9,000) -> drawdown MUST stay $0 (0%)
    w1 = client.post(f"/api/strategies/{sid}/deposits", headers=d["headers"], json={
        "kind": "withdrawal", "amount": 3000.0, "date": today_str, "note": "Profit payout"
    })
    assert w1.status_code == 200, w1.text

    rs1 = client.get(f"/api/strategies/{sid}/risk-status", headers=d["headers"]).json()
    assert rs1["capital"]["current_balance_usd"] == 9000.0
    assert rs1["psychology"]["drawdown_usd"] == 0.0
    assert rs1["psychology"]["drawdown_pct"] == 0.0
    assert rs1["psychology"]["max_drawdown_usd"] == 0.0

    # 4. Opening a new trade in HARD BLOCK mode succeeds (withdrawal did NOT trigger 10% drawdown block)
    t2 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 1.0
    })
    assert t2.status_code == 200, t2.text

    # 5. Close t2 at -$1,000 loss (balance $9,000 -> $8,000 => 11.11% TWR drawdown, $1,000 trading drawdown)
    c2 = client.put(f"/api/trades/{t2.json()['id']}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.0900
    })
    assert c2.status_code == 200, c2.text

    rs2 = client.get(f"/api/strategies/{sid}/risk-status", headers=d["headers"]).json()
    assert rs2["psychology"]["drawdown_usd"] == 1000.0
    assert rs2["psychology"]["drawdown_pct"] == pytest.approx(11.11, abs=0.02)

    # 6. Withdraw another $4,000 while in drawdown -> both $ and % drawdown MUST remain unchanged
    w2 = client.post(f"/api/strategies/{sid}/deposits", headers=d["headers"], json={
        "kind": "withdrawal", "amount": 4000.0, "date": today_str, "note": "Second withdrawal"
    })
    assert w2.status_code == 200, w2.text

    rs3 = client.get(f"/api/strategies/{sid}/risk-status", headers=d["headers"]).json()
    assert rs3["capital"]["current_balance_usd"] == 4000.0
    assert rs3["psychology"]["drawdown_usd"] == 1000.0
    assert rs3["psychology"]["drawdown_pct"] == pytest.approx(11.11, abs=0.02)


# ---------------- Custom opened_at & Bulk Excel Template + Import (Guardrail Override) ----------------
def test_custom_opened_at_and_bulk_excel_import_overrides_guardrails(client, db, test_user_data):
    import io
    from openpyxl import load_workbook

    d = test_user_data
    iid = d["instrument_id"]
    inst_sym = db.execute(text("SELECT symbol FROM instruments WHERE id=:i"), {"i": iid}).scalar()

    # 1. Create a strategy with strict HARD BLOCK guardrails (max 1 trade/day, 0.5% max risk) + 1 rule
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Bulk Import Test Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 10000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    rule_res = client.post(f"/api/strategies/{sid}/rules", headers=d["headers"], json={
        "rule_type": "entry", "label": "HTF Structure Clean", "is_required": True, "params": {}
    })
    assert rule_res.status_code == 200, rule_res.text
    rule_id = rule_res.json()["id"]

    cfg_res = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        "capital_base": "current_balance",
        "enforcement_mode": "block",
        "max_trades_per_day": 1,
        "max_risk_pct_per_trade": 0.5,
    })
    assert cfg_res.status_code == 200, cfg_res.text

    # 2. Create a single trade with a custom past opened_at (IST) -> verify trade + entry execution match
    custom_open = "2026-10-15T09:30:00+05:30"  # 04:00:00 UTC
    t_custom = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0998, "size": 0.10,
        "opened_at": custom_open,
    })
    assert t_custom.status_code == 200, t_custom.text
    assert t_custom.json()["opened_at"].startswith("2026-10-15T04:00:00")
    entry_exec = t_custom.json()["executions"][0]
    assert entry_exec["executed_at"].startswith("2026-10-15T04:00:00")

    # 3. Download strategy-specific Excel template -> verify dynamic rule column exists
    tpl_res = client.get(f"/api/trades/import-template?strategy_id={sid}", headers=d["headers"])
    assert tpl_res.status_code == 200, tpl_res.text
    wb = load_workbook(io.BytesIO(tpl_res.content))
    assert "Trades_Import" in wb.sheetnames
    assert "Instructions_&_Reference" in wb.sheetnames

    ws = wb["Trades_Import"]
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    assert f"Rule [{rule_id}]: HTF Structure Clean" in headers

    # 4. Fill 3 historical trades on the same day (2 closed, 1 open), exceeding max_trades_per_day=1 & max_risk=0.5%
    ws.append([
        "2026-10-10 10:00", inst_sym, "long", 1.0, 1.1000, 1.0950, 1.1100,
        "closed", 1.1100, "2026-10-10 12:30", 5.0, "", "calm", "breakout,london", "Trade 1", "PASS"
    ])
    ws.append([
        "2026-10-10 14:00", inst_sym, "short", 1.0, 1.1200, 1.1250, 1.1100,
        "closed", 1.1250, "2026-10-10 15:00", 0.0, "", "fomo", "revenge", "Trade 2", "FAIL"
    ])
    ws.append([
        "2026-10-10 16:00", inst_sym, "long", 0.5, 1.1050, 1.1000, 1.1150,
        "open", "", "", 0.0, "", "calm", "swing", "Trade 3 open", "PASS"
    ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    # 5. Upload with override_guardrails=true -> MUST succeed despite Hard Block daily limit & risk cap
    imp_res = client.post(
        "/api/trades/import",
        headers=d["headers"],
        data={"strategy_id": str(sid), "override_guardrails": "true"},
        files={"file": ("filled.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp_res.status_code == 200, imp_res.text
    body = imp_res.json()
    assert body["imported_count"] == 3
    assert body["closed_count"] == 2
    assert body["open_count"] == 1

    # Verify imported P&L (+1000 - $5 fees = +995.0, and -500.0) & condition checks persisted
    trades_list = client.get(f"/api/trades/?strategy_id={sid}", headers=d["headers"]).json()
    by_note = {t.get("notes"): t for t in trades_list}
    assert by_note["Trade 1"]["pnl_realized"] == pytest.approx(995.0, abs=0.01)
    assert by_note["Trade 1"]["commission"] == pytest.approx(5.0, abs=0.01)
    dash_imp = client.get(f"/api/dashboard/performance?strategy_ids={sid}", headers=d["headers"]).json()
    assert dash_imp["summary"]["commissions"] == pytest.approx(5.0, abs=0.01)
    assert by_note["Trade 1"]["r_multiple"] == pytest.approx(2.0, abs=0.01)
    assert by_note["Trade 1"]["condition_checks"][0]["passed"] is True
    assert by_note["Trade 2"]["pnl_realized"] == pytest.approx(-500.0, abs=0.01)
    assert by_note["Trade 2"]["condition_checks"][0]["passed"] is False
    assert by_note["Trade 3 open"]["status"] == "open"

    # 6. Verify invalid instrument fails atomically with 400 and row number
    wb_bad = load_workbook(io.BytesIO(tpl_res.content))
    wb_bad["Trades_Import"].append([
        "2026-10-11 10:00", "FAKE/ZZZ", "long", 0.1, 1.1000, "", "", "open", "", "", 0, "", "", "", "", ""
    ])
    bad_buf = io.BytesIO()
    wb_bad.save(bad_buf)
    bad_res = client.post(
        "/api/trades/import",
        headers=d["headers"],
        data={"strategy_id": str(sid), "override_guardrails": "true"},
        files={"file": ("bad.xlsx", bad_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_res.status_code == 400
    assert "Row 2" in bad_res.json()["detail"]


# ---------------- Commission, Spread (pips/$), Ongoing Swap Ledger & Custom Close Date ----------------
def test_commission_spread_swap_ledger_and_custom_close_date(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]  # pip_size=0.0001, contract_size=100000, quote_ccy=USD -> $10/pip on 1.0 lot

    # 1. Create trade with $7 commission, 1.5 pips spread ($15), deduct_spread=True, opened in the past
    t_res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"],
        "instrument_id": iid,
        "direction": "long",
        "entry_price": 1.1000,
        "stop_loss": 1.0950,
        "size": 1.0,
        "opened_at": "2026-11-20T10:00:00+05:30",
        "commission": 7.0,
        "spread_value": 1.5,
        "spread_unit": "pips",
        "deduct_spread": True,
    })
    assert t_res.status_code == 200, t_res.text
    t = t_res.json()
    tid = t["id"]
    assert t["commission"] == 7.0
    assert t["spread_usd"] == 15.0
    assert t["swap"] == 0.0

    # 2. Consistently add overnight swaps while open (-$2.50 fee, +$0.75 credit)
    s1 = client.post(f"/api/trades/{tid}/swaps", headers=d["headers"], json={
        "date": "2026-11-21", "amount": -2.50, "note": "Night 1 rollover"
    })
    assert s1.status_code == 200, s1.text
    assert s1.json()["swap"] == pytest.approx(-2.50, abs=0.01)

    s2 = client.post(f"/api/trades/{tid}/swaps", headers=d["headers"], json={
        "date": "2026-11-22", "amount": 0.75, "note": "Positive carry credit"
    })
    assert s2.status_code == 200, s2.text
    assert s2.json()["swap"] == pytest.approx(-1.75, abs=0.01)
    swap2_id = s2.json()["swap_entries"][1]["id"]

    # 3. Close position with a custom close date/time (IST) + final exit swap (-$1.25)
    # Gross P&L = +100 pips * $10 = +$1000.00
    # Net P&L = 1000.00 - 7.00 (comm) - 15.00 (spread) + (-3.00 swap) = $975.00
    close_res = client.post(f"/api/trades/{tid}/executions", headers=d["headers"], json={
        "execution_type": "exit",
        "price": 1.1100,
        "size": 1.0,
        "executed_at": "2026-11-24T18:30:00+05:30",  # 13:00:00 UTC
        "swap_amount": -1.25,
        "swap_note": "Final close rollover",
        "note": "Closed at target",
    })
    assert close_res.status_code == 200, close_res.text
    closed = close_res.json()
    assert closed["status"] == "closed"
    assert closed["closed_at"].startswith("2026-11-24T13:00:00")
    assert closed["swap"] == pytest.approx(-3.00, abs=0.01)
    assert len(closed["swap_entries"]) == 3
    assert closed["pnl_realized"] == pytest.approx(975.00, abs=0.01)

    # 4. Delete the +$0.75 swap entry -> net swap becomes -$3.75 and P&L recalculates to $974.25
    del_sw = client.delete(f"/api/trades/{tid}/swaps/{swap2_id}", headers=d["headers"])
    assert del_sw.status_code == 200, del_sw.text
    assert del_sw.json()["swap"] == pytest.approx(-3.75, abs=0.01)
    assert del_sw.json()["pnl_realized"] == pytest.approx(974.25, abs=0.01)

    # 5. Track-only spread in USD (deduct_spread=False) records spread_usd without deducting from P&L
    t2_res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"],
        "instrument_id": iid,
        "direction": "long",
        "entry_price": 1.1000,
        "size": 1.0,
        "commission": 4.0,
        "spread_value": 12.0,
        "spread_unit": "usd",
        "deduct_spread": False,
    })
    assert t2_res.status_code == 200, t2_res.text
    t2_id = t2_res.json()["id"]
    assert t2_res.json()["spread_usd"] == 12.0

    c2 = client.put(f"/api/trades/{t2_id}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.1050
    })
    assert c2.status_code == 200, c2.text
    # Gross +$500 - $4 comm (spread not deducted) = $496.00
    assert c2.json()["pnl_realized"] == pytest.approx(496.00, abs=0.01)


# ---------------- Partial Close Accounting (Dashboard, Risk Daily P&L, Zombie & Cancel Guards) ----------------
def test_partial_close_accounted_in_dashboard_and_risk_guardrails(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]

    # 1. Create an isolated strategy with $10,000 and a $200 max daily loss hard-block
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Partial Close Accounting Test",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 10000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    cfg_res = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        "capital_base": "current_balance",
        "enforcement_mode": "block",
        "max_daily_loss_usd": 200.0,
    })
    assert cfg_res.status_code == 200, cfg_res.text

    # 2. Open 1.0 lot EUR/USD-style trade at 1.1000
    t_res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0900, "size": 1.0,
    })
    assert t_res.status_code == 200, t_res.text
    tid = t_res.json()["id"]

    # 3. Partial exit 0.5 lots at 1.1050 -> books +$250.00 realized while trade remains OPEN
    ex1 = client.post(f"/api/trades/{tid}/executions", headers=d["headers"], json={
        "execution_type": "exit", "price": 1.1050, "size": 0.5, "note": "Partial take profit"
    })
    assert ex1.status_code == 200, ex1.text
    assert ex1.json()["status"] == "open"
    assert ex1.json()["pnl_realized"] == pytest.approx(250.0, abs=0.01)

    # 4. Dashboard performance MUST account for the +$250 partial realized P&L & equity point
    dash = client.get(f"/api/dashboard/performance?strategy_ids={sid}", headers=d["headers"])
    assert dash.status_code == 200, dash.text
    ddata = dash.json()
    assert ddata["total_pnl"] == pytest.approx(250.0, abs=0.01)
    assert len(ddata["equity_curve"]) == 1
    assert ddata["equity_curve"][0]["cumulative_pnl"] == pytest.approx(250.0, abs=0.01)
    assert ddata["total_trades"] == 0  # still open, not double-counted as closed

    # 5. Risk status MUST account for today's +$250 partial realized profit
    rs = client.get(f"/api/strategies/{sid}/risk-status", headers=d["headers"]).json()
    assert rs["daily"]["realized_pnl_usd"] == pytest.approx(250.0, abs=0.01)
    assert rs["daily"]["profit_usd"] == pytest.approx(250.0, abs=0.01)
    assert rs["weekly"]["realized_pnl_usd"] == pytest.approx(250.0, abs=0.01)

    # 6. Zombie 0-lot edit (reducing size to 0.50 while open) and cancelling with partial exits MUST fail (400)
    z_res = client.put(f"/api/trades/{tid}", headers=d["headers"], json={"size": 0.5})
    assert z_res.status_code == 400
    c_res = client.put(f"/api/trades/{tid}", headers=d["headers"], json={"status": "cancelled"})
    assert c_res.status_code == 400

    # 7. Second partial exit 0.25 lots at a loss (1.0800 -> -$500.00) -> net today = -$250.00 -> triggers $200 daily loss block!
    ex2 = client.post(f"/api/trades/{tid}/executions", headers=d["headers"], json={
        "execution_type": "exit", "price": 1.0800, "size": 0.25, "note": "Cut partial at loss"
    })
    assert ex2.status_code == 200, ex2.text
    assert ex2.json()["status"] == "open"
    assert ex2.json()["pnl_realized"] == pytest.approx(-250.0, abs=0.01)

    rs2 = client.get(f"/api/strategies/{sid}/risk-status", headers=d["headers"]).json()
    assert rs2["daily"]["loss_usd"] == pytest.approx(250.0, abs=0.01)

    dash2 = client.get(f"/api/dashboard/performance?strategy_ids={sid}", headers=d["headers"]).json()
    assert dash2["total_pnl"] == pytest.approx(-250.0, abs=0.01)
    assert dash2["max_drawdown"] == pytest.approx(500.0, abs=0.01)  # peak +250 -> trough -250

    blocked = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0990, "size": 0.05,
    })
    assert blocked.status_code == 400
    assert "daily loss" in blocked.json()["detail"].lower()


# ---------------- User-Friendly Activity Logs & Diff Merging ----------------
def test_friendly_activity_logs_merge_and_explain_changes(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]

    # 1. Create a strategy and update its risk guardrails
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Friendly Log Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    rc_res = client.put(f"/api/strategies/{sid}/risk-config", headers=d["headers"], json={
        "capital_base": "current_balance",
        "enforcement_mode": "block",
        "max_risk_pct_per_trade": 1.5,
        "max_trades_per_day": 3,
    })
    assert rc_res.status_code == 200, rc_res.text

    # 2. Friendly logs filtered by entity_type=strategy MUST return human-readable guardrail diff
    strat_logs = client.get("/api/logs/?entity_type=strategy&view=friendly", headers=d["headers"])
    assert strat_logs.status_code == 200, strat_logs.text
    entries = strat_logs.json()
    guard_entry = next((e for e in entries if e["entity_id"] == sid and "Risk Guardrails" in e["title"]), None)
    assert guard_entry is not None
    assert guard_entry["entity_label"] == "Friendly Log Strategy"
    changed_fields = {c["field"]: (c["before"], c["after"]) for c in guard_entry["changes"]}
    assert changed_fields["Max Risk / Trade (%)"] == ("None", "1.50%")
    assert changed_fields["Max Trades / Day"] == ("None", "3")
    assert changed_fields["Enforcement Mode"] == ("Soft Warning", "Hard Block")

    # 3. Create a trade -> friendly mode merges trade.create + db_trigger.insert into 1 entry
    t_res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 0.10,
    })
    assert t_res.status_code == 200, t_res.text
    tid = t_res.json()["id"]

    friendly_trade_logs = [
        e for e in client.get("/api/logs/?entity_type=trade&view=friendly", headers=d["headers"]).json()
        if e["entity_id"] == tid
    ]
    raw_trade_logs = [
        e for e in client.get("/api/logs/?entity_type=trade&view=raw", headers=d["headers"]).json()
        if e["entity_id"] == tid
    ]
    assert len(friendly_trade_logs) == 1
    assert "Logged New Trade" in friendly_trade_logs[0]["title"]
    assert len(raw_trade_logs) >= 2  # raw view still exposes both api + db_trigger rows


# ---------------- Broker Profile, Encrypted Credentials & Live Funding Counts ----------------
def test_strategy_broker_details_encrypted_password_and_funding_counts(client, db, test_user_data):
    d = test_user_data

    # 1. Create strategy with initial deposit
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Broker Vault Test Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 5000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    # Add a second deposit and a withdrawal to verify live counters
    client.post(f"/api/strategies/{sid}/deposits", headers=d["headers"], json={
        "kind": "deposit", "amount": 1000.0, "date": "2026-02-01", "note": "Top up"
    })
    client.post(f"/api/strategies/{sid}/deposits", headers=d["headers"], json={
        "kind": "withdrawal", "amount": 500.0, "date": "2026-03-01", "note": "First payout"
    })

    # 2. Save broker profile + encrypted password
    secret_pwd = "MT5_Super$ecret!99"
    upd = client.put(f"/api/strategies/{sid}/broker-details", headers=d["headers"], json={
        "broker_details": {
            "broker_name": "IC Markets",
            "account_type": "Raw Spread",
            "leverage": "1:500",
            "trading_platform": "MT5",
            "server_name": "ICMarketsSC-Live25",
            "login_id": "51209481",
            "regulated_in": "ASIC / FSA",
            "trust_score": 8.8,
            "support_phone": "+61 2 8014 4280",
            "contact_modes": ["Live Chat", "Email", "Phone"],
            "website_url": "https://www.icmarkets.com",
        },
        "broker_password": secret_pwd,
    })
    assert upd.status_code == 200, upd.text
    data = upd.json()
    assert data["broker_details"]["broker_name"] == "IC Markets"
    assert data["broker_details"]["trust_score"] == 8.8
    assert data["has_broker_password"] is True
    assert secret_pwd not in upd.text  # plaintext never leaked in response

    # Verify DB stores ciphertext, never plaintext
    enc_val = db.execute(text("SELECT broker_password_enc FROM strategies WHERE id=:s"), {"s": sid}).scalar()
    assert enc_val and secret_pwd not in enc_val

    # 3. Wrong account password returns 403; correct account password ("testpass") decrypts cleanly
    bad_rev = client.post(
        f"/api/strategies/{sid}/broker-credentials/reveal",
        headers=d["headers"],
        json={"account_password": "wrong_password"},
    )
    assert bad_rev.status_code == 403

    ok_rev = client.post(
        f"/api/strategies/{sid}/broker-credentials/reveal",
        headers=d["headers"],
        json={"account_password": "testpass"},
    )
    assert ok_rev.status_code == 200, ok_rev.text
    assert ok_rev.json()["password"] == secret_pwd
    assert ok_rev.json()["login_id"] == "51209481"

    # 4. Balance endpoint returns live deposit & withdrawal counts
    bal = client.get(f"/api/strategies/{sid}/balance", headers=d["headers"]).json()
    assert bal["deposit_count"] == 2
    assert bal["withdrawal_count"] == 1
    assert bal["total_deposited"] == 6000.0
    assert bal["total_withdrawn"] == 500.0


# ---------------- DST-Aware Forex Session Recording ----------------
def test_trade_records_dst_aware_forex_session(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]

    # 1. UK Summer (BST, DST active): 12:30 IST = 07:00 UTC = 08:00 London -> London session
    t_summer = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "size": 0.10,
        "opened_at": "2026-07-15T12:30:00+05:30",
    })
    assert t_summer.status_code == 200, t_summer.text
    assert t_summer.json()["forex_session"] == "London"

    # 2. UK Winter (GMT, no DST): 12:30 IST = 07:00 UTC = 07:00 London (closed), 16:00 Tokyo -> Tokyo session
    t_winter_early = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "size": 0.10,
        "opened_at": "2026-01-15T12:30:00+05:30",
    })
    assert t_winter_early.status_code == 200, t_winter_early.text
    assert t_winter_early.json()["forex_session"] == "Tokyo"
    tid = t_winter_early.json()["id"]

    # 3. UK Winter at 13:30 IST = 08:00 UTC = 08:00 London -> London session (editing opened_at updates session)
    upd = client.put(f"/api/trades/{tid}", headers=d["headers"], json={
        "opened_at": "2026-01-15T13:30:00+05:30",
    })
    assert upd.status_code == 200, upd.text
    assert upd.json()["forex_session"] == "London"

    # 4. Summer Overlap (17:30 IST = 12:00 UTC = 13:00 London + 08:00 NY) vs Winter (17:30 IST = 12:00 London, 07:00 NY)
    t_ov = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": iid, "direction": "short",
        "entry_price": 1.1000, "size": 0.10,
        "opened_at": "2026-07-15T17:30:00+05:30",
    })
    assert t_ov.status_code == 200, t_ov.text
    assert t_ov.json()["forex_session"] == "London_NY_Overlap"

    t_no_ov = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": iid, "direction": "short",
        "entry_price": 1.1000, "size": 0.10,
        "opened_at": "2026-01-15T17:30:00+05:30",
    })
    assert t_no_ov.status_code == 200, t_no_ov.text
    assert t_no_ov.json()["forex_session"] == "London"

    # 5. Filtering GET /api/trades/?session=London_NY_Overlap returns matching trades
    filtered = client.get("/api/trades/?session=London_NY_Overlap", headers=d["headers"]).json()
    assert any(t["id"] == t_ov.json()["id"] for t in filtered)
    assert all(t["forex_session"] == "London_NY_Overlap" for t in filtered)


# ---------------- Screenshot Stage Tags & Structured Post-Trade Analysis ----------------
def test_attachment_tags_and_post_trade_analysis_on_closed_trade(client, db, test_user_data):
    import csv
    import io
    import zipfile

    d = test_user_data
    iid = d["instrument_id"]

    # 1. Open and close a trade
    t_res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"], "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "take_profit": 1.1100, "size": 1.0,
    })
    assert t_res.status_code == 200, t_res.text
    tid = t_res.json()["id"]

    c_res = client.put(f"/api/trades/{tid}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.0950
    })
    assert c_res.status_code == 200, c_res.text
    locked_pnl = c_res.json()["pnl_realized"]

    # 2. Upload screenshots tagged as 'analysis' and 'sl', then re-tag 'analysis' -> 'entry'
    png_stub = b"\x89PNG\r\n\x1a\n"
    up1 = client.post(
        "/api/attachments/",
        headers=d["headers"],
        data={"owner_type": "trade", "owner_id": str(tid), "tag": "analysis", "caption": "H4 supply zone"},
        files={"file": ("h4.png", png_stub, "image/png")},
    )
    assert up1.status_code == 200, up1.text
    att1 = up1.json()
    assert att1["tag"] == "analysis"
    assert att1["caption"] == "H4 supply zone"

    up2 = client.post(
        "/api/attachments/",
        headers=d["headers"],
        data={"owner_type": "trade", "owner_id": str(tid), "tag": "sl", "caption": "Stopped out on US CPI spike"},
        files={"file": ("sl.png", png_stub, "image/png")},
    )
    assert up2.status_code == 200, up2.text
    assert up2.json()["tag"] == "sl"

    retag = client.put(
        f"/api/attachments/{att1['id']}",
        headers=d["headers"],
        json={"tag": "entry", "caption": "M15 entry confirmation"},
    )
    assert retag.status_code == 200, retag.text
    assert retag.json()["tag"] == "entry"
    assert retag.json()["caption"] == "M15 entry confirmation"

    # 3. Add structured Post-Trade Analysis to the CLOSED trade -> must succeed & preserve locked P&L
    rev_res = client.put(f"/api/trades/{tid}", headers=d["headers"], json={
        "post_trade_reason": "News / Volatility Spike",
        "post_trade_review": {
            "execution_grade": "B",
            "followed_plan": True,
            "would_take_again": False,
            "contributing_factors": ["High-Impact News", "Liquidity Sweep"],
            "what_went_well": "Clean entry structure at H4 level.",
            "what_went_wrong": "Held position straight into US CPI release.",
            "lesson_learned": "Close or trim before red-folder USD news.",
        },
    })
    assert rev_res.status_code == 200, rev_res.text
    body = rev_res.json()
    assert body["pnl_realized"] == locked_pnl
    assert body["post_trade_reason"] == "News / Volatility Spike"
    assert body["post_trade_review"]["execution_grade"] == "B"
    assert body["post_trade_review"]["followed_plan"] is True
    assert body["post_trade_review"]["reviewed_at"] is not None

    # 4. Verify Analytics ZIP exports post-trade analysis fields & screenshot tags
    exp = client.get("/api/export/analytics", headers=d["headers"])
    assert exp.status_code == 200, exp.text
    with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
        rows = list(csv.DictReader(io.StringIO(zf.read("csv/01_trades_enriched.csv").decode("utf-8"))))
        row = next(r for r in rows if int(r["trade_id"]) == tid)
        assert row["post_trade_reason"] == "News / Volatility Spike"
        assert row["execution_grade"] == "B"
        assert row["followed_plan"] == "true"
        assert row["contributing_factors"] == "High-Impact News|Liquidity Sweep"
        assert row["lesson_learned"] == "Close or trim before red-folder USD news."
        assert set(row["screenshot_tags"].split("|")) == {"entry", "sl"}

    # Clean up uploaded stub files
    client.delete(f"/api/attachments/{att1['id']}", headers=d["headers"])
    client.delete(f"/api/attachments/{up2.json()['id']}", headers=d["headers"])


# ---------------- Multi-Tab Dashboard Analytics & Metrics Help Guide ----------------
def test_advanced_dashboard_metrics_and_help_guide(client, db, test_user_data):
    d = test_user_data
    iid = d["instrument_id"]

    # 1. Isolated strategy with $10,000 funding & 1:100 broker leverage
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "Analytics Dashboard Suite Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
        "initial_deposit": 10000.0,
        "initial_deposit_date": "2026-01-01",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    client.put(f"/api/strategies/{sid}/broker-details", headers=d["headers"], json={
        "broker_details": {"broker_name": "TestBroker", "leverage": "1:100"}
    })

    # 2. Log 3 trades across 2 IST days: 2 Wins (long) + 1 Loss (short) with costs & review
    specs = [
        ("long",  "2026-11-10T13:00:00+05:30", "2026-11-10T15:00:00+05:30", 1.1000, 1.0950, 1.1100, 1.0, 5.0, -1.0, "A", True,  "Clean Setup / Followed Plan"),
        ("long",  "2026-11-10T16:00:00+05:30", "2026-11-10T18:00:00+05:30", 1.1000, 1.0950, 1.1050, 1.0, 5.0,  0.0, "B", True,  "Clean Setup / Followed Plan"),
        ("short", "2026-11-11T14:00:00+05:30", "2026-11-11T19:00:00+05:30", 1.1000, 1.1050, 1.1050, 1.0, 5.0, -2.0, "D", False, "Early Entry / FOMO"),
    ]
    for direction, op_at, cl_at, ep, sl, xp, sz, comm, sw, grade, followed, reason in specs:
        tr = client.post("/api/trades/", headers=d["headers"], json={
            "strategy_id": sid, "instrument_id": iid, "direction": direction,
            "entry_price": ep, "stop_loss": sl, "size": sz,
            "opened_at": op_at, "commission": comm, "swap": sw,
        })
        assert tr.status_code == 200, tr.text
        tid = tr.json()["id"]
        ex = client.post(f"/api/trades/{tid}/executions", headers=d["headers"], json={
            "execution_type": "exit", "price": xp, "size": sz, "executed_at": cl_at,
        })
        assert ex.status_code == 200, ex.text
        rev = client.put(f"/api/trades/{tid}", headers=d["headers"], json={
            "post_trade_reason": reason,
            "post_trade_review": {"execution_grade": grade, "followed_plan": followed},
        })
        assert rev.status_code == 200, rev.text

    # 3. Query Dashboard performance for this strategy
    res = client.get(f"/api/dashboard/performance?strategy_ids={sid}", headers=d["headers"])
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["summary"]["wins"] == 2
    assert data["summary"]["losses"] == 1
    assert data["summary"]["commissions"] == pytest.approx(15.0, abs=0.01)
    assert data["summary"]["swaps"] == pytest.approx(-3.0, abs=0.01)
    assert data["directions"]["long"]["trades"] == 2
    assert data["directions"]["short"]["trades"] == 1
    assert data["best_trade"]["pnl"] > 0
    assert data["worst_trade"]["pnl"] < 0
    assert data["risk"]["max_consecutive_wins"] == 2
    assert data["risk"]["max_consecutive_losses"] == 1
    assert data["risk"]["recovery_factor"] is not None
    assert data["risk"]["sharpe_ratio"] is not None
    assert data["risk"]["max_deposit_load_pct"] is not None and data["risk"]["max_deposit_load_pct"] > 0
    assert len(data["symbol_stats"]) == 1
    assert len(data["time"]["session_heatmap"]) == 35  # 7 days * 5 sessions
    assert len(data["time"]["period_curves"]["daily"]) == 2
    assert data["time"]["avg_loss_hold_mins"] > data["time"]["avg_win_hold_mins"]
    assert data["behavior"]["in_plan"]["trades"] == 2
    assert data["behavior"]["out_of_plan"]["trades"] == 1
    assert len(data["behavior"]["trade_count_decay"]) == 2

    # 4. Verify Help Metrics Guide articles exist
    articles = client.get("/api/help/").json()
    slugs = {a["slug"] for a in articles}
    assert "metrics-edge-profitability" in slugs
    assert "metrics-risk-survival" in slugs
    assert "metrics-symbols-time" in slugs
    assert "metrics-behavior-review" in slugs


# ---------------- Final Pre-Launch Sweep Regressions ----------------
def test_superseded_alerts_hidden_from_api(client, db, test_user_data):
    d = test_user_data
    tid = _create(client, d, "instrument_id", "long", 1.1000, stop_loss=1.0950)
    alert_service.create_alert(db, d["user_id"], "sl_hit", "Stop Loss (1.095) hit for X at 1.0949", tid)
    db.commit()

    active_before = [a for a in client.get("/api/alerts/", headers=d["headers"]).json() if a["trade_id"] == tid]
    assert len(active_before) == 1

    alert_service.rearm(db, tid, "sl_hit")
    db.commit()
    alert_service.create_alert(db, d["user_id"], "sl_hit", "Stop Loss (1.095) hit for X at 1.0940", tid)
    db.commit()

    active_after = [a for a in client.get("/api/alerts/", headers=d["headers"]).json() if a["trade_id"] == tid]
    assert len(active_after) == 1  # superseded alert excluded; only latest breach shown


def test_create_trade_rejects_preclosed_status(client, test_user_data):
    d = test_user_data
    res = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": d["strategy_id"],
        "instrument_id": d["instrument_id"],
        "direction": "long",
        "status": "closed",
        "entry_price": 1.1000,
        "size": 1.0,
    })
    assert res.status_code == 422


def test_restore_validation_returns_400_and_preferences_roundtrip(client, db, test_user_data):
    import io
    import json
    import zipfile

    d = test_user_data

    # 1. Invalid restore ZIP with an unmapped strategy_id must return 400 (not 500)
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("trades.json", json.dumps([{
            "id": 999, "strategy_id": 888888, "instrument_id": d["instrument_id"],
            "direction": "long", "status": "open", "entry_price": 1.1, "size": 1.0,
            "future_unknown_col": "ignored"
        }]))
    bad_zip.seek(0)

    r_bad = client.post(
        "/api/restore/",
        headers=d["headers"],
        data={"password": "testpass"},
        files={"file": ("broken.zip", bad_zip.getvalue(), "application/zip")},
    )
    assert r_bad.status_code == 400, r_bad.text
    assert "unmapped strategy" in r_bad.json()["detail"].lower()

    # 2. Save preferences -> download backup -> verify user_preferences.json is included
    p_put = client.put("/api/settings/preferences", headers=d["headers"], json={
        "theme": "light",
        "default_strategy_ids": [d["strategy_id"]],
        "refresh_secs": 45,
    })
    assert p_put.status_code == 200, p_put.text

    b_res = client.get("/api/backup/download", headers=d["headers"])
    assert b_res.status_code == 200, b_res.text
    with zipfile.ZipFile(io.BytesIO(b_res.content), "r") as zf:
        assert "user_preferences.json" in zf.namelist()
        prefs_dump = json.loads(zf.read("user_preferences.json").decode("utf-8"))
        assert len(prefs_dump) == 1
        assert prefs_dump[0]["refresh_secs"] == 45
        assert prefs_dump[0]["theme"] == "light"


# ---------------- CESTR Typed Strategy Rules (C / E / S / T / R) ----------------
def test_cestr_typed_rules_evaluation_dashboard_and_export(client, db, test_user_data):
    import csv
    import io
    import zipfile

    d = test_user_data
    iid = d["instrument_id"]

    # 1. Create dedicated strategy
    s_res = client.post("/api/strategies/", headers=d["headers"], json={
        "name": "CESTR Typed Playbook Strategy",
        "market": "FOREX",
        "funding_mode": "non_systematic",
    })
    assert s_res.status_code == 200, s_res.text
    sid = s_res.json()["id"]

    # 2. Define 5 typed CESTR rules across all pillars and data types
    rule_specs = [
        ("condition", "Market Structure Break", True,  {"data_type": "percent", "operator": ">=", "target_value": 30}),
        ("entry",     "Entry Trigger Pattern",  True,  {"data_type": "choice",  "options": ["Engulfing", "Directional Pressure", "Liquidity Sweep"], "match_mode": "any"}),
        ("stop",      "SL Buffer Pips",         True,  {"data_type": "number",  "operator": "between", "target_value": 5, "target_max": 15, "unit": "pips"}),
        ("target",    "Structure Word",         False, {"data_type": "text",    "operator": "equals", "target_value": "New LL"}),
        ("risk",      "News Clear",             True,  {"data_type": "boolean", "true_label": "Confirmed", "false_label": "Blocked"}),
    ]
    rule_ids = {}
    for rtype, label, req, params in rule_specs:
        rr = client.post(f"/api/strategies/{sid}/rules", headers=d["headers"], json={
            "rule_type": rtype, "label": label, "is_required": req, "params": params,
        })
        assert rr.status_code == 200, rr.text
        rule_ids[rtype] = rr.json()["id"]

    # 3. Trade 1: All rules PASS (35% >= 30%, Liquidity Sweep, 8 pips in 5..15, New LL, Confirmed)
    t1 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 1.0,
        "condition_checks": [
            {"rule_id": rule_ids["condition"], "actual_value": "35"},
            {"rule_id": rule_ids["entry"],     "actual_value": "Liquidity Sweep"},
            {"rule_id": rule_ids["stop"],      "actual_value": "8"},
            {"rule_id": rule_ids["target"],    "actual_value": "New LL"},
            {"rule_id": rule_ids["risk"],      "actual_value": "Confirmed"},
        ],
    })
    assert t1.status_code == 200, t1.text
    t1_data = t1.json()
    assert t1_data["rule_violations"] == {}
    checks_t1 = {c["rule_id"]: c for c in t1_data["condition_checks"]}
    assert all(c["passed"] is True for c in checks_t1.values())
    assert checks_t1[rule_ids["condition"]]["actual_value"] == "35"
    assert checks_t1[rule_ids["entry"]]["actual_value"] == "Liquidity Sweep"

    # Close Trade 1 at a profit (+$500)
    c1 = client.put(f"/api/trades/{t1_data['id']}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.1050,
    })
    assert c1.status_code == 200, c1.text

    # 4. Trade 2: Fails Condition (18% < 30%) & Entry (Random Candle) -> still saves, auto-marks FAIL, logs violations
    t2 = client.post("/api/trades/", headers=d["headers"], json={
        "strategy_id": sid, "instrument_id": iid, "direction": "long",
        "entry_price": 1.1000, "stop_loss": 1.0950, "size": 1.0,
        "condition_checks": [
            {"rule_id": rule_ids["condition"], "actual_value": "18"},
            {"rule_id": rule_ids["entry"],     "actual_value": "Random Candle"},
            {"rule_id": rule_ids["stop"],      "actual_value": "10"},
            {"rule_id": rule_ids["risk"],      "actual_value": "Confirmed"},
        ],
    })
    assert t2.status_code == 200, t2.text
    t2_data = t2.json()
    checks_t2 = {c["rule_id"]: c for c in t2_data["condition_checks"]}
    assert checks_t2[rule_ids["condition"]]["passed"] is False
    assert checks_t2[rule_ids["condition"]]["actual_value"] == "18"
    assert checks_t2[rule_ids["entry"]]["passed"] is False
    assert f"rule_{rule_ids['condition']}" in t2_data["rule_violations"]
    assert "18%" in t2_data["rule_violations"][f"rule_{rule_ids['condition']}"]
    assert f"rule_{rule_ids['entry']}" in t2_data["rule_violations"]

    # Close Trade 2 at a loss (-$300)
    c2 = client.put(f"/api/trades/{t2_data['id']}", headers=d["headers"], json={
        "direction": "long", "status": "closed", "exit_price": 1.0970,
    })
    assert c2.status_code == 200, c2.text

    # 5. Dashboard behavior.rule_stats reflects Passed (+$500, 100%) vs Failed (-$300, 0%) for Market Structure Break
    dash = client.get(f"/api/dashboard/performance?strategy_ids={sid}", headers=d["headers"])
    assert dash.status_code == 200, dash.text
    rstats = {r["rule_id"]: r for r in dash.json()["behavior"]["rule_stats"]}
    cond_stat = rstats[rule_ids["condition"]]
    assert cond_stat["passed_trades"] == 1 and cond_stat["passed_pnl"] == pytest.approx(500.0, abs=0.01)
    assert cond_stat["failed_trades"] == 1 and cond_stat["failed_pnl"] == pytest.approx(-300.0, abs=0.01)

    # 6. Analytics ZIP exports actual_value in 03_trade_condition_checks.csv and rule_spec in 07_strategies_and_rules.csv
    exp = client.get(f"/api/export/analytics?strategy_id={sid}", headers=d["headers"])
    assert exp.status_code == 200, exp.text
    with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
        ck_rows = list(csv.DictReader(io.StringIO(zf.read("csv/03_trade_condition_checks.csv").decode("utf-8"))))
        assert any(int(r["trade_id"]) == t1_data["id"] and r["actual_value"] == "35" and r["passed"] == "true" for r in ck_rows)
        assert any(int(r["trade_id"]) == t2_data["id"] and r["actual_value"] == "18" and r["passed"] == "false" for r in ck_rows)

        sr_rows = list(csv.DictReader(io.StringIO(zf.read("csv/07_strategies_and_rules.csv").decode("utf-8"))))
        assert any(int(r["rule_id"]) == rule_ids["condition"] and ">= 30%" in r["rule_spec"] for r in sr_rows)


# ---------------- Instrument Behaviour & Character Study ----------------
def test_instrument_behaviour_study_analytics_excel_and_backup_roundtrip(client, db, test_user_data):
    import io
    import zipfile
    from openpyxl import load_workbook

    d = test_user_data
    iid = d["instrument_id"]

    # 1. Create a Fib Retracement Depth study on the test pair
    st_res = client.post("/api/studies/", headers=d["headers"], json={
        "instrument_id": iid,
        "name": "Trending Fib Retracement Depth",
        "category": "Pullback & Fib",
        "timeframes": ["H1", "H4"],
        "primary_metric": {"label": "Retracement Depth", "data_type": "percent", "unit": "%", "bucket_size": 10},
        "extra_fields": [
            {"key": "outcome", "label": "After Pullback", "data_type": "choice", "options": ["Trend Continued", "Full Reversal"]},
        ],
    })
    assert st_res.status_code == 200, st_res.text
    study_id = st_res.json()["id"]

    # 2. Log 4 observations across H1 and H4
    samples_payload = [
        ("2026-07-10T14:00:00+05:30", "H1", "Trending", "52", "Trend Continued"),
        ("2026-07-12T18:00:00+05:30", "H4", "Trending", "55", "Trend Continued"),
        ("2026-07-15T13:30:00+05:30", "H4", "Trending", "58", "Trend Continued"),
        ("2026-07-20T15:00:00+05:30", "H1", "Trending", "72", "Full Reversal"),
    ]
    sample_ids = []
    for obs_at, tf, reg, val, outcome in samples_payload:
        r = client.post(f"/api/studies/{study_id}/samples", headers=d["headers"], json={
            "observed_at": obs_at, "timeframe": tf, "market_regime": reg,
            "primary_value": val, "extra_values": {"outcome": outcome},
        })
        assert r.status_code == 200, r.text
        sample_ids.append(r.json()["id"])

    # 3. Verify statistical summary: coverage dates, mode bucket (50-60%), median, and H4 slice
    sm = client.get(f"/api/studies/{study_id}/summary", headers=d["headers"]).json()
    assert sm["sample_count"] == 4
    assert sm["date_from_ist"] == "2026-07-10"
    assert sm["date_to_ist"] == "2026-07-20"
    assert sm["peak_bucket"]["bucket"] == "50–60%"
    assert sm["peak_bucket"]["count"] == 3
    assert sm["numeric_stats"]["median"] == pytest.approx(56.5, abs=0.01)

    sm_h4 = client.get(f"/api/studies/{study_id}/summary?timeframe=H4", headers=d["headers"]).json()
    assert sm_h4["sample_count"] == 2
    assert sm_h4["numeric_stats"]["median"] == pytest.approx(56.5, abs=0.01)

    # 4. Download Excel template, append 2 rows, bulk import, and export study workbook
    tpl = client.get(f"/api/studies/{study_id}/import-template", headers=d["headers"])
    assert tpl.status_code == 200, tpl.text
    wb = load_workbook(io.BytesIO(tpl.content))
    ws = wb["Samples_Import"]
    ws.append(["2026-08-01 14:00", "H4", "Trending", "54", "Trend Continued", "Clean H4 OB"])
    ws.append(["2026-08-05 15:00", "H1", "Sideways", "63", "Trend Continued", "London pullback"])
    buf = io.BytesIO()
    wb.save(buf)

    imp = client.post(
        f"/api/studies/{study_id}/import",
        headers=d["headers"],
        files={"file": ("study.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp.status_code == 200, imp.text
    assert imp.json()["imported_count"] == 2

    exp = client.get(f"/api/studies/{study_id}/export", headers=d["headers"])
    assert exp.status_code == 200, exp.text
    wb_exp = load_workbook(io.BytesIO(exp.content))
    assert wb_exp.sheetnames == ["Summary", "Samples"]
    assert wb_exp["Samples"].max_row == 7  # header + 6 samples

    # 5. Attach chart screenshot to a sample and verify backup ZIP contains studies + samples
    png_stub = b"\x89PNG\r\n\x1a\n"
    up = client.post(
        "/api/attachments/",
        headers=d["headers"],
        data={"owner_type": "study_sample", "owner_id": str(sample_ids[0])},
        files={"file": ("fib.png", png_stub, "image/png")},
    )
    assert up.status_code == 200, up.text
    att_id = up.json()["id"]

    b_res = client.get("/api/backup/download", headers=d["headers"])
    assert b_res.status_code == 200, b_res.text
    with zipfile.ZipFile(io.BytesIO(b_res.content), "r") as zf:
        assert "instrument_studies.json" in zf.namelist()
        assert "study_samples.json" in zf.namelist()

    client.delete(f"/api/attachments/{att_id}", headers=d["headers"])
