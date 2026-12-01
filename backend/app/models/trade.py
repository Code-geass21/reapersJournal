from sqlalchemy import Column, Integer, String, Boolean, DateTime, Numeric, Text, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import relationship
from app.database import Base

class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    strategy_id = Column(Integer, ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("instruments.id", ondelete="RESTRICT"), nullable=False)

    direction = Column(String(10), nullable=False)
    status = Column(String(20), default='open')

    # Aggregated fields (now driven by executions)
    entry_price = Column(Numeric(15, 5), nullable=False)
    size = Column(Numeric(15, 2), nullable=False)

    stop_loss = Column(Numeric(15, 5))
    initial_stop_loss = Column(Numeric(15, 5))
    take_profit = Column(Numeric(15, 5))

    opened_at = Column(DateTime(timezone=True), server_default=func.now())
    closed_at = Column(DateTime(timezone=True))
    exit_price = Column(Numeric(15, 5))
    fees = Column(Numeric(15, 2), default=0)
    commission = Column(Numeric(15, 2), nullable=False, default=0, server_default='0')
    spread_value = Column(Numeric(15, 5), nullable=True)
    spread_unit = Column(String(10), nullable=False, default='pips', server_default='pips')
    spread_usd = Column(Numeric(15, 2), nullable=False, default=0, server_default='0')
    deduct_spread = Column(Boolean, nullable=False, default=True, server_default='true')
    swap = Column(Numeric(15, 2), nullable=False, default=0, server_default='0')
    swap_entries = Column(JSONB, nullable=False, default=list, server_default='[]')
    pnl_realized = Column(Numeric(15, 2))
    r_multiple = Column(Numeric(10, 2))

    notes = Column(Text)
    tags = Column(ARRAY(Text), default=[])
    emotion = Column(String(50))
    forex_session = Column(String(30))
    post_trade_reason = Column(String(80), nullable=True)
    post_trade_review = Column(JSONB, nullable=False, default=dict, server_default='{}')
    rule_violations = Column(JSONB, server_default='{}')

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    instrument = relationship("Instrument", back_populates="trades")
    strategy = relationship("Strategy", back_populates="trades")
    condition_checks = relationship("TradeConditionCheck", back_populates="trade", cascade="all, delete-orphan")

    # Granular execution ledger supporting scale-ins and scale-outs
    executions = relationship("TradeExecution", back_populates="trade", cascade="all, delete-orphan", order_by="TradeExecution.executed_at")

class TradeExecution(Base):
    __tablename__ = "trade_executions"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(Integer, ForeignKey("trades.id", ondelete="CASCADE"), nullable=False)
    execution_type = Column(String(10), nullable=False)  # e.g., 'entry', 'exit', 'scale_in', 'scale_out'
    price = Column(Numeric(15, 5), nullable=False)
    size = Column(Numeric(15, 2), nullable=False)
    executed_at = Column(DateTime(timezone=True), server_default=func.now())
    note = Column(Text)
    exchange_rate = Column(Numeric(20, 10))  # quote->USD rate locked at execution time
    rate_source = Column(String(20))  # live | trade_last | stale | implied | stale_backfill

    trade = relationship("Trade", back_populates="executions")

class TradeConditionCheck(Base):
    __tablename__ = "trade_condition_checks"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(Integer, ForeignKey("trades.id", ondelete="CASCADE"), nullable=False)
    rule_id = Column(Integer, ForeignKey("strategy_rules.id", ondelete="CASCADE"), nullable=False)
    passed = Column(Boolean, nullable=False)
    actual_value = Column(Text, nullable=True)
    note = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    trade = relationship("Trade", back_populates="condition_checks")
