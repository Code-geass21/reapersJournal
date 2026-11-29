from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import asc, func
from sqlalchemy.orm import Session

from app.models.instrument import Instrument
from app.models.strategy import Strategy, StrategyDeposit
from app.models.trade import Trade, TradeExecution
from app.utils.trading_math import calculate_quote_pnl

CENT = Decimal("0.01")
ZERO = Decimal("0")


def _execution_usd_pnl(trade: Trade, ex: TradeExecution, instrument: Optional[Instrument], total_exited_size: Decimal) -> Decimal:
    """Computes exact USD P&L for a single exit execution using its locked FX rate."""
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


def get_performance_stats(
    db: Session,
    user_id: int,
    strategy_ids: Optional[List[int]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    # Closed trades drive completed-trade KPIs (win rate, profit factor, expectancy, emotion/tag stats)
    query = db.query(Trade).filter(
        Trade.user_id == user_id,
        Trade.status == 'closed',
        Trade.pnl_realized.isnot(None),
    )

    # Open trades with partial exits contribute their booked exit P&L to Realized P&L, Equity Curve & Drawdown
    partial_exec_query = (
        db.query(TradeExecution, Trade, Instrument)
        .join(Trade, TradeExecution.trade_id == Trade.id)
        .join(Instrument, Trade.instrument_id == Instrument.id)
        .filter(
            Trade.user_id == user_id,
            Trade.status == 'open',
            TradeExecution.execution_type == 'exit',
        )
    )

    dep_query = db.query(StrategyDeposit).join(Strategy).filter(Strategy.user_id == user_id)

    if strategy_ids:
        query = query.filter(Trade.strategy_id.in_(strategy_ids))
        partial_exec_query = partial_exec_query.filter(Trade.strategy_id.in_(strategy_ids))
        dep_query = dep_query.filter(StrategyDeposit.strategy_id.in_(strategy_ids))

    # Apply date filters with explicit 400 validation
    if start_date:
        try:
            dt_start = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            query = query.filter(Trade.closed_at >= dt_start)
            partial_exec_query = partial_exec_query.filter(TradeExecution.executed_at >= dt_start)
            dep_query = dep_query.filter(StrategyDeposit.date >= dt_start.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format")

    if end_date:
        try:
            dt_end = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
            query = query.filter(Trade.closed_at <= dt_end)
            partial_exec_query = partial_exec_query.filter(TradeExecution.executed_at <= dt_end)
            dep_query = dep_query.filter(StrategyDeposit.date <= dt_end.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format")

    trades = query.order_by(asc(func.coalesce(Trade.closed_at, Trade.updated_at))).all()
    partial_rows = partial_exec_query.order_by(asc(TradeExecution.executed_at), asc(TradeExecution.id)).all()
    deposits = dep_query.all()

    net_funding = sum(float(d.amount) if d.kind == 'deposit' else -float(d.amount) for d in deposits)

    if not trades and not partial_rows:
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
        }

    # Pre-sum exited lots per open trade for legacy fallback pro-rating
    open_exited_totals = defaultdict(lambda: ZERO)
    for ex, tr, _ in partial_rows:
        open_exited_totals[tr.id] += Decimal(str(ex.size))

    # Build chronological realized P&L events (closed trades + open partial exits)
    realized_events = []
    partial_pnl_total = ZERO

    for ex, tr, inst in partial_rows:
        ex_pnl = _execution_usd_pnl(tr, ex, inst, open_exited_totals[tr.id])
        partial_pnl_total += ex_pnl
        dt = ex.executed_at or tr.updated_at
        realized_events.append((dt, 0, ex.id, float(ex_pnl)))

    winning_trades = [t for t in trades if float(t.pnl_realized) > 0]
    losing_trades = [t for t in trades if float(t.pnl_realized) < 0]

    total_trades = len(trades)
    resolved_trades = len(winning_trades) + len(losing_trades)
    win_rate = (len(winning_trades) / resolved_trades * 100) if resolved_trades > 0 else 0.0

    gross_profit = sum(float(t.pnl_realized) for t in winning_trades)
    gross_loss = abs(sum(float(t.pnl_realized) for t in losing_trades))
    closed_pnl = gross_profit - gross_loss
    total_pnl = closed_pnl + float(partial_pnl_total)

    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (None if gross_profit > 0 else 0.0)

    avg_win = (gross_profit / len(winning_trades)) if winning_trades else 0
    avg_loss = (gross_loss / len(losing_trades)) if losing_trades else 0
    expectancy = ((win_rate / 100) * avg_win) - (((100 - win_rate) / 100) * avg_loss)

    emotion_data = defaultdict(lambda: {"wins": 0, "total": 0, "pnl": 0.0})
    tag_data = defaultdict(lambda: {"wins": 0, "total": 0, "pnl": 0.0})

    for t in trades:
        pnl = float(t.pnl_realized)
        is_win = 1 if pnl > 0 else 0
        dt = t.closed_at or t.updated_at
        realized_events.append((dt, 1, t.id, pnl))

        if t.emotion:
            emotion_data[t.emotion]["total"] += 1
            emotion_data[t.emotion]["wins"] += is_win
            emotion_data[t.emotion]["pnl"] += pnl

        if t.tags:
            for tag in t.tags:
                tag_data[tag]["total"] += 1
                tag_data[tag]["wins"] += is_win
                tag_data[tag]["pnl"] += pnl

    # Sort all realized events chronologically to build accurate Equity Curve & Max Drawdown
    realized_events.sort(key=lambda item: (item[0] or datetime.min, item[1], item[2]))

    equity_curve = []
    cumulative = 0.0
    peak = 0.0
    max_drawdown = 0.0

    for dt, _, _, pnl in realized_events:
        cumulative = round(cumulative + pnl, 2)
        if cumulative > peak:
            peak = cumulative
        drawdown = peak - cumulative
        if drawdown > max_drawdown:
            max_drawdown = drawdown

        date_str = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
        equity_curve.append({"date": date_str, "cumulative_pnl": cumulative})

    emotion_stats = [
        {"name": k.title(), "trades": v["total"], "win_rate": round((v["wins"] / v["total"]) * 100, 1) if v["total"] > 0 else 0.0, "pnl": round(v["pnl"], 2)}
        for k, v in emotion_data.items()
    ]
    tag_stats = [
        {"name": k, "trades": v["total"], "win_rate": round((v["wins"] / v["total"]) * 100, 1) if v["total"] > 0 else 0.0, "pnl": round(v["pnl"], 2)}
        for k, v in tag_data.items()
    ]

    emotion_stats.sort(key=lambda x: x["pnl"], reverse=True)
    tag_stats.sort(key=lambda x: x["pnl"], reverse=True)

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
    }
