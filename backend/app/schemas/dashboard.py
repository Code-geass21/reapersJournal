from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class EquityDataPoint(BaseModel):
    date: str
    cumulative_pnl: float


class PeriodCurvePoint(BaseModel):
    label: str
    period_pnl: float
    cumulative_pnl: float
    trades: int = 0


class CategoryStat(BaseModel):
    name: str
    pnl: float
    win_rate: float
    trades: int
    expectancy: Optional[float] = None


class SummaryMetrics(BaseModel):
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    net_pnl: float = 0.0
    avg_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_win_r: Optional[float] = None
    avg_loss_r: Optional[float] = None
    payoff_ratio: Optional[float] = None
    expectancy_r: Optional[float] = None
    wins: int = 0
    losses: int = 0
    breakevens: int = 0
    commissions: float = 0.0
    swaps: float = 0.0
    spread_usd: float = 0.0
    fees: float = 0.0
    total_costs: float = 0.0
    cost_drag_pct: Optional[float] = None


class DirectionStat(BaseModel):
    trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    avg_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: Optional[float] = None


class DirectionBreakdown(BaseModel):
    long: DirectionStat = Field(default_factory=DirectionStat)
    short: DirectionStat = Field(default_factory=DirectionStat)


class TradeHighlight(BaseModel):
    trade_id: int
    symbol: str
    direction: str
    pnl: float
    r_multiple: Optional[float] = None
    closed_at: Optional[str] = None


class RollingPoint(BaseModel):
    trade_num: int
    date: str
    rolling_expectancy_usd: float
    rolling_expectancy_r: Optional[float] = None
    rolling_pf: Optional[float] = None


class RDistBucket(BaseModel):
    bucket: str
    count: int


class EdgeMetrics(BaseModel):
    rolling_window_size: int = 20
    rolling_series: List[RollingPoint] = Field(default_factory=list)
    r_distribution: List[RDistBucket] = Field(default_factory=list)


class DrawdownPoint(BaseModel):
    date: str
    drawdown_usd: float
    drawdown_pct: float


class CorrelatedOverlap(BaseModel):
    currency: str
    pair_combo: str
    overlap_count: int


class RiskMetrics(BaseModel):
    max_drawdown_usd: float = 0.0
    max_drawdown_pct: float = 0.0
    max_drawdown_r: float = 0.0
    recovery_factor: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_deposit_load_pct: Optional[float] = None
    max_deposit_load_note: Optional[str] = None
    max_consecutive_wins: int = 0
    max_consecutive_losses: int = 0
    max_consecutive_profit: float = 0.0
    max_consecutive_loss: float = 0.0
    avg_planned_risk_usd: Optional[float] = None
    max_planned_risk_usd: Optional[float] = None
    avg_actual_loss_usd: Optional[float] = None
    daily_limit_breaches: int = 0
    correlated_overlaps: List[CorrelatedOverlap] = Field(default_factory=list)
    drawdown_curve: List[DrawdownPoint] = Field(default_factory=list)


class SymbolStat(BaseModel):
    symbol: str
    trades: int
    wins: int
    losses: int
    win_rate: float
    net_pnl: float
    total_pips: float
    avg_r: Optional[float] = None
    commissions: float = 0.0
    swaps: float = 0.0


class SessionStat(BaseModel):
    session: str
    trades: int
    wins: int
    win_rate: float
    net_pnl: float
    expectancy: float
    avg_r: Optional[float] = None


class HeatmapCell(BaseModel):
    day: str
    day_idx: int
    bucket: str
    trades: int
    wins: int
    win_rate: float
    net_pnl: float


class WeeklyVolumePoint(BaseModel):
    week: str
    trades: int
    net_pnl: float
    expectancy: float


class TimeMetrics(BaseModel):
    period_curves: Dict[str, List[PeriodCurvePoint]] = Field(default_factory=dict)
    trades_per_week: float = 0.0
    weekly_volume: List[WeeklyVolumePoint] = Field(default_factory=list)
    avg_hold_mins: Optional[float] = None
    avg_win_hold_mins: Optional[float] = None
    avg_loss_hold_mins: Optional[float] = None
    session_stats: List[SessionStat] = Field(default_factory=list)
    session_heatmap: List[HeatmapCell] = Field(default_factory=list)
    ist_block_heatmap: List[HeatmapCell] = Field(default_factory=list)


class PlanSplitStat(BaseModel):
    trades: int = 0
    wins: int = 0
    win_rate: float = 0.0
    net_pnl: float = 0.0
    expectancy: float = 0.0


class DecayPoint(BaseModel):
    slot: str
    trades: int
    win_rate: float
    net_pnl: float
    expectancy: float


class WeeklyViolationPoint(BaseModel):
    week: str
    violations: int
    trades: int


class RuleEdgeStat(BaseModel):
    rule_id: int
    rule_type: str
    label: str
    spec: str = ""
    passed_trades: int = 0
    passed_win_rate: float = 0.0
    passed_pnl: float = 0.0
    failed_trades: int = 0
    failed_win_rate: float = 0.0
    failed_pnl: float = 0.0


class BehaviorMetrics(BaseModel):
    in_plan: PlanSplitStat = Field(default_factory=PlanSplitStat)
    out_of_plan: PlanSplitStat = Field(default_factory=PlanSplitStat)
    avg_checklist_compliance_pct: Optional[float] = None
    grade_stats: List[CategoryStat] = Field(default_factory=list)
    reason_stats: List[CategoryStat] = Field(default_factory=list)
    factor_stats: List[CategoryStat] = Field(default_factory=list)
    trade_count_decay: List[DecayPoint] = Field(default_factory=list)
    violations_per_week: List[WeeklyViolationPoint] = Field(default_factory=list)
    rule_stats: List[RuleEdgeStat] = Field(default_factory=list)


class PerformanceStatsOut(BaseModel):
    # Legacy top-level keys (kept intact for MiniPerformance & existing tests)
    net_funding: float
    total_trades: int
    win_rate: float
    total_pnl: float
    expectancy: float
    profit_factor: Optional[float] = None
    max_drawdown: float
    equity_curve: List[EquityDataPoint]
    emotion_stats: List[CategoryStat] = []
    tag_stats: List[CategoryStat] = []

    # Rich sub-dashboard payloads
    summary: SummaryMetrics = Field(default_factory=SummaryMetrics)
    directions: DirectionBreakdown = Field(default_factory=DirectionBreakdown)
    best_trade: Optional[TradeHighlight] = None
    worst_trade: Optional[TradeHighlight] = None
    edge: EdgeMetrics = Field(default_factory=EdgeMetrics)
    risk: RiskMetrics = Field(default_factory=RiskMetrics)
    symbol_stats: List[SymbolStat] = Field(default_factory=list)
    time: TimeMetrics = Field(default_factory=TimeMetrics)
    behavior: BehaviorMetrics = Field(default_factory=BehaviorMetrics)
