from datetime import date
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Strategy Risk & Psychology Guardrails Schema ---
ForexSession = Literal['Tokyo', 'London', 'London_NY_Overlap', 'New_York', 'Sydney']


class StrategyRiskConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')

    # Behaviour toggles
    capital_base: Literal['current_balance', 'net_funding'] = 'current_balance'
    enforcement_mode: Literal['warn', 'block'] = 'warn'

    # 1. Per-Trade Risk
    max_risk_pct_per_trade: Optional[float] = Field(None, gt=0, le=100)
    max_risk_usd_per_trade: Optional[float] = Field(None, gt=0)
    requires_sl: bool = False
    min_rr: Optional[float] = Field(None, gt=0)
    max_lot_size: Optional[float] = Field(None, gt=0)

    # 2. Live Market Exposure
    max_open_risk_pct: Optional[float] = Field(None, gt=0, le=100)
    max_open_risk_usd: Optional[float] = Field(None, gt=0)
    max_concurrent_trades: Optional[int] = Field(None, ge=1)
    max_open_lots: Optional[float] = Field(None, gt=0)
    max_open_trades_per_pair: Optional[int] = Field(None, ge=1)

    # 3. Overtrading & Daily / Weekly Limits (IST)
    max_trades_per_day: Optional[int] = Field(None, ge=1)
    max_daily_loss_usd: Optional[float] = Field(None, gt=0)
    max_daily_loss_pct: Optional[float] = Field(None, gt=0, le=100)
    max_weekly_loss_usd: Optional[float] = Field(None, gt=0)
    max_weekly_loss_pct: Optional[float] = Field(None, gt=0, le=100)
    daily_profit_cap_usd: Optional[float] = Field(None, gt=0)
    daily_profit_cap_pct: Optional[float] = Field(None, gt=0, le=100)

    # 4. Psychology & Anti-Tilt
    max_consecutive_losses: Optional[int] = Field(None, ge=1)
    cooldown_after_loss_mins: Optional[int] = Field(None, ge=1)
    allowed_sessions: List[ForexSession] = Field(default_factory=list)
    news_buffer_mins: Optional[int] = Field(None, ge=1)
    max_drawdown_pct: Optional[float] = Field(None, gt=0, le=100)
    max_drawdown_usd: Optional[float] = Field(None, gt=0)


# --- Strategy Rule Schemas ---
class StrategyRuleBase(BaseModel):
    rule_type: Literal['entry', 'exit', 'risk', 'filter']
    label: str
    params: Dict[str, Any] = Field(default_factory=dict)
    is_required: bool = True
    sort_order: int = 0


class StrategyRuleCreate(StrategyRuleBase):
    pass


class StrategyRuleOut(StrategyRuleBase):
    id: int
    strategy_id: int

    class Config:
        from_attributes = True


# --- Strategy Schemas ---
class StrategyBase(BaseModel):
    name: str
    description: Optional[str] = None
    market: str = "FOREX"
    funding_mode: str = "non_systematic"
    sip_amount: Optional[float] = None
    sip_frequency: Optional[str] = None
    start_date: Optional[date] = None
    is_active: bool = True
    risk_config: StrategyRiskConfig = Field(default_factory=StrategyRiskConfig)

    @field_validator("risk_config", mode="before")
    @classmethod
    def _default_risk_config(cls, v):
        return v if v is not None else {}


class StrategyCreate(StrategyBase):
    initial_deposit: Optional[float] = Field(None, gt=0)
    initial_deposit_date: Optional[date] = None
    initial_deposit_note: Optional[str] = None


class StrategyOut(StrategyBase):
    id: int
    user_id: int

    class Config:
        from_attributes = True


# --- Strategy Deposit Schemas ---
class StrategyDepositBase(BaseModel):
    amount: float
    kind: Literal['deposit', 'withdrawal']
    date: date
    note: Optional[str] = None


class StrategyDepositCreate(StrategyDepositBase):
    pass


class StrategyDepositOut(StrategyDepositBase):
    id: int
    strategy_id: int

    class Config:
        from_attributes = True
