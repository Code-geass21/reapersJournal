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


# --- Broker & Account Details Schemas ---
ContactMode = Literal['Live Chat', 'Email', 'Phone', 'WhatsApp', 'Telegram', 'Support Ticket']


class BrokerDetails(BaseModel):
    model_config = ConfigDict(extra='ignore')

    # Broker & Account Setup
    broker_name: Optional[str] = None
    account_type: Optional[str] = None          # e.g. Raw Spread, ECN, Standard, Cent, Prop Firm, Demo
    leverage: Optional[str] = None              # e.g. 1:100, 1:500
    trading_platform: Optional[str] = None      # e.g. MT5, MT4, cTrader, TradingView, Match-Trader
    server_name: Optional[str] = None           # e.g. ICMarketsSC-Live25
    account_currency: Optional[str] = "USD"

    # Credentials (password stored separately & encrypted)
    login_id: Optional[str] = None              # Trading account / MT5 login ID
    portal_email: Optional[str] = None          # Client portal login email/username

    # Regulation & Reliability
    regulated_in: Optional[str] = None          # e.g. ASIC (Australia), FCA (UK), CySEC, FSCA
    license_number: Optional[str] = None
    trust_score: Optional[float] = Field(None, ge=0, le=10)
    trust_score_source: Optional[str] = None    # e.g. Personal / Trustpilot / WikiFX
    avg_withdrawal_time: Optional[str] = None   # e.g. Instant, 2-4 hrs, 1-2 business days
    prior_deposit_count: int = Field(0, ge=0)   # Optional count prior to Reaper's Journal
    prior_withdrawal_count: int = Field(0, ge=0)

    # Support & Contact Details
    website_url: Optional[str] = None
    support_phone: Optional[str] = None
    support_email: Optional[str] = None
    support_address: Optional[str] = None
    contact_modes: List[ContactMode] = Field(default_factory=list)
    extra_notes: Optional[str] = None


class StrategyBrokerUpdate(BaseModel):
    broker_details: BrokerDetails = Field(default_factory=BrokerDetails)
    broker_password: Optional[str] = None       # Omit or None to keep existing password
    clear_broker_password: bool = False


class BrokerRevealRequest(BaseModel):
    account_password: str


# --- Strategy Rule Schemas ---
class StrategyRuleBase(BaseModel):
    rule_type: Literal['condition', 'entry', 'stop', 'target', 'risk', 'filter', 'exit']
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
    broker_details: BrokerDetails = Field(default_factory=BrokerDetails)

    @field_validator("risk_config", "broker_details", mode="before")
    @classmethod
    def _default_json_dict(cls, v):
        return v if v is not None else {}


class StrategyCreate(StrategyBase):
    initial_deposit: Optional[float] = Field(None, gt=0)
    initial_deposit_date: Optional[date] = None
    initial_deposit_note: Optional[str] = None


class StrategyOut(StrategyBase):
    id: int
    user_id: int
    has_broker_password: bool = False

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
