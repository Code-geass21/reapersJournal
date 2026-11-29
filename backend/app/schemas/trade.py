from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime

class TradeConditionCheckBase(BaseModel):
    rule_id: int
    passed: bool
    note: Optional[str] = None

class TradeConditionCheckCreate(TradeConditionCheckBase):
    pass

class TradeConditionCheckOut(TradeConditionCheckBase):
    id: int
    trade_id: int
    created_at: datetime

    class Config:
        from_attributes = True

# FIX FOR BUG 91: Enforce strict > 0 boundaries
class TradeExecutionBase(BaseModel):
    execution_type: Literal['entry', 'exit', 'scale_in', 'scale_out']
    price: float = Field(..., gt=0)
    size: float = Field(..., gt=0)
    note: Optional[str] = None
    executed_at: Optional[datetime] = None

class TradeExecutionCreate(TradeExecutionBase):
    pass # Note: exchange_rate is NOT exposed to the client here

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

    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    emotion: Optional[str] = None

class TradeCreate(TradeBase):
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

    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    emotion: Optional[str] = None
    # NOTE: initial_stop_loss is strictly omitted here to prevent retroactive tampering (Bug 74)

class TradeOut(TradeBase):
    id: int
    user_id: int
    opened_at: datetime
    closed_at: Optional[datetime] = None
    exit_price: Optional[float] = None
    fees: float
    pnl_realized: Optional[float] = None
    r_multiple: Optional[float] = None
    rule_violations: Dict[str, Any] = {}
    condition_checks: List[TradeConditionCheckOut] = []
    executions: List[TradeExecutionOut] = []

    class Config:
        from_attributes = True
