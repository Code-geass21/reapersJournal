import csv
import io
import json
import os
import tempfile
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.user import User
from app.utils import cestr_rules
from app.utils.forex_sessions import get_forex_session as _forex_session

IST = timezone(timedelta(hours=5, minutes=30))
ZERO = Decimal("0")
DIRECT_USD_QUOTES = {"EUR", "GBP", "AUD", "NZD"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _table_exists(db: Session, table_name: str) -> bool:
    return bool(db.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": f"public.{table_name}"}).scalar())


def _pick(row: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    return default


def _d(val: Any) -> Optional[Decimal]:
    if val is None or val == "":
        return None
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _q(val: Optional[Decimal], places: int = 4) -> Optional[Decimal]:
    if val is None:
        return None
    fmt = Decimal("1") if places == 0 else Decimal("1." + ("0" * places))
    return val.quantize(fmt, rounding=ROUND_HALF_UP)


def _csv_num(val: Optional[Decimal], places: Optional[int] = None) -> str:
    if val is None:
        return ""
    v = _q(val, places) if places is not None else val
    return format(v, "f")


def _xl_num(val: Optional[Decimal], places: Optional[int] = None) -> Optional[float]:
    if val is None:
        return None
    v = _q(val, places) if places is not None else val
    return float(v)


def _to_utc(dt: Any) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return datetime(dt.year, dt.month, dt.day, tzinfo=IST).astimezone(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_utc(dt: Any) -> str:
    u = _to_utc(dt)
    return u.isoformat() if u else ""


def _iso_ist(dt: Any) -> str:
    u = _to_utc(dt)
    return u.astimezone(IST).isoformat() if u else ""


def _fmt_ist_human(dt: Any) -> str:
    u = _to_utc(dt)
    return u.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S") if u else ""


def _parse_ist_bound(date_str: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not date_str:
        return None
    try:
        parsed = date.fromisoformat(date_str.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid date format '{date_str}'. Use YYYY-MM-DD.")
    if end_of_day:
        dt_ist = datetime(parsed.year, parsed.month, parsed.day, 23, 59, 59, 999999, tzinfo=IST)
    else:
        dt_ist = datetime(parsed.year, parsed.month, parsed.day, 0, 0, 0, 0, tzinfo=IST)
    return dt_ist.astimezone(timezone.utc)


def _resolve_live_price(price_rows: List[Dict[str, Any]], provider_symbol: str) -> Tuple[Optional[Decimal], Optional[datetime]]:
    if not provider_symbol:
        return None, None
    target = provider_symbol.upper().strip()
    alt = target.replace("=X", "").replace("/", "")
    for row in price_rows:
        ps = str(_pick(row, "provider_symbol", "symbol", default="")).upper().strip()
        ps_norm = ps.replace("=X", "").replace("/", "")
        if ps == target or ps_norm == alt:
            return _d(_pick(row, "price", "last_price")), _to_utc(_pick(row, "fetched_at", "updated_at"))
    return None, None


def _resolve_usd_multiplier(
    quote_ccy: Optional[str],
    price_rows: List[Dict[str, Any]],
    fallback_pair_symbol: Optional[str] = None,
    fallback_pair_price: Optional[Decimal] = None,
) -> Optional[Decimal]:
    ccy = (quote_ccy or "USD").upper().strip()
    if ccy == "USD":
        return Decimal("1")

    if ccy in DIRECT_USD_QUOTES:
        candidates = (f"{ccy}USD=X", f"{ccy}/USD", f"{ccy}USD")
        for sym in candidates:
            px, _ = _resolve_live_price(price_rows, sym)
            if px and px > ZERO:
                return px
    else:
        candidates = (f"USD{ccy}=X", f"USD/{ccy}", f"USD{ccy}")
        for sym in candidates:
            px, _ = _resolve_live_price(price_rows, sym)
            if px and px > ZERO:
                return Decimal("1") / px

    # Fallback: if the instrument itself is USD/{CCY}, its own price converts quote_ccy -> USD
    if fallback_pair_symbol and fallback_pair_price and fallback_pair_price > ZERO:
        clean_sym = fallback_pair_symbol.upper().replace("/", "").replace("=X", "")
        if clean_sym == f"USD{ccy}":
            return Decimal("1") / fallback_pair_price
        if clean_sym == f"{ccy}USD":
            return fallback_pair_price
    return None


def _rows_to_csv_bytes(headers: List[str], rows: List[Dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore", quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        clean = {}
        for h in headers:
            v = row.get(h)
            if v is None:
                clean[h] = ""
            elif isinstance(v, bool):
                clean[h] = "true" if v else "false"
            else:
                clean[h] = v
        writer.writerow(clean)
    return buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Excel Styling & Workbook Builder
# ---------------------------------------------------------------------------

def _style_sheet(ws, col_formats: Optional[Dict[int, str]] = None, bold_last_row: bool = False) -> None:
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="22D3EE")
    total_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    total_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    thin_border = Border(
        bottom=Side(style="thin", color="CBD5E1"),
    )

    max_row = ws.max_row
    max_col = ws.max_column
    if max_row < 1 or max_col < 1:
        return

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(max_col)}{max_row}"

    for col_idx in range(1, max_col + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r in range(2, max_row + 1):
        is_total = bold_last_row and (r == max_row)
        for c in range(1, max_col + 1):
            cell = ws.cell(row=r, column=c)
            if is_total:
                cell.fill = total_fill
                cell.font = total_font
            else:
                cell.font = body_font
                cell.border = thin_border
            if col_formats and c in col_formats and cell.value is not None:
                cell.number_format = col_formats[c]

    for col_idx in range(1, max_col + 1):
        max_len = 0
        for r in range(1, min(max_row, 500) + 1):
            val = ws.cell(row=r, column=col_idx).value
            if val is not None:
                s = str(val).split("\n")[0]
                if len(s) > max_len:
                    max_len = len(s)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 10), 42)


def _build_excel_bytes(
    summary_rows: List[Dict[str, Any]],
    grand_total: Dict[str, Any],
    trade_excel_rows: List[Dict[str, Any]],
    single_strategy_rule_cols: List[Tuple[int, str]],
    exec_rows: List[Dict[str, Any]],
    funding_rows: List[Dict[str, Any]],
    check_rows: List[Dict[str, Any]],
) -> bytes:
    wb = Workbook()

    # ---------------- Sheet 1: Transaction Summary ----------------
    ws_sum = wb.active
    ws_sum.title = "Transaction Summary"
    sum_headers = [
        "Strategy", "Status", "Funding Mode",
        "Total Deposits (USD)", "Total Withdrawals (USD)", "Net Funding (USD)",
        "Total Trades", "Closed", "Open", "Cancelled",
        "Wins", "Losses", "Breakeven", "Win Rate %",
        "Gross Profit (USD)", "Gross Loss (USD)", "Profit Factor", "Expectancy (USD)",
        "Net Cost Drag (USD)", "Net Realized P&L (USD)", "Current Balance (USD)", "Return on Net Funding %",
        "Total Commissions (USD)", "Total Spread (USD)", "Total Net Swap (USD)", "Total Other Fees (USD)",
    ]
    ws_sum.append(sum_headers)
    for r in summary_rows + [grand_total]:
        ws_sum.append([
            r["strategy_name"], r["status"], r["funding_mode"],
            _xl_num(r["total_deposits"], 2), _xl_num(r["total_withdrawals"], 2), _xl_num(r["net_funding"], 2),
            r["total_trades"], r["closed_trades"], r["open_trades"], r["cancelled_trades"],
            r["wins"], r["losses"], r["breakevens"], _xl_num(r["win_rate_pct"], 2),
            _xl_num(r["gross_profit"], 2), _xl_num(r["gross_loss"], 2), _xl_num(r["profit_factor"], 2), _xl_num(r["expectancy"], 2),
            _xl_num(r["total_fees"], 2), _xl_num(r["net_realized_pnl"], 2), _xl_num(r["current_balance"], 2),
            _xl_num(r["return_on_funding_pct"], 2),
            _xl_num(r["total_commissions"], 2), _xl_num(r["total_spread_usd"], 2),
            _xl_num(r["total_swaps"], 2), _xl_num(r["total_other_fees"], 2),
        ])
    _style_sheet(
        ws_sum,
        col_formats={
            4: "#,##0.00", 5: "#,##0.00", 6: "#,##0.00",
            14: "0.00", 15: "#,##0.00", 16: "#,##0.00", 17: "0.00", 18: "#,##0.00",
            19: "#,##0.00", 20: "#,##0.00", 21: "#,##0.00", 22: "0.00",
            23: "#,##0.00", 24: "#,##0.00", 25: "#,##0.00", 26: "#,##0.00",
        },
        bold_last_row=True,
    )

    # ---------------- Sheet 2: Trades ----------------
    ws_tr = wb.create_sheet("Trades")
    base_trade_cols = [
        ("trade_id", "Trade ID"),
        ("strategy_name", "Strategy"),
        ("symbol", "Pair"),
        ("direction", "Direction"),
        ("status", "Status"),
        ("outcome", "Outcome"),
        ("opened_at_ist_fmt", "Opened (IST)"),
        ("closed_at_ist_fmt", "Closed (IST)"),
        ("hold_duration_mins", "Hold (Mins)"),
        ("forex_session", "Session"),
        ("entry_price", "Entry Price"),
        ("weighted_exit_price", "Avg Exit Price"),
        ("total_lots", "Total Lots"),
        ("exited_lots", "Exited Lots"),
        ("open_lots", "Open Lots"),
        ("exit_count", "Exit Count"),
        ("is_partial_exit", "Partial Exit"),
        ("initial_stop_loss", "Initial SL"),
        ("stop_loss", "Final SL"),
        ("take_profit", "Take Profit"),
        ("sl_was_moved", "SL Moved"),
        ("sl_move_pips", "SL Move (Pips)"),
        ("initial_risk_pips", "Init Risk (Pips)"),
        ("initial_risk_usd", "Init Risk (USD)"),
        ("risk_pct_of_balance", "Risk % of Bal"),
        ("planned_reward_pips", "Planned Reward (Pips)"),
        ("planned_rr", "Planned R:R"),
        ("realized_pips", "Realized Pips"),
        ("gross_pnl_usd", "Gross P&L (USD)"),
        ("commission_usd", "Commission (USD)"),
        ("spread_value", "Spread Value"),
        ("spread_unit", "Spread Unit"),
        ("spread_usd", "Spread (USD)"),
        ("deduct_spread", "Spread Deducted"),
        ("swap_usd", "Swap (USD)"),
        ("fees_usd", "Other Fees (USD)"),
        ("total_cost_drag_usd", "Net Cost Drag (USD)"),
        ("fee_drag_pct", "Cost Drag %"),
        ("net_pnl_usd", "Net P&L (USD)"),
        ("unrealized_pips", "Unrealized Pips"),
        ("unrealized_pnl_usd", "Unrealized P&L (USD)"),
        ("r_multiple", "R-Multiple"),
        ("r_capture_ratio", "R Capture Ratio"),
        ("strategy_balance_before_usd", "Balance Before (USD)"),
        ("cumulative_strategy_pnl_usd", "Cum. Strategy P&L (USD)"),
        ("strategy_drawdown_usd", "Strategy Drawdown (USD)"),
        ("prior_streak", "Prior Streak"),
        ("checklist_compliance_pct", "Checklist %"),
        ("violation_count", "Violations"),
        ("sl_alert_touches", "SL Alerts"),
        ("tp_alert_touches", "TP Alerts"),
        ("screenshot_count", "Screenshots"),
        ("screenshot_tags", "Screenshot Tags"),
        ("emotion", "Emotion"),
        ("tags", "Tags"),
        ("notes", "Notes"),
        ("post_trade_reason", "Post-Trade Reason"),
        ("execution_grade", "Grade"),
        ("followed_plan", "Followed Plan"),
        ("would_take_again", "Would Take Again"),
        ("contributing_factors", "Contributing Factors"),
        ("what_went_well", "What Went Well"),
        ("what_went_wrong", "What Went Wrong"),
        ("lesson_learned", "Lesson Learned"),
    ]
    rule_headers = [f"Rule: {label}" for _, label in single_strategy_rule_cols]
    ws_tr.append([lbl for _, lbl in base_trade_cols] + rule_headers)

    for r in trade_excel_rows:
        followed_plan_val = (
            "Yes" if r["followed_plan"] is True
            else ("No" if r["followed_plan"] is False else "—")
        )
        would_take_again_val = (
            "Yes" if r["would_take_again"] is True
            else ("No" if r["would_take_again"] is False else "—")
        )
        row_vals = [
            r["trade_id"], r["strategy_name"], r["symbol"], r["direction"], r["status"], r["outcome"],
            r["opened_at_ist_fmt"], r["closed_at_ist_fmt"], _xl_num(r["hold_duration_mins"], 2), r["forex_session"],
            _xl_num(r["entry_price"], 5), _xl_num(r["weighted_exit_price"], 5),
            _xl_num(r["total_lots"], 2), _xl_num(r["exited_lots"], 2), _xl_num(r["open_lots"], 2),
            r["exit_count"], "Yes" if r["is_partial_exit"] else "No",
            _xl_num(r["initial_stop_loss"], 5), _xl_num(r["stop_loss"], 5), _xl_num(r["take_profit"], 5),
            "Yes" if r["sl_was_moved"] else "No", _xl_num(r["sl_move_pips"], 2),
            _xl_num(r["initial_risk_pips"], 2), _xl_num(r["initial_risk_usd"], 2), _xl_num(r["risk_pct_of_balance"], 2),
            _xl_num(r["planned_reward_pips"], 2), _xl_num(r["planned_rr"], 2),
            _xl_num(r["realized_pips"], 2), _xl_num(r["gross_pnl_usd"], 2),
            _xl_num(r["commission_usd"], 2), _xl_num(r["spread_value"], 2), r["spread_unit"],
            _xl_num(r["spread_usd"], 2), "Yes" if r["deduct_spread"] else "No",
            _xl_num(r["swap_usd"], 2), _xl_num(r["fees_usd"], 2),
            _xl_num(r["total_cost_drag_usd"], 2), _xl_num(r["fee_drag_pct"], 2),
            _xl_num(r["net_pnl_usd"], 2), _xl_num(r["unrealized_pips"], 2), _xl_num(r["unrealized_pnl_usd"], 2),
            _xl_num(r["r_multiple"], 2), _xl_num(r["r_capture_ratio"], 2),
            _xl_num(r["strategy_balance_before_usd"], 2), _xl_num(r["cumulative_strategy_pnl_usd"], 2),
            _xl_num(r["strategy_drawdown_usd"], 2), r["prior_streak"],
            _xl_num(r["checklist_compliance_pct"], 1), r["violation_count"],
            r["sl_alert_touches"], r["tp_alert_touches"],
            r["screenshot_count"], r["screenshot_tags"],
            r["emotion"], r["tags"], r["notes"],
            r["post_trade_reason"], r["execution_grade"], followed_plan_val, would_take_again_val,
            r["contributing_factors"], r["what_went_well"], r["what_went_wrong"], r["lesson_learned"],
        ]
        if single_strategy_rule_cols:
            check_map = r.get("_rule_pass_map", {})
            val_map = r.get("_rule_val_map", {})
            for rid, _ in single_strategy_rule_cols:
                passed = check_map.get(rid)
                aval = val_map.get(rid)
                status_txt = "PASS" if passed is True else ("FAIL" if passed is False else "—")
                row_vals.append(f"{status_txt} ({aval})" if (aval and status_txt != "—") else status_txt)
        ws_tr.append(row_vals)

    _style_sheet(
        ws_tr,
        col_formats={
            9: "#,##0.00", 11: "0.00000", 12: "0.00000", 13: "0.00", 14: "0.00", 15: "0.00",
            18: "0.00000", 19: "0.00000", 20: "0.00000", 22: "0.00", 23: "0.00",
            24: "#,##0.00", 25: "0.00", 26: "0.00", 27: "0.00", 28: "0.00",
            29: "#,##0.00", 30: "#,##0.00", 31: "0.00", 33: "#,##0.00",
            35: "#,##0.00", 36: "#,##0.00", 37: "#,##0.00", 38: "0.00",
            39: "#,##0.00", 40: "0.00", 41: "#,##0.00", 42: "0.00", 43: "0.00",
            44: "#,##0.00", 45: "#,##0.00", 46: "#,##0.00", 48: "0.0",
        },
    )

    # ---------------- Sheet 3: Executions ----------------
    ws_ex = wb.create_sheet("Executions")
    ws_ex.append([
        "Execution ID", "Trade ID", "Strategy", "Pair", "Direction", "Execution Type",
        "Executed At (IST)", "Price", "Lots", "Chunk Pips", "Chunk Quote P&L",
        "Locked FX Rate (to USD)", "Rate Source", "Chunk USD P&L", "Hold (Mins)", "Note",
    ])
    for r in exec_rows:
        ws_ex.append([
            r["execution_id"], r["trade_id"], r["strategy_name"], r["symbol"], r["direction"], r["execution_type"],
            r["_executed_at_ist_fmt"], _xl_num(_d(r["price"]), 5), _xl_num(_d(r["lots"]), 2),
            _xl_num(_d(r["chunk_pips"]), 2), _xl_num(_d(r["chunk_quote_pnl"]), 2),
            _xl_num(_d(r["exchange_rate"]), 10), r["rate_source"], _xl_num(_d(r["chunk_usd_pnl"]), 2),
            _xl_num(_d(r["hold_duration_mins"]), 2), r["note"],
        ])
    _style_sheet(
        ws_ex,
        col_formats={8: "0.00000", 9: "0.00", 10: "0.00", 11: "#,##0.00", 12: "0.0000000000", 14: "#,##0.00", 15: "#,##0.00"},
    )

    # ---------------- Sheet 4: Funding Transactions ----------------
    ws_fn = wb.create_sheet("Funding Transactions")
    ws_fn.append([
        "Transaction ID", "Strategy", "Timestamp (IST)", "Kind",
        "Amount (USD)", "Signed Cashflow (USD)", "Cumulative Net Funding (USD)", "Note",
    ])
    for r in funding_rows:
        ws_fn.append([
            r["transaction_id"], r["strategy_name"], r["_timestamp_ist_fmt"], r["kind"],
            _xl_num(_d(r["amount_usd"]), 2), _xl_num(_d(r["signed_cashflow_usd"]), 2),
            _xl_num(_d(r["cumulative_strategy_funding_usd"]), 2), r["note"],
        ])
    _style_sheet(ws_fn, col_formats={5: "#,##0.00", 6: "#,##0.00", 7: "#,##0.00"})

    # ---------------- Sheet 5: Rule Checks ----------------
    ws_ck = wb.create_sheet("Rule Checks")
    ws_ck.append([
        "Check ID", "Trade ID", "Strategy", "Pair", "Rule ID", "Rule Type",
        "Rule Label", "Required", "Passed", "Actual Value", "Note",
    ])
    for r in check_rows:
        ws_ck.append([
            r["check_id"], r["trade_id"], r["strategy_name"], r["symbol"], r["rule_id"], r["rule_type"],
            r["rule_label"], "Yes" if r["is_required"] else "No",
            "PASS" if r["passed"] is True else ("FAIL" if r["passed"] is False else "—"),
            r.get("actual_value") or "",
            r["note"],
        ])
    _style_sheet(ws_ck)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Main Export Builder
# ---------------------------------------------------------------------------

def build_analytics_bundle(
    db: Session,
    current_user: User,
    strategy_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Tuple[str, str]:
    start_utc = _parse_ist_bound(start_date, end_of_day=False)
    end_utc = _parse_ist_bound(end_date, end_of_day=True)
    if start_utc and end_utc and start_utc > end_utc:
        raise HTTPException(status_code=400, detail="start_date cannot be after end_date.")

    # 1. Load Strategies (active + archived) owned by user
    strat_sql = "SELECT * FROM strategies WHERE user_id = :uid"
    strat_params: Dict[str, Any] = {"uid": current_user.id}
    if strategy_id is not None:
        strat_sql += " AND id = :sid"
        strat_params["sid"] = strategy_id
    strat_sql += " ORDER BY id ASC"
    strategies = [dict(r) for r in db.execute(text(strat_sql), strat_params).mappings().all()]

    if strategy_id is not None and not strategies:
        raise HTTPException(status_code=404, detail="Strategy not found.")

    strategy_map: Dict[int, Dict[str, Any]] = {s["id"]: s for s in strategies}
    strategy_ids = list(strategy_map.keys())

    # 2. Load Strategy Rules
    rules: List[Dict[str, Any]] = []
    if strategy_ids and _table_exists(db, "strategy_rules"):
        rules = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM strategy_rules WHERE strategy_id = ANY(:sids) ORDER BY strategy_id ASC, id ASC"),
                {"sids": strategy_ids},
            ).mappings().all()
        ]
    rule_map: Dict[int, Dict[str, Any]] = {r["id"]: r for r in rules}
    rules_by_strategy: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in rules:
        rules_by_strategy[r["strategy_id"]].append(r)

    # 3. Load Instruments (all active + archived so historical trades always resolve)
    instruments = [
        dict(r)
        for r in db.execute(text("SELECT * FROM instruments ORDER BY id ASC")).mappings().all()
    ]
    inst_map: Dict[int, Dict[str, Any]] = {i["id"]: i for i in instruments}

    # 4. Load Price Cache (latest first so staleness/duplicate lookups pick freshest)
    price_rows: List[Dict[str, Any]] = []
    if _table_exists(db, "price_cache"):
        price_rows = [
            dict(r)
            for r in db.execute(text("SELECT * FROM price_cache ORDER BY fetched_at DESC NULLS LAST")).mappings().all()
        ]

    # 5. Load Funding Transactions (all time for selected strategies, for accurate running balance)
    deposits_all: List[Dict[str, Any]] = []
    if strategy_ids and _table_exists(db, "strategy_deposits"):
        deposits_all = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM strategy_deposits WHERE strategy_id = ANY(:sids) ORDER BY id ASC"),
                {"sids": strategy_ids},
            ).mappings().all()
        ]
    deposits_all.sort(
        key=lambda r: (_to_utc(_pick(r, "date", "deposited_at", "deposit_date", "created_at")) or datetime.min.replace(tzinfo=timezone.utc), r["id"])
    )

    # 6. Load ALL Trades for selected strategies (chronological) BEFORE date filtering
    #    so running balances, drawdowns, and streaks stay mathematically exact.
    trades_all: List[Dict[str, Any]] = []
    if strategy_ids:
        trades_all = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM trades WHERE user_id = :uid AND strategy_id = ANY(:sids) ORDER BY opened_at ASC NULLS LAST, id ASC"),
                {"uid": current_user.id, "sids": strategy_ids},
            ).mappings().all()
        ]
    all_trade_ids = [t["id"] for t in trades_all]

    # 7. Load Child Tables (executions, condition checks, alerts, attachments, news)
    execs_by_trade: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    if all_trade_ids and _table_exists(db, "trade_executions"):
        raw_execs = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM trade_executions WHERE trade_id = ANY(:tids) ORDER BY executed_at ASC NULLS LAST, id ASC"),
                {"tids": all_trade_ids},
            ).mappings().all()
        ]
        for ex in raw_execs:
            execs_by_trade[ex["trade_id"]].append(ex)

    checks_by_trade: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    if all_trade_ids and _table_exists(db, "trade_condition_checks"):
        raw_checks = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM trade_condition_checks WHERE trade_id = ANY(:tids) ORDER BY trade_id ASC, id ASC"),
                {"tids": all_trade_ids},
            ).mappings().all()
        ]
        for ck in raw_checks:
            checks_by_trade[ck["trade_id"]].append(ck)

    alerts_all: List[Dict[str, Any]] = []
    alerts_by_trade: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    if _table_exists(db, "alerts"):
        raw_alerts = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM alerts WHERE user_id = :uid ORDER BY created_at ASC NULLS LAST, id ASC"),
                {"uid": current_user.id},
            ).mappings().all()
        ]
        allowed_tids = set(all_trade_ids)
        for al in raw_alerts:
            tid = al.get("trade_id")
            if strategy_id is not None and tid not in allowed_tids:
                continue
            alerts_all.append(al)
            if tid is not None:
                alerts_by_trade[tid].append(al)

    screenshot_count_by_trade: Dict[int, int] = defaultdict(int)
    screenshot_tags_by_trade: Dict[int, List[str]] = defaultdict(list)
    if all_trade_ids and _table_exists(db, "attachments"):
        att_rows = db.execute(
            text("SELECT owner_id, tag FROM attachments WHERE owner_type = 'trade' AND owner_id = ANY(:tids) ORDER BY created_at ASC, id ASC"),
            {"tids": all_trade_ids},
        ).mappings().all()
        for ar in att_rows:
            screenshot_count_by_trade[ar["owner_id"]] += 1
            if ar.get("tag"):
                screenshot_tags_by_trade[ar["owner_id"]].append(str(ar["tag"]))

    news_rows_raw: List[Dict[str, Any]] = []
    news_table = "news_events" if _table_exists(db, "news_events") else ("economic_news" if _table_exists(db, "economic_news") else None)
    if news_table:
        news_rows_raw = [
            dict(r)
            for r in db.execute(text(f"SELECT * FROM {news_table} ORDER BY event_time_utc ASC NULLS LAST, id ASC")).mappings().all()
        ]

    # -----------------------------------------------------------------------
    # Compute Running Funding Ledger per Strategy
    # -----------------------------------------------------------------------
    funding_csv_rows: List[Dict[str, Any]] = []
    funding_events_by_strategy: Dict[int, List[Tuple[datetime, Decimal]]] = defaultdict(list)
    running_funding_by_strategy: Dict[int, Decimal] = defaultdict(lambda: ZERO)

    for dep in deposits_all:
        sid = dep["strategy_id"]
        strat = strategy_map.get(sid, {})
        kind = str(_pick(dep, "kind", "transaction_type", default="deposit")).lower()
        amt = _d(_pick(dep, "amount", default=0)) or ZERO
        signed = -abs(amt) if kind == "withdrawal" else abs(amt)
        ts_utc = _to_utc(_pick(dep, "date", "deposited_at", "deposit_date", "created_at")) or datetime.min.replace(tzinfo=timezone.utc)
        running_funding_by_strategy[sid] += signed
        funding_events_by_strategy[sid].append((ts_utc, signed))

        in_window = True
        if start_utc and ts_utc < start_utc:
            in_window = False
        if end_utc and ts_utc > end_utc:
            in_window = False

        if in_window:
            funding_csv_rows.append({
                "transaction_id": dep["id"],
                "strategy_id": sid,
                "strategy_name": strat.get("name", ""),
                "timestamp_utc": _iso_utc(ts_utc),
                "timestamp_ist": _iso_ist(ts_utc),
                "_timestamp_ist_fmt": _fmt_ist_human(ts_utc),
                "kind": kind,
                "amount_usd": _csv_num(abs(amt), 2),
                "signed_cashflow_usd": _csv_num(signed, 2),
                "cumulative_strategy_funding_usd": _csv_num(running_funding_by_strategy[sid], 2),
                "note": _pick(dep, "note", "notes", default="") or "",
            })

    # -----------------------------------------------------------------------
    # Enrich Trades Chronologically per Strategy
    # -----------------------------------------------------------------------
    trades_by_strategy: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for t in trades_all:
        trades_by_strategy[t["strategy_id"]].append(t)

    now_utc = datetime.now(timezone.utc)
    stale_cutoff = now_utc - timedelta(minutes=15)

    enriched_trades_csv: List[Dict[str, Any]] = []
    enriched_trades_excel: List[Dict[str, Any]] = []
    exec_csv_rows: List[Dict[str, Any]] = []
    check_csv_rows: List[Dict[str, Any]] = []
    violation_csv_rows: List[Dict[str, Any]] = []
    tag_csv_rows: List[Dict[str, Any]] = []
    filtered_trade_ids: set = set()

    # For Transaction Summary (respects selected scope & date window)
    summary_stats: Dict[int, Dict[str, Any]] = {}
    for s in strategies:
        summary_stats[s["id"]] = {
            "strategy_id": s["id"],
            "strategy_name": s.get("name", ""),
            "status": "Active" if s.get("is_active", True) else "Archived",
            "funding_mode": _pick(s, "funding_mode", default="manual") or "manual",
            "total_deposits": ZERO,
            "total_withdrawals": ZERO,
            "net_funding": ZERO,
            "total_trades": 0,
            "closed_trades": 0,
            "open_trades": 0,
            "cancelled_trades": 0,
            "wins": 0,
            "losses": 0,
            "breakevens": 0,
            "gross_profit": ZERO,
            "gross_loss": ZERO,
            "total_fees": ZERO,
            "total_commissions": ZERO,
            "total_spread_usd": ZERO,
            "total_swaps": ZERO,
            "total_other_fees": ZERO,
            "net_realized_pnl": ZERO,
            "current_balance": ZERO,
            "win_rate_pct": None,
            "profit_factor": None,
            "expectancy": None,
            "return_on_funding_pct": None,
        }

    for fn in funding_csv_rows:
        st = summary_stats.get(fn["strategy_id"])
        if not st:
            continue
        amt = _d(fn["amount_usd"]) or ZERO
        if fn["kind"] == "withdrawal":
            st["total_withdrawals"] += amt
            st["net_funding"] -= amt
        else:
            st["total_deposits"] += amt
            st["net_funding"] += amt

    for sid, s_trades in trades_by_strategy.items():
        strat = strategy_map[sid]
        strat_rules = rules_by_strategy.get(sid, [])
        fund_events = funding_events_by_strategy.get(sid, [])

        cum_pnl = ZERO
        peak_pnl = ZERO
        streak = 0  # positive = consecutive wins, negative = consecutive losses
        trade_seq = 0

        for t in s_trades:
            tid = t["id"]
            inst = inst_map.get(t["instrument_id"], {})
            symbol = inst.get("symbol", "Unknown")
            provider_symbol = inst.get("provider_symbol", "")
            quote_ccy = inst.get("quote_ccy", "USD") or "USD"
            pip_size = _d(inst.get("pip_size")) or Decimal("0.0001")
            contract_size = _d(inst.get("contract_size")) or Decimal("100000")

            direction = str(t.get("direction", "long")).lower()
            status = str(t.get("status", "open")).lower()
            entry_price = _d(t.get("entry_price"))
            exit_price_raw = _d(t.get("exit_price"))
            total_lots = _d(t.get("size")) or ZERO
            stop_loss = _d(t.get("stop_loss"))
            initial_sl = _d(_pick(t, "initial_stop_loss")) or stop_loss
            take_profit = _d(t.get("take_profit"))
            fees = _d(t.get("fees")) or ZERO
            commission = _d(t.get("commission")) or ZERO
            spread_value = _d(t.get("spread_value"))
            spread_unit = str(t.get("spread_unit") or "pips")
            spread_usd = _d(t.get("spread_usd")) or ZERO
            deduct_spread = bool(t.get("deduct_spread", True))
            swap = _d(t.get("swap")) or ZERO
            total_cost_drag = fees + commission + (spread_usd if deduct_spread else ZERO) - swap
            pnl_realized = _d(t.get("pnl_realized"))
            r_multiple = _d(t.get("r_multiple"))

            opened_utc = _to_utc(_pick(t, "opened_at", "created_at"))
            closed_utc = _to_utc(t.get("closed_at"))

            # Portfolio & tilt context BEFORE this trade settles
            if status != "cancelled":
                trade_seq += 1
            prior_funding = sum(
                (cf for ts, cf in fund_events if opened_utc is None or ts <= opened_utc),
                ZERO,
            )
            balance_before = prior_funding + cum_pnl
            prior_streak_val = streak
            trade_num_val = trade_seq if status != "cancelled" else None

            # Process Executions for this trade
            t_execs = execs_by_trade.get(tid, [])
            exit_execs = [
                e for e in t_execs
                if str(_pick(e, "execution_type", "type", default="exit")).lower() != "entry"
            ]
            exited_lots = sum((_d(_pick(e, "size", "lots", default=0)) or ZERO for e in exit_execs), ZERO)
            if status in ("closed", "cancelled"):
                open_lots = ZERO
                if status == "closed" and exited_lots == ZERO:
                    exited_lots = total_lots
            else:
                open_lots = max(ZERO, total_lots - exited_lots)

            if exit_execs and exited_lots > ZERO:
                weighted_num = sum(
                    ((_d(e.get("price")) or ZERO) * (_d(_pick(e, "size", "lots", default=0)) or ZERO) for e in exit_execs),
                    ZERO,
                )
                weighted_exit_price: Optional[Decimal] = weighted_num / exited_lots
            else:
                weighted_exit_price = exit_price_raw

            # Initial risk & planned R:R
            initial_risk_pips: Optional[Decimal] = None
            if entry_price is not None and initial_sl is not None and pip_size > ZERO:
                risk_diff = (entry_price - initial_sl) if direction == "long" else (initial_sl - entry_price)
                initial_risk_pips = risk_diff / pip_size

            planned_reward_pips: Optional[Decimal] = None
            if entry_price is not None and take_profit is not None and pip_size > ZERO:
                rew_diff = (take_profit - entry_price) if direction == "long" else (entry_price - take_profit)
                planned_reward_pips = rew_diff / pip_size

            planned_rr: Optional[Decimal] = None
            if initial_risk_pips is not None and initial_risk_pips > ZERO and planned_reward_pips is not None:
                planned_rr = planned_reward_pips / initial_risk_pips

            # SL movement analysis
            sl_was_moved = False
            sl_move_pips: Optional[Decimal] = None
            if initial_sl is not None and stop_loss is not None and pip_size > ZERO:
                raw_sl_diff = stop_loss - initial_sl
                if raw_sl_diff != ZERO:
                    sl_was_moved = True
                # Positive means SL moved in trade's favour (tighter / toward breakeven / trailing profit)
                fav_sl_diff = raw_sl_diff if direction == "long" else -raw_sl_diff
                sl_move_pips = fav_sl_diff / pip_size

            # Realized pips, gross vs net P&L, outcome
            realized_pips: Optional[Decimal] = None
            if entry_price is not None and weighted_exit_price is not None and pip_size > ZERO and (status == "closed" or exited_lots > ZERO):
                pdiff = (weighted_exit_price - entry_price) if direction == "long" else (entry_price - weighted_exit_price)
                realized_pips = pdiff / pip_size

            net_pnl_usd = pnl_realized
            gross_pnl_usd = (net_pnl_usd + total_cost_drag) if net_pnl_usd is not None else None
            fee_drag_pct: Optional[Decimal] = None
            if gross_pnl_usd is not None and gross_pnl_usd != ZERO and total_cost_drag > ZERO:
                fee_drag_pct = (total_cost_drag / abs(gross_pnl_usd)) * Decimal("100")

            if status == "closed":
                if net_pnl_usd is None or net_pnl_usd == ZERO:
                    outcome = "breakeven"
                elif net_pnl_usd > ZERO:
                    outcome = "win"
                else:
                    outcome = "loss"
            else:
                outcome = status

            r_capture_ratio: Optional[Decimal] = None
            if r_multiple is not None and planned_rr is not None and planned_rr > ZERO:
                r_capture_ratio = r_multiple / planned_rr

            # FX rate for initial risk USD & live unrealized P&L
            fx_from_exec = next((_d(e.get("exchange_rate")) for e in exit_execs if _d(e.get("exchange_rate")) is not None), None)
            live_px, live_px_ts = _resolve_live_price(price_rows, provider_symbol)
            fx_mult = fx_from_exec or _resolve_usd_multiplier(quote_ccy, price_rows, symbol, live_px or entry_price)

            initial_risk_usd: Optional[Decimal] = None
            if entry_price is not None and initial_sl is not None and fx_mult is not None:
                risk_quote = abs(entry_price - initial_sl) * contract_size * total_lots
                initial_risk_usd = risk_quote * fx_mult

            risk_pct_of_balance: Optional[Decimal] = None
            if initial_risk_usd is not None and balance_before > ZERO:
                risk_pct_of_balance = (initial_risk_usd / balance_before) * Decimal("100")

            unrealized_pnl_usd: Optional[Decimal] = None
            unrealized_pips: Optional[Decimal] = None
            price_is_stale: Optional[bool] = None
            if status == "open" and open_lots > ZERO and entry_price is not None:
                if live_px is not None:
                    price_is_stale = bool(live_px_ts is None or live_px_ts < stale_cutoff)
                    udiff = (live_px - entry_price) if direction == "long" else (entry_price - live_px)
                    if pip_size > ZERO:
                        unrealized_pips = udiff / pip_size
                    live_fx = _resolve_usd_multiplier(quote_ccy, price_rows, symbol, live_px)
                    if live_fx is not None:
                        unrealized_pnl_usd = (udiff * contract_size * open_lots) * live_fx
                else:
                    price_is_stale = True

            # Hold duration
            hold_mins: Optional[Decimal] = None
            hold_hours: Optional[Decimal] = None
            if opened_utc and closed_utc:
                secs = Decimal(str((closed_utc - opened_utc).total_seconds()))
                hold_mins = secs / Decimal("60")
                hold_hours = secs / Decimal("3600")

            # Advance cumulative strategy P&L, drawdown, and streak for closed trades
            if status == "closed" and net_pnl_usd is not None:
                cum_pnl += net_pnl_usd
                if cum_pnl > peak_pnl:
                    peak_pnl = cum_pnl
                if net_pnl_usd > ZERO:
                    streak = (streak + 1) if streak > 0 else 1
                elif net_pnl_usd < ZERO:
                    streak = (streak - 1) if streak < 0 else -1
            drawdown_after = cum_pnl - peak_pnl  # <= 0

            # Date Window Check (filter by opened_at IST window)
            in_window = True
            ref_dt = opened_utc or closed_utc
            if start_utc and (ref_dt is None or ref_dt < start_utc):
                in_window = False
            if end_utc and (ref_dt is None or ref_dt > end_utc):
                in_window = False

            if not in_window:
                continue

            filtered_trade_ids.add(tid)

            # Update Transaction Summary Stats
            st = summary_stats[sid]
            st["total_trades"] += 1
            st["total_fees"] += total_cost_drag
            st["total_commissions"] += commission
            st["total_spread_usd"] += (spread_usd if deduct_spread else ZERO)
            st["total_swaps"] += swap
            st["total_other_fees"] += fees
            if status == "closed":
                st["closed_trades"] += 1
                if net_pnl_usd is not None:
                    st["net_realized_pnl"] += net_pnl_usd
                    if net_pnl_usd > ZERO:
                        st["wins"] += 1
                        st["gross_profit"] += net_pnl_usd
                    elif net_pnl_usd < ZERO:
                        st["losses"] += 1
                        st["gross_loss"] += abs(net_pnl_usd)
                    else:
                        st["breakevens"] += 1
                else:
                    st["breakevens"] += 1
            elif status == "open":
                st["open_trades"] += 1
                if net_pnl_usd is not None:
                    st["net_realized_pnl"] += net_pnl_usd
            else:
                st["cancelled_trades"] += 1

            # Condition Checks for this trade
            t_checks = checks_by_trade.get(tid, [])
            rule_pass_map: Dict[int, Optional[bool]] = {}
            rule_val_map: Dict[int, str] = {}
            req_total = 0
            req_passed = 0
            for ck in t_checks:
                rid = ck.get("rule_id")
                rule_obj = rule_map.get(rid, {})
                is_req = bool(_pick(rule_obj, "is_required", "required", default=True))
                passed_val = _pick(ck, "passed", "is_passed", "checked")
                if passed_val is not None:
                    passed_val = bool(passed_val)
                actual_val = ck.get("actual_value") or ""
                if rid is not None:
                    rule_pass_map[rid] = passed_val
                    rule_val_map[rid] = actual_val
                if is_req:
                    req_total += 1
                    if passed_val is True:
                        req_passed += 1
                check_csv_rows.append({
                    "check_id": ck["id"],
                    "trade_id": tid,
                    "strategy_id": sid,
                    "strategy_name": strat.get("name", ""),
                    "symbol": symbol,
                    "rule_id": rid,
                    "rule_type": _pick(rule_obj, "rule_type", default="") or "",
                    "rule_label": _pick(rule_obj, "label", "name", "description", default=f"Rule {rid}") or "",
                    "is_required": is_req,
                    "passed": passed_val,
                    "actual_value": actual_val,
                    "note": _pick(ck, "note", "notes", default="") or "",
                })
            # Fallback total required rules if no check rows were written for a strategy with checklist rules
            if req_total == 0:
                checklist_req = [
                    r for r in strat_rules
                    if str(_pick(r, "rule_type", default="")).lower() in ("condition", "entry", "stop", "target", "risk", "filter", "exit")
                    and bool(_pick(r, "is_required", "required", default=True))
                ]
                req_total = len(checklist_req)
            compliance_pct = (Decimal(req_passed) / Decimal(req_total) * Decimal("100")) if req_total > 0 else None

            # Explode Rule Violations
            raw_viol = t.get("rule_violations")
            if isinstance(raw_viol, str):
                try:
                    raw_viol = json.loads(raw_viol)
                except ValueError:
                    raw_viol = [raw_viol] if raw_viol else []
            viol_items: List[Tuple[str, str]] = []
            if isinstance(raw_viol, dict):
                for vk, vv in raw_viol.items():
                    viol_items.append((str(vk), str(vv)))
            elif isinstance(raw_viol, list):
                for idx, item in enumerate(raw_viol):
                    if isinstance(item, dict):
                        vk = str(_pick(item, "rule", "rule_type", "key", "code", default=f"violation_{idx + 1}"))
                        vm = str(_pick(item, "message", "detail", "reason", default=json.dumps(item)))
                        viol_items.append((vk, vm))
                    else:
                        viol_items.append((f"violation_{idx + 1}", str(item)))
            for vk, vm in viol_items:
                violation_csv_rows.append({
                    "trade_id": tid,
                    "strategy_id": sid,
                    "strategy_name": strat.get("name", ""),
                    "symbol": symbol,
                    "violation_key": vk,
                    "message": vm,
                })

            # Explode Tags
            raw_tags = t.get("tags") or []
            if isinstance(raw_tags, str):
                raw_tags = [x.strip() for x in raw_tags.split(",") if x.strip()]
            clean_tags = [str(tg).strip() for tg in raw_tags if str(tg).strip()]
            for tg in clean_tags:
                tag_csv_rows.append({
                    "trade_id": tid,
                    "strategy_id": sid,
                    "strategy_name": strat.get("name", ""),
                    "symbol": symbol,
                    "tag": tg,
                })

            # Alerts summary for this trade
            t_alerts = alerts_by_trade.get(tid, [])
            sl_touches = sum(1 for a in t_alerts if str(_pick(a, "kind", "alert_type", "type", default="")).lower() == "sl_hit")
            tp_touches = sum(1 for a in t_alerts if str(_pick(a, "kind", "alert_type", "type", default="")).lower() == "tp_hit")

            # Build Execution Rows for this trade
            for ex in t_execs:
                ex_type = str(_pick(ex, "execution_type", "type", default="exit")).lower()
                ex_px = _d(ex.get("price"))
                ex_sz = _d(_pick(ex, "size", "lots"))
                ex_rate = _d(ex.get("exchange_rate"))
                ex_ts = _to_utc(_pick(ex, "executed_at", "created_at"))
                ex_pips: Optional[Decimal] = None
                ex_quote_pnl: Optional[Decimal] = None
                ex_usd_pnl: Optional[Decimal] = None
                ex_hold_mins: Optional[Decimal] = None

                if ex_type != "entry" and entry_price is not None and ex_px is not None and ex_sz is not None:
                    ediff = (ex_px - entry_price) if direction == "long" else (entry_price - ex_px)
                    if pip_size > ZERO:
                        ex_pips = ediff / pip_size
                    ex_quote_pnl = ediff * contract_size * ex_sz
                    use_rate = ex_rate if ex_rate is not None else fx_mult
                    if use_rate is not None:
                        ex_usd_pnl = ex_quote_pnl * use_rate
                if opened_utc and ex_ts and ex_type != "entry":
                    ex_hold_mins = Decimal(str((ex_ts - opened_utc).total_seconds())) / Decimal("60")

                exec_csv_rows.append({
                    "execution_id": ex["id"],
                    "trade_id": tid,
                    "strategy_id": sid,
                    "strategy_name": strat.get("name", ""),
                    "instrument_id": t["instrument_id"],
                    "symbol": symbol,
                    "direction": direction,
                    "execution_type": ex_type,
                    "executed_at_utc": _iso_utc(ex_ts),
                    "executed_at_ist": _iso_ist(ex_ts),
                    "_executed_at_ist_fmt": _fmt_ist_human(ex_ts),
                    "price": _csv_num(ex_px, 5),
                    "lots": _csv_num(ex_sz, 2),
                    "chunk_pips": _csv_num(ex_pips, 2),
                    "chunk_quote_pnl": _csv_num(ex_quote_pnl, 4),
                    "quote_ccy": quote_ccy,
                    "exchange_rate": _csv_num(ex_rate, 10),
                    "rate_source": _pick(ex, "rate_source", default="") or "",
                    "chunk_usd_pnl": _csv_num(ex_usd_pnl, 4),
                    "hold_duration_mins": _csv_num(ex_hold_mins, 2),
                    "note": _pick(ex, "note", "notes", default="") or "",
                })

            raw_review = t.get("post_trade_review") or {}
            if isinstance(raw_review, str):
                try:
                    raw_review = json.loads(raw_review)
                except ValueError:
                    raw_review = {}
            review_factors = raw_review.get("contributing_factors") or []
            if not isinstance(review_factors, list):
                review_factors = []

            opened_ist = opened_utc.astimezone(IST) if opened_utc else None
            base_record = {
                "trade_id": tid,
                "strategy_id": sid,
                "strategy_name": strat.get("name", ""),
                "strategy_is_active": bool(strat.get("is_active", True)),
                "instrument_id": t["instrument_id"],
                "symbol": symbol,
                "provider_symbol": provider_symbol,
                "quote_ccy": quote_ccy,
                "instrument_is_active": bool(inst.get("is_active", True)),
                "direction": direction,
                "status": status,
                "outcome": outcome,
                "opened_at_utc": _iso_utc(opened_utc),
                "closed_at_utc": _iso_utc(closed_utc),
                "opened_at_ist": _iso_ist(opened_utc),
                "closed_at_ist": _iso_ist(closed_utc),
                "opened_at_ist_fmt": _fmt_ist_human(opened_utc),
                "closed_at_ist_fmt": _fmt_ist_human(closed_utc),
                "open_day_of_week": opened_ist.strftime("%A") if opened_ist else "",
                "open_hour_utc": opened_utc.hour if opened_utc else None,
                "open_hour_ist": opened_ist.hour if opened_ist else None,
                "forex_session": t.get("forex_session") or (_forex_session(opened_utc) if opened_utc else ""),
                "hold_duration_mins": hold_mins,
                "hold_duration_hours": hold_hours,
                "entry_price": entry_price,
                "exit_price_last": exit_price_raw,
                "weighted_exit_price": weighted_exit_price,
                "total_lots": total_lots,
                "exited_lots": exited_lots,
                "open_lots": open_lots,
                "exit_count": len(exit_execs),
                "is_partial_exit": len(exit_execs) > 1,
                "initial_stop_loss": initial_sl,
                "stop_loss": stop_loss,
                "take_profit": take_profit,
                "sl_was_moved": sl_was_moved,
                "sl_move_pips": sl_move_pips,
                "initial_risk_pips": initial_risk_pips,
                "initial_risk_usd": initial_risk_usd,
                "planned_reward_pips": planned_reward_pips,
                "planned_rr": planned_rr,
                "realized_pips": realized_pips,
                "gross_pnl_usd": gross_pnl_usd,
                "fees_usd": fees,
                "commission_usd": commission,
                "spread_value": spread_value,
                "spread_unit": spread_unit,
                "spread_usd": spread_usd,
                "deduct_spread": deduct_spread,
                "swap_usd": swap,
                "total_cost_drag_usd": total_cost_drag,
                "net_pnl_usd": net_pnl_usd,
                "fee_drag_pct": fee_drag_pct,
                "r_multiple": r_multiple,
                "r_capture_ratio": r_capture_ratio,
                "unrealized_pnl_usd": unrealized_pnl_usd,
                "unrealized_pips": unrealized_pips,
                "price_is_stale": price_is_stale,
                "required_rules_total": req_total,
                "required_rules_passed": req_passed,
                "checklist_compliance_pct": compliance_pct,
                "violation_count": len(viol_items),
                "had_rule_violation": len(viol_items) > 0,
                "sl_alert_touches": sl_touches,
                "tp_alert_touches": tp_touches,
                "screenshot_count": screenshot_count_by_trade.get(tid, 0),
                "screenshot_tags": "|".join(screenshot_tags_by_trade.get(tid, [])),
                "strategy_balance_before_usd": balance_before,
                "risk_pct_of_balance": risk_pct_of_balance,
                "cumulative_strategy_pnl_usd": cum_pnl,
                "strategy_drawdown_usd": drawdown_after,
                "trade_number_in_strategy": trade_num_val,
                "prior_streak": prior_streak_val,
                "emotion": _pick(t, "emotion", default="") or "",
                "tags": "|".join(clean_tags),
                "notes": _pick(t, "notes", "note", default="") or "",
                "post_trade_reason": t.get("post_trade_reason") or "",
                "execution_grade": raw_review.get("execution_grade") or "",
                "followed_plan": raw_review.get("followed_plan"),
                "would_take_again": raw_review.get("would_take_again"),
                "contributing_factors": "|".join(str(x) for x in review_factors if x),
                "what_went_well": raw_review.get("what_went_well") or "",
                "what_went_wrong": raw_review.get("what_went_wrong") or "",
                "lesson_learned": raw_review.get("lesson_learned") or "",
                "_rule_pass_map": rule_pass_map,
                "_rule_val_map": rule_val_map,
            }
            enriched_trades_excel.append(base_record)
            enriched_trades_csv.append({
                **base_record,
                "hold_duration_mins": _csv_num(hold_mins, 2),
                "hold_duration_hours": _csv_num(hold_hours, 4),
                "entry_price": _csv_num(entry_price, 5),
                "exit_price_last": _csv_num(exit_price_raw, 5),
                "weighted_exit_price": _csv_num(weighted_exit_price, 5),
                "total_lots": _csv_num(total_lots, 2),
                "exited_lots": _csv_num(exited_lots, 2),
                "open_lots": _csv_num(open_lots, 2),
                "initial_stop_loss": _csv_num(initial_sl, 5),
                "stop_loss": _csv_num(stop_loss, 5),
                "take_profit": _csv_num(take_profit, 5),
                "sl_move_pips": _csv_num(sl_move_pips, 2),
                "initial_risk_pips": _csv_num(initial_risk_pips, 2),
                "initial_risk_usd": _csv_num(initial_risk_usd, 2),
                "planned_reward_pips": _csv_num(planned_reward_pips, 2),
                "planned_rr": _csv_num(planned_rr, 4),
                "realized_pips": _csv_num(realized_pips, 2),
                "gross_pnl_usd": _csv_num(gross_pnl_usd, 2),
                "fees_usd": _csv_num(fees, 2),
                "commission_usd": _csv_num(commission, 2),
                "spread_value": _csv_num(spread_value, 2),
                "spread_unit": spread_unit,
                "spread_usd": _csv_num(spread_usd, 2),
                "swap_usd": _csv_num(swap, 2),
                "net_pnl_usd": _csv_num(net_pnl_usd, 2),
                "fee_drag_pct": _csv_num(fee_drag_pct, 2),
                "r_multiple": _csv_num(r_multiple, 4),
                "r_capture_ratio": _csv_num(r_capture_ratio, 4),
                "unrealized_pnl_usd": _csv_num(unrealized_pnl_usd, 2),
                "unrealized_pips": _csv_num(unrealized_pips, 2),
                "checklist_compliance_pct": _csv_num(compliance_pct, 2),
                "strategy_balance_before_usd": _csv_num(balance_before, 2),
                "risk_pct_of_balance": _csv_num(risk_pct_of_balance, 4),
                "cumulative_strategy_pnl_usd": _csv_num(cum_pnl, 2),
                "strategy_drawdown_usd": _csv_num(drawdown_after, 2),
            })

    # Finalize Transaction Summary metrics & Grand Total
    summary_rows: List[Dict[str, Any]] = []
    grand = {
        "strategy_name": "GRAND TOTAL",
        "status": "—",
        "funding_mode": "—",
        "total_deposits": ZERO,
        "total_withdrawals": ZERO,
        "net_funding": ZERO,
        "total_trades": 0,
        "closed_trades": 0,
        "open_trades": 0,
        "cancelled_trades": 0,
        "wins": 0,
        "losses": 0,
        "breakevens": 0,
        "gross_profit": ZERO,
        "gross_loss": ZERO,
        "total_fees": ZERO,
        "total_commissions": ZERO,
        "total_spread_usd": ZERO,
        "total_swaps": ZERO,
        "total_other_fees": ZERO,
        "net_realized_pnl": ZERO,
        "current_balance": ZERO,
        "win_rate_pct": None,
        "profit_factor": None,
        "expectancy": None,
        "return_on_funding_pct": None,
    }

    def _finalize_metrics(st: Dict[str, Any]) -> None:
        st["current_balance"] = st["net_funding"] + st["net_realized_pnl"]
        decisive = st["wins"] + st["losses"]
        st["win_rate_pct"] = (Decimal(st["wins"]) / Decimal(decisive) * Decimal("100")) if decisive > 0 else None
        st["profit_factor"] = (st["gross_profit"] / st["gross_loss"]) if st["gross_loss"] > ZERO else None
        st["expectancy"] = (st["net_realized_pnl"] / Decimal(st["closed_trades"])) if st["closed_trades"] > 0 else None
        st["return_on_funding_pct"] = (st["net_realized_pnl"] / st["net_funding"] * Decimal("100")) if st["net_funding"] > ZERO else None

    for s in strategies:
        st = summary_stats[s["id"]]
        _finalize_metrics(st)
        summary_rows.append(st)
        for k in (
            "total_deposits", "total_withdrawals", "net_funding",
            "gross_profit", "gross_loss", "total_fees",
            "total_commissions", "total_spread_usd", "total_swaps", "total_other_fees",
            "net_realized_pnl",
        ):
            grand[k] += st[k]
        for k in ("total_trades", "closed_trades", "open_trades", "cancelled_trades", "wins", "losses", "breakevens"):
            grand[k] += st[k]
    _finalize_metrics(grand)

    # -----------------------------------------------------------------------
    # Build Remaining Normalized Tables (07, 08, 09, 10)
    # -----------------------------------------------------------------------
    strat_rules_csv_rows: List[Dict[str, Any]] = []
    for s in strategies:
        s_rules = rules_by_strategy.get(s["id"], [])
        if not s_rules:
            strat_rules_csv_rows.append({
                "strategy_id": s["id"],
                "strategy_name": s.get("name", ""),
                "strategy_is_active": bool(s.get("is_active", True)),
                "funding_mode": _pick(s, "funding_mode", default="") or "",
                "sip_amount_usd": _csv_num(_d(_pick(s, "sip_amount")), 2),
                "strategy_created_at_utc": _iso_utc(s.get("created_at")),
                "risk_config_json": json.dumps(s.get("risk_config") or {}, sort_keys=True),
                "rule_id": "",
                "rule_type": "",
                "rule_label": "",
                "is_required": "",
                "rule_spec": "",
                "params_json": "",
            })
        else:
            for r in s_rules:
                params_val = r.get("params")
                params_str = json.dumps(params_val, sort_keys=True) if isinstance(params_val, (dict, list)) else (str(params_val) if params_val is not None else "")
                strat_rules_csv_rows.append({
                    "strategy_id": s["id"],
                    "strategy_name": s.get("name", ""),
                    "strategy_is_active": bool(s.get("is_active", True)),
                    "funding_mode": _pick(s, "funding_mode", default="") or "",
                    "sip_amount_usd": _csv_num(_d(_pick(s, "sip_amount")), 2),
                    "strategy_created_at_utc": _iso_utc(s.get("created_at")),
                    "risk_config_json": json.dumps(s.get("risk_config") or {}, sort_keys=True),
                    "rule_id": r["id"],
                    "rule_type": _pick(r, "rule_type", default="") or "",
                    "rule_label": _pick(r, "label", "name", "description", default="") or "",
                    "is_required": bool(_pick(r, "is_required", "required", default=True)),
                    "rule_spec": cestr_rules.format_rule_spec(r.get("params")),
                    "params_json": params_str,
                })

    instruments_csv_rows = [
        {
            "instrument_id": i["id"],
            "symbol": i.get("symbol", ""),
            "provider_symbol": i.get("provider_symbol", ""),
            "market_code": i.get("market_code", ""),
            "quote_ccy": i.get("quote_ccy", ""),
            "pip_size": _csv_num(_d(i.get("pip_size"))),
            "contract_size": _csv_num(_d(i.get("contract_size"))),
            "is_active": bool(i.get("is_active", True)),
        }
        for i in instruments
    ]

    alerts_csv_rows: List[Dict[str, Any]] = []
    for a in alerts_all:
        ts = _to_utc(a.get("created_at"))
        if start_utc and (ts is None or ts < start_utc):
            continue
        if end_utc and (ts is None or ts > end_utc):
            continue
        if (start_utc or end_utc) and a.get("trade_id") is not None and a.get("trade_id") not in filtered_trade_ids:
            continue
        alerts_csv_rows.append({
            "alert_id": a["id"],
            "trade_id": a.get("trade_id", ""),
            "alert_type": _pick(a, "kind", "alert_type", "type", default="") or "",
            "status": a.get("status", ""),
            "superseded": bool(a.get("superseded", False)),
            "message": a.get("message", "") or "",
            "created_at_utc": _iso_utc(ts),
            "created_at_ist": _iso_ist(ts),
        })

    news_csv_rows: List[Dict[str, Any]] = []
    for n in news_rows_raw:
        ts = _to_utc(_pick(n, "event_time_utc", "event_time", "created_at"))
        if start_utc and (ts is None or ts < start_utc):
            continue
        if end_utc and (ts is None or ts > end_utc):
            continue
        news_csv_rows.append({
            "news_id": n["id"],
            "event_time_utc": _iso_utc(ts),
            "event_time_ist": _iso_ist(ts),
            "currency": _pick(n, "currency", "country", default="") or "",
            "impact": _pick(n, "impact", default="") or "",
            "title": _pick(n, "title", "event", default="") or "",
            "forecast": _pick(n, "forecast", default="") or "",
            "previous": _pick(n, "previous", default="") or "",
            "actual": _pick(n, "actual", default="") or "",
        })

    # Dynamic rule columns for Excel Sheet 2 ONLY when filtered to a single strategy
    single_strategy_rule_cols: List[Tuple[int, str]] = []
    if strategy_id is not None:
        for r in rules_by_strategy.get(strategy_id, []):
            single_strategy_rule_cols.append((r["id"], _pick(r, "label", "name", "rule_type", default=f"Rule {r['id']}")))

    # -----------------------------------------------------------------------
    # Build Excel Workbook + 10 CSVs + Data Dictionary into One ZIP
    # -----------------------------------------------------------------------
    excel_bytes = _build_excel_bytes(
        summary_rows=summary_rows,
        grand_total=grand,
        trade_excel_rows=enriched_trades_excel,
        single_strategy_rule_cols=single_strategy_rule_cols,
        exec_rows=exec_csv_rows,
        funding_rows=funding_csv_rows,
        check_rows=check_csv_rows,
    )

    csv_specs = [
        (
            "csv/01_trades_enriched.csv",
            [
                "trade_id", "strategy_id", "strategy_name", "strategy_is_active",
                "instrument_id", "symbol", "provider_symbol", "quote_ccy", "instrument_is_active",
                "direction", "status", "outcome",
                "opened_at_utc", "closed_at_utc", "opened_at_ist", "closed_at_ist",
                "open_day_of_week", "open_hour_utc", "open_hour_ist", "forex_session",
                "hold_duration_mins", "hold_duration_hours",
                "entry_price", "exit_price_last", "weighted_exit_price",
                "total_lots", "exited_lots", "open_lots", "exit_count", "is_partial_exit",
                "initial_stop_loss", "stop_loss", "take_profit", "sl_was_moved", "sl_move_pips",
                "initial_risk_pips", "initial_risk_usd", "planned_reward_pips", "planned_rr",
                "realized_pips", "gross_pnl_usd", "fees_usd",
                "commission_usd", "spread_value", "spread_unit", "spread_usd", "swap_usd",
                "net_pnl_usd", "fee_drag_pct",
                "r_multiple", "r_capture_ratio",
                "unrealized_pnl_usd", "unrealized_pips", "price_is_stale",
                "required_rules_total", "required_rules_passed", "checklist_compliance_pct",
                "violation_count", "had_rule_violation", "sl_alert_touches", "tp_alert_touches",
                "screenshot_count", "screenshot_tags",
                "strategy_balance_before_usd", "risk_pct_of_balance",
                "cumulative_strategy_pnl_usd", "strategy_drawdown_usd",
                "trade_number_in_strategy", "prior_streak",
                "emotion", "tags", "notes",
                "post_trade_reason", "execution_grade", "followed_plan", "would_take_again",
                "contributing_factors", "what_went_well", "what_went_wrong", "lesson_learned",
            ],
            enriched_trades_csv,
        ),
        (
            "csv/02_trade_executions.csv",
            [
                "execution_id", "trade_id", "strategy_id", "strategy_name",
                "instrument_id", "symbol", "direction", "execution_type",
                "executed_at_utc", "executed_at_ist", "price", "lots",
                "chunk_pips", "chunk_quote_pnl", "quote_ccy",
                "exchange_rate", "rate_source", "chunk_usd_pnl", "hold_duration_mins", "note",
            ],
            exec_csv_rows,
        ),
        (
            "csv/03_trade_condition_checks.csv",
            [
                "check_id", "trade_id", "strategy_id", "strategy_name", "symbol",
                "rule_id", "rule_type", "rule_label", "is_required", "passed", "actual_value", "note",
            ],
            check_csv_rows,
        ),
        (
            "csv/04_trade_rule_violations.csv",
            ["trade_id", "strategy_id", "strategy_name", "symbol", "violation_key", "message"],
            violation_csv_rows,
        ),
        (
            "csv/05_trade_tags.csv",
            ["trade_id", "strategy_id", "strategy_name", "symbol", "tag"],
            tag_csv_rows,
        ),
        (
            "csv/06_strategy_funding.csv",
            [
                "transaction_id", "strategy_id", "strategy_name",
                "timestamp_utc", "timestamp_ist", "kind",
                "amount_usd", "signed_cashflow_usd", "cumulative_strategy_funding_usd", "note",
            ],
            funding_csv_rows,
        ),
        (
            "csv/07_strategies_and_rules.csv",
            [
                "strategy_id", "strategy_name", "strategy_is_active", "funding_mode",
                "sip_amount_usd", "strategy_created_at_utc", "risk_config_json",
                "rule_id", "rule_type", "rule_label", "is_required", "rule_spec", "params_json",
            ],
            strat_rules_csv_rows,
        ),
        (
            "csv/08_instruments.csv",
            ["instrument_id", "symbol", "provider_symbol", "market_code", "quote_ccy", "pip_size", "contract_size", "is_active"],
            instruments_csv_rows,
        ),
        (
            "csv/09_alerts.csv",
            ["alert_id", "trade_id", "alert_type", "status", "superseded", "message", "created_at_utc", "created_at_ist"],
            alerts_csv_rows,
        ),
        (
            "csv/10_news_events.csv",
            ["news_id", "event_time_utc", "event_time_ist", "currency", "impact", "title", "forecast", "previous", "actual"],
            news_csv_rows,
        ),
    ]

    export_now_utc = datetime.now(timezone.utc)
    export_now_ist = export_now_utc.astimezone(IST)
    scope_label = f"strategy_{strategy_id}" if strategy_id is not None else "all_strategies"
    filename = f"reapers_analytics_{scope_label}_{export_now_ist.strftime('%Y%m%d_%H%M%S')}_IST.zip"

    data_dictionary = {
        "schema_version": "1.0.0",
        "application": "Reaper's Journal",
        "exported_at_utc": export_now_utc.isoformat(),
        "exported_at_ist": export_now_ist.isoformat(),
        "account_currency": "USD",
        "filters": {
            "strategy_id": strategy_id,
            "strategy_name": strategy_map[strategy_id]["name"] if strategy_id is not None else "All Strategies",
            "start_date_ist": start_date,
            "end_date_ist": end_date,
        },
        "conventions": {
            "null_representation": "Empty string ('') in CSV; NULL/blank in Excel. Numeric 0 is explicitly preserved.",
            "timestamps": "ISO-8601 UTC (*_utc) and Asia/Kolkata IST (*_ist) in CSVs; human IST in Excel.",
            "forex_sessions_utc": {
                "Tokyo": "00:00–07:59 UTC",
                "London": "08:00–12:59 UTC",
                "London_NY_Overlap": "13:00–16:59 UTC",
                "New_York": "17:00–21:59 UTC",
                "Sydney": "22:00–23:59 UTC",
            },
            "formulas": {
                "win_rate_pct": "wins / (wins + losses) * 100 (excludes breakeven trades)",
                "profit_factor": "gross_profit_usd / abs(gross_loss_usd)",
                "expectancy_usd": "net_realized_pnl_usd / closed_trades",
                "current_balance_usd": "net_funding_usd + net_realized_pnl_usd",
                "sl_move_pips": "Positive = SL moved in trade's favour (tighter/trailing); Negative = SL widened",
                "prior_streak": "Consecutive wins (>0) or consecutive losses (<0) in the same strategy before this trade opened",
                "strategy_balance_before_usd": "Cumulative funding + realized P&L in the same strategy prior to trade open (computed across full history even when date-filtered)",
            },
        },
        "files": {
            "00_reapers_report.xlsx": {
                "description": "Formatted 5-tab Excel report (Transaction Summary, Trades, Executions, Funding Transactions, Rule Checks).",
                "single_strategy_rule_columns": [lbl for _, lbl in single_strategy_rule_cols],
            },
            **{
                path: {"row_count": len(rows), "columns": headers}
                for path, headers, rows in csv_specs
            },
        },
    }

    fd, temp_zip_path = tempfile.mkstemp(prefix="rj_analytics_", suffix=".zip")
    os.close(fd)
    try:
        with zipfile.ZipFile(temp_zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("00_reapers_report.xlsx", excel_bytes)
            zf.writestr("data_dictionary.json", json.dumps(data_dictionary, indent=2).encode("utf-8"))
            for path, headers, rows in csv_specs:
                zf.writestr(path, _rows_to_csv_bytes(headers, rows))
    except Exception:
        if os.path.exists(temp_zip_path):
            os.remove(temp_zip_path)
        raise

    return temp_zip_path, filename
