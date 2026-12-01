from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime


class PostTradeReview(BaseModel):
    model_config = ConfigDict(extra='ignore')

    execution_grade: Optional[Literal['A', 'B', 'C', 'D', 'F']] = None
    followed_plan: Optional[bool] = None
    would_take_again: Optional[bool] = None
    contributing_factors: List[str] = Field(default_factory=list)
    what_went_well: Optional[str] = None
    what_went_wrong: Optional[str] = None
    lesson_learned: Optional[str] = None
    reviewed_at: Optional[str] = None


class TradeConditionCheckBase(BaseModel):
    rule_id: int
    passed: bool = False
    actual_value: Optional[str] = None
    note: Optional[str] = None


class TradeConditionCheckCreate(TradeConditionCheckBase):
    pass


class TradeConditionCheckOut(TradeConditionCheckBase):
    id: int
    trade_id: int
    created_at: datetime

    class Config:
        from_attributes = True


class TradeSwapEntry(BaseModel):
    id: str
    date: str  # YYYY-MM-DD (IST)
    amount: float  # Signed USD: negative = fee paid, positive = credit earned
    note: Optional[str] = None


class TradeSwapCreate(BaseModel):
    date: Optional[str] = None  # YYYY-MM-DD (IST); defaults to today IST
    amount: float = Field(..., allow_inf_nan=False)
    note: Optional[str] = None


# FIX FOR BUG 91: Enforce strict > 0 boundaries
class TradeExecutionBase(BaseModel):
    execution_type: Literal['entry', 'exit', 'scale_in', 'scale_out']
    price: float = Field(..., gt=0)
    size: float = Field(..., gt=0)
    note: Optional[str] = None
    executed_at: Optional[datetime] = None


class TradeExecutionCreate(TradeExecutionBase):
    # Optional final rollover swap to log atomically with this exit
    swap_amount: Optional[float] = Field(None, allow_inf_nan=False)
    swap_note: Optional[str] = None


# FIX FOR BUG 91: Specific schema for initial execution to prevent spoofing
class InitialTradeExecution(BaseModel):
    execution_type: Literal['entry'] = 'entry'
    price: float = Field(..., gt=0)
    size: float = Field(..., gt=0)
    note: Optional[str] = None
    executed_at: Optional[datetime] = None


class TradeExecutionOut(TradeExecutionBase):
    id: int
    trade_id: int
    exchange_rate: Optional[float] = None

    class Config:
        from_attributes = True


class TradeBase(BaseModel):
    strategy_id: int
    instrument_id: int
    direction: Literal['long', 'short']
    status: Literal['open', 'closed', 'cancelled'] = 'open'
    entry_price: float = Field(..., gt=0)
    size: float = Field(..., gt=0)

    # FIX FOR BUG 97: Strict positive validation for risks and non-negative fees
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)
    fees: Optional[float] = Field(0.0, ge=0)
    commission: Optional[float] = Field(0.0, ge=0)
    spread_value: Optional[float] = Field(None, ge=0)
    spread_unit: Literal['pips', 'usd'] = 'pips'
    deduct_spread: bool = True
    swap: Optional[float] = Field(0.0, allow_inf_nan=False)

    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    emotion: Optional[str] = None


class TradeCreate(TradeBase):
    status: Literal['open'] = 'open'
    opened_at: Optional[datetime] = None
    condition_checks: List[TradeConditionCheckCreate] = []
    initial_execution: Optional[InitialTradeExecution] = None


class TradeUpdate(BaseModel):
    strategy_id: Optional[int] = None
    instrument_id: Optional[int] = None
    direction: Optional[Literal['long', 'short']] = None
    status: Optional[Literal['open', 'closed', 'cancelled']] = None

    # FIX FOR BUG 97: Apply boundaries to Update model to prevent 0 or negative values on edit
    entry_price: Optional[float] = Field(None, gt=0)
    size: Optional[float] = Field(None, gt=0)
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)
    opened_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    exit_price: Optional[float] = Field(None, gt=0)
    fees: Optional[float] = Field(None, ge=0)
    commission: Optional[float] = Field(None, ge=0)
    spread_value: Optional[float] = Field(None, ge=0)
    spread_unit: Optional[Literal['pips', 'usd']] = None
    deduct_spread: Optional[bool] = None
    swap: Optional[float] = Field(None, allow_inf_nan=False)

    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    emotion: Optional[str] = None
    post_trade_reason: Optional[str] = None
    post_trade_review: Optional[PostTradeReview] = None
    condition_checks: Optional[List[TradeConditionCheckCreate]] = None
    # NOTE: initial_stop_loss is strictly omitted here to prevent retroactive tampering (Bug 74)


class TradeOut(TradeBase):
    id: int
    user_id: int
    opened_at: datetime
    closed_at: Optional[datetime] = None
    forex_session: Optional[str] = None
    exit_price: Optional[float] = None
    fees: float = 0.0
    commission: float = 0.0
    spread_usd: float = 0.0
    swap: float = 0.0
    swap_entries: List[TradeSwapEntry] = []
    pnl_realized: Optional[float] = None
    r_multiple: Optional[float] = None
    post_trade_reason: Optional[str] = None
    post_trade_review: PostTradeReview = Field(default_factory=PostTradeReview)
    rule_violations: Dict[str, Any] = {}
    condition_checks: List[TradeConditionCheckOut] = []
    executions: List[TradeExecutionOut] = []

    @field_validator("swap_entries", mode="before")
    @classmethod
    def _default_swap_entries(cls, v):
        return v if v is not None else []

    @field_validator("post_trade_review", mode="before")
    @classmethod
    def _default_post_trade_review(cls, v):
        return v if v is not None else {}

    class Config:
        from_attributes = True
