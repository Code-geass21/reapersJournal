from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

MetricDataType = Literal["percent", "number", "choice", "boolean", "text"]


class PrimaryMetricSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str = Field(..., min_length=1, max_length=100)
    data_type: MetricDataType = "number"
    unit: Optional[str] = Field(None, max_length=25)
    options: List[str] = Field(default_factory=list)
    bucket_size: Optional[float] = Field(None, gt=0, allow_inf_nan=False)


class ExtraFieldSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str = Field(..., min_length=1, max_length=60)
    label: str = Field(..., min_length=1, max_length=100)
    data_type: MetricDataType = "text"
    unit: Optional[str] = Field(None, max_length=25)
    options: List[str] = Field(default_factory=list)


class StudyCreate(BaseModel):
    instrument_id: int
    name: str = Field(..., min_length=1, max_length=150)
    category: str = Field("Custom", max_length=60)
    description: Optional[str] = None
    timeframes: List[str] = Field(default_factory=list)
    primary_metric: PrimaryMetricSpec
    extra_fields: List[ExtraFieldSpec] = Field(default_factory=list)
    conclusions: Optional[str] = None


class StudyUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    category: Optional[str] = Field(None, max_length=60)
    description: Optional[str] = None
    timeframes: Optional[List[str]] = None
    primary_metric: Optional[PrimaryMetricSpec] = None
    extra_fields: Optional[List[ExtraFieldSpec]] = None
    conclusions: Optional[str] = None
    is_active: Optional[bool] = None


class StudyOut(BaseModel):
    id: int
    user_id: int
    instrument_id: int
    instrument_symbol: Optional[str] = None
    name: str
    category: str = "Custom"
    description: Optional[str] = None
    timeframes: List[str] = Field(default_factory=list)
    primary_metric: PrimaryMetricSpec
    extra_fields: List[ExtraFieldSpec] = Field(default_factory=list)
    conclusions: Optional[str] = None
    is_active: bool = True
    sample_count: int = 0
    date_from_ist: Optional[str] = None
    date_to_ist: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @field_validator("timeframes", "extra_fields", mode="before")
    @classmethod
    def _default_list(cls, v):
        return v if v is not None else []

    class Config:
        from_attributes = True


class StudySampleCreate(BaseModel):
    observed_at: Optional[datetime] = None
    timeframe: str = Field("H1", min_length=1, max_length=20)
    market_regime: Optional[str] = Field(None, max_length=40)
    primary_value: str = Field(..., min_length=1)
    extra_values: Dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = None


class StudySampleUpdate(BaseModel):
    observed_at: Optional[datetime] = None
    timeframe: Optional[str] = Field(None, min_length=1, max_length=20)
    market_regime: Optional[str] = Field(None, max_length=40)
    primary_value: Optional[str] = Field(None, min_length=1)
    extra_values: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None


class StudySampleOut(BaseModel):
    id: int
    study_id: int
    user_id: int
    observed_at: datetime
    timeframe: str
    forex_session: Optional[str] = None
    market_regime: Optional[str] = None
    primary_value: str
    primary_numeric: Optional[float] = None
    extra_values: Dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = None
    attachment_count: int = 0
    created_at: datetime

    @field_validator("extra_values", mode="before")
    @classmethod
    def _default_dict(cls, v):
        return v if v is not None else {}

    class Config:
        from_attributes = True
