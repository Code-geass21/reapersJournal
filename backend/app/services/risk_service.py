from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.instrument import Instrument
from app.models.news import NewsEvent
from app.models.price import PriceCache
from app.models.strategy import Strategy, StrategyDeposit, StrategyRule
from app.models.trade import Trade, TradeExecution
from app.schemas.strategy import StrategyRiskConfig
from app.services import pnl_service
from app.utils.trading_math import calculate_quote_pnl

IST = timezone(timedelta(hours=5, minutes=30))
ZERO = Decimal("0")
CENT = Decimal("0.01")


def _d(val: Any) -> Optional[Decimal]:
    if val is None or val == "":
        return None
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def _r2(val: Optional[Decimal]) -> Optional[float]:
    if val is None:
        return None
    return float(val.quantize(CENT, rounding=ROUND_HALF_UP))


def _to_utc(dt: Any) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, date) and not isinstance(dt, datetime):
        return datetime(dt.year, dt.month, dt.day, tzinfo=IST).astimezone(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _cashflow_utc(dep: StrategyDeposit) -> datetime:
    """Use exact created_at for same-day IST funding events; day bounds for backdated rows."""
    created_utc = _to_utc(getattr(dep, "created_at", None))
    if created_utc and created_utc.astimezone(IST).date() == dep.date:
        return created_utc
    if dep.kind == "withdrawal":
        return datetime(dep.date.year, dep.date.month, dep.date.day, 23, 59, 59, tzinfo=IST).astimezone(timezone.utc)
    return datetime(dep.date.year, dep.date.month, dep.date.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)


def _forex_session(dt_utc: datetime) -> str:
    h = dt_utc.hour
    if 13 <= h < 17:
        return "London_NY_Overlap"
    if 8 <= h < 13:
        return "London"
    if 17 <= h < 22:
        return "New_York"
    if 0 <= h < 8:
        return "Tokyo"
    return "Sydney"


def _pct_of(usd: Optional[Decimal], base: Decimal) -> Optional[Decimal]:
    if usd is None or base <= ZERO:
        return None
    return (usd / base) * Decimal("100")


def _fmt_dual(usd: Optional[Decimal], pct: Optional[Decimal]) -> str:
    if usd is not None and pct is not None:
        return f"${usd.quantize(CENT)} ({pct.quantize(CENT)}%)"
    if usd is not None:
        return f"${usd.quantize(CENT)}"
    if pct is not None:
        return f"{pct.quantize(CENT)}%"
    return "N/A"


def _resolve_fx_to_usd(
    db: Session,
    instrument: Instrument,
    reference_price: Optional[Decimal] = None,
) -> Optional[Decimal]:
    quote_ccy = (instrument.quote_ccy or "USD").strip().upper()
    if quote_ccy == "USD":
        return Decimal("1")

    try:
        return pnl_service.get_usd_conversion_rate(db, quote_ccy, allow_stale=True)
    except ValueError:
        pass

    # Fallback: if the traded pair itself is USD/{quote_ccy} or {quote_ccy}/USD
    clean = (instrument.symbol or "").upper().replace("/", "").replace("=X", "")
    if reference_price and reference_price > ZERO:
        if clean == f"USD{quote_ccy}":
            return Decimal("1") / reference_price
        if clean == f"{quote_ccy}USD":
            return reference_price
    return None


def _pair_currencies(instrument: Instrument) -> List[str]:
    ccys = set()
    sym = (instrument.symbol or "").upper().replace("=X", "")
    if "/" in sym:
        parts = [p.strip() for p in sym.split("/") if len(p.strip()) == 3]
        ccys.update(parts)
    elif len(sym) == 6:
        ccys.add(sym[:3])
        ccys.add(sym[3:])
    if instrument.quote_ccy:
        ccys.add(instrument.quote_ccy.strip().upper())
    return sorted(ccys)


def _position_risk_usd(
    direction: str,
    entry_price: Decimal,
    stop_loss: Optional[Decimal],
    lots: Decimal,
    contract_size: int,
    fx_rate: Optional[Decimal],
) -> Optional[Decimal]:
    if stop_loss is None or fx_rate is None or lots <= ZERO:
        return None
    dist = (entry_price - stop_loss) if direction == "long" else (stop_loss - entry_price)
    if dist <= ZERO:
        # SL moved to breakeven or locked in profit -> $0 remaining downside risk
        return ZERO
    return dist * Decimal(str(contract_size)) * lots * fx_rate


def _resolve_limit_pair(
    limit_usd: Optional[float],
    limit_pct: Optional[float],
    base: Decimal,
) -> Dict[str, Optional[float]]:
    """Returns configured + derived USD and % values plus the tightest effective cap."""
    u = _d(limit_usd)
    p = _d(limit_pct)

    derived_usd_from_pct = (base * p / Decimal("100")) if (p is not None and base > ZERO) else None
    derived_pct_from_usd = _pct_of(u, base) if u is not None else None

    effective_usd: Optional[Decimal] = None
    if u is not None and derived_usd_from_pct is not None:
        effective_usd = min(u, derived_usd_from_pct)
    elif u is not None:
        effective_usd = u
    elif derived_usd_from_pct is not None:
        effective_usd = derived_usd_from_pct

    effective_pct = _pct_of(effective_usd, base) if effective_usd is not None else p

    return {
        "configured_usd": _r2(u),
        "configured_pct": _r2(p),
        "effective_usd": _r2(effective_usd),
        "effective_pct": _r2(effective_pct),
        "derived_usd_from_pct": _r2(derived_usd_from_pct),
        "derived_pct_from_usd": _r2(derived_pct_from_usd),
    }


def get_strategy_risk_status(
    db: Session,
    user_id: int,
    strategy_id: int,
    proposed: Optional[Dict[str, Any]] = None,
    exclude_trade_id: Optional[int] = None,
) -> Dict[str, Any]:
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == user_id,
    ).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    cfg = StrategyRiskConfig(**(strategy.risk_config or {}))
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)
    day_start_utc = datetime(now_ist.year, now_ist.month, now_ist.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)
    week_start_ist = (now_ist - timedelta(days=now_ist.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start_utc = week_start_ist.astimezone(timezone.utc)

    # 1. Funding & Strategy Capital
    deposits = db.query(StrategyDeposit).filter(StrategyDeposit.strategy_id == strategy_id).all()
    net_funding = sum(
        (_d(dep.amount) if dep.kind == "deposit" else -_d(dep.amount) for dep in deposits),
        ZERO,
    )

    trades = (
        db.query(Trade)
        .filter(Trade.strategy_id == strategy_id, Trade.user_id == user_id)
        .order_by(Trade.opened_at.asc(), Trade.id.asc())
        .all()
    )

    realized_pnl_total = sum(
        (_d(t.pnl_realized) or ZERO for t in trades if t.status != "cancelled" and t.pnl_realized is not None),
        ZERO,
    )
    current_balance = net_funding + realized_pnl_total
    capital_base = current_balance if cfg.capital_base == "current_balance" else net_funding

    # 2. Live Open Market Exposure & Unrealized P&L
    all_open_trades = [t for t in trades if t.status == "open"]
    open_trades = [t for t in all_open_trades if t.id != exclude_trade_id]
    all_open_ids = [t.id for t in all_open_trades]

    exits_by_trade: Dict[int, Decimal] = defaultdict(lambda: ZERO)
    exit_execs_by_trade: Dict[int, List[TradeExecution]] = defaultdict(list)
    if all_open_ids:
        exit_rows = (
            db.query(TradeExecution)
            .filter(TradeExecution.trade_id.in_(all_open_ids), TradeExecution.execution_type == "exit")
            .order_by(TradeExecution.executed_at.asc(), TradeExecution.id.asc())
            .all()
        )
        for ex in exit_rows:
            exits_by_trade[ex.trade_id] += _d(ex.size) or ZERO
            exit_execs_by_trade[ex.trade_id].append(ex)

    inst_ids = list({t.instrument_id for t in all_open_trades})
    if proposed and proposed.get("instrument_id"):
        inst_ids.append(int(proposed["instrument_id"]))
    inst_map: Dict[int, Instrument] = {}
    if inst_ids:
        for inst in db.query(Instrument).filter(Instrument.id.in_(set(inst_ids))).all():
            inst_map[inst.id] = inst

    open_risk_usd = ZERO
    open_lots_total = ZERO
    unrealized_pnl_total = ZERO
    unprotected_open_trades = 0
    open_trades_by_pair: Dict[int, int] = defaultdict(int)

    for ot in open_trades:
        inst = inst_map.get(ot.instrument_id)
        rem_lots = max(ZERO, (_d(ot.size) or ZERO) - exits_by_trade[ot.id])
        if rem_lots <= ZERO:
            continue
        open_lots_total += rem_lots
        open_trades_by_pair[ot.instrument_id] += 1

        if not inst:
            continue
        entry_d = _d(ot.entry_price)
        sl_d = _d(ot.stop_loss)
        fx = _resolve_fx_to_usd(db, inst, entry_d)

        if sl_d is None:
            unprotected_open_trades += 1
        else:
            tr_risk = _position_risk_usd(ot.direction, entry_d, sl_d, rem_lots, inst.contract_size, fx)
            if tr_risk is not None:
                open_risk_usd += tr_risk

        cached = db.query(PriceCache).filter(PriceCache.provider_symbol == inst.provider_symbol).first()
        if cached and cached.price is not None and fx is not None:
            cur_px = _d(cached.price)
            pdiff = (cur_px - entry_d) if ot.direction == "long" else (entry_d - cur_px)
            unrealized_pnl_total += pdiff * Decimal(str(inst.contract_size)) * rem_lots * fx

    # 3. Daily & Weekly Counts / P&L (IST)
    trades_today = sum(
        1
        for t in trades
        if t.id != exclude_trade_id
        and t.status != "cancelled"
        and (_to_utc(t.opened_at) or datetime.min.replace(tzinfo=timezone.utc)) >= day_start_utc
    )

    closed_trades = [t for t in trades if t.status == "closed" and t.pnl_realized is not None]
    daily_realized_pnl = sum(
        (_d(t.pnl_realized) or ZERO for t in closed_trades if (_to_utc(t.closed_at) or datetime.min.replace(tzinfo=timezone.utc)) >= day_start_utc),
        ZERO,
    )
    weekly_realized_pnl = sum(
        (_d(t.pnl_realized) or ZERO for t in closed_trades if (_to_utc(t.closed_at) or datetime.min.replace(tzinfo=timezone.utc)) >= week_start_utc),
        ZERO,
    )

    # Include realized P&L from partial exits executed today / this week on still-open trades
    for ot in all_open_trades:
        inst = inst_map.get(ot.instrument_id)
        tot_ex_sz = exits_by_trade[ot.id]
        for ex in exit_execs_by_trade[ot.id]:
            if inst and ex.exchange_rate is not None:
                q_pnl = Decimal(str(calculate_quote_pnl(
                    ot.direction, float(ot.entry_price), float(ex.price), float(ex.size), inst.contract_size
                )))
                ex_usd = (q_pnl * Decimal(str(ex.exchange_rate))).quantize(CENT, rounding=ROUND_HALF_UP)
            elif ot.pnl_realized is not None and tot_ex_sz > ZERO:
                ex_usd = ((_d(ot.pnl_realized) or ZERO) * ((_d(ex.size) or ZERO) / tot_ex_sz)).quantize(CENT, rounding=ROUND_HALF_UP)
            else:
                ex_usd = ZERO

            ex_ts = _to_utc(ex.executed_at) or datetime.min.replace(tzinfo=timezone.utc)
            if ex_ts >= day_start_utc:
                daily_realized_pnl += ex_usd
            if ex_ts >= week_start_utc:
                weekly_realized_pnl += ex_usd

    floating_loss = min(ZERO, unrealized_pnl_total)
    daily_effective_pnl = daily_realized_pnl + floating_loss
    weekly_effective_pnl = weekly_realized_pnl + floating_loss

    daily_loss_usd = max(ZERO, -daily_effective_pnl)
    daily_profit_usd = max(ZERO, daily_realized_pnl)
    weekly_loss_usd = max(ZERO, -weekly_effective_pnl)

    # 4. Cashflow-Immune Strategy Drawdown (Pure Trading P&L for $, Time-Weighted NAV for %)
    events: List[Tuple[datetime, int, int, str, Decimal]] = []
    for dep in deposits:
        cf = _d(dep.amount) if dep.kind == "deposit" else -_d(dep.amount)
        prio = 0 if dep.kind == "deposit" else 2
        events.append((_cashflow_utc(dep), prio, dep.id, "cashflow", cf))
    for ct in closed_trades:
        ts = _to_utc(ct.closed_at or ct.opened_at) or datetime.min.replace(tzinfo=timezone.utc)
        events.append((ts, 1, ct.id, "trade", _d(ct.pnl_realized) or ZERO))
    events.sort(key=lambda x: (x[0], x[1], x[2]))

    running_bal = ZERO
    cum_pnl = ZERO
    peak_pnl = ZERO
    max_drawdown_usd = ZERO

    nav = Decimal("1")
    peak_nav = Decimal("1")
    max_drawdown_pct = ZERO
    has_twr_base = False

    for _, _, _, ev_kind, delta in events:
        if ev_kind == "cashflow":
            # Deposits and withdrawals adjust account balance ONLY; NAV & trading P&L peak stay untouched
            running_bal += delta
        else:
            if running_bal > ZERO:
                has_twr_base = True
                nav = max(ZERO, nav * (Decimal("1") + (delta / running_bal)))
                if nav > peak_nav:
                    peak_nav = nav
                if peak_nav > ZERO:
                    dd_pct_now = ((peak_nav - nav) / peak_nav) * Decimal("100")
                    if dd_pct_now > max_drawdown_pct:
                        max_drawdown_pct = dd_pct_now

            running_bal += delta
            cum_pnl += delta
            if cum_pnl > peak_pnl:
                peak_pnl = cum_pnl
            dd_usd_now = peak_pnl - cum_pnl
            if dd_usd_now > max_drawdown_usd:
                max_drawdown_usd = dd_usd_now

    # Include partial realized P&L booked on still-open trades
    open_partial_pnl = sum(
        (_d(ot.pnl_realized) or ZERO for ot in all_open_trades if ot.pnl_realized is not None),
        ZERO,
    )
    if open_partial_pnl != ZERO:
        if running_bal > ZERO:
            has_twr_base = True
            nav = max(ZERO, nav * (Decimal("1") + (open_partial_pnl / running_bal)))
            if nav > peak_nav:
                peak_nav = nav
            if peak_nav > ZERO:
                max_drawdown_pct = max(max_drawdown_pct, ((peak_nav - nav) / peak_nav) * Decimal("100"))
        cum_pnl += open_partial_pnl
        if cum_pnl > peak_pnl:
            peak_pnl = cum_pnl
        max_drawdown_usd = max(max_drawdown_usd, peak_pnl - cum_pnl)

    current_drawdown_usd = max(ZERO, peak_pnl - cum_pnl)
    if has_twr_base and peak_nav > ZERO:
        current_drawdown_pct = ((peak_nav - nav) / peak_nav) * Decimal("100")
    else:
        fallback_denom = (capital_base + current_drawdown_usd) if capital_base > ZERO else peak_pnl
        current_drawdown_pct = ((current_drawdown_usd / fallback_denom) * Decimal("100")) if fallback_denom > ZERO else ZERO
        max_drawdown_pct = max(max_drawdown_pct, current_drawdown_pct)

    # 5. Psychology: Consecutive Losses, Cooldown, Session, News
    closed_desc = sorted(
        closed_trades,
        key=lambda t: (_to_utc(t.closed_at or t.opened_at) or datetime.min.replace(tzinfo=timezone.utc), t.id),
        reverse=True,
    )
    consecutive_losses = 0
    for ct in closed_desc:
        pnl = _d(ct.pnl_realized) or ZERO
        if pnl < ZERO:
            consecutive_losses += 1
        elif pnl > ZERO:
            break

    last_loss_trade = next((ct for ct in closed_desc if (_d(ct.pnl_realized) or ZERO) < ZERO), None)
    last_loss_at_utc = _to_utc(last_loss_trade.closed_at) if last_loss_trade and last_loss_trade.closed_at else None
    cooldown_remaining_mins = 0.0
    if cfg.cooldown_after_loss_mins and last_loss_at_utc:
        elapsed_mins = (now_utc - last_loss_at_utc).total_seconds() / 60.0
        if elapsed_mins < cfg.cooldown_after_loss_mins:
            cooldown_remaining_mins = round(cfg.cooldown_after_loss_mins - elapsed_mins, 1)

    current_session = _forex_session(now_utc)

    # Upcoming / active High-impact news within buffer
    news_hits: List[Dict[str, Any]] = []
    if cfg.news_buffer_mins:
        win_start = now_utc - timedelta(minutes=cfg.news_buffer_mins)
        win_end = now_utc + timedelta(minutes=cfg.news_buffer_mins)
        news_events = (
            db.query(NewsEvent)
            .filter(
                NewsEvent.impact == "High",
                NewsEvent.event_time_utc >= win_start,
                NewsEvent.event_time_utc <= win_end,
            )
            .order_by(NewsEvent.event_time_utc.asc())
            .all()
        )
        for ev in news_events:
            news_hits.append({
                "currency": ev.currency,
                "title": ev.title,
                "impact": ev.impact,
                "event_time_utc": _to_utc(ev.event_time_utc).isoformat(),
                "mins_away": round(((_to_utc(ev.event_time_utc) - now_utc).total_seconds()) / 60.0, 1),
            })

    # Also read legacy strategy_rules (type='filter') so existing filter rules are respected
    filter_rules = (
        db.query(StrategyRule)
        .filter(StrategyRule.strategy_id == strategy_id, StrategyRule.rule_type == "filter")
        .all()
    )

    # 6. Resolved Dual Limits ($ and %)
    limits_resolved = {
        "max_risk_per_trade": _resolve_limit_pair(cfg.max_risk_usd_per_trade, cfg.max_risk_pct_per_trade, capital_base),
        "max_open_risk": _resolve_limit_pair(cfg.max_open_risk_usd, cfg.max_open_risk_pct, capital_base),
        "max_daily_loss": _resolve_limit_pair(cfg.max_daily_loss_usd, cfg.max_daily_loss_pct, capital_base),
        "max_weekly_loss": _resolve_limit_pair(cfg.max_weekly_loss_usd, cfg.max_weekly_loss_pct, capital_base),
        "daily_profit_cap": _resolve_limit_pair(cfg.daily_profit_cap_usd, cfg.daily_profit_cap_pct, capital_base),
        "max_drawdown": _resolve_limit_pair(cfg.max_drawdown_usd, cfg.max_drawdown_pct, capital_base),
    }

    # 7. Proposed Trade Preview & Guardrail Evaluation
    violations: Dict[str, str] = {}
    proposed_summary: Optional[Dict[str, Any]] = None

    if proposed:
        p_inst_id = proposed.get("instrument_id")
        p_inst = inst_map.get(int(p_inst_id)) if p_inst_id else None
        p_dir = str(proposed.get("direction") or "long").lower()
        p_entry = _d(proposed.get("entry_price"))
        p_sl = _d(proposed.get("stop_loss"))
        p_tp = _d(proposed.get("take_profit"))
        p_size = _d(proposed.get("size"))

        p_fx = _resolve_fx_to_usd(db, p_inst, p_entry) if p_inst else None
        p_risk_usd: Optional[Decimal] = None
        p_risk_pct: Optional[Decimal] = None
        p_rr: Optional[Decimal] = None
        suggested_max_lots: Optional[Decimal] = None
        invalid_sl = False

        if p_inst and p_entry is not None and p_sl is not None:
            sl_dist = (p_entry - p_sl) if p_dir == "long" else (p_sl - p_entry)
            if sl_dist <= ZERO:
                invalid_sl = True
            else:
                if p_size is not None and p_size > ZERO and p_fx is not None:
                    p_risk_usd = sl_dist * Decimal(str(p_inst.contract_size)) * p_size * p_fx
                    p_risk_pct = _pct_of(p_risk_usd, capital_base)

                if p_tp is not None:
                    rew_dist = (p_tp - p_entry) if p_dir == "long" else (p_entry - p_tp)
                    if rew_dist > ZERO:
                        p_rr = rew_dist / sl_dist

                # Suggested max lots based on tightest per-trade risk cap (and remaining open-risk budget)
                eff_trade_cap = _d(limits_resolved["max_risk_per_trade"]["effective_usd"])
                eff_open_cap = _d(limits_resolved["max_open_risk"]["effective_usd"])
                budget = eff_trade_cap
                if eff_open_cap is not None:
                    rem_open_budget = max(ZERO, eff_open_cap - open_risk_usd)
                    budget = rem_open_budget if budget is None else min(budget, rem_open_budget)

                if budget is not None and p_fx is not None and p_fx > ZERO:
                    per_lot_risk = sl_dist * Decimal(str(p_inst.contract_size)) * p_fx
                    if per_lot_risk > ZERO:
                        raw_lots = (budget / per_lot_risk).quantize(CENT, rounding=ROUND_HALF_UP)
                        if cfg.max_lot_size is not None:
                            raw_lots = min(raw_lots, _d(cfg.max_lot_size))
                        suggested_max_lots = max(ZERO, raw_lots)

        proj_open_risk_usd = open_risk_usd + (p_risk_usd or ZERO)
        proj_open_risk_pct = _pct_of(proj_open_risk_usd, capital_base)
        proj_open_lots = open_lots_total + (p_size or ZERO)
        proj_open_trades = len(open_trades) + 1
        pair_open_count = open_trades_by_pair.get(int(p_inst_id), 0) if p_inst_id else 0

        # --- Evaluate All 18 Guardrails ---
        # 1. Require SL
        if cfg.requires_sl and p_sl is None:
            violations["guard_requires_sl"] = "Stop Loss is required by strategy risk guardrails."
        if invalid_sl:
            violations["guard_invalid_sl"] = "Stop Loss is on the wrong side of Entry Price (zero/negative risk distance)."

        # 2. Max Risk % per Trade
        if cfg.max_risk_pct_per_trade is not None and p_risk_pct is not None and p_risk_pct > _d(cfg.max_risk_pct_per_trade):
            cap_usd = _d(limits_resolved["max_risk_per_trade"]["derived_usd_from_pct"])
            violations["guard_max_risk_pct"] = (
                f"Trade risk {_fmt_dual(p_risk_usd, p_risk_pct)} exceeds per-trade limit of "
                f"{_fmt_dual(cap_usd, _d(cfg.max_risk_pct_per_trade))}."
            )

        # 3. Max Risk $ per Trade
        if cfg.max_risk_usd_per_trade is not None and p_risk_usd is not None and p_risk_usd > _d(cfg.max_risk_usd_per_trade):
            cap_pct = _d(limits_resolved["max_risk_per_trade"]["derived_pct_from_usd"])
            violations["guard_max_risk_usd"] = (
                f"Trade risk {_fmt_dual(p_risk_usd, p_risk_pct)} exceeds per-trade cap of "
                f"{_fmt_dual(_d(cfg.max_risk_usd_per_trade), cap_pct)}."
            )

        # 4. Min R:R
        if cfg.min_rr is not None:
            if p_sl is None or p_tp is None:
                violations["guard_min_rr_missing"] = f"Both SL and TP are required to verify Min R:R ({cfg.min_rr})."
            elif p_rr is not None and p_rr < _d(cfg.min_rr):
                violations["guard_min_rr"] = f"Planned R:R ({p_rr.quantize(CENT)}) is below minimum ({cfg.min_rr})."

        # 5. Max Lot Size
        if cfg.max_lot_size is not None and p_size is not None and p_size > _d(cfg.max_lot_size):
            violations["guard_max_lot_size"] = f"Lot size {p_size} exceeds max lot size of {cfg.max_lot_size}."

        # 6. Max Total Open Risk %
        if cfg.max_open_risk_pct is not None and proj_open_risk_pct is not None and proj_open_risk_pct > _d(cfg.max_open_risk_pct):
            cap_usd = _d(limits_resolved["max_open_risk"]["derived_usd_from_pct"])
            violations["guard_max_open_risk_pct"] = (
                f"Total open market exposure {_fmt_dual(proj_open_risk_usd, proj_open_risk_pct)} exceeds limit of "
                f"{_fmt_dual(cap_usd, _d(cfg.max_open_risk_pct))}."
            )

        # 7. Max Total Open Risk $
        if cfg.max_open_risk_usd is not None and proj_open_risk_usd > _d(cfg.max_open_risk_usd):
            cap_pct = _d(limits_resolved["max_open_risk"]["derived_pct_from_usd"])
            violations["guard_max_open_risk_usd"] = (
                f"Total open market exposure {_fmt_dual(proj_open_risk_usd, proj_open_risk_pct)} exceeds cap of "
                f"{_fmt_dual(_d(cfg.max_open_risk_usd), cap_pct)}."
            )

        # 8. Max Concurrent Open Trades
        if cfg.max_concurrent_trades is not None and proj_open_trades > cfg.max_concurrent_trades:
            violations["guard_max_concurrent_trades"] = (
                f"Opening this trade reaches {proj_open_trades} concurrent open trades (max {cfg.max_concurrent_trades})."
            )

        # 9. Max Open Lots
        if cfg.max_open_lots is not None and proj_open_lots > _d(cfg.max_open_lots):
            violations["guard_max_open_lots"] = (
                f"Total open lots ({proj_open_lots.quantize(CENT)}) exceeds max open lots ({cfg.max_open_lots})."
            )

        # 10. Max Open Trades per Pair
        if cfg.max_open_trades_per_pair is not None and (pair_open_count + 1) > cfg.max_open_trades_per_pair:
            sym = p_inst.symbol if p_inst else f"Instrument #{p_inst_id}"
            violations["guard_max_open_per_pair"] = (
                f"Already have {pair_open_count} open trade(s) on {sym} (max {cfg.max_open_trades_per_pair} per pair)."
            )

        # 11. Max Trades per Day (IST) (also check legacy filter rules)
        eff_max_daily = cfg.max_trades_per_day
        for fr in filter_rules:
            f_max = (fr.params or {}).get("max_daily_trades")
            if f_max is not None:
                eff_max_daily = min(eff_max_daily, int(f_max)) if eff_max_daily is not None else int(f_max)
        if eff_max_daily is not None and (trades_today + 1) > eff_max_daily:
            violations["guard_max_trades_per_day"] = (
                f"Daily trade limit reached: {trades_today}/{eff_max_daily} trades already taken today (IST)."
            )

        # 12. Max Daily Loss $ & %
        daily_loss_pct = _pct_of(daily_loss_usd, capital_base)
        if cfg.max_daily_loss_usd is not None and daily_loss_usd >= _d(cfg.max_daily_loss_usd):
            cap_pct = _d(limits_resolved["max_daily_loss"]["derived_pct_from_usd"])
            violations["guard_max_daily_loss_usd"] = (
                f"Daily loss {_fmt_dual(daily_loss_usd, daily_loss_pct)} has hit daily limit of "
                f"{_fmt_dual(_d(cfg.max_daily_loss_usd), cap_pct)}."
            )
        if cfg.max_daily_loss_pct is not None and daily_loss_pct is not None and daily_loss_pct >= _d(cfg.max_daily_loss_pct):
            cap_usd = _d(limits_resolved["max_daily_loss"]["derived_usd_from_pct"])
            violations["guard_max_daily_loss_pct"] = (
                f"Daily loss {_fmt_dual(daily_loss_usd, daily_loss_pct)} has hit daily limit of "
                f"{_fmt_dual(cap_usd, _d(cfg.max_daily_loss_pct))}."
            )

        # 13. Max Weekly Loss $ & %
        weekly_loss_pct = _pct_of(weekly_loss_usd, capital_base)
        if cfg.max_weekly_loss_usd is not None and weekly_loss_usd >= _d(cfg.max_weekly_loss_usd):
            cap_pct = _d(limits_resolved["max_weekly_loss"]["derived_pct_from_usd"])
            violations["guard_max_weekly_loss_usd"] = (
                f"Weekly loss {_fmt_dual(weekly_loss_usd, weekly_loss_pct)} has hit weekly limit of "
                f"{_fmt_dual(_d(cfg.max_weekly_loss_usd), cap_pct)}."
            )
        if cfg.max_weekly_loss_pct is not None and weekly_loss_pct is not None and weekly_loss_pct >= _d(cfg.max_weekly_loss_pct):
            cap_usd = _d(limits_resolved["max_weekly_loss"]["derived_usd_from_pct"])
            violations["guard_max_weekly_loss_pct"] = (
                f"Weekly loss {_fmt_dual(weekly_loss_usd, weekly_loss_pct)} has hit weekly limit of "
                f"{_fmt_dual(cap_usd, _d(cfg.max_weekly_loss_pct))}."
            )

        # 14. Daily Profit Cap / Walk-Away ($ & %)
        daily_profit_pct = _pct_of(daily_profit_usd, capital_base)
        if cfg.daily_profit_cap_usd is not None and daily_profit_usd >= _d(cfg.daily_profit_cap_usd):
            cap_pct = _d(limits_resolved["daily_profit_cap"]["derived_pct_from_usd"])
            violations["guard_daily_profit_cap_usd"] = (
                f"Daily profit target {_fmt_dual(daily_profit_usd, daily_profit_pct)} reached "
                f"(cap {_fmt_dual(_d(cfg.daily_profit_cap_usd), cap_pct)}) — lock in gains and stop trading today."
            )
        if cfg.daily_profit_cap_pct is not None and daily_profit_pct is not None and daily_profit_pct >= _d(cfg.daily_profit_cap_pct):
            cap_usd = _d(limits_resolved["daily_profit_cap"]["derived_usd_from_pct"])
            violations["guard_daily_profit_cap_pct"] = (
                f"Daily profit target {_fmt_dual(daily_profit_usd, daily_profit_pct)} reached "
                f"(cap {_fmt_dual(cap_usd, _d(cfg.daily_profit_cap_pct))}) — lock in gains and stop trading today."
            )

        # 15. Max Consecutive Losses
        if cfg.max_consecutive_losses is not None and consecutive_losses >= cfg.max_consecutive_losses:
            violations["guard_consecutive_losses"] = (
                f"Tilt guardrail: {consecutive_losses} consecutive losses reached (max {cfg.max_consecutive_losses}). Review before trading."
            )

        # 16. Post-Loss Cooldown
        if cooldown_remaining_mins > 0:
            violations["guard_cooldown"] = (
                f"Post-loss cooldown active: wait {cooldown_remaining_mins} more min(s) before entering a new trade."
            )

        # 17. Allowed Forex Sessions (also check legacy filter rules)
        allowed_sessions = list(cfg.allowed_sessions or [])
        if not allowed_sessions:
            for fr in filter_rules:
                f_sess = (fr.params or {}).get("sessions")
                if f_sess:
                    allowed_sessions.extend(f_sess)
        if allowed_sessions and current_session not in allowed_sessions:
            violations["guard_session"] = (
                f"Current session '{current_session}' is outside allowed sessions ({', '.join(allowed_sessions)})."
            )

        # 18. High-Impact News Buffer (filtered to pair currencies)
        if cfg.news_buffer_mins and news_hits:
            pair_ccys = set(_pair_currencies(p_inst)) if p_inst else set()
            matching = [nh for nh in news_hits if not pair_ccys or nh["currency"].upper() in pair_ccys]
            if matching:
                first_ev = matching[0]
                violations["guard_high_impact_news"] = (
                    f"High-impact {first_ev['currency']} news ('{first_ev['title']}') is {abs(first_ev['mins_away'])} min(s) away "
                    f"(buffer ±{cfg.news_buffer_mins} mins)."
                )

        # 19. Max Drawdown from Peak ($ & %)
        if cfg.max_drawdown_pct is not None and current_drawdown_pct >= _d(cfg.max_drawdown_pct):
            cap_usd = _d(limits_resolved["max_drawdown"]["derived_usd_from_pct"])
            violations["guard_max_drawdown_pct"] = (
                f"Strategy drawdown {_fmt_dual(current_drawdown_usd, current_drawdown_pct)} reached limit of "
                f"{_fmt_dual(cap_usd, _d(cfg.max_drawdown_pct))}."
            )
        if cfg.max_drawdown_usd is not None and current_drawdown_usd >= _d(cfg.max_drawdown_usd):
            cap_pct = _d(limits_resolved["max_drawdown"]["derived_pct_from_usd"])
            violations["guard_max_drawdown_usd"] = (
                f"Strategy drawdown {_fmt_dual(current_drawdown_usd, current_drawdown_pct)} reached cap of "
                f"{_fmt_dual(_d(cfg.max_drawdown_usd), cap_pct)}."
            )

        proposed_summary = {
            "risk_usd": _r2(p_risk_usd),
            "risk_pct": _r2(p_risk_pct),
            "planned_rr": _r2(p_rr),
            "suggested_max_lots": _r2(suggested_max_lots),
            "projected_open_risk_usd": _r2(proj_open_risk_usd),
            "projected_open_risk_pct": _r2(proj_open_risk_pct),
            "projected_open_lots": _r2(proj_open_lots),
            "projected_open_trades": proj_open_trades,
            "fx_rate_used": float(p_fx) if p_fx is not None else None,
            "is_blocked": cfg.enforcement_mode == "block" and len(violations) > 0,
        }

    return {
        "strategy_id": strategy.id,
        "strategy_name": strategy.name,
        "risk_config": cfg.model_dump(),
        "capital": {
            "net_funding_usd": _r2(net_funding),
            "realized_pnl_usd": _r2(realized_pnl_total),
            "current_balance_usd": _r2(current_balance),
            "capital_base_mode": cfg.capital_base,
            "capital_base_usd": _r2(capital_base),
            "peak_realized_pnl_usd": _r2(peak_pnl),
        },
        "exposure": {
            "open_trades_count": len(open_trades),
            "open_lots_total": _r2(open_lots_total),
            "open_risk_usd": _r2(open_risk_usd),
            "open_risk_pct": _r2(_pct_of(open_risk_usd, capital_base)),
            "unprotected_open_trades": unprotected_open_trades,
            "unrealized_pnl_usd": _r2(unrealized_pnl_total),
            "unrealized_pnl_pct": _r2(_pct_of(unrealized_pnl_total, capital_base)),
        },
        "daily": {
            "trades_today": trades_today,
            "realized_pnl_usd": _r2(daily_realized_pnl),
            "realized_pnl_pct": _r2(_pct_of(daily_realized_pnl, capital_base)),
            "loss_usd": _r2(daily_loss_usd),
            "loss_pct": _r2(_pct_of(daily_loss_usd, capital_base)),
            "profit_usd": _r2(daily_profit_usd),
            "profit_pct": _r2(_pct_of(daily_profit_usd, capital_base)),
        },
        "weekly": {
            "realized_pnl_usd": _r2(weekly_realized_pnl),
            "realized_pnl_pct": _r2(_pct_of(weekly_realized_pnl, capital_base)),
            "loss_usd": _r2(weekly_loss_usd),
            "loss_pct": _r2(_pct_of(weekly_loss_usd, capital_base)),
        },
        "psychology": {
            "consecutive_losses": consecutive_losses,
            "cooldown_remaining_mins": cooldown_remaining_mins,
            "current_session": current_session,
            "drawdown_usd": _r2(current_drawdown_usd),
            "drawdown_pct": _r2(current_drawdown_pct),
            "max_drawdown_usd": _r2(max_drawdown_usd),
            "max_drawdown_pct": _r2(max_drawdown_pct),
            "high_impact_news_in_buffer": news_hits,
        },
        "limits_resolved": limits_resolved,
        "proposed": proposed_summary,
        "violations": violations,
    }


def evaluate_trade_risk(
    db: Session,
    user_id: int,
    strategy_id: int,
    trade_payload: Dict[str, Any],
    exclude_trade_id: Optional[int] = None,
) -> Tuple[Dict[str, str], str]:
    status = get_strategy_risk_status(
        db=db,
        user_id=user_id,
        strategy_id=strategy_id,
        proposed=trade_payload,
        exclude_trade_id=exclude_trade_id,
    )
    return status["violations"], status["risk_config"]["enforcement_mode"]
