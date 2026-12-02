from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.models.app_log import AppLog
from app.models.instrument import Instrument
from app.models.strategy import Strategy
from app.models.trade import Trade
from app.models.user import User
from app.utils import cestr_rules

IGNORED_FIELDS = {
    "id",
    "user_id",
    "created_at",
    "updated_at",
    "reviewed_at",
    "password_hash",
    "broker_password_enc",
    "swap_entries",
    "initial_stop_loss",
}

FIELD_LABELS: Dict[str, str] = {
    # Trades
    "strategy_id": "Strategy",
    "instrument_id": "Instrument",
    "direction": "Direction",
    "status": "Status",
    "entry_price": "Entry Price",
    "exit_price": "Exit Price",
    "size": "Size (Lots)",
    "stop_loss": "Stop Loss",
    "take_profit": "Take Profit",
    "opened_at": "Opened At",
    "closed_at": "Closed At",
    "fees": "Fees ($)",
    "commission": "Commission ($)",
    "spread_value": "Spread",
    "spread_unit": "Spread Unit",
    "spread_usd": "Spread ($)",
    "deduct_spread": "Deduct Spread",
    "swap": "Total Swap ($)",
    "pnl_realized": "Realized P&L ($)",
    "r_multiple": "R-Multiple",
    "emotion": "Emotion",
    "tags": "Tags",
    "notes": "Notes",
    "post_trade_reason": "Post-Trade Reason",
    "execution_grade": "Execution Grade",
    "followed_plan": "Followed Plan",
    "would_take_again": "Would Take Again",
    "contributing_factors": "Contributing Factors",
    "what_went_well": "What Went Well",
    "what_went_wrong": "What Went Wrong",
    "lesson_learned": "Lesson Learned",
    "rule_violations": "Rule Violations",
    "forex_session": "Forex Session",
    # Strategies
    "name": "Name",
    "description": "Description",
    "market": "Market",
    "funding_mode": "Funding Mode",
    "sip_amount": "SIP Amount ($)",
    "sip_frequency": "SIP Frequency",
    "start_date": "Start Date",
    "is_active": "Active",
    # Rules & Deposits
    "rule_type": "Rule Type",
    "label": "Rule Label",
    "is_required": "Required",
    "params": "Rule Parameters",
    "amount": "Amount ($)",
    "kind": "Type",
    "date": "Date",
    "note": "Note",
    # Instruments & Users
    "symbol": "Symbol",
    "provider_symbol": "API Symbol",
    "quote_ccy": "Quote Currency",
    "pip_size": "Pip Size",
    "contract_size": "Contract Size",
    "display_name": "Display Name",
    "username": "Username",
    "email": "Email",
    "role": "Role",
}

RISK_CONFIG_LABELS: Dict[str, str] = {
    "capital_base": "Risk Capital Base",
    "enforcement_mode": "Enforcement Mode",
    "max_risk_pct_per_trade": "Max Risk / Trade (%)",
    "max_risk_usd_per_trade": "Max Risk / Trade ($)",
    "requires_sl": "Require Stop Loss",
    "min_rr": "Min Planned R:R",
    "max_lot_size": "Max Lot Size",
    "max_open_risk_pct": "Max Open Risk (%)",
    "max_open_risk_usd": "Max Open Risk ($)",
    "max_concurrent_trades": "Max Concurrent Trades",
    "max_open_lots": "Max Open Lots",
    "max_open_trades_per_pair": "Max Open Trades / Pair",
    "max_trades_per_day": "Max Trades / Day",
    "max_daily_loss_usd": "Max Daily Loss ($)",
    "max_daily_loss_pct": "Max Daily Loss (%)",
    "max_weekly_loss_usd": "Max Weekly Loss ($)",
    "max_weekly_loss_pct": "Max Weekly Loss (%)",
    "daily_profit_cap_usd": "Daily Profit Walk-Away ($)",
    "daily_profit_cap_pct": "Daily Profit Walk-Away (%)",
    "max_consecutive_losses": "Max Consecutive Losses",
    "cooldown_after_loss_mins": "Post-Loss Cooldown (Mins)",
    "allowed_sessions": "Allowed Sessions",
    "news_buffer_mins": "News Buffer (Mins)",
    "max_drawdown_pct": "Max Strategy Drawdown (%)",
    "max_drawdown_usd": "Max Strategy Drawdown ($)",
}

USD_FIELDS = {
    "pnl_realized", "fees", "commission", "spread_usd", "swap", "amount", "sip_amount",
    "max_risk_usd_per_trade", "max_open_risk_usd", "max_daily_loss_usd",
    "max_weekly_loss_usd", "daily_profit_cap_usd", "max_drawdown_usd",
}
PCT_FIELDS = {
    "max_risk_pct_per_trade", "max_open_risk_pct", "max_daily_loss_pct",
    "max_weekly_loss_pct", "daily_profit_cap_pct", "max_drawdown_pct",
}


def _norm_entity(entity_type: Optional[str]) -> str:
    e = (entity_type or "").lower()
    mapping = {
        "trades": "trade",
        "trade": "trade",
        "strategies": "strategy",
        "strategy": "strategy",
        "strategy_rules": "strategy_rule",
        "strategy_deposits": "strategy_deposit",
        "instruments": "instrument",
        "instrument": "instrument",
        "instrument_studies": "study",
        "instrument_study": "study",
        "users": "user",
        "user": "user",
        "export": "export",
    }
    return mapping.get(e, e or "system")


def _values_equal(a: Any, b: Any) -> bool:
    if a == b:
        return True
    if a in (None, "", [], {}) and b in (None, "", [], {}):
        return True
    if isinstance(a, (int, float, Decimal, str)) and isinstance(b, (int, float, Decimal, str)):
        if not isinstance(a, bool) and not isinstance(b, bool):
            try:
                return Decimal(str(a)) == Decimal(str(b))
            except (InvalidOperation, ValueError):
                pass
    return False


def _fmt_val(key: str, val: Any, ctx: Dict[str, Dict[int, Any]]) -> str:
    if val is None or val == "" or val == [] or val == {}:
        return "None"
    if isinstance(val, bool):
        return "Yes" if val else "No"
    if key == "strategy_id" and isinstance(val, int):
        return ctx["strategies"].get(val, f"Strategy #{val}")
    if key == "instrument_id" and isinstance(val, int):
        return ctx["instruments"].get(val, f"Pair #{val}")
    if key == "enforcement_mode":
        return "Hard Block" if val == "block" else "Soft Warning"
    if key == "capital_base":
        return "Net Deposited Capital" if val == "net_funding" else "Current Strategy Balance"
    if key == "funding_mode":
        return "Systematic (SIP)" if val == "systematic" else "Manual"
    if key in ("direction", "status", "emotion", "kind", "rule_type", "forex_session"):
        return str(val).replace("_", " ").title()
    if key == "rule_violations" and isinstance(val, dict):
        return f"{len(val)} breach(es)"
    if key in USD_FIELDS:
        try:
            num = float(val)
            sign = "+" if (key in ("pnl_realized", "swap") and num > 0) else ("-" if num < 0 else "")
            return f"{sign}${abs(num):,.2f}"
        except (ValueError, TypeError):
            return str(val)
    if key in PCT_FIELDS:
        try:
            return f"{float(val):.2f}%"
        except (ValueError, TypeError):
            return str(val)
    if key == "r_multiple":
        try:
            return f"{float(val):.2f} R"
        except (ValueError, TypeError):
            return str(val)
    if isinstance(val, list):
        return ", ".join(str(x).replace("_", " ") for x in val)
    if key == "params" and isinstance(val, dict):
        return cestr_rules.format_rule_spec(val)
    if isinstance(val, dict):
        return ", ".join(f"{k}: {v}" for k, v in val.items())
    text_val = str(val)
    return (text_val[:120] + "…") if len(text_val) > 120 else text_val


def _diff_dicts(
    before: Optional[Dict[str, Any]],
    after: Optional[Dict[str, Any]],
    ctx: Dict[str, Dict[int, Any]],
    is_risk_config: bool = False,
) -> List[Dict[str, str]]:
    b = before if isinstance(before, dict) else {}
    a = after if isinstance(after, dict) else {}
    changes: List[Dict[str, str]] = []

    all_keys = list(dict.fromkeys(list(b.keys()) + list(a.keys())))
    for key in all_keys:
        if key in IGNORED_FIELDS:
            continue
        old_v = b.get(key)
        new_v = a.get(key)

        if key == "risk_config" and (isinstance(old_v, dict) or isinstance(new_v, dict)):
            changes.extend(_diff_dicts(old_v or {}, new_v or {}, ctx, is_risk_config=True))
            continue

        if key == "post_trade_review" and (isinstance(old_v, dict) or isinstance(new_v, dict)):
            changes.extend(_diff_dicts(old_v or {}, new_v or {}, ctx))
            continue

        if key == "broker_details" and (isinstance(old_v, dict) or isinstance(new_v, dict)):
            changes.extend(_diff_dicts(old_v or {}, new_v or {}, ctx))
            continue

        if _values_equal(old_v, new_v):
            continue

        label_map = RISK_CONFIG_LABELS if is_risk_config else FIELD_LABELS
        label = label_map.get(key, key.replace("_", " ").title())
        changes.append({
            "field": label,
            "before": _fmt_val(key, old_v, ctx),
            "after": _fmt_val(key, new_v, ctx),
        })
    return changes


def _load_lookup_context(db: Session, logs: List[AppLog]) -> Dict[str, Dict[int, Any]]:
    strategies = {s.id: s.name for s in db.query(Strategy.id, Strategy.name).all()}
    instruments = {i.id: i.symbol for i in db.query(Instrument.id, Instrument.symbol).all()}
    users = {
        u.id: (u.display_name.strip() if u.display_name and u.display_name.strip() else u.username)
        for u in db.query(User.id, User.username, User.display_name).all()
    }

    trade_ids = {
        lg.entity_id
        for lg in logs
        if lg.entity_id is not None and _norm_entity(lg.entity_type) == "trade"
    }
    trades_info: Dict[int, Dict[str, Any]] = {}
    if trade_ids:
        for t in db.query(Trade.id, Trade.instrument_id, Trade.strategy_id, Trade.direction).filter(Trade.id.in_(trade_ids)).all():
            trades_info[t.id] = {
                "instrument_id": t.instrument_id,
                "strategy_id": t.strategy_id,
                "direction": t.direction,
            }

    return {
        "strategies": strategies,
        "instruments": instruments,
        "users": users,
        "trades": trades_info,
    }


def _merge_paired_logs(raw_logs: List[AppLog]) -> List[Tuple[AppLog, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]]:
    """
    Collapses redundant API + DB-trigger rows emitted for the same user action within 2.5s
    so traders see one clean event with both the clear action name and the exact field diff.
    raw_logs must be ordered newest-first.
    """
    merged: List[Dict[str, Any]] = []

    for lg in raw_logs:
        norm = _norm_entity(lg.entity_type)
        paired_item = None

        if lg.entity_id is not None and lg.source in ("api", "db_trigger"):
            for item in merged:
                other: AppLog = item["primary"]
                if item["norm"] != norm or other.entity_id != lg.entity_id:
                    continue
                if other.user_id != lg.user_id:
                    continue
                if abs((other.ts - lg.ts).total_seconds()) > 2.5:
                    continue

                # Pair an API log with its matching DB trigger, or collapse back-to-back db_trigger updates
                sources = {other.source, lg.source}
                same_trigger_update = (
                    other.source == "db_trigger"
                    and lg.source == "db_trigger"
                    and other.action == "db_trigger.update"
                    and lg.action == "db_trigger.update"
                )
                if sources == {"api", "db_trigger"} or same_trigger_update:
                    paired_item = item
                    break

        if paired_item is None:
            merged.append({
                "primary": lg,
                "norm": norm,
                "before": lg.before,
                "after": lg.after,
            })
        else:
            other = paired_item["primary"]
            if other.source == "db_trigger" and lg.source == "api":
                # Keep the more specific API action name, preserve DB trigger's richer before/after
                paired_item["primary"] = lg
                if paired_item["before"] is None and lg.before is not None:
                    paired_item["before"] = lg.before
                if paired_item["after"] is None and lg.after is not None:
                    paired_item["after"] = lg.after
            elif other.source == "api" and lg.source == "db_trigger":
                # API log came first; enrich it with trigger's before/after if API didn't store them
                if paired_item["before"] is None and lg.before is not None:
                    paired_item["before"] = lg.before
                if paired_item["after"] is None and lg.after is not None:
                    paired_item["after"] = lg.after
            else:
                # Two consecutive db_trigger.update rows (newest-first): older row holds the original `before`
                if lg.before is not None:
                    paired_item["before"] = lg.before

    return [(m["primary"], m["before"], m["after"]) for m in merged]


def _describe_entry(
    lg: AppLog,
    before: Optional[Dict[str, Any]],
    after: Optional[Dict[str, Any]],
    ctx: Dict[str, Dict[int, Any]],
) -> Dict[str, Any]:
    norm = _norm_entity(lg.entity_type)
    action = (lg.action or "").lower()
    snap = after if isinstance(after, dict) else (before if isinstance(before, dict) else {})
    actor = ctx["users"].get(lg.user_id) if lg.user_id else ("Background Worker" if lg.source == "worker" else "System")

    category = "System"
    title = lg.action
    summary = ""
    entity_label = f"{lg.entity_type} #{lg.entity_id}" if lg.entity_type and lg.entity_id else (lg.entity_type or "System")
    changes: List[Dict[str, str]] = []

    # ---- TRADES ----
    if norm == "trade":
        category = "Trade"
        t_info = ctx["trades"].get(lg.entity_id, {}) if lg.entity_id else {}
        inst_id = snap.get("instrument_id") or t_info.get("instrument_id")
        strat_id = snap.get("strategy_id") or t_info.get("strategy_id")
        symbol = ctx["instruments"].get(inst_id, "Trade") if inst_id else "Trade"
        strat_name = ctx["strategies"].get(strat_id, "") if strat_id else ""
        direction = str(snap.get("direction") or t_info.get("direction") or "").upper()

        entity_label = f"{symbol} (#{lg.entity_id})" if lg.entity_id else symbol

        if action in ("trade.create", "db_trigger.insert"):
            title = f"Logged New Trade ({symbol})"
            parts = [p for p in (direction, f"{snap.get('size')} lots" if snap.get("size") else "", f"@ {snap.get('entry_price')}" if snap.get("entry_price") else "", strat_name) if p]
            summary = " · ".join(parts)
            if snap.get("stop_loss"):
                changes.append({"field": "Stop Loss", "before": "—", "after": str(snap.get("stop_loss"))})
            if snap.get("take_profit"):
                changes.append({"field": "Take Profit", "before": "—", "after": str(snap.get("take_profit"))})
        elif action in ("trade.delete", "db_trigger.delete"):
            title = f"Deleted Trade ({symbol})"
            parts = [p for p in (direction, f"Status: {str(snap.get('status')).title()}" if snap.get("status") else "", strat_name) if p]
            summary = " · ".join(parts)
        elif action == "trade.add_swap":
            amt = (after or {}).get("amount")
            title = f"Added Swap on {symbol}"
            summary = f"{_fmt_val('swap', amt, ctx)}" + (f" · {(after or {}).get('note')}" if (after or {}).get("note") else "")
        elif action == "trade.delete_swap":
            amt = (before or {}).get("amount")
            title = f"Removed Swap on {symbol}"
            summary = f"Removed {_fmt_val('swap', amt, ctx)}"
        elif action == "fx.stale_rate_used":
            title = f"Used Cached FX Rate ({symbol})"
            summary = (after or {}).get("reason", "Live FX rate was unavailable; used last cached rate.")
        else:
            changes = _diff_dicts(before, after, ctx)
            old_status = (before or {}).get("status")
            new_status = (after or {}).get("status")
            if new_status == "closed" and old_status != "closed":
                title = f"Closed Trade ({symbol})"
                pnl_txt = _fmt_val("pnl_realized", (after or {}).get("pnl_realized"), ctx)
                r_txt = _fmt_val("r_multiple", (after or {}).get("r_multiple"), ctx) if (after or {}).get("r_multiple") is not None else ""
                summary = " · ".join(p for p in (direction, f"Net P&L: {pnl_txt}", r_txt, strat_name) if p)
            elif action == "trade.add_execution":
                title = f"Logged Partial Exit ({symbol})"
                pnl_txt = _fmt_val("pnl_realized", (after or {}).get("pnl_realized"), ctx)
                summary = " · ".join(p for p in (direction, f"Booked P&L: {pnl_txt}", strat_name) if p)
            else:
                title = f"Updated Trade ({symbol})"
                if changes:
                    preview = ", ".join(f"{c['field']}: {c['before']} → {c['after']}" for c in changes[:3])
                    summary = preview + (f" (+{len(changes) - 3} more)" if len(changes) > 3 else "")
                else:
                    summary = " · ".join(p for p in (direction, strat_name) if p)

    # ---- STRATEGIES ----
    elif norm == "strategy":
        category = "Strategy"
        strat_name = snap.get("name") or (ctx["strategies"].get(lg.entity_id) if lg.entity_id else None) or f"Strategy #{lg.entity_id}"
        entity_label = strat_name

        if action == "strategy.update_risk_config":
            title = f"Updated Risk Guardrails ({strat_name})"
            changes = _diff_dicts(before, after, ctx, is_risk_config=True)
            if changes:
                preview = ", ".join(f"{c['field']}: {c['before']} → {c['after']}" for c in changes[:3])
                summary = preview + (f" (+{len(changes) - 3} more)" if len(changes) > 3 else "")
            else:
                summary = "Saved guardrail settings with no changes."
        elif action == "strategy.update_broker_details":
            title = f"Updated Broker & Account ({strat_name})"
            changes = _diff_dicts(before, after, ctx)
            if changes:
                preview = ", ".join(f"{c['field']}: {c['before']} → {c['after']}" for c in changes[:3])
                summary = preview + (f" (+{len(changes) - 3} more)" if len(changes) > 3 else "")
            else:
                summary = "Saved broker & account details with no changes."
        elif action == "strategy.reveal_broker_password":
            title = f"Viewed Broker Password ({strat_name})"
            summary = "Verified account password to reveal encrypted credentials."
        elif action == "trade.bulk_import":
            cnt = (after or {}).get("imported_count", 0)
            closed_c = (after or {}).get("closed_count", 0)
            open_c = (after or {}).get("open_count", 0)
            title = f"Bulk Imported {cnt} Trade(s)"
            summary = f"Into {strat_name} ({closed_c} closed, {open_c} open)"
        elif action == "db_trigger.insert":
            title = f"Created Strategy ({strat_name})"
            mode = _fmt_val("funding_mode", snap.get("funding_mode"), ctx)
            summary = f"{snap.get('market', 'FOREX')} · {mode}"
        elif action == "db_trigger.delete":
            title = f"Deleted Strategy ({strat_name})"
            summary = "Permanently removed unused strategy."
        else:
            changes = _diff_dicts(before, after, ctx)
            if (before or {}).get("is_active") is True and (after or {}).get("is_active") is False:
                title = f"Archived Strategy ({strat_name})"
                summary = "Strategy deactivated to preserve historical trades."
            elif changes and all(c["field"] in RISK_CONFIG_LABELS.values() for c in changes):
                title = f"Updated Risk Guardrails ({strat_name})"
                preview = ", ".join(f"{c['field']}: {c['before']} → {c['after']}" for c in changes[:3])
                summary = preview + (f" (+{len(changes) - 3} more)" if len(changes) > 3 else "")
            else:
                title = f"Updated Strategy ({strat_name})"
                if changes:
                    preview = ", ".join(f"{c['field']}: {c['before']} → {c['after']}" for c in changes[:3])
                    summary = preview + (f" (+{len(changes) - 3} more)" if len(changes) > 3 else "")

    # ---- STRATEGY RULES ----
    elif norm == "strategy_rule":
        category = "Rule"
        strat_name = ctx["strategies"].get(snap.get("strategy_id"), "Strategy")
        rule_label = snap.get("label") or f"Rule #{lg.entity_id}"
        entity_label = strat_name
        if action == "db_trigger.insert":
            title = f"Added Strategy Rule"
            summary = f"'{rule_label}' ({str(snap.get('rule_type', '')).title()}) in {strat_name}"
        elif action == "db_trigger.delete":
            title = f"Deleted Strategy Rule"
            summary = f"Removed '{rule_label}' from {strat_name}"
        else:
            title = f"Updated Strategy Rule"
            changes = _diff_dicts(before, after, ctx)
            summary = f"'{rule_label}' in {strat_name}"

    # ---- STRATEGY FUNDING (DEPOSITS / WITHDRAWALS) ----
    elif norm == "strategy_deposit":
        category = "Funding"
        strat_name = ctx["strategies"].get(snap.get("strategy_id"), "Strategy")
        kind = str(snap.get("kind", "deposit")).lower()
        amt_str = _fmt_val("amount", snap.get("amount"), ctx)
        entity_label = strat_name
        if action == "db_trigger.insert":
            title = f"Logged {'Withdrawal' if kind == 'withdrawal' else 'Deposit'}"
            summary = f"{'-' if kind == 'withdrawal' else '+'}{amt_str} on {snap.get('date', '')}" + (f" · {snap.get('note')}" if snap.get("note") else "")
        elif action == "db_trigger.delete":
            title = f"Deleted {'Withdrawal' if kind == 'withdrawal' else 'Deposit'}"
            summary = f"Removed {amt_str} transaction from {strat_name}"
        else:
            title = "Updated Funding Transaction"
            changes = _diff_dicts(before, after, ctx)
            summary = f"{amt_str} in {strat_name}"

    # ---- INSTRUMENTS ----
    elif norm == "instrument":
        category = "Instrument"
        sym = snap.get("symbol") or (ctx["instruments"].get(lg.entity_id) if lg.entity_id else f"Instrument #{lg.entity_id}")
        entity_label = sym
        if action == "instrument.create":
            title = f"Added Currency Pair ({sym})"
            summary = f"API Symbol: {(after or {}).get('provider_symbol', '')}"
        elif action == "instrument.archive":
            title = f"Archived Currency Pair ({sym})"
            summary = "Hidden from new trades; kept for historical trade records."
        elif action == "instrument.reactivate":
            title = f"Reactivated Currency Pair ({sym})"
            summary = "Restored to active instrument list."
        elif action == "instrument.delete":
            title = f"Deleted Currency Pair ({sym})"
            summary = "Removed unused pair from catalog."
        else:
            title = f"Updated Currency Pair ({sym})"
            changes = _diff_dicts(before, after, ctx)

    # ---- EXPORTS ----
    elif norm == "export":
        category = "Export"
        strat_id = (after or {}).get("strategy_id")
        scope = ctx["strategies"].get(strat_id, f"Strategy #{strat_id}") if strat_id else "All Strategies"
        entity_label = scope
        title = "Downloaded Analytics Report (.zip)"
        date_bits = []
        if (after or {}).get("start_date"):
            date_bits.append(f"from {(after or {}).get('start_date')}")
        if (after or {}).get("end_date"):
            date_bits.append(f"to {(after or {}).get('end_date')}")
        summary = f"Scope: {scope}" + (f" ({' '.join(date_bits)})" if date_bits else "")

    # ---- USERS / ACCOUNT ----
    elif norm == "user":
        category = "Account"
        target_name = ctx["users"].get(lg.entity_id) or snap.get("username") or f"User #{lg.entity_id}"
        entity_label = target_name
        if action == "user.update_profile":
            title = "Updated Display Name"
            changes = _diff_dicts(before, after, ctx)
            summary = f"Display name changed to '{(after or {}).get('display_name', '')}'"
        elif action == "user.update_password":
            title = "Changed Account Password"
            summary = "Password updated successfully."
        elif action == "user.delete":
            title = f"Deleted User Account ({snap.get('username', target_name)})"
            summary = snap.get("email", "")
        else:
            title = "Updated Account"
            changes = _diff_dicts(before, after, ctx)

    # ---- STUDIES ----
    elif norm == "study":
        category = "Study"
        study_name = snap.get("name") or snap.get("study_name") or f"Study #{lg.entity_id}"
        entity_label = study_name
        if action in ("study.create", "db_trigger.insert"):
            title = f"Created Behaviour Study ({study_name})"
            summary = f"{snap.get('instrument', '')} · {snap.get('category', 'Custom')}".strip(" ·")
        elif action == "study.bulk_import":
            title = f"Bulk Imported {snap.get('imported_count', 0)} Study Sample(s)"
            summary = study_name
        elif action in ("study.delete", "db_trigger.delete"):
            title = f"Deleted Behaviour Study ({study_name})"
            summary = "Removed study and its recorded observations."
        else:
            title = f"Updated Behaviour Study ({study_name})"
            changes = _diff_dicts(before, after, ctx)

    # ---- SYSTEM / WORKER / ERRORS ----
    else:
        category = "System"
        if action.startswith("worker_job_failed:"):
            job_name = action.split(":", 1)[1].replace("_", " ").title()
            title = f"Background Job Failed ({job_name})"
            summary = (lg.error_text or "Check error details below.")[:140]
            entity_label = job_name
        elif action.startswith("unhandled exception"):
            title = "Unexpected Server Error"
            summary = lg.action.replace("Unhandled Exception: ", "")
            entity_label = "API Server"
        else:
            title = lg.action.replace("_", " ").replace(".", " ").title()
            changes = _diff_dicts(before, after, ctx)

    return {
        "id": lg.id,
        "ts": lg.ts,
        "level": lg.level,
        "user_id": lg.user_id,
        "action": lg.action,
        "entity_type": lg.entity_type,
        "entity_id": lg.entity_id,
        "before": before,
        "after": after,
        "source": lg.source,
        "error_text": lg.error_text,
        "request_id": lg.request_id,
        "category": category,
        "title": title,
        "summary": summary,
        "entity_label": entity_label,
        "actor": actor,
        "changes": changes,
    }


def format_logs(
    db: Session,
    raw_logs: List[AppLog],
    view: str = "friendly",
    limit: int = 100,
    search: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ctx = _load_lookup_context(db, raw_logs)

    if view == "raw":
        items = [(lg, lg.before, lg.after) for lg in raw_logs]
    else:
        items = _merge_paired_logs(raw_logs)

    results: List[Dict[str, Any]] = []
    q = search.strip().lower() if search and search.strip() else None

    for lg, before, after in items:
        entry = _describe_entry(lg, before, after, ctx)

        # In friendly view, skip empty no-op DB updates where only updated_at changed
        if view != "raw" and lg.source == "db_trigger" and lg.action == "db_trigger.update" and not entry["changes"]:
            continue

        if q:
            haystack = " ".join([
                entry["title"],
                entry["summary"],
                entry["entity_label"],
                entry["category"],
                entry["actor"] or "",
                entry["action"],
                " ".join(f"{c['field']} {c['before']} {c['after']}" for c in entry["changes"]),
            ]).lower()
            if q not in haystack:
                continue

        results.append(entry)
        if len(results) >= limit:
            break

    return results
