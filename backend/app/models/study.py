from sqlalchemy import Column, Integer, String, Boolean, DateTime, Numeric, Text, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import relationship
from app.database import Base


class InstrumentStudy(Base):
    __tablename__ = "instrument_studies"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("instruments.id", ondelete="RESTRICT"), nullable=False)
    name = Column(String(150), nullable=False)
    category = Column(String(60), default="Custom")
    description = Column(Text)
    timeframes = Column(ARRAY(Text), nullable=False, default=list, server_default="{}")
    primary_metric = Column(JSONB, nullable=False, default=dict, server_default='{"label": "Value", "data_type": "number"}')
    extra_fields = Column(JSONB, nullable=False, default=list, server_default="[]")
    conclusions = Column(Text)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    instrument = relationship("Instrument")
    samples = relationship("StudySample", back_populates="study", cascade="all, delete-orphan")


class StudySample(Base):
    __tablename__ = "study_samples"

    id = Column(Integer, primary_key=True, index=True)
    study_id = Column(Integer, ForeignKey("instrument_studies.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    timeframe = Column(String(20), nullable=False, default="H1")
    forex_session = Column(String(30))
    market_regime = Column(String(40))
    primary_value = Column(Text, nullable=False)
    primary_numeric = Column(Numeric(18, 6), nullable=True)
    extra_values = Column(JSONB, nullable=False, default=dict, server_default="{}")
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    study = relationship("InstrumentStudy", back_populates="samples")
