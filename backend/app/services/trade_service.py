import uuid
from sqlalchemy.orm import Session
from fastapi import HTTPException
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from app.models.trade import Trade, TradeConditionCheck, TradeExecution
from app.models.instrument import Instrument
from app.models.strategy import Strategy, StrategyRule
from app.schemas.trade import TradeCreate, TradeUpdate, TradeExecutionCreate, TradeSwapCreate
from app.services import pnl_service, log_service, alert_service, risk_service
from app.utils import cestr_rules
from app.utils.trading_math import calculate_quote_pnl
from app.utils.forex_sessions import get_forex_session

IST = timezone(timedelta(hours=5, minutes=30))
CENT = Decimal("0.01")


def _evaluate_rules_and_checks(db: Session, strategy_id: int, trade_in: TradeCreate):
    """
    Evaluates all CESTR typed checks (plus legacy JSON risk params) and returns:
      (violations_dict, normalized_checks_list)
    """
    rules = db.query(StrategyRule).filter(StrategyRule.strategy_id == strategy_id).all()
    rule_by_id = {r.id: r for r in rules}
    incoming_by_rule = {c.rule_id: c for c in (trade_in.condition_checks or [])}

    violations = {}
    normalized_checks = []
    evaluated_map = {}

    for rule_id, ck in incoming_by_rule.items():
        rule = rule_by_id.get(rule_id)
        if not rule:
            continue
        passed, clean_val, reason = cestr_rules.evaluate_rule_check(rule, ck.actual_value, ck.passed)
        evaluated_map[rule_id] = (passed, clean_val, reason)
        normalized_checks.append({
            "rule_id": rule_id,
            "passed": passed,
            "actual_value": clean_val,
            "note": ck.note,
        })

    for rule in rules:
        pillar = cestr_rules.canonical_pillar(rule.rule_type).title()
        if rule.id in evaluated_map:
            passed, _, reason = evaluated_map[rule.id]
        else:
            passed, _, reason = False, None, None

        if rule.is_required and not passed:
            detail = f" ({reason})" if reason else ""
            violations[f"rule_{rule.id}"] = f"Required {pillar} rule '{rule.label}' was not passed{detail}."

        params = rule.params or {}
        if rule.rule_type == 'risk' and 'data_type' not in params:
            if params.get('requires_sl', False) and not trade_in.stop_loss:
                violations['risk_no_sl'] = f"Risk Rule '{rule.label}' requires a Stop Loss."

            max_lot = params.get('max_lot_size')
            if max_lot and trade_in.size > max_lot:
                violations['risk_max_lot'] = f"Size {trade_in.size} exceeds maximum {max_lot} lots."

            min_rr = params.get('min_rr')
            if min_rr:
                if not trade_in.stop_loss or not trade_in.take_profit:
                    violations['risk_min_rr_missing'] = f"Rule '{rule.label}' requires both SL and TP to evaluate Minimum RR."
                else:
                    entry = float(trade_in.entry_price)
                    sl = float(trade_in.stop_loss)
                    tp = float(trade_in.take_profit)

                    risk = (entry - sl) if trade_in.direction == 'long' else (sl - entry)
                    reward = (tp - entry) if trade_in.direction == 'long' else (entry - tp)

                    if risk > 0:
                        calc_rr = reward / risk
                        if calc_rr < float(min_rr):
                            violations['risk_min_rr'] = f"Trade RR ({calc_rr:.2f}) is below strategy minimum ({min_rr})."
                    else:
                        violations['risk_invalid_sl'] = "Invalid Stop Loss placement. Risk must be > 0."

    return violations, normalized_checks


def _evaluate_rule_violations(db: Session, strategy_id: int, trade_in: TradeCreate) -> dict:
    violations, _ = _evaluate_rules_and_checks(db, strategy_id, trade_in)
    return violations


def _calculate_weighted_r_multiple(db: Session, trade: Trade) -> float:
    # FIX FOR BUG 52: Use the initial stop loss to calculate R, preventing breaks when SL is moved to breakeven
    if not trade.initial_stop_loss:
        return None

    exits = db.query(TradeExecution).filter(
        TradeExecution.trade_id == trade.id,
        TradeExecution.execution_type == 'exit'
    ).all()

    if not exits:
        return None

    # Use exact Decimal math to prevent precision drift
    total_exited_size = sum(Decimal(str(e.size)) for e in exits)
    if total_exited_size == Decimal('0'):
        return None

    weighted_sum = sum(Decimal(str(e.price)) * Decimal(str(e.size)) for e in exits)
    weighted_exit_price = float(weighted_sum / total_exited_size)

    return pnl_service.calculate_r_multiple(
        direction=trade.direction,
        entry_price=float(trade.entry_price),
        exit_price=weighted_exit_price,
        stop_loss=float(trade.initial_stop_loss)
    )


def _quote_pnl(trade: Trade, ex: TradeExecution, contract_size) -> Decimal:
    """P&L of one exit in the instrument's quote currency (exact Decimal)."""
    return Decimal(str(calculate_quote_pnl(
        trade.direction, float(trade.entry_price), float(ex.price), float(ex.size), contract_size
    )))


def _exit_executions(db: Session, trade: Trade):
    return db.query(TradeExecution).filter(
        TradeExecution.trade_id == trade.id,
        TradeExecution.execution_type == 'exit'
    ).order_by(TradeExecution.executed_at.asc(), TradeExecution.id.asc()).all()


def _compute_spread_usd(
    db: Session,
    instrument: Instrument,
    spread_value,
    spread_unit: str,
    size,
    reference_price,
) -> Decimal:
    if spread_value is None:
        return Decimal("0.00")
    val = Decimal(str(spread_value))
    if val <= Decimal("0"):
        return Decimal("0.00")

    unit = (spread_unit or "pips").lower()
    if unit == "usd":
        return val.quantize(CENT, rounding=ROUND_HALF_UP)

    # Convert spread in pips -> quote currency -> USD
    quote_cost = (
        val
        * Decimal(str(instrument.pip_size))
        * Decimal(str(instrument.contract_size))
        * Decimal(str(size))
    )
    ref_px = Decimal(str(reference_price)) if reference_price is not None else None
    fx = risk_service._resolve_fx_to_usd(db, instrument, ref_px)
    if fx is None:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot convert spread from pips to USD for {instrument.symbol} (missing FX rate). Enter spread in $ instead.",
        )
    return (quote_cost * fx).quantize(CENT, rounding=ROUND_HALF_UP)


def _net_cost_adjustment(trade: Trade) -> Decimal:
    """Signed adjustment applied on close: positive swap adds to P&L; costs subtract."""
    fees = Decimal(str(trade.fees or "0"))
    commission = Decimal(str(trade.commission or "0"))
    spread_ded = Decimal(str(trade.spread_usd or "0")) if getattr(trade, "deduct_spread", True) else Decimal("0")
    swap = Decimal(str(trade.swap or "0"))
    return swap - fees - commission - spread_ded


def _freeze_legacy_rates(db: Session, trade: Trade, instrument: Instrument):
    """
    FIX FOR BUG 72: Exits saved before migration 015 have no stored FX rate. Instead of re-pricing
    them at today's rate, derive the rate that reproduces the P&L already recorded on the trade and
    store it. Call this BEFORE the trade is modified, so trade.pnl_realized / fees are still the old values.
    """
    exits = _exit_executions(db, trade)
    legacy = [e for e in exits if not e.exchange_rate]
    if not legacy:
        return

    contract_size = instrument.contract_size
    known_usd = sum((_quote_pnl(trade, e, contract_size) * Decimal(str(e.exchange_rate))
                     for e in exits if e.exchange_rate), Decimal('0'))
    legacy_quote = sum((_quote_pnl(trade, e, contract_size) for e in legacy), Decimal('0'))

    rate, source = None, None
    if (instrument.quote_ccy or 'USD').strip().upper() == 'USD':
        rate, source = Decimal('1'), 'implied'
    elif trade.pnl_realized is not None and legacy_quote != 0:
        net_adj = _net_cost_adjustment(trade) if trade.status == 'closed' else Decimal('0')
        candidate = (Decimal(str(trade.pnl_realized)) - net_adj - known_usd) / legacy_quote
        if candidate > 0:
            rate, source = candidate, 'implied'

    if rate is None:
        try:
            rate = pnl_service.get_usd_conversion_rate(db, instrument.quote_ccy, allow_stale=True)
            source = 'stale_backfill'
        except ValueError as e:
            db.rollback()
            raise HTTPException(status_code=400, detail=f"No exchange rate available to recalculate this older trade: {e}")

    rate = rate.quantize(Decimal('0.0000000001'))
    for e in legacy:
        e.exchange_rate = rate
        e.rate_source = source
    db.flush()


def _pnl_for_exit(db: Session, trade: Trade, instrument: Instrument, exit_price, size):
    """
    FIX FOR BUGS 88 & 102: one place for the FX fallback chain. Returns (pnl_data, rate_source).
1. fresh live rate            -> 'live'
2. last rate stored on trade  -> 'trade_last'
3. any cached rate, stale ok  -> 'stale' (written to app_logs as WARNING)
    """
    inst_dict = {"contract_size": instrument.contract_size, "pip_size": instrument.pip_size, "quote_ccy": instrument.quote_ccy}
    kw = dict(db=db, direction=trade.direction, entry_price=float(trade.entry_price),
              exit_price=float(exit_price), size=float(size), instrument=inst_dict)
    try:
        return pnl_service.calculate_pnl(**kw), 'live'
    except ValueError as live_error:
        last_exec = db.query(TradeExecution).filter(
            TradeExecution.trade_id == trade.id,
            TradeExecution.exchange_rate.isnot(None)
        ).order_by(TradeExecution.executed_at.desc(), TradeExecution.id.desc()).first()
        if last_exec:
            return pnl_service.calculate_pnl(**kw, force_fx_rate=Decimal(str(last_exec.exchange_rate))), 'trade_last'
        try:
            data = pnl_service.calculate_pnl(**kw, allow_stale=True)
        except ValueError:
            db.rollback()
            raise HTTPException(status_code=400, detail=f"{live_error} No live, historical or cached rate is available.")
        log_service.write(
            db, action="fx.stale_rate_used", level="WARNING", user_id=trade.user_id,
            entity_type="trade", entity_id=trade.id,
            after={"symbol": instrument.symbol, "fx_rate": data["fx_rate"], "reason": str(live_error)}
        )
        return data, 'stale'


def _recalculate_trade_metrics(db: Session, trade: Trade, instrument: Instrument):
    """
    FIX FOR BUGS 54, 72 & 37: Single source of truth for P&L math, in exact Decimal.
    Rebuilds booked P&L and R-multiple from executions using the FX rate locked on each execution.
    No live price lookup happens here, so editing notes can never re-price history.
    """
    exits = _exit_executions(db, trade)
    if any(not e.exchange_rate for e in exits):
        _freeze_legacy_rates(db, trade, instrument)

    contract_size = instrument.contract_size
    total_pnl = sum((_quote_pnl(trade, e, contract_size) * Decimal(str(e.exchange_rate)) for e in exits), Decimal('0'))

    cent = Decimal('0.01')
    if trade.status == 'closed':
        # Deduct commission, spread (if enabled), fees, and apply signed swap once when closed
        trade.pnl_realized = (total_pnl + _net_cost_adjustment(trade)).quantize(cent)
        if trade.initial_stop_loss:
            trade.r_multiple = _calculate_weighted_r_multiple(db, trade)
    else:
        trade.pnl_realized = total_pnl.quantize(cent)


def create_trade(db: Session, user_id: int, trade_in: TradeCreate) -> Trade:
    strategy = db.query(Strategy).filter(Strategy.id == trade_in.strategy_id, Strategy.user_id == user_id).first()
    if not strategy:
        raise HTTPException(status_code=403, detail="Invalid strategy or you do not own it.")

    # FIX FOR BUG 49: Prevent trades against soft-deleted strategies
    if not strategy.is_active:
        raise HTTPException(status_code=400, detail="Cannot log new trades against an archived strategy.")

    instrument = db.query(Instrument).filter(Instrument.id == trade_in.instrument_id).first()
    if not instrument:
        raise HTTPException(status_code=400, detail="Invalid instrument.")
    if not instrument.is_active:
        raise HTTPException(status_code=400, detail="Cannot log new trades against an archived instrument.")

    trade_data = trade_in.model_dump(exclude={"condition_checks", "initial_execution"})

    opened_at = trade_in.opened_at
    if opened_at is not None:
        opened_at = opened_at.replace(tzinfo=timezone.utc) if opened_at.tzinfo is None else opened_at.astimezone(timezone.utc)
    else:
        opened_at = datetime.now(timezone.utc)
    trade_data['opened_at'] = opened_at
    trade_data['forex_session'] = get_forex_session(opened_at)

    trade_data['commission'] = Decimal(str(trade_in.commission or 0)).quantize(CENT, rounding=ROUND_HALF_UP)
    trade_data['spread_usd'] = _compute_spread_usd(
        db, instrument, trade_in.spread_value, trade_in.spread_unit, trade_in.size, trade_in.entry_price
    )
    init_swap = Decimal(str(trade_in.swap or 0)).quantize(CENT, rounding=ROUND_HALF_UP)
    trade_data['swap'] = init_swap
    if init_swap != Decimal("0.00"):
        trade_data['swap_entries'] = [{
            "id": uuid.uuid4().hex[:12],
            "date": opened_at.astimezone(IST).date().isoformat(),
            "amount": float(init_swap),
            "note": "Initial swap",
        }]
    else:
        trade_data['swap_entries'] = []

    # FIX FOR BUG 52 & 69: Record initial risk safely without checking missing schema fields
    if trade_in.stop_loss:
        trade_data['initial_stop_loss'] = trade_in.stop_loss

    new_trade = Trade(**trade_data, user_id=user_id)

    violations, normalized_checks = _evaluate_rules_and_checks(db, trade_in.strategy_id, trade_in)

    risk_violations, enforcement_mode = risk_service.evaluate_trade_risk(
        db=db,
        user_id=user_id,
        strategy_id=trade_in.strategy_id,
        trade_payload={
            "instrument_id": trade_in.instrument_id,
            "direction": trade_in.direction,
            "entry_price": trade_in.entry_price,
            "stop_loss": trade_in.stop_loss,
            "take_profit": trade_in.take_profit,
            "size": trade_in.size,
        },
    )
    if enforcement_mode == "block" and risk_violations:
        raise HTTPException(
            status_code=400,
            detail="Blocked by strategy risk guardrails: " + " | ".join(risk_violations.values()),
        )

    violations.update(risk_violations)
    new_trade.rule_violations = violations

    db.add(new_trade)
    db.flush()

    if trade_in.initial_execution:
        exec_data = trade_in.initial_execution.model_dump()
        new_execution = TradeExecution(**exec_data, trade_id=new_trade.id)
    else:
        new_execution = TradeExecution(
            trade_id=new_trade.id,
            execution_type='entry',
            price=trade_in.entry_price,
            size=trade_in.size,
            executed_at=opened_at
        )
    db.add(new_execution)

    for check_data in normalized_checks:
        db.add(TradeConditionCheck(**check_data, trade_id=new_trade.id))

    if violations:
        violation_text = " | ".join(violations.values())
        alert_message = f"Discipline breach on new trade: {violation_text}"
        alert_service.create_alert(db, user_id, 'rule_violation', alert_message, new_trade.id)

    log_service.write(db, action="trade.create", user_id=user_id, entity_type="trade", entity_id=new_trade.id)

    db.commit()
    db.refresh(new_trade)
    return new_trade


def update_trade(db: Session, user_id: int, trade_id: int, trade_in: TradeUpdate) -> Trade:
    # Always lock the row during structural updates
    trade = db.query(Trade).with_for_update().filter(Trade.id == trade_id, Trade.user_id == user_id).first()
    if not trade:
        db.rollback()
        raise HTTPException(status_code=404, detail="Trade not found")

    update_data = trade_in.model_dump(exclude_unset=True)
    incoming_checks = update_data.pop('condition_checks', None)

    if 'strategy_id' in update_data and update_data['strategy_id'] != trade.strategy_id:
        strategy = db.query(Strategy).filter(Strategy.id == update_data['strategy_id'], Strategy.user_id == user_id).first()
        if not strategy:
            db.rollback()
            raise HTTPException(status_code=403, detail="Invalid strategy or you do not own it.")

    if 'instrument_id' in update_data and update_data['instrument_id'] != trade.instrument_id:
        instrument = db.query(Instrument).filter(Instrument.id == update_data['instrument_id']).first()
        if not instrument or not instrument.is_active:
            db.rollback()
            raise HTTPException(status_code=400, detail="Invalid or archived instrument.")

    exits = db.query(TradeExecution).filter(
        TradeExecution.trade_id == trade.id,
        TradeExecution.execution_type == 'exit'
    ).all()
    total_exited = sum(Decimal(str(e.size)) for e in exits)
    current_open_size = Decimal(str(trade.size)) - total_exited

    # FIX FOR BUG 105: exits freeze FX rates for the original pair, so the instrument
    # cannot change once any exit exists (it would mix two pairs in realised P&L).
    if ('instrument_id' in update_data and update_data['instrument_id'] != trade.instrument_id
            and exits):
        db.rollback()
        raise HTTPException(status_code=400, detail="Cannot change the instrument after partial exits exist.")

    if update_data.get('status') == 'cancelled' and exits:
        db.rollback()
        raise HTTPException(status_code=400, detail="Cannot cancel a trade that already has partial exits.")

    # FIX FOR BUG 51 & 50: Quantize to prevent precision ghosts & 0-lot zombie open trades
    if 'size' in update_data:
        new_size = Decimal(str(update_data['size'])).quantize(Decimal('0.01'))
        if new_size < total_exited:
            db.rollback()
            raise HTTPException(status_code=400, detail=f"Cannot reduce total size below already exited amount ({total_exited} lots).")
        target_status = update_data.get('status', trade.status)
        if total_exited > Decimal('0') and new_size == total_exited and target_status == 'open':
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Cannot set total size equal to already exited amount ({total_exited} lots) while trade remains open. Close the trade instead."
            )
        current_open_size = new_size - total_exited

    if trade.status == 'closed':
        # FIX FOR BUG 97: Added stop_loss and take_profit to the forbidden list to lock in historical risk data
        forbidden_edits = [
            'entry_price', 'size', 'direction', 'instrument_id',
            'strategy_id', 'status', 'exit_price', 'stop_loss', 'take_profit'
        ]

        for key in forbidden_edits:
            if key in update_data:
                new_val = update_data[key]
                old_val = getattr(trade, key)

                # FIX FOR BUG 86: Safely normalize floats and Decimals for comparison
                if new_val is not None and old_val is not None and isinstance(old_val, Decimal):
                    if Decimal(str(new_val)).quantize(Decimal('0.00001')) != Decimal(str(old_val)).quantize(Decimal('0.00001')):
                        db.rollback()
                        raise HTTPException(status_code=400, detail=f"Cannot modify {key} on a closed trade.")
                elif new_val != old_val:
                    db.rollback()
                    raise HTTPException(status_code=400, detail=f"Cannot modify {key} on a closed trade.")

    # FIX FOR BUG 72: lock FX rates of older exits BEFORE anything on the trade is changed
    _freeze_legacy_rates(db, trade, db.query(Instrument).filter(Instrument.id == trade.instrument_id).first())

    if 'opened_at' in update_data and update_data['opened_at'] is not None:
        dt_open = update_data['opened_at']
        norm_open = dt_open.replace(tzinfo=timezone.utc) if dt_open.tzinfo is None else dt_open.astimezone(timezone.utc)
        update_data['opened_at'] = norm_open
        update_data['forex_session'] = get_forex_session(norm_open)

    if trade.status == 'open' and ('entry_price' in update_data or 'size' in update_data or 'opened_at' in update_data):
        entry_exec = db.query(TradeExecution).filter(
            TradeExecution.trade_id == trade.id,
            TradeExecution.execution_type == 'entry'
        ).order_by(TradeExecution.executed_at.asc()).first()

        if entry_exec:
            if 'entry_price' in update_data:
                entry_exec.price = update_data['entry_price']
            if 'size' in update_data:
                entry_exec.size = update_data['size']
            if 'opened_at' in update_data and update_data['opened_at'] is not None:
                entry_exec.executed_at = update_data['opened_at']

    # Handle Trade Closure via full form update
    if trade.status == 'open' and update_data.get('status') == 'closed':
        if current_open_size <= Decimal('0'):
            db.rollback()
            raise HTTPException(status_code=400, detail="No remaining open lots to close.")
        if not update_data.get('exit_price'):
            db.rollback()
            raise HTTPException(status_code=400, detail="Exit price is required to close a trade")

        closed_at = update_data.get('closed_at') or datetime.now(timezone.utc)
        if closed_at.tzinfo is None:
            closed_at = closed_at.replace(tzinfo=timezone.utc)
        update_data['closed_at'] = closed_at

        instrument = db.query(Instrument).filter(Instrument.id == trade.instrument_id).first()

        pnl_data, rate_source = _pnl_for_exit(db, trade, instrument, update_data['exit_price'], current_open_size)

        exit_execution = TradeExecution(
            trade_id=trade.id,
            execution_type='exit',
            price=update_data['exit_price'],
            size=float(current_open_size),
            executed_at=closed_at,
            exchange_rate=pnl_data.get('fx_rate'),
            rate_source=rate_source
        )
        db.add(exit_execution)
        db.flush()

    re_eval_needed = any(k in update_data for k in ['entry_price', 'size', 'direction', 'stop_loss', 'take_profit'])

    if 'post_trade_reason' in update_data and update_data['post_trade_reason'] is not None:
        clean_reason = update_data['post_trade_reason'].strip()
        update_data['post_trade_reason'] = clean_reason or None

    if 'post_trade_review' in update_data and isinstance(update_data['post_trade_review'], dict):
        review_dict = {**update_data['post_trade_review']}
        has_review_data = any(
            review_dict.get(k) not in (None, "", [])
            for k in (
                'execution_grade', 'followed_plan', 'would_take_again',
                'contributing_factors', 'what_went_well', 'what_went_wrong', 'lesson_learned'
            )
        )
        if has_review_data or update_data.get('post_trade_reason'):
            review_dict['reviewed_at'] = datetime.now(timezone.utc).isoformat()
        update_data['post_trade_review'] = review_dict

    for key, value in update_data.items():
        setattr(trade, key, value)

    if incoming_checks is not None and trade.status != 'cancelled':
        eval_input = TradeCreate(
            strategy_id=trade.strategy_id,
            instrument_id=trade.instrument_id,
            direction=trade.direction,
            entry_price=float(trade.entry_price),
            size=float(trade.size),
            stop_loss=float(trade.stop_loss) if trade.stop_loss else None,
            take_profit=float(trade.take_profit) if trade.take_profit else None,
            condition_checks=incoming_checks,
        )
        _, normalized_checks = _evaluate_rules_and_checks(db, trade.strategy_id, eval_input)
        db.query(TradeConditionCheck).filter(TradeConditionCheck.trade_id == trade.id).delete()
        for ck_data in normalized_checks:
            db.add(TradeConditionCheck(**ck_data, trade_id=trade.id))
        db.flush()
        re_eval_needed = True

    instrument = db.query(Instrument).filter(Instrument.id == trade.instrument_id).first()

    if any(k in update_data for k in ('spread_value', 'spread_unit', 'size', 'entry_price', 'instrument_id')):
        trade.spread_usd = _compute_spread_usd(
            db, instrument, trade.spread_value, trade.spread_unit, trade.size, trade.entry_price
        )

    if 'swap' in update_data and update_data['swap'] is not None:
        target_swap = Decimal(str(update_data['swap'])).quantize(CENT, rounding=ROUND_HALF_UP)
        existing_entries = list(trade.swap_entries or [])
        current_sum = sum((Decimal(str(e['amount'])) for e in existing_entries), Decimal('0')).quantize(CENT)
        diff = (target_swap - current_sum).quantize(CENT)
        if diff != Decimal('0.00'):
            existing_entries.append({
                "id": uuid.uuid4().hex[:12],
                "date": datetime.now(IST).date().isoformat(),
                "amount": float(diff),
                "note": "Manual swap adjustment",
            })
            trade.swap_entries = existing_entries
        trade.swap = target_swap

    # Re-evaluate strategy constraints based on edits
    if re_eval_needed and trade.status == 'open':
        checks_data = [
            {"rule_id": c.rule_id, "passed": c.passed, "actual_value": c.actual_value, "note": c.note}
            for c in db.query(TradeConditionCheck).filter(TradeConditionCheck.trade_id == trade.id).all()
        ]
        current_state = TradeCreate(
            strategy_id=trade.strategy_id,
            instrument_id=trade.instrument_id,
            direction=trade.direction,
            entry_price=float(trade.entry_price),
            size=float(trade.size),
            stop_loss=float(trade.stop_loss) if trade.stop_loss else None,
            take_profit=float(trade.take_profit) if trade.take_profit else None,
            condition_checks=checks_data
        )

        new_violations = _evaluate_rule_violations(db, trade.strategy_id, current_state)

        if trade.rule_violations != new_violations:
            trade.rule_violations = new_violations
            if new_violations:
                violation_text = " | ".join(new_violations.values())
                alert_service.create_alert(db, user_id, 'rule_violation', f"Trade edit triggered rule breach: {violation_text}", trade.id)

    # Route all edits / closures through the master metrics function
    _recalculate_trade_metrics(db, trade, instrument)

    log_service.write(db, action="trade.update", user_id=user_id, entity_type="trade", entity_id=trade.id)

    db.commit()
    db.refresh(trade)
    return trade


def add_execution(db: Session, user_id: int, trade_id: int, exec_in: TradeExecutionCreate) -> Trade:
    trade = db.query(Trade).with_for_update().filter(Trade.id == trade_id, Trade.user_id == user_id).first()
    if not trade:
        db.rollback()
        raise HTTPException(status_code=404, detail="Trade not found")

    if trade.status in ['closed', 'cancelled']:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Cannot add executions to a {trade.status} trade")

    if exec_in.execution_type not in ('exit', 'scale_out'):
        db.rollback()
        raise HTTPException(status_code=400, detail="Only exit executions can be logged manually.")

    if exec_in.price <= 0:
        db.rollback()
        raise HTTPException(status_code=400, detail="Execution price must be strictly greater than 0.")

    # FIX FOR BUG 50: Use strict Decimal math and quantization to prevent precision ghost lots
    exits = db.query(TradeExecution).filter(
        TradeExecution.trade_id == trade.id,
        TradeExecution.execution_type == 'exit'
    ).all()

    total_exited = sum(Decimal(str(e.size)) for e in exits)
    current_open_size = Decimal(str(trade.size)) - total_exited

    exec_size = Decimal(str(exec_in.size)).quantize(Decimal('0.01'))
    if exec_size <= Decimal('0') or exec_size > current_open_size:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Invalid size. Must be between 0.01 and {current_open_size}")

    execution_time = exec_in.executed_at if exec_in.executed_at else datetime.now(timezone.utc)

    # FIX FOR BUG 77: Ensure tz-aware execution time
    if execution_time.tzinfo is None:
        execution_time = execution_time.replace(tzinfo=timezone.utc)

    # FIX FOR BUG 55: Validate execution bounds properly against DB records
    now_utc = datetime.now(timezone.utc)
    trade_opened = trade.opened_at.replace(tzinfo=timezone.utc) if trade.opened_at.tzinfo is None else trade.opened_at

    if execution_time < trade_opened:
        db.rollback()
        raise HTTPException(status_code=400, detail="Execution time cannot be before the trade was opened.")
    if execution_time > now_utc + timedelta(minutes=2):
        db.rollback()
        raise HTTPException(status_code=400, detail="Execution time cannot be in the future.")

    instrument = db.query(Instrument).filter(Instrument.id == trade.instrument_id).first()
    _freeze_legacy_rates(db, trade, instrument)
    pnl_data, rate_source = _pnl_for_exit(db, trade, instrument, exec_in.price, exec_size)

    new_exec = TradeExecution(
        trade_id=trade.id,
        execution_type='exit',
        price=exec_in.price,
        size=float(exec_size),
        executed_at=execution_time,
        note=exec_in.note,
        exchange_rate=pnl_data.get('fx_rate'),
        rate_source=rate_source
    )
    db.add(new_exec)
    db.flush()

    new_open_size = current_open_size - exec_size

    # Liquidate when completely flat
    if new_open_size <= Decimal('0.00001'):
        trade.status = 'closed'
        trade.closed_at = execution_time
        trade.exit_price = exec_in.price

    if exec_in.swap_amount is not None:
        swap_dec = Decimal(str(exec_in.swap_amount)).quantize(CENT, rounding=ROUND_HALF_UP)
        if swap_dec != Decimal("0.00"):
            entries = list(trade.swap_entries or [])
            entries.append({
                "id": uuid.uuid4().hex[:12],
                "date": execution_time.astimezone(IST).date().isoformat(),
                "amount": float(swap_dec),
                "note": exec_in.swap_note or ("Final swap on close" if new_open_size <= Decimal('0.00001') else "Swap on partial exit"),
            })
            trade.swap_entries = entries
            trade.swap = sum((Decimal(str(e["amount"])) for e in entries), Decimal("0")).quantize(CENT)

    # Single source of truth calculation guarantees correct P&L and R-multiple matching
    _recalculate_trade_metrics(db, trade, instrument)

    log_service.write(db, action="trade.add_execution", user_id=user_id, entity_type="trade", entity_id=trade.id)

    db.commit()
    db.refresh(trade)
    return trade


def add_swap(db: Session, user_id: int, trade_id: int, swap_in: TradeSwapCreate) -> Trade:
    trade = db.query(Trade).with_for_update().filter(Trade.id == trade_id, Trade.user_id == user_id).first()
    if not trade:
        db.rollback()
        raise HTTPException(status_code=404, detail="Trade not found")

    if trade.status == 'cancelled':
        db.rollback()
        raise HTTPException(status_code=400, detail="Cannot add swap to a cancelled trade.")

    amt = Decimal(str(swap_in.amount)).quantize(CENT, rounding=ROUND_HALF_UP)
    if amt == Decimal("0.00"):
        db.rollback()
        raise HTTPException(status_code=400, detail="Swap amount must be non-zero (negative for cost, positive for credit).")

    if swap_in.date:
        try:
            swap_date_str = date.fromisoformat(swap_in.date.strip()).isoformat()
        except ValueError:
            db.rollback()
            raise HTTPException(status_code=400, detail="Invalid swap date. Use YYYY-MM-DD.")
    else:
        swap_date_str = datetime.now(IST).date().isoformat()

    entries = list(trade.swap_entries or [])
    new_entry = {
        "id": uuid.uuid4().hex[:12],
        "date": swap_date_str,
        "amount": float(amt),
        "note": swap_in.note.strip() if swap_in.note else None,
    }
    entries.append(new_entry)
    entries.sort(key=lambda e: e["date"])

    trade.swap_entries = entries
    trade.swap = sum((Decimal(str(e["amount"])) for e in entries), Decimal("0")).quantize(CENT)

    instrument = db.query(Instrument).filter(Instrument.id == trade.instrument_id).first()
    _recalculate_trade_metrics(db, trade, instrument)

    log_service.write(
        db, action="trade.add_swap", user_id=user_id,
        entity_type="trade", entity_id=trade.id, after=new_entry
    )
    db.commit()
    db.refresh(trade)
    return trade


def delete_swap(db: Session, user_id: int, trade_id: int, swap_id: str) -> Trade:
    trade = db.query(Trade).with_for_update().filter(Trade.id == trade_id, Trade.user_id == user_id).first()
    if not trade:
        db.rollback()
        raise HTTPException(status_code=404, detail="Trade not found")

    entries = list(trade.swap_entries or [])
    removed = next((e for e in entries if e.get("id") == swap_id), None)
    if not removed:
        db.rollback()
        raise HTTPException(status_code=404, detail="Swap entry not found")

    remaining = [e for e in entries if e.get("id") != swap_id]
    trade.swap_entries = remaining
    trade.swap = sum((Decimal(str(e["amount"])) for e in remaining), Decimal("0")).quantize(CENT)

    instrument = db.query(Instrument).filter(Instrument.id == trade.instrument_id).first()
    _recalculate_trade_metrics(db, trade, instrument)

    log_service.write(
        db, action="trade.delete_swap", user_id=user_id,
        entity_type="trade", entity_id=trade.id, before=removed
    )
    db.commit()
    db.refresh(trade)
    return trade
