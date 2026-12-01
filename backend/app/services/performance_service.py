import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import asc, func
from sqlalchemy.orm import Session

from app.models.instrument import Instrument
from app.models.strategy import Strategy, StrategyDeposit, StrategyRule
from app.models.trade import Trade, TradeConditionCheck, TradeExecution
from app.utils import cestr_rules
from app.utils.forex_sessions import get_forex_session
from app.utils.trading_math import calculate_pips, calculate_quote_pnl

IST = timezone(timedelta(hours=5, minutes=30))
CENT = Decimal("0.01")
ZERO = Decimal("0")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SESSION_ORDER = ["Sydney", "Tokyo", "London", "London_NY_Overlap", "New_York"]
IST_BLOCKS = ["00–04", "04–08", "08–12", "12–16", "16–20", "20–24"]


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_ist(dt: Optional[datetime]) -> Optional[datetime]:
    u = _to_utc(dt)
    return u.astimezone(IST) if u else None


def _parse_leverage(raw_lev: Optional[str]) -> Tuple[float, bool]:
    """Parses '1:100', '1:500', '200' -> (float, is_configured)."""
    if not raw_lev:
        return 100.0, False
    text_val = str(raw_lev).strip()
    m = re.search(r"1\s*:\s*(\d+(?:\.\d+)?)", text_val)
    if m and float(m.group(1)) > 0:
        return float(m.group(1)), True
    m2 = re.search(r"(\d+(?:\.\d+)?)", text_val)
    if m2 and float(m2.group(1)) > 0:
        return float(m2.group(1)), True
    return 100.0, False


def _pair_currencies(inst: Optional[Instrument]) -> List[str]:
    if not inst:
        return []
    ccys = set()
    sym = (inst.symbol or "").upper().replace("=X", "")
    if "/" in sym:
        for p in sym.split("/"):
            if len(p.strip()) == 3:
                ccys.add(p.strip())
    elif len(sym) == 6:
        ccys.add(sym[:3])
        ccys.add(sym[3:])
    if inst.quote_ccy:
        ccys.add(inst.quote_ccy.strip().upper())
    return sorted(ccys)


def _execution_usd_pnl(
    trade: Trade,
    ex: TradeExecution,
    instrument: Optional[Instrument],
    total_exited_size: Decimal,
) -> Decimal:
    if instrument and ex.exchange_rate is not None:
        quote_pnl = Decimal(str(calculate_quote_pnl(
            trade.direction,
            float(trade.entry_price),
            float(ex.price),
            float(ex.size),
            instrument.contract_size,
        )))
        return (quote_pnl * Decimal(str(ex.exchange_rate))).quantize(CENT, rounding=ROUND_HALF_UP)

    if trade.pnl_realized is not None and total_exited_size > ZERO:
        share = Decimal(str(ex.size)) / total_exited_size
        return (Decimal(str(trade.pnl_realized)) * share).quantize(CENT, rounding=ROUND_HALF_UP)

    return ZERO


def _weighted_exit_price(trade: Trade, exits: List[TradeExecution]) -> Optional[float]:
    if exits:
        tot = sum(Decimal(str(e.size)) for e in exits)
        if tot > ZERO:
            wsum = sum(Decimal(str(e.price)) * Decimal(str(e.size)) for e in exits)
            return float(wsum / tot)
    return float(trade.exit_price) if trade.exit_price is not None else None


def _approx_fx_rate(trade: Trade, inst: Optional[Instrument], exits: List[TradeExecution]) -> Optional[float]:
    for e in exits:
        if e.exchange_rate is not None:
            return float(e.exchange_rate)
    if not inst:
        return None
    q = (inst.quote_ccy or "USD").strip().upper()
    if q == "USD":
        return 1.0
    clean = (inst.symbol or "").upper().replace("/", "").replace("=X", "")
    ep = float(trade.entry_price or 0)
    if ep > 0:
        if clean == f"USD{q}":
            return 1.0 / ep
        if clean == f"{q}USD":
            return ep
    return None


def _notional_usd(trade: Trade, inst: Optional[Instrument], fx: Optional[float]) -> Optional[float]:
    if not inst:
        return None
    clean = (inst.symbol or "").upper().replace("/", "").replace("=X", "")
    csize = float(inst.contract_size or 100000)
    lots = float(trade.size or 0)
    ep = float(trade.entry_price or 0)
    if lots <= 0 or ep <= 0:
        return None
    if clean.startswith("USD"):
        return csize * lots
    q = (inst.quote_ccy or "USD").strip().upper()
    if q == "USD":
        return ep * csize * lots
    if fx and fx > 0:
        return ep * csize * lots * fx
    return None


def _iso_week_label(dt_ist: datetime) -> str:
    iso = dt_ist.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _ist_block_label(hour: int) -> str:
    return IST_BLOCKS[min(max(hour // 4, 0), 5)]


def _compute_direction_stat(subset: List[Trade]) -> Dict[str, Any]:
    if not subset:
        return {
            "trades": 0, "wins": 0, "losses": 0, "win_rate": 0.0,
            "net_pnl": 0.0, "avg_pnl": 0.0, "avg_win": 0.0, "avg_loss": 0.0, "profit_factor": None,
        }
    wins = [float(t.pnl_realized) for t in subset if float(t.pnl_realized) > 0]
    losses = [abs(float(t.pnl_realized)) for t in subset if float(t.pnl_realized) < 0]
    resolved = len(wins) + len(losses)
    gp = sum(wins)
    gl = sum(losses)
    net = gp - gl
    pf = (gp / gl) if gl > 0 else (None if gp > 0 else 0.0)
    return {
        "trades": len(subset),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round((len(wins) / resolved) * 100, 2) if resolved > 0 else 0.0,
        "net_pnl": round(net, 2),
        "avg_pnl": round(net / len(subset), 2),
        "avg_win": round(gp / len(wins), 2) if wins else 0.0,
        "avg_loss": round(gl / len(losses), 2) if losses else 0.0,
        "profit_factor": round(pf, 2) if pf is not None else None,
    }


def _empty_response(net_funding: float) -> Dict[str, Any]:
    return {
        "net_funding": round(net_funding, 2),
        "total_trades": 0,
        "win_rate": 0.0,
        "total_pnl": 0.0,
        "expectancy": 0.0,
        "profit_factor": None,
        "max_drawdown": 0.0,
        "equity_curve": [],
        "emotion_stats": [],
        "tag_stats": [],
        "summary": {},
        "directions": {"long": _compute_direction_stat([]), "short": _compute_direction_stat([])},
        "best_trade": None,
        "worst_trade": None,
        "edge": {"rolling_window_size": 20, "rolling_series": [], "r_distribution": []},
        "risk": {
            "max_drawdown_usd": 0.0, "max_drawdown_pct": 0.0, "max_drawdown_r": 0.0,
            "recovery_factor": None, "sharpe_ratio": None,
            "max_deposit_load_pct": None, "max_deposit_load_note": None,
            "max_consecutive_wins": 0, "max_consecutive_losses": 0,
            "max_consecutive_profit": 0.0, "max_consecutive_loss": 0.0,
            "avg_planned_risk_usd": None, "max_planned_risk_usd": None,
            "avg_actual_loss_usd": None, "daily_limit_breaches": 0,
            "correlated_overlaps": [], "drawdown_curve": [],
        },
        "symbol_stats": [],
        "time": {
            "period_curves": {"trade": [], "daily": [], "weekly": [], "monthly": []},
            "trades_per_week": 0.0, "weekly_volume": [],
            "avg_hold_mins": None, "avg_win_hold_mins": None, "avg_loss_hold_mins": None,
            "session_stats": [], "session_heatmap": [], "ist_block_heatmap": [],
        },
        "behavior": {
            "in_plan": {"trades": 0, "wins": 0, "win_rate": 0.0, "net_pnl": 0.0, "expectancy": 0.0},
            "out_of_plan": {"trades": 0, "wins": 0, "win_rate": 0.0, "net_pnl": 0.0, "expectancy": 0.0},
            "avg_checklist_compliance_pct": None,
            "grade_stats": [], "reason_stats": [], "factor_stats": [],
            "rule_stats": [],
            "trade_count_decay": [], "violations_per_week": [],
        },
    }


def get_performance_stats(
    db: Session,
    user_id: int,
    strategy_ids: Optional[List[int]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    query = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.status == "closed",
        Trade.pnl_realized.isnot(None),
    )

    partial_exec_query = (
        db.query(TradeExecution, Trade, Instrument)
        .join(Trade, TradeExecution.trade_id == Trade.id)
        .join(Instrument, Trade.instrument_id == Instrument.id)
        .filter(
            Trade.user_id == user_id,
            Trade.status == "open",
            TradeExecution.execution_type == "exit",
        )
    )

    all_active_query = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.status != "cancelled",
    )

    dep_query = db.query(StrategyDeposit).join(Strategy).filter(Strategy.user_id == user_id)
    strat_query = db.query(Strategy).filter(Strategy.user_id == user_id)

    if strategy_ids:
        query = query.filter(Trade.strategy_id.in_(strategy_ids))
        partial_exec_query = partial_exec_query.filter(Trade.strategy_id.in_(strategy_ids))
        all_active_query = all_active_query.filter(Trade.strategy_id.in_(strategy_ids))
        dep_query = dep_query.filter(StrategyDeposit.strategy_id.in_(strategy_ids))
        strat_query = strat_query.filter(Strategy.id.in_(strategy_ids))

    dt_start = None
    dt_end = None
    if start_date:
        try:
            dt_start = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            query = query.filter(Trade.closed_at >= dt_start)
            partial_exec_query = partial_exec_query.filter(TradeExecution.executed_at >= dt_start)
            all_active_query = all_active_query.filter(Trade.opened_at >= dt_start)
            dep_query = dep_query.filter(StrategyDeposit.date >= dt_start.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format")

    if end_date:
        try:
            dt_end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
            query = query.filter(Trade.closed_at <= dt_end)
            partial_exec_query = partial_exec_query.filter(TradeExecution.executed_at <= dt_end)
            all_active_query = all_active_query.filter(Trade.opened_at <= dt_end)
            dep_query = dep_query.filter(StrategyDeposit.date <= dt_end.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format")

    trades = query.order_by(asc(func.coalesce(Trade.closed_at, Trade.updated_at)), asc(Trade.id)).all()
    partial_rows = partial_exec_query.order_by(asc(TradeExecution.executed_at), asc(TradeExecution.id)).all()
    active_trades = all_active_query.order_by(asc(Trade.opened_at), asc(Trade.id)).all()
    deposits = dep_query.all()
    strategies = strat_query.all()

    net_funding = sum(float(d.amount) if d.kind == "deposit" else -float(d.amount) for d in deposits)

    if not trades and not partial_rows:
        return _empty_response(net_funding)

    # Load lookup maps
    strat_map = {s.id: s for s in strategies}
    inst_ids = {t.instrument_id for t in trades} | {t.instrument_id for t in active_trades}
    inst_map = (
        {i.id: i for i in db.query(Instrument).filter(Instrument.id.in_(inst_ids)).all()}
        if inst_ids else {}
    )

    closed_ids = [t.id for t in trades]
    exits_by_trade: Dict[int, List[TradeExecution]] = defaultdict(list)
    if closed_ids:
        for ex in (
            db.query(TradeExecution)
            .filter(TradeExecution.trade_id.in_(closed_ids), TradeExecution.execution_type == "exit")
            .order_by(asc(TradeExecution.executed_at), asc(TradeExecution.id))
            .all()
        ):
            exits_by_trade[ex.trade_id].append(ex)

    # Condition checks & rules for checklist compliance + per-rule performance
    req_rules_by_strat: Dict[int, set] = defaultdict(set)
    rule_lookup: Dict[int, StrategyRule] = {}
    if strat_map:
        for r in (
            db.query(StrategyRule)
            .filter(StrategyRule.strategy_id.in_(list(strat_map.keys())))
            .order_by(StrategyRule.sort_order.asc(), StrategyRule.id.asc())
            .all()
        ):
            rule_lookup[r.id] = r
            if r.is_required:
                req_rules_by_strat[r.strategy_id].add(r.id)

    checks_by_trade: Dict[int, List[TradeConditionCheck]] = defaultdict(list)
    if closed_ids:
        for ck in db.query(TradeConditionCheck).filter(TradeConditionCheck.trade_id.in_(closed_ids)).all():
            checks_by_trade[ck.trade_id].append(ck)

    # 1. Partial Exits on Open Trades -> Realized Events
    open_exited_totals = defaultdict(lambda: ZERO)
    for ex, tr, _ in partial_rows:
        open_exited_totals[tr.id] += Decimal(str(ex.size))

    realized_events: List[Tuple[datetime, int, int, float]] = []
    partial_pnl_total = ZERO
    for ex, tr, inst in partial_rows:
        ex_pnl = _execution_usd_pnl(tr, ex, inst, open_exited_totals[tr.id])
        partial_pnl_total += ex_pnl
        dt = _to_utc(ex.executed_at or tr.updated_at) or datetime.min.replace(tzinfo=timezone.utc)
        realized_events.append((dt, 0, ex.id, float(ex_pnl)))

    # 2. Core Summary & Edge Calculations
    winning_trades = [t for t in trades if float(t.pnl_realized) > 0]
    losing_trades = [t for t in trades if float(t.pnl_realized) < 0]
    breakeven_trades = [t for t in trades if float(t.pnl_realized) == 0]

    total_trades = len(trades)
    resolved_trades = len(winning_trades) + len(losing_trades)
    win_rate = (len(winning_trades) / resolved_trades * 100.0) if resolved_trades > 0 else 0.0

    gross_profit = sum(float(t.pnl_realized) for t in winning_trades)
    gross_loss = abs(sum(float(t.pnl_realized) for t in losing_trades))
    closed_pnl = gross_profit - gross_loss
    total_pnl = closed_pnl + float(partial_pnl_total)

    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (None if gross_profit > 0 else 0.0)
    avg_win = (gross_profit / len(winning_trades)) if winning_trades else 0.0
    avg_loss = (gross_loss / len(losing_trades)) if losing_trades else 0.0
    avg_pnl = (closed_pnl / total_trades) if total_trades > 0 else 0.0
    expectancy = ((win_rate / 100.0) * avg_win) - (((100.0 - win_rate) / 100.0) * avg_loss)
    payoff_ratio = (avg_win / avg_loss) if avg_loss > 0 else None

    # R-multiple metrics
    win_rs = [float(t.r_multiple) for t in winning_trades if t.r_multiple is not None]
    loss_rs = [abs(float(t.r_multiple)) for t in losing_trades if t.r_multiple is not None]
    all_rs = [float(t.r_multiple) for t in trades if t.r_multiple is not None]
    avg_win_r = (sum(win_rs) / len(win_rs)) if win_rs else None
    avg_loss_r = (sum(loss_rs) / len(loss_rs)) if loss_rs else None
    expectancy_r = (sum(all_rs) / len(all_rs)) if all_rs else None

    # Costs & Cost Drag
    total_commissions = sum(float(getattr(t, "commission", 0) or 0) for t in trades)
    total_swaps = sum(float(getattr(t, "swap", 0) or 0) for t in trades)
    total_spread_usd = sum(float(getattr(t, "spread_usd", 0) or 0) for t in trades)
    total_fees = sum(float(t.fees or 0) for t in trades)
    # Net friction paid (positive swap reduces drag, negative swap increases drag)
    total_costs = total_commissions + total_spread_usd + total_fees - total_swaps

    # Planned Risk & Actual Loss
    planned_risks: List[float] = []
    for t in trades:
        sl = getattr(t, "initial_stop_loss", None) or t.stop_loss
        inst = inst_map.get(t.instrument_id)
        if sl is not None and inst:
            fx = _approx_fx_rate(t, inst, exits_by_trade[t.id])
            dist = (float(t.entry_price) - float(sl)) if t.direction == "long" else (float(sl) - float(t.entry_price))
            if dist > 0 and fx and fx > 0:
                planned_risks.append(dist * float(inst.contract_size) * float(t.size) * fx)

    total_risk_taken = sum(planned_risks)
    cost_drag_pct = ((total_costs / total_risk_taken) * 100.0) if total_risk_taken > 0 else None

    # Best & Worst Trade
    best_trade_obj = None
    worst_trade_obj = None
    if trades:
        best_t = max(trades, key=lambda t: float(t.pnl_realized))
        worst_t = min(trades, key=lambda t: float(t.pnl_realized))
        best_inst = inst_map.get(best_t.instrument_id)
        worst_inst = inst_map.get(worst_t.instrument_id)
        best_trade_obj = {
            "trade_id": best_t.id,
            "symbol": best_inst.symbol if best_inst else f"#{best_t.instrument_id}",
            "direction": best_t.direction,
            "pnl": round(float(best_t.pnl_realized), 2),
            "r_multiple": round(float(best_t.r_multiple), 2) if best_t.r_multiple is not None else None,
            "closed_at": _to_ist(best_t.closed_at).strftime("%Y-%m-%d %H:%M") if best_t.closed_at else None,
        }
        worst_trade_obj = {
            "trade_id": worst_t.id,
            "symbol": worst_inst.symbol if worst_inst else f"#{worst_t.instrument_id}",
            "direction": worst_t.direction,
            "pnl": round(float(worst_t.pnl_realized), 2),
            "r_multiple": round(float(worst_t.r_multiple), 2) if worst_t.r_multiple is not None else None,
            "closed_at": _to_ist(worst_t.closed_at).strftime("%Y-%m-%d %H:%M") if worst_t.closed_at else None,
        }

    # 3. Single-pass breakdowns over closed trades
    emotion_data = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0, "pnl": 0.0})
    tag_data = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0, "pnl": 0.0})
    symbol_data = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0, "pips": 0.0, "rs": [], "comm": 0.0, "swap": 0.0})
    session_data = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0, "rs": []})
    sess_heat = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0})
    block_heat = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0})
    grade_data = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0, "pnl": 0.0})
    reason_data = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0, "pnl": 0.0})
    factor_data = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0, "pnl": 0.0})
    rule_perf = defaultdict(lambda: {"p_trades": 0, "p_wins": 0, "p_losses": 0, "p_pnl": 0.0, "f_trades": 0, "f_wins": 0, "f_losses": 0, "f_pnl": 0.0})
    in_plan_bucket = {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0}
    out_plan_bucket = {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0}

    hold_all: List[float] = []
    hold_wins: List[float] = []
    hold_losses: List[float] = []
    checklist_scores: List[float] = []

    # Consecutive streaks & Max R Drawdown
    cur_win_cnt = cur_loss_cnt = 0
    cur_win_amt = cur_loss_amt = 0.0
    max_win_cnt = max_loss_cnt = 0
    max_win_amt = max_loss_amt = 0.0

    cum_r = 0.0
    peak_r = 0.0
    max_dd_r = 0.0

    # R-distribution histogram
    r_buckets = {"<-2R": 0, "-2R to -1R": 0, "-1R to 0R": 0, "0R (BE)": 0, "0R to +1R": 0, "+1R to +2R": 0, "+2R to +3R": 0, ">+3R": 0}

    for t in trades:
        pnl = float(t.pnl_realized)
        is_win = 1 if pnl > 0 else 0
        is_loss = 1 if pnl < 0 else 0
        dt_close = _to_utc(t.closed_at or t.updated_at) or datetime.min.replace(tzinfo=timezone.utc)
        dt_open_ist = _to_ist(t.opened_at)
        realized_events.append((dt_close, 1, t.id, pnl))

        # Streaks
        if pnl > 0:
            cur_win_cnt += 1
            cur_win_amt += pnl
            cur_loss_cnt = 0
            cur_loss_amt = 0.0
            max_win_cnt = max(max_win_cnt, cur_win_cnt)
            max_win_amt = max(max_win_amt, cur_win_amt)
        elif pnl < 0:
            cur_loss_cnt += 1
            cur_loss_amt += abs(pnl)
            cur_win_cnt = 0
            cur_win_amt = 0.0
            max_loss_cnt = max(max_loss_cnt, cur_loss_cnt)
            max_loss_amt = max(max_loss_amt, cur_loss_amt)
        else:
            cur_win_cnt = cur_loss_cnt = 0
            cur_win_amt = cur_loss_amt = 0.0

        # R drawdown & distribution
        if t.r_multiple is not None:
            rv = float(t.r_multiple)
            cum_r += rv
            if cum_r > peak_r:
                peak_r = cum_r
            max_dd_r = max(max_dd_r, peak_r - cum_r)
            if rv < -2.0:
                r_buckets["<-2R"] += 1
            elif rv < -1.0:
                r_buckets["-2R to -1R"] += 1
            elif rv < 0.0:
                r_buckets["-1R to 0R"] += 1
            elif rv == 0.0:
                r_buckets["0R (BE)"] += 1
            elif rv < 1.0:
                r_buckets["0R to +1R"] += 1
            elif rv < 2.0:
                r_buckets["+1R to +2R"] += 1
            elif rv < 3.0:
                r_buckets["+2R to +3R"] += 1
            else:
                r_buckets[">+3R"] += 1

        # Hold duration
        if t.opened_at and t.closed_at:
            mins = (_to_utc(t.closed_at) - _to_utc(t.opened_at)).total_seconds() / 60.0
            if mins >= 0:
                hold_all.append(mins)
                if pnl > 0:
                    hold_wins.append(mins)
                elif pnl < 0:
                    hold_losses.append(mins)

        # Symbol stats & pips
        inst = inst_map.get(t.instrument_id)
        sym = inst.symbol if inst else f"#{t.instrument_id}"
        w_exit = _weighted_exit_price(t, exits_by_trade[t.id])
        pips_val = 0.0
        if inst and w_exit is not None and float(inst.pip_size or 0) > 0:
            pips_val = calculate_pips(t.direction, float(t.entry_price), w_exit, float(inst.pip_size))
        srec = symbol_data[sym]
        srec["trades"] += 1
        srec["wins"] += is_win
        srec["losses"] += is_loss
        srec["pnl"] += pnl
        srec["pips"] += pips_val
        srec["comm"] += float(getattr(t, "commission", 0) or 0)
        srec["swap"] += float(getattr(t, "swap", 0) or 0)
        if t.r_multiple is not None:
            srec["rs"].append(float(t.r_multiple))

        # Session & Heatmaps (based on entry timestamp IST)
        sess = getattr(t, "forex_session", None) or (get_forex_session(t.opened_at) if t.opened_at else "Unknown")
        sd = session_data[sess]
        sd["trades"] += 1
        sd["wins"] += is_win
        sd["losses"] += is_loss
        sd["pnl"] += pnl
        if t.r_multiple is not None:
            sd["rs"].append(float(t.r_multiple))

        if dt_open_ist:
            day_idx = dt_open_ist.weekday()
            sh = sess_heat[(day_idx, sess)]
            sh["trades"] += 1
            sh["wins"] += is_win
            sh["losses"] += is_loss
            sh["pnl"] += pnl

            blk = _ist_block_label(dt_open_ist.hour)
            bh = block_heat[(day_idx, blk)]
            bh["trades"] += 1
            bh["wins"] += is_win
            bh["losses"] += is_loss
            bh["pnl"] += pnl

        # Emotions & Tags
        if t.emotion:
            ed = emotion_data[t.emotion]
            ed["total"] += 1
            ed["wins"] += is_win
            ed["losses"] += is_loss
            ed["pnl"] += pnl
        if t.tags:
            for tag in t.tags:
                td = tag_data[tag]
                td["total"] += 1
                td["wins"] += is_win
                td["losses"] += is_loss
                td["pnl"] += pnl

        # Post-Trade Review & Plan Adherence
        rev = getattr(t, "post_trade_review", None) or {}
        if isinstance(rev, dict):
            grade = rev.get("execution_grade")
            if grade:
                gd = grade_data[str(grade).upper()]
                gd["total"] += 1
                gd["wins"] += is_win
                gd["losses"] += is_loss
                gd["pnl"] += pnl

            fp = rev.get("followed_plan")
            if fp is True:
                in_plan_bucket["trades"] += 1
                in_plan_bucket["wins"] += is_win
                in_plan_bucket["losses"] += is_loss
                in_plan_bucket["pnl"] += pnl
            elif fp is False:
                out_plan_bucket["trades"] += 1
                out_plan_bucket["wins"] += is_win
                out_plan_bucket["losses"] += is_loss
                out_plan_bucket["pnl"] += pnl

            for fac in (rev.get("contributing_factors") or []):
                if fac:
                    fd = factor_data[str(fac)]
                    fd["total"] += 1
                    fd["wins"] += is_win
                    fd["losses"] += is_loss
                    fd["pnl"] += pnl

        reason = getattr(t, "post_trade_reason", None)
        if reason:
            rd = reason_data[str(reason)]
            rd["total"] += 1
            rd["wins"] += is_win
            rd["losses"] += is_loss
            rd["pnl"] += pnl

        # Checklist compliance
        req_ids = req_rules_by_strat.get(t.strategy_id, set())
        if req_ids:
            passed_ids = {c.rule_id for c in checks_by_trade[t.id] if c.passed and c.rule_id in req_ids}
            checklist_scores.append((len(passed_ids) / len(req_ids)) * 100.0)

        for ck in checks_by_trade[t.id]:
            if ck.rule_id not in rule_lookup:
                continue
            rp = rule_perf[ck.rule_id]
            if ck.passed:
                rp["p_trades"] += 1
                rp["p_wins"] += is_win
                rp["p_losses"] += is_loss
                rp["p_pnl"] += pnl
            else:
                rp["f_trades"] += 1
                rp["f_wins"] += is_win
                rp["f_losses"] += is_loss
                rp["f_pnl"] += pnl

    # 4. Chronological Equity Curve, Period Curves (Trade/Daily/Weekly/Monthly), Drawdown & Sharpe
    realized_events.sort(key=lambda item: (item[0], item[1], item[2]))

    equity_curve = []
    drawdown_curve = []
    trade_curve = []
    daily_buckets = defaultdict(lambda: {"pnl": 0.0, "trades": 0})
    weekly_buckets = defaultdict(lambda: {"pnl": 0.0, "trades": 0})
    monthly_buckets = defaultdict(lambda: {"pnl": 0.0, "trades": 0})

    cumulative = 0.0
    peak = 0.0
    max_drawdown = 0.0
    max_drawdown_pct = 0.0

    for dt_utc, ev_type, _, pnl in realized_events:
        cumulative = round(cumulative + pnl, 2)
        if cumulative > peak:
            peak = cumulative
        dd_usd = round(peak - cumulative, 2)
        if dd_usd > max_drawdown:
            max_drawdown = dd_usd

        peak_equity = net_funding + peak if net_funding > 0 else peak
        dd_pct = round((dd_usd / peak_equity) * 100.0, 2) if peak_equity > 0 else 0.0
        if dd_pct > max_drawdown_pct:
            max_drawdown_pct = dd_pct

        dt_ist = dt_utc.astimezone(IST) if dt_utc.year > 1 else None
        date_str = dt_ist.strftime("%Y-%m-%d %H:%M") if dt_ist else ""

        equity_curve.append({"date": date_str, "cumulative_pnl": cumulative})
        drawdown_curve.append({"date": date_str, "drawdown_usd": -dd_usd, "drawdown_pct": -dd_pct})
        trade_curve.append({"label": date_str, "period_pnl": round(pnl, 2), "cumulative_pnl": cumulative, "trades": 1})

        if dt_ist:
            d_key = dt_ist.strftime("%Y-%m-%d")
            w_key = _iso_week_label(dt_ist)
            m_key = dt_ist.strftime("%Y-%m")
            daily_buckets[d_key]["pnl"] += pnl
            daily_buckets[d_key]["trades"] += 1
            weekly_buckets[w_key]["pnl"] += pnl
            weekly_buckets[w_key]["trades"] += 1
            monthly_buckets[m_key]["pnl"] += pnl
            monthly_buckets[m_key]["trades"] += 1

    def _build_period_curve(buckets: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        run = 0.0
        for key in sorted(buckets.keys()):
            pp = round(buckets[key]["pnl"], 2)
            run = round(run + pp, 2)
            out.append({
                "label": key,
                "period_pnl": pp,
                "cumulative_pnl": run,
                "trades": buckets[key]["trades"],
            })
        return out

    daily_curve = _build_period_curve(daily_buckets)
    weekly_curve = _build_period_curve(weekly_buckets)
    monthly_curve = _build_period_curve(monthly_buckets)

    # Recovery Factor & Annualized Sharpe Ratio (daily active returns)
    recovery_factor = round(total_pnl / max_drawdown, 2) if max_drawdown > 0 else None

    sharpe_ratio = None
    if len(daily_curve) >= 2:
        daily_returns = []
        running_eq = net_funding if net_funding > 0 else None
        for pt in daily_curve:
            if running_eq and running_eq > 0:
                daily_returns.append(pt["period_pnl"] / running_eq)
                running_eq += pt["period_pnl"]
            else:
                daily_returns.append(pt["period_pnl"])
        mean_r = sum(daily_returns) / len(daily_returns)
        var_r = sum((r - mean_r) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
        std_r = math.sqrt(var_r) if var_r > 0 else 0.0
        if std_r > 0:
            sharpe_ratio = round((mean_r / std_r) * math.sqrt(252), 2)

    # 5. Rolling 20-Trade Expectancy & Profit Factor
    rolling_window = 20
    rolling_series = []
    if total_trades >= 5:
        win_n = min(rolling_window, max(5, total_trades))
        for idx in range(win_n - 1, total_trades):
            chunk = trades[idx - win_n + 1: idx + 1]
            c_pnls = [float(x.pnl_realized) for x in chunk]
            c_gp = sum(p for p in c_pnls if p > 0)
            c_gl = abs(sum(p for p in c_pnls if p < 0))
            c_exp_usd = sum(c_pnls) / len(c_pnls)
            c_rs = [float(x.r_multiple) for x in chunk if x.r_multiple is not None]
            c_exp_r = round(sum(c_rs) / len(c_rs), 2) if c_rs else None
            c_pf = round(c_gp / c_gl, 2) if c_gl > 0 else None
            dt_c = _to_ist(chunk[-1].closed_at or chunk[-1].updated_at)
            rolling_series.append({
                "trade_num": idx + 1,
                "date": dt_c.strftime("%Y-%m-%d") if dt_c else f"#{idx + 1}",
                "rolling_expectancy_usd": round(c_exp_usd, 2),
                "rolling_expectancy_r": c_exp_r,
                "rolling_pf": c_pf,
            })

    # 6. Sweep-line: Max Deposit Load (%) & Correlated Overlapping Exposure
    now_utc = datetime.now(timezone.utc)
    max_deposit_load_pct = None
    max_deposit_load_note = None
    any_explicit_leverage = False
    overlap_counter: Dict[Tuple[str, str], int] = defaultdict(int)

    if active_trades:
        intervals = []
        for tr in active_trades:
            t_open = _to_utc(tr.opened_at)
            t_close = _to_utc(tr.closed_at) if tr.status == "closed" and tr.closed_at else now_utc
            if not t_open or t_close < t_open:
                continue
            inst = inst_map.get(tr.instrument_id)
            strat = strat_map.get(tr.strategy_id)
            bd = getattr(strat, "broker_details", None) or {}
            lev, is_cfg = _parse_leverage(bd.get("leverage") if isinstance(bd, dict) else None)
            if is_cfg:
                any_explicit_leverage = True
            fx = _approx_fx_rate(tr, inst, exits_by_trade.get(tr.id, []))
            notional = _notional_usd(tr, inst, fx)
            margin_req = (notional / lev) if (notional and lev > 0) else 0.0
            intervals.append({
                "id": tr.id,
                "open": t_open,
                "close": t_close,
                "margin": margin_req,
                "symbol": inst.symbol if inst else f"#{tr.instrument_id}",
                "ccys": set(_pair_currencies(inst)),
            })

        # Pairwise overlap for correlated currencies
        for i in range(len(intervals)):
            a = intervals[i]
            for j in range(i + 1, len(intervals)):
                b = intervals[j]
                if b["open"] >= a["close"]:
                    break
                shared = a["ccys"] & b["ccys"]
                if shared:
                    pair_combo = " + ".join(sorted([a["symbol"], b["symbol"]]))
                    for ccy in shared:
                        overlap_counter[(ccy, pair_combo)] += 1

        # Sweep-line for peak margin load against equity
        if net_funding > 0 and intervals:
            margin_events = []
            for iv in intervals:
                if iv["margin"] > 0:
                    margin_events.append((iv["open"], 1, iv["margin"]))
                    margin_events.append((iv["close"], -1, iv["margin"]))
            margin_events.sort(key=lambda x: (x[0], x[1]))

            # Running closed PnL pointer for approximate equity at each event
            pnl_idx = 0
            running_closed_pnl = 0.0
            active_margin = 0.0
            peak_load = 0.0
            for ts, kind, amt in margin_events:
                while pnl_idx < len(realized_events) and realized_events[pnl_idx][0] <= ts:
                    running_closed_pnl += realized_events[pnl_idx][3]
                    pnl_idx += 1
                if kind == 1:
                    active_margin += amt
                else:
                    active_margin = max(0.0, active_margin - amt)
                eq = net_funding + running_closed_pnl
                if eq > 0 and active_margin > 0:
                    peak_load = max(peak_load, (active_margin / eq) * 100.0)
            if peak_load > 0:
                max_deposit_load_pct = round(peak_load, 2)
                max_deposit_load_note = (
                    "Based on configured strategy broker leverage"
                    if any_explicit_leverage
                    else "Estimated at 1:100 (set Leverage in Strategy → Broker Details for exact margin)"
                )

    correlated_overlaps = [
        {"currency": ccy, "pair_combo": combo, "overlap_count": cnt}
        for (ccy, combo), cnt in sorted(overlap_counter.items(), key=lambda x: x[1], reverse=True)[:10]
    ]

    # 7. Trade-Count Decay (Trade #1, #2, #3+ per IST day) & Daily Loss Adherence
    daily_seq_buckets = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0})
    trades_by_day_opened = defaultdict(list)
    for t in trades:
        dt_o = _to_ist(t.opened_at)
        if dt_o:
            trades_by_day_opened[dt_o.strftime("%Y-%m-%d")].append(t)

    for day_key, day_trades in trades_by_day_opened.items():
        day_trades.sort(key=lambda x: (_to_utc(x.opened_at), x.id))
        for seq_idx, t in enumerate(day_trades, start=1):
            slot = f"Trade #{seq_idx}" if seq_idx <= 3 else "Trade #4+"
            b = daily_seq_buckets[slot]
            pnl = float(t.pnl_realized)
            b["trades"] += 1
            if pnl > 0:
                b["wins"] += 1
            elif pnl < 0:
                b["losses"] += 1
            b["pnl"] += pnl

    decay_order = ["Trade #1", "Trade #2", "Trade #3", "Trade #4+"]
    trade_count_decay = []
    for slot in decay_order:
        if slot in daily_seq_buckets:
            b = daily_seq_buckets[slot]
            res = b["wins"] + b["losses"]
            trade_count_decay.append({
                "slot": slot,
                "trades": b["trades"],
                "win_rate": round((b["wins"] / res) * 100, 1) if res > 0 else 0.0,
                "net_pnl": round(b["pnl"], 2),
                "expectancy": round(b["pnl"] / b["trades"], 2) if b["trades"] > 0 else 0.0,
            })

    # Daily loss limit adherence + Violations per week
    daily_limit_breaches = 0
    weekly_viol = defaultdict(lambda: {"violations": 0, "trades": 0})
    trades_by_strat_day = defaultdict(list)

    for t in active_trades:
        dt_o = _to_ist(t.opened_at)
        if not dt_o:
            continue
        wk = _iso_week_label(dt_o)
        weekly_viol[wk]["trades"] += 1
        viols = t.rule_violations if isinstance(t.rule_violations, dict) else {}
        if viols:
            weekly_viol[wk]["violations"] += len(viols)
        if "guard_max_daily_loss_usd" in viols or "guard_max_daily_loss_pct" in viols:
            daily_limit_breaches += 1
        trades_by_strat_day[(t.strategy_id, dt_o.strftime("%Y-%m-%d"))].append(t)

    # Also detect post-limit trades retroactively if strategy has max_daily_loss_usd configured
    if daily_limit_breaches == 0:
        for (sid, _), sday_trades in trades_by_strat_day.items():
            strat = strat_map.get(sid)
            rc = getattr(strat, "risk_config", None) or {}
            cap = rc.get("max_daily_loss_usd") if isinstance(rc, dict) else None
            if not cap:
                continue
            sday_trades.sort(key=lambda x: (_to_utc(x.opened_at), x.id))
            closed_so_far = []
            for tr in sday_trades:
                tr_open = _to_utc(tr.opened_at)
                loss_before = sum(
                    float(prev.pnl_realized)
                    for prev in closed_so_far
                    if prev.closed_at and _to_utc(prev.closed_at) <= tr_open
                )
                if loss_before <= -float(cap):
                    daily_limit_breaches += 1
                if tr.status == "closed" and tr.pnl_realized is not None:
                    closed_so_far.append(tr)

    violations_per_week = [
        {"week": wk, "violations": d["violations"], "trades": d["trades"]}
        for wk, d in sorted(weekly_viol.items())
    ]

    # 8. Trades per week & Weekly volume
    weekly_volume = [
        {
            "week": pt["label"],
            "trades": pt["trades"],
            "net_pnl": pt["period_pnl"],
            "expectancy": round(pt["period_pnl"] / pt["trades"], 2) if pt["trades"] > 0 else 0.0,
        }
        for pt in weekly_curve
    ]
    trades_per_week = round(total_trades / len(weekly_curve), 2) if weekly_curve else float(total_trades)

    # Helper to format CategoryStat lists
    def _fmt_cat_list(raw_map: Dict[str, Dict[str, Any]], title_case: bool = False) -> List[Dict[str, Any]]:
        out = []
        for k, v in raw_map.items():
            res = v["wins"] + v["losses"]
            out.append({
                "name": k.title() if title_case else k,
                "trades": v["total"],
                "win_rate": round((v["wins"] / res) * 100, 1) if res > 0 else 0.0,
                "pnl": round(v["pnl"], 2),
                "expectancy": round(v["pnl"] / v["total"], 2) if v["total"] > 0 else 0.0,
            })
        out.sort(key=lambda x: x["pnl"], reverse=True)
        return out

    emotion_stats = _fmt_cat_list(emotion_data, title_case=True)
    tag_stats = _fmt_cat_list(tag_data)
    reason_stats = _fmt_cat_list(reason_data)
    factor_stats = _fmt_cat_list(factor_data)

    grade_order = ["A", "B", "C", "D", "F"]
    grade_stats = []
    for g in grade_order:
        if g in grade_data:
            v = grade_data[g]
            res = v["wins"] + v["losses"]
            grade_stats.append({
                "name": f"Grade {g}",
                "trades": v["total"],
                "win_rate": round((v["wins"] / res) * 100, 1) if res > 0 else 0.0,
                "pnl": round(v["pnl"], 2),
                "expectancy": round(v["pnl"] / v["total"], 2) if v["total"] > 0 else 0.0,
            })

    def _fmt_plan(b: Dict[str, Any]) -> Dict[str, Any]:
        res = b["wins"] + b["losses"]
        return {
            "trades": b["trades"],
            "wins": b["wins"],
            "win_rate": round((b["wins"] / res) * 100, 1) if res > 0 else 0.0,
            "net_pnl": round(b["pnl"], 2),
            "expectancy": round(b["pnl"] / b["trades"], 2) if b["trades"] > 0 else 0.0,
        }

    # Format Symbol, Session, and Heatmap arrays
    symbol_stats = []
    for sym, v in symbol_data.items():
        res = v["wins"] + v["losses"]
        symbol_stats.append({
            "symbol": sym,
            "trades": v["trades"],
            "wins": v["wins"],
            "losses": v["losses"],
            "win_rate": round((v["wins"] / res) * 100, 1) if res > 0 else 0.0,
            "net_pnl": round(v["pnl"], 2),
            "total_pips": round(v["pips"], 1),
            "avg_r": round(sum(v["rs"]) / len(v["rs"]), 2) if v["rs"] else None,
            "commissions": round(v["comm"], 2),
            "swaps": round(v["swap"], 2),
        })
    symbol_stats.sort(key=lambda x: x["net_pnl"], reverse=True)

    session_stats = []
    for sess in SESSION_ORDER:
        if sess in session_data:
            v = session_data[sess]
            res = v["wins"] + v["losses"]
            session_stats.append({
                "session": sess,
                "trades": v["trades"],
                "wins": v["wins"],
                "win_rate": round((v["wins"] / res) * 100, 1) if res > 0 else 0.0,
                "net_pnl": round(v["pnl"], 2),
                "expectancy": round(v["pnl"] / v["trades"], 2) if v["trades"] > 0 else 0.0,
                "avg_r": round(sum(v["rs"]) / len(v["rs"]), 2) if v["rs"] else None,
            })

    def _build_heatmap(raw_heat, buckets: List[str]) -> List[Dict[str, Any]]:
        cells = []
        for day_idx, day_name in enumerate(WEEKDAYS):
            for bk in buckets:
                v = raw_heat.get((day_idx, bk))
                if v:
                    res = v["wins"] + v["losses"]
                    cells.append({
                        "day": day_name,
                        "day_idx": day_idx,
                        "bucket": bk,
                        "trades": v["trades"],
                        "wins": v["wins"],
                        "win_rate": round((v["wins"] / res) * 100, 1) if res > 0 else 0.0,
                        "net_pnl": round(v["pnl"], 2),
                    })
                else:
                    cells.append({
                        "day": day_name,
                        "day_idx": day_idx,
                        "bucket": bk,
                        "trades": 0,
                        "wins": 0,
                        "win_rate": 0.0,
                        "net_pnl": 0.0,
                    })
        return cells

    pillar_rank = {"condition": 0, "entry": 1, "stop": 2, "target": 3, "risk": 4}
    rule_stats = []
    for rid, rp in rule_perf.items():
        robj = rule_lookup[rid]
        p_res = rp["p_wins"] + rp["p_losses"]
        f_res = rp["f_wins"] + rp["f_losses"]
        canon = cestr_rules.canonical_pillar(robj.rule_type)
        rule_stats.append({
            "rule_id": rid,
            "rule_type": canon,
            "label": robj.label,
            "spec": cestr_rules.format_rule_spec(robj.params),
            "passed_trades": rp["p_trades"],
            "passed_win_rate": round((rp["p_wins"] / p_res) * 100, 1) if p_res > 0 else 0.0,
            "passed_pnl": round(rp["p_pnl"], 2),
            "failed_trades": rp["f_trades"],
            "failed_win_rate": round((rp["f_wins"] / f_res) * 100, 1) if f_res > 0 else 0.0,
            "failed_pnl": round(rp["f_pnl"], 2),
        })
    rule_stats.sort(key=lambda x: (pillar_rank.get(x["rule_type"], 9), -x["passed_pnl"]))

    return {
        "net_funding": round(net_funding, 2),
        "total_trades": total_trades,
        "win_rate": round(win_rate, 2),
        "total_pnl": round(total_pnl, 2),
        "expectancy": round(expectancy, 2),
        "profit_factor": round(profit_factor, 2) if profit_factor is not None else None,
        "max_drawdown": round(max_drawdown, 2),
        "equity_curve": equity_curve,
        "emotion_stats": emotion_stats,
        "tag_stats": tag_stats,
        "summary": {
            "gross_profit": round(gross_profit, 2),
            "gross_loss": round(gross_loss, 2),
            "net_pnl": round(total_pnl, 2),
            "avg_pnl": round(avg_pnl, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "avg_win_r": round(avg_win_r, 2) if avg_win_r is not None else None,
            "avg_loss_r": round(avg_loss_r, 2) if avg_loss_r is not None else None,
            "payoff_ratio": round(payoff_ratio, 2) if payoff_ratio is not None else None,
            "expectancy_r": round(expectancy_r, 2) if expectancy_r is not None else None,
            "wins": len(winning_trades),
            "losses": len(losing_trades),
            "breakevens": len(breakeven_trades),
            "commissions": round(total_commissions, 2),
            "swaps": round(total_swaps, 2),
            "spread_usd": round(total_spread_usd, 2),
            "fees": round(total_fees, 2),
            "total_costs": round(total_costs, 2),
            "cost_drag_pct": round(cost_drag_pct, 2) if cost_drag_pct is not None else None,
        },
        "directions": {
            "long": _compute_direction_stat([t for t in trades if t.direction == "long"]),
            "short": _compute_direction_stat([t for t in trades if t.direction == "short"]),
        },
        "best_trade": best_trade_obj,
        "worst_trade": worst_trade_obj,
        "edge": {
            "rolling_window_size": min(rolling_window, max(5, total_trades)) if total_trades >= 5 else rolling_window,
            "rolling_series": rolling_series,
            "r_distribution": [{"bucket": k, "count": v} for k, v in r_buckets.items()],
        },
        "risk": {
            "max_drawdown_usd": round(max_drawdown, 2),
            "max_drawdown_pct": round(max_drawdown_pct, 2),
            "max_drawdown_r": round(max_dd_r, 2),
            "recovery_factor": recovery_factor,
            "sharpe_ratio": sharpe_ratio,
            "max_deposit_load_pct": max_deposit_load_pct,
            "max_deposit_load_note": max_deposit_load_note,
            "max_consecutive_wins": max_win_cnt,
            "max_consecutive_losses": max_loss_cnt,
            "max_consecutive_profit": round(max_win_amt, 2),
            "max_consecutive_loss": round(max_loss_amt, 2),
            "avg_planned_risk_usd": round(sum(planned_risks) / len(planned_risks), 2) if planned_risks else None,
            "max_planned_risk_usd": round(max(planned_risks), 2) if planned_risks else None,
            "avg_actual_loss_usd": round(avg_loss, 2) if losing_trades else None,
            "daily_limit_breaches": daily_limit_breaches,
            "correlated_overlaps": correlated_overlaps,
            "drawdown_curve": drawdown_curve,
        },
        "symbol_stats": symbol_stats,
        "time": {
            "period_curves": {
                "trade": trade_curve,
                "daily": daily_curve,
                "weekly": weekly_curve,
                "monthly": monthly_curve,
            },
            "trades_per_week": trades_per_week,
            "weekly_volume": weekly_volume,
            "avg_hold_mins": round(sum(hold_all) / len(hold_all), 1) if hold_all else None,
            "avg_win_hold_mins": round(sum(hold_wins) / len(hold_wins), 1) if hold_wins else None,
            "avg_loss_hold_mins": round(sum(hold_losses) / len(hold_losses), 1) if hold_losses else None,
            "session_stats": session_stats,
            "session_heatmap": _build_heatmap(sess_heat, SESSION_ORDER),
            "ist_block_heatmap": _build_heatmap(block_heat, IST_BLOCKS),
        },
        "behavior": {
            "in_plan": _fmt_plan(in_plan_bucket),
            "out_of_plan": _fmt_plan(out_plan_bucket),
            "avg_checklist_compliance_pct": round(sum(checklist_scores) / len(checklist_scores), 1) if checklist_scores else None,
            "grade_stats": grade_stats,
            "reason_stats": reason_stats,
            "factor_stats": factor_stats,
            "rule_stats": rule_stats,
            "trade_count_decay": trade_count_decay,
            "violations_per_week": violations_per_week,
        },
    }
