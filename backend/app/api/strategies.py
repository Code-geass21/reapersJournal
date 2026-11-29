from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ValidationError, ConfigDict
from app.database import get_db
from app.models.strategy import Strategy, StrategyRule, StrategyDeposit
from app.models.trade import Trade
from app.schemas.strategy import (
    StrategyCreate, StrategyOut, StrategyRiskConfig,
    StrategyBrokerUpdate, BrokerRevealRequest,
    StrategyRuleCreate, StrategyRuleOut, StrategyDepositCreate, StrategyDepositOut,
)
from app.api.deps import get_current_user
from app.models.user import User
from app.services import trade_service, risk_service, log_service
from app.schemas.trade import TradeCreate
from app.utils.security import encrypt_secret, decrypt_secret, verify_password

router = APIRouter(prefix="/strategies", tags=["Strategies"])


# --- FIX FOR BUG 29: Pydantic Validation Models for Rule Params ---

class RiskRuleParams(BaseModel):
    model_config = ConfigDict(extra='forbid')

    requires_sl: Optional[bool] = None
    max_lot_size: Optional[float] = Field(
        None, gt=0, allow_inf_nan=False, description="Must be > 0"
    )
    min_rr: Optional[float] = Field(
        None, gt=0, allow_inf_nan=False, description="Must be strictly positive"
    )


class FilterRuleParams(BaseModel):
    model_config = ConfigDict(extra='forbid')
    # Example for future expansion, ensuring lists are actually lists
    sessions: Optional[List[str]] = None
    max_daily_trades: Optional[int] = Field(None, ge=1)


# --- Strategy Endpoints ---

@router.get("/", response_model=List[StrategyOut])
def get_strategies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(Strategy).filter(Strategy.user_id == current_user.id).all()


@router.post("/", response_model=StrategyOut)
def create_strategy(
    strategy_in: StrategyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strat_data = strategy_in.model_dump(exclude={"initial_deposit", "initial_deposit_date", "initial_deposit_note"})
    new_strategy = Strategy(**strat_data, user_id=current_user.id)
    db.add(new_strategy)
    db.flush()

    if strategy_in.initial_deposit and strategy_in.initial_deposit > 0:
        dep = StrategyDeposit(
            strategy_id=new_strategy.id,
            amount=strategy_in.initial_deposit,
            kind="deposit",
            date=strategy_in.initial_deposit_date or date.today(),
            note=strategy_in.initial_deposit_note or "Initial strategy deposit",
        )
        db.add(dep)

    db.commit()
    db.refresh(new_strategy)
    return new_strategy


# --- ADDED: Update Strategy ---

@router.put("/{strategy_id}", response_model=StrategyOut)
def update_strategy(
    strategy_id: int,
    strategy_in: StrategyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Preserve existing risk_config if the basic edit form didn't send it
    update_fields = strategy_in.model_dump(
        exclude_unset=True,
        exclude={"initial_deposit", "initial_deposit_date", "initial_deposit_note"},
    )
    for key, value in update_fields.items():
        setattr(strategy, key, value)

    db.commit()
    db.refresh(strategy)
    return strategy


@router.put("/{strategy_id}/risk-config", response_model=StrategyOut)
def update_strategy_risk_config(
    strategy_id: int,
    config_in: StrategyRiskConfig,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    before_cfg = strategy.risk_config or {}
    new_cfg = config_in.model_dump()
    strategy.risk_config = new_cfg
    db.flush()

    log_service.write(
        db,
        action="strategy.update_risk_config",
        user_id=current_user.id,
        entity_type="strategy",
        entity_id=strategy.id,
        before=before_cfg,
        after=new_cfg,
    )
    db.commit()
    db.refresh(strategy)
    return strategy


@router.put("/{strategy_id}/broker-details", response_model=StrategyOut)
def update_strategy_broker_details(
    strategy_id: int,
    payload: StrategyBrokerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == current_user.id,
    ).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    before_details = strategy.broker_details or {}
    new_details = payload.broker_details.model_dump()
    strategy.broker_details = new_details

    password_action = None
    if payload.clear_broker_password:
        strategy.broker_password_enc = None
        password_action = "cleared"
    elif payload.broker_password is not None and payload.broker_password != "":
        strategy.broker_password_enc = encrypt_secret(payload.broker_password)
        password_action = "updated"

    db.flush()
    log_after = {**new_details}
    if password_action:
        log_after["broker_password_status"] = password_action

    log_service.write(
        db,
        action="strategy.update_broker_details",
        user_id=current_user.id,
        entity_type="strategy",
        entity_id=strategy.id,
        before=before_details,
        after=log_after,
    )
    db.commit()
    db.refresh(strategy)
    return strategy


@router.post("/{strategy_id}/broker-credentials/reveal")
def reveal_strategy_broker_password(
    strategy_id: int,
    body: BrokerRevealRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == current_user.id,
    ).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Return 403 (not 401) so the frontend doesn't log the user out on a typo
    if not verify_password(body.account_password, current_user.password_hash):
        raise HTTPException(status_code=403, detail="Incorrect account password.")

    if not strategy.broker_password_enc:
        return {"login_id": (strategy.broker_details or {}).get("login_id"), "password": None}

    try:
        plaintext = decrypt_secret(strategy.broker_password_enc)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))

    log_service.write(
        db,
        action="strategy.reveal_broker_password",
        user_id=current_user.id,
        entity_type="strategy",
        entity_id=strategy.id,
        after={"broker_name": (strategy.broker_details or {}).get("broker_name")},
    )
    db.commit()
    return {
        "login_id": (strategy.broker_details or {}).get("login_id"),
        "portal_email": (strategy.broker_details or {}).get("portal_email"),
        "password": plaintext,
    }


@router.get("/{strategy_id}/risk-status")
def get_strategy_risk_status(
    strategy_id: int,
    instrument_id: Optional[int] = Query(None),
    direction: Optional[str] = Query(None),
    entry_price: Optional[float] = Query(None),
    stop_loss: Optional[float] = Query(None),
    take_profit: Optional[float] = Query(None),
    size: Optional[float] = Query(None),
    exclude_trade_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    proposed = None
    if any(v is not None for v in (instrument_id, direction, entry_price, stop_loss, take_profit, size)):
        proposed = {
            "instrument_id": instrument_id,
            "direction": direction or "long",
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "size": size,
        }
    return risk_service.get_strategy_risk_status(
        db=db,
        user_id=current_user.id,
        strategy_id=strategy_id,
        proposed=proposed,
        exclude_trade_id=exclude_trade_id,
    )


# --- ADDED: Delete Strategy ---

@router.delete("/{strategy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_strategy(
    strategy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # FIX FOR BUG 24: Prevent cascading delete if trades exist
    trade_count = db.query(Trade).filter(Trade.strategy_id == strategy_id).count()

    if trade_count > 0:
        # Soft-delete the strategy by deactivating it
        strategy.is_active = False
        db.commit()
        # Note: We return 204 No Content here, which is standard for DELETE operations
        # even if it was a soft delete under the hood.
        # Alternatively, you could raise a 400 error to force the user to manually archive it.
        return None
    else:
        # Hard delete is safe because no historical trade data relies on it
        db.delete(strategy)
        db.commit()
        return None


# --- Strategy Rule Endpoints ---

# --- Helper: Sanitize JSON Parameters ---

def sanitize_rule_params(rule_type: str, params: dict) -> dict:
    if not params:
        return {}

    try:
        if rule_type == 'risk':
            validated = RiskRuleParams(**params)
            return validated.model_dump(exclude_none=True)

        elif rule_type == 'filter':
            validated = FilterRuleParams(**params)
            return validated.model_dump(exclude_none=True)

    except ValidationError as e:
        errors = [
            f"{err['loc'][0]}: {err['msg']}"
            for err in e.errors()
        ]
        raise HTTPException(
            status_code=400,
            detail=f"Invalid rule parameters: {', '.join(errors)}"
        )

    # For unhandled rule types, prevent arbitrary garbage data injection.
    return {}


@router.get("/{strategy_id}/rules", response_model=List[StrategyRuleOut])
def get_strategy_rules(
    strategy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    return db.query(StrategyRule).filter(StrategyRule.strategy_id == strategy_id).order_by(StrategyRule.sort_order).all()


@router.post("/{strategy_id}/rules", response_model=StrategyRuleOut)
def create_strategy_rule(
    strategy_id: int,
    rule_in: StrategyRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    clean_params = sanitize_rule_params(rule_in.rule_type, rule_in.params)

    new_rule = StrategyRule(
        **rule_in.model_dump(exclude={"params"}),
        params=clean_params,
        strategy_id=strategy_id
    )
    db.add(new_rule)
    db.commit()
    db.refresh(new_rule)

    return new_rule


# --- ADDED: Update Rule ---

@router.put("/{strategy_id}/rules/{rule_id}", response_model=StrategyRuleOut)
def update_strategy_rule(
    strategy_id: int,
    rule_id: int,
    rule_in: StrategyRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == current_user.id
    ).first()

    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    rule = db.query(StrategyRule).filter(
        StrategyRule.id == rule_id,
        StrategyRule.strategy_id == strategy_id
    ).first()

    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    clean_params = sanitize_rule_params(rule_in.rule_type, rule_in.params)

    update_data = rule_in.model_dump(exclude={"params"})

    for key, value in update_data.items():
        setattr(rule, key, value)

    rule.params = clean_params

    # Flush the rule update so the evaluator sees the new parameters
    db.flush()

    # FIX FOR BUG 28: Re-evaluate all OPEN trades for this strategy
    open_trades = db.query(Trade).filter(
        Trade.strategy_id == strategy_id,
        Trade.status == 'open'
    ).all()

    for trade in open_trades:
        checks_data = [
            {"rule_id": c.rule_id, "passed": c.passed}
            for c in trade.condition_checks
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

        new_violations = trade_service._evaluate_rule_violations(
            db,
            strategy_id,
            current_state
        )

        if trade.rule_violations != new_violations:
            trade.rule_violations = new_violations

    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/{strategy_id}/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_strategy_rule(
    strategy_id: int,
    rule_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    rule = db.query(StrategyRule).filter(StrategyRule.id == rule_id, StrategyRule.strategy_id == strategy_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    db.delete(rule)
    db.commit()
    return None


# --- Strategy Deposit Endpoints ---

@router.get("/{strategy_id}/deposits", response_model=List[StrategyDepositOut])
def get_strategy_deposits(
    strategy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    return db.query(StrategyDeposit).filter(StrategyDeposit.strategy_id == strategy_id).order_by(StrategyDeposit.date.desc()).all()


@router.post("/{strategy_id}/deposits", response_model=StrategyDepositOut)
def create_strategy_deposit(
    strategy_id: int,
    deposit_in: StrategyDepositCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    new_deposit = StrategyDeposit(**deposit_in.model_dump(), strategy_id=strategy_id)
    db.add(new_deposit)
    db.commit()
    db.refresh(new_deposit)
    return new_deposit


@router.delete("/{strategy_id}/deposits/{deposit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_strategy_deposit(
    strategy_id: int,
    deposit_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    deposit = db.query(StrategyDeposit).filter(StrategyDeposit.id == deposit_id, StrategyDeposit.strategy_id == strategy_id).first()
    if not deposit:
        raise HTTPException(status_code=404, detail="Deposit not found")

    db.delete(deposit)
    db.commit()
    return None


# --- ADDED: Strategy Balance Endpoint ---
@router.get("/{strategy_id}/balance")
def get_strategy_balance(
    strategy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    strategy = db.query(Strategy).filter(Strategy.id == strategy_id, Strategy.user_id == current_user.id).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    deposits = db.query(StrategyDeposit).filter(StrategyDeposit.strategy_id == strategy_id).all()
    dep_rows = [d for d in deposits if d.kind == 'deposit']
    wd_rows = [d for d in deposits if d.kind == 'withdrawal']

    total_deposited = sum(float(d.amount) for d in dep_rows)
    total_withdrawn = sum(float(d.amount) for d in wd_rows)
    net_funding = total_deposited - total_withdrawn

    # FIX FOR BUG 34: Removed Trade.status == 'closed'
    # to include P&L booked from open partial exits.
    realized_pnl = db.query(func.sum(Trade.pnl_realized)).filter(
        Trade.strategy_id == strategy_id,
        Trade.status != 'cancelled'
    ).scalar() or 0.0

    return {
        "net_funding": net_funding,
        "realized_pnl": float(realized_pnl),
        "total_balance": net_funding + float(realized_pnl),
        "deposit_count": len(dep_rows),
        "withdrawal_count": len(wd_rows),
        "total_deposited": total_deposited,
        "total_withdrawn": total_withdrawn,
        "last_deposit_date": max((d.date.isoformat() for d in dep_rows), default=None),
        "last_withdrawal_date": max((d.date.isoformat() for d in wd_rows), default=None),
    }
