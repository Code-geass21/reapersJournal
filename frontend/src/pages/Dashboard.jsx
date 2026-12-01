import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { cachedGet, getCached } from '../utils/api';
import {
    ResponsiveContainer, LineChart, Line, AreaChart, Area,
    BarChart, Bar, ComposedChart, XAxis, YAxis, CartesianGrid,
    Tooltip as RechartsTooltip, Cell, ReferenceLine, Legend
} from 'recharts';
import NewsPanel from '../components/NewsPanel';
import StrategyPicker from '../components/StrategyPicker';
import { DateRangePicker } from '../components/DatePicker';
import { getPillarMeta } from '../utils/cestr';

const TABS = [
    { id: 'summary',  label: 'Summary',              helpTopic: 'metrics-edge-profitability' },
    { id: 'edge',     label: 'Edge & Profitability', helpTopic: 'metrics-edge-profitability' },
    { id: 'risk',     label: 'Risk & Survival',      helpTopic: 'metrics-risk-survival' },
    { id: 'time',     label: 'Symbols & Time',       helpTopic: 'metrics-symbols-time' },
    { id: 'behavior', label: 'Behavior & Review',    helpTopic: 'metrics-behavior-review' },
];

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const SESSION_COLS = ['Sydney', 'Tokyo', 'London', 'London_NY_Overlap', 'New_York'];
const IST_BLOCK_COLS = ['00–04', '04–08', '08–12', '12–16', '16–20', '20–24'];

const buildPerfUrl = (strats, start, end) => {
    const params = new URLSearchParams();
    if (strats.length > 0) params.append('strategy_ids', strats.join(','));
    if (start) params.append('start_date', `${start}T00:00:00+05:30`);
    if (end) params.append('end_date', `${end}T23:59:59.999+05:30`);
    return `/dashboard/performance?${params.toString()}`;
};

const fmtSignedUsd = (v) => {
    if (v === null || v === undefined) return '—';
    const num = Number(v);
    return `${num > 0 ? '+' : (num < 0 ? '-' : '')}$${Math.abs(num).toFixed(2)}`;
};

const fmtUsd = (v) => (v === null || v === undefined ? '—' : `$${Number(v).toFixed(2)}`);

const fmtDuration = (mins) => {
    if (mins === null || mins === undefined) return '—';
    const m = Math.round(mins);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    const rem = m % 60;
    if (h < 24) return rem > 0 ? `${h}h ${rem}m` : `${h}h`;
    const d = Math.floor(h / 24);
    const remH = h % 24;
    return remH > 0 ? `${d}d ${remH}h` : `${d}d`;
};

const cardStyle = {
    background: 'var(--bg-panel)',
    padding: '1.25rem',
    borderRadius: '8px',
    border: '1px solid var(--border-color)',
};

const tooltipStyle = {
    backgroundColor: 'var(--bg-color)',
    border: '1px solid var(--border-color)',
    borderRadius: '6px',
    fontSize: '0.82rem',
    color: 'var(--text-primary)',
};

function StatCard({ title, value, sub, color }) {
    return (
        <div style={{ ...cardStyle, flex: '1 1 165px', minWidth: '160px' }}>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.4px', marginBottom: '0.4rem' }}>
                {title}
            </div>
            <div style={{ fontSize: '1.45rem', fontWeight: 'bold', color: color || 'var(--text-primary)', lineHeight: 1.2 }}>
                {value}
            </div>
            {sub && (
                <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
                    {sub}
                </div>
            )}
        </div>
    );
}

function HeatmapGrid({ cells, columns, metric }) {
    if (!cells || cells.length === 0) {
        return <p style={{ color: 'var(--text-muted)', textAlign: 'center', margin: '2rem 0' }}>No closed trades to plot heatmap.</p>;
    }

    const byKey = {};
    let maxAbsPnl = 1;
    let hasWeekend = false;
    cells.forEach(c => {
        byKey[`${c.day_idx}:${c.bucket}`] = c;
        if (Math.abs(c.net_pnl) > maxAbsPnl) maxAbsPnl = Math.abs(c.net_pnl);
        if (c.day_idx >= 5 && c.trades > 0) hasWeekend = true;
    });

    const visibleDays = hasWeekend ? WEEKDAYS : WEEKDAYS.slice(0, 5);

    const cellBg = (c) => {
        if (!c || c.trades === 0) return 'var(--bg-color)';
        if (metric === 'win_rate') {
            const diff = (c.win_rate - 50) / 50; // -1..+1
            const alpha = Math.min(0.65, 0.14 + Math.abs(diff) * 0.5);
            return diff >= 0 ? `rgba(34, 197, 94, ${alpha.toFixed(2)})` : `rgba(239, 68, 68, ${alpha.toFixed(2)})`;
        }
        const ratio = Math.min(1, Math.abs(c.net_pnl) / maxAbsPnl);
        const alpha = 0.15 + ratio * 0.55;
        if (c.net_pnl > 0) return `rgba(34, 197, 94, ${alpha.toFixed(2)})`;
        if (c.net_pnl < 0) return `rgba(239, 68, 68, ${alpha.toFixed(2)})`;
        return 'rgba(148, 163, 184, 0.16)';
    };

    return (
        <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'separate', borderSpacing: '4px', fontSize: '0.8rem' }}>
                <thead>
                    <tr>
                        <th style={{ textAlign: 'left', color: 'var(--text-muted)', padding: '0.35rem 0.5rem', width: '64px' }}>Day</th>
                        {columns.map(col => (
                            <th key={col} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '0.35rem 0.4rem', fontWeight: 600 }}>
                                {col.replace(/_/g, ' ')}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {visibleDays.map((dayName, dayIdx) => (
                        <tr key={dayName}>
                            <td style={{ fontWeight: 'bold', color: 'var(--text-secondary)', padding: '0.35rem 0.5rem' }}>{dayName}</td>
                            {columns.map(col => {
                                const c = byKey[`${dayIdx}:${col}`] || { trades: 0, wins: 0, win_rate: 0, net_pnl: 0 };
                                return (
                                    <td
                                        key={col}
                                        title={c.trades > 0 ? `${dayName} · ${col.replace(/_/g, ' ')}: ${fmtSignedUsd(c.net_pnl)} | Win Rate ${c.win_rate}% (${c.wins}/${c.trades} trades)` : `${dayName} · ${col.replace(/_/g, ' ')}: No trades`}
                                        style={{
                                            background: cellBg(c),
                                            border: '1px solid var(--border-color)',
                                            borderRadius: '6px',
                                            padding: '0.55rem 0.4rem',
                                            textAlign: 'center',
                                            minWidth: '88px',
                                        }}
                                    >
                                        {c.trades > 0 ? (
                                            <>
                                                <div style={{ fontWeight: 'bold', color: 'var(--text-primary)' }}>
                                                    {metric === 'win_rate' ? `${c.win_rate}%` : fmtSignedUsd(c.net_pnl)}
                                                </div>
                                                <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)', opacity: 0.85 }}>
                                                    {c.trades} {c.trades === 1 ? 'trade' : 'trades'}
                                                </div>
                                            </>
                                        ) : (
                                            <span style={{ color: 'var(--text-muted)', opacity: 0.45 }}>—</span>
                                        )}
                                    </td>
                                );
                            })}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}

export default function Dashboard() {
    const cachedPrefs = getCached('/settings/preferences');
    const initialStrats = cachedPrefs?.default_strategy_ids || [];
    const initialUrl = buildPerfUrl(initialStrats, '', '');

    const [activeTab, setActiveTab] = useState('summary');
    const [periodMode, setPeriodMode] = useState('trade'); // trade | daily | weekly | monthly
    const [heatmapMode, setHeatmapMode] = useState('session'); // session | ist_block
    const [heatmapMetric, setHeatmapMetric] = useState('pnl'); // pnl | win_rate

    const [stats, setStats] = useState(() => getCached(initialUrl));
    const [loadingStats, setLoadingStats] = useState(() => !getCached(initialUrl));
    const [error, setError] = useState('');

    const [selectedStrats, setSelectedStrats] = useState(initialStrats);
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');
    const [isReady, setIsReady] = useState(Boolean(cachedPrefs));

    useEffect(() => {
        cachedGet('/settings/preferences')
            .then(res => {
                const defaults = res.data.default_strategy_ids || [];
                setSelectedStrats(prev => (prev.length === 0 ? defaults : prev));
            })
            .catch(err => console.error('Failed to fetch defaults', err))
            .finally(() => setIsReady(true));
    }, []);

    useEffect(() => {
        if (!isReady) return;
        const fullUrl = buildPerfUrl(selectedStrats, startDate, endDate);
        const hit = getCached(fullUrl);
        if (hit) {
            setStats(hit);
            setLoadingStats(false);
        } else {
            setLoadingStats(true);
        }

        cachedGet(fullUrl)
            .then(res => {
                setStats(res.data);
                setError('');
            })
            .catch(err => {
                setError('Failed to load performance statistics.');
                console.error(err);
            })
            .finally(() => setLoadingStats(false));
    }, [selectedStrats, startDate, endDate, isReady]);

    if (loadingStats && !stats) return <div style={{ padding: '2rem', color: 'var(--text-muted)' }}>Loading Dashboard...</div>;
    if (error && !stats) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error}</div>;

    const s = stats?.summary || {};
    const d = stats?.directions || { long: {}, short: {} };
    const r = stats?.risk || {};
    const e = stats?.edge || {};
    const tm = stats?.time || {};
    const bh = stats?.behavior || {};

    const activeCurve = tm.period_curves?.[periodMode] || [];
    const activeTabMeta = TABS.find(t => t.id === activeTab) || TABS[0];

    const grossVsCostsData = [
        { name: 'Gross Profit', value: s.gross_profit || 0, fill: '#22c55e' },
        { name: 'Gross Loss',   value: -(s.gross_loss || 0), fill: '#ef4444' },
        { name: 'Commissions',  value: -(s.commissions || 0), fill: '#f59e0b' },
        { name: 'Spread',       value: -(s.spread_usd || 0), fill: '#fb923c' },
        { name: 'Net Swaps',    value: s.swaps || 0, fill: (s.swaps || 0) >= 0 ? '#14b8a6' : '#ec4899' },
        { name: 'Net P&L',      value: stats?.total_pnl || 0, fill: (stats?.total_pnl || 0) >= 0 ? '#22d3ee' : '#ef4444' },
    ];

    const periodBtn = (mode, label) => (
        <button
            key={mode}
            type="button"
            onClick={() => setPeriodMode(mode)}
            style={{
                padding: '0.32rem 0.65rem',
                fontSize: '0.76rem',
                fontWeight: periodMode === mode ? 'bold' : 'normal',
                border: 'none',
                borderRadius: '4px',
                cursor: 'pointer',
                background: periodMode === mode ? 'var(--accent)' : 'transparent',
                color: periodMode === mode ? '#0f172a' : 'var(--text-muted)',
            }}
        >
            {label}
        </button>
    );

    return (
        <div style={{ padding: '1.75rem 2rem', maxWidth: '1320px', margin: '0 auto' }}>
            {/* Top Header & Shared Filter Bar */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem', flexWrap: 'wrap', gap: '1rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
                    <h2 style={{ margin: 0, color: 'var(--text-primary)' }}>Performance Dashboard</h2>
                    <Link
                        to={`/help?topic=${activeTabMeta.helpTopic}`}
                        title="Open plain-English formulas, benchmarks, and Forex examples for these metrics"
                        style={{
                            fontSize: '0.76rem',
                            color: 'var(--accent)',
                            textDecoration: 'none',
                            border: '1px solid var(--border-color)',
                            padding: '0.25rem 0.6rem',
                            borderRadius: '999px',
                            background: 'var(--bg-panel)',
                        }}
                    >
                        ? Metrics Guide
                    </Link>
                </div>

                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.75rem',
                    background: 'var(--bg-panel)',
                    padding: '0.55rem 0.85rem',
                    borderRadius: '8px',
                    border: '1px solid var(--border-color)',
                    flexWrap: 'wrap',
                }}>
                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Strategies:</span>
                    <StrategyPicker selectedIds={selectedStrats} onChange={setSelectedStrats} />

                    <div style={{ width: '1px', height: '24px', background: 'var(--border-color)' }} />

                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Period:</span>
                    <DateRangePicker
                        startDate={startDate}
                        endDate={endDate}
                        onChange={({ startDate: st, endDate: en }) => { setStartDate(st); setEndDate(en); }}
                    />

                    {(selectedStrats.length > 0 || startDate || endDate) && (
                        <button
                            type="button"
                            onClick={() => { setSelectedStrats([]); setStartDate(''); setEndDate(''); }}
                            style={{
                                height: '36px',
                                padding: '0 0.7rem',
                                background: 'transparent',
                                color: 'var(--text-muted)',
                                border: '1px solid var(--border-color)',
                                borderRadius: '4px',
                                cursor: 'pointer',
                                fontSize: '0.8rem',
                            }}
                        >
                            Reset
                        </button>
                    )}
                </div>
            </div>

            {/* Sub-Dashboard Tab Bar */}
            <div style={{
                display: 'flex',
                gap: '0.35rem',
                borderBottom: '1px solid var(--border-color)',
                marginBottom: '1.5rem',
                overflowX: 'auto',
            }}>
                {TABS.map(tab => {
                    const active = activeTab === tab.id;
                    return (
                        <button
                            key={tab.id}
                            type="button"
                            onClick={() => setActiveTab(tab.id)}
                            style={{
                                background: 'none',
                                border: 'none',
                                padding: '0.65rem 1rem',
                                fontSize: '0.88rem',
                                whiteSpace: 'nowrap',
                                cursor: 'pointer',
                                color: active ? 'var(--accent)' : 'var(--text-muted)',
                                fontWeight: active ? 'bold' : 'normal',
                                borderBottom: active ? '2px solid var(--accent)' : '2px solid transparent',
                            }}
                        >
                            {tab.label}
                        </button>
                    );
                })}
            </div>

            {stats && (
                <>
                    {/* ==================== TAB 1: SUMMARY ==================== */}
                    {activeTab === 'summary' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                            {/* Top KPI Row */}
                            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                                <StatCard
                                    title="Net P&L"
                                    value={fmtSignedUsd(stats.total_pnl)}
                                    sub={`Net Funding: ${fmtUsd(stats.net_funding)}`}
                                    color={stats.total_pnl >= 0 ? '#22c55e' : '#ef4444'}
                                />
                                <StatCard
                                    title="Win Rate"
                                    value={`${stats.win_rate}%`}
                                    sub={`${stats.total_trades} closed (${s.wins || 0}W / ${s.losses || 0}L / ${s.breakevens || 0}BE)`}
                                />
                                <StatCard
                                    title="Profit Factor"
                                    value={stats.profit_factor !== null ? stats.profit_factor : '∞'}
                                    sub={`Payoff: ${s.payoff_ratio !== null && s.payoff_ratio !== undefined ? `${s.payoff_ratio}x` : '—'}`}
                                    color={(stats.profit_factor ?? 2) >= 1.3 ? '#22c55e' : '#eab308'}
                                />
                                <StatCard
                                    title="Expectancy"
                                    value={fmtSignedUsd(stats.expectancy)}
                                    sub={`Avg R: ${s.expectancy_r !== null && s.expectancy_r !== undefined ? `${s.expectancy_r > 0 ? '+' : ''}${s.expectancy_r}R` : '—'}`}
                                    color={stats.expectancy >= 0 ? '#22c55e' : '#ef4444'}
                                />
                                <StatCard
                                    title="Max Drawdown"
                                    value={`-${fmtUsd(r.max_drawdown_usd ?? stats.max_drawdown)}`}
                                    sub={`${r.max_drawdown_pct ? `-${r.max_drawdown_pct}%` : '0%'} · Recovery: ${r.recovery_factor ?? '—'}`}
                                    color="#ef4444"
                                />
                                <StatCard
                                    title="Sharpe Ratio"
                                    value={r.sharpe_ratio !== null && r.sharpe_ratio !== undefined ? r.sharpe_ratio : '—'}
                                    sub={`Avg P&L: ${fmtSignedUsd(s.avg_pnl)}`}
                                    color={r.sharpe_ratio >= 1 ? '#22c55e' : 'var(--text-primary)'}
                                />
                            </div>

                            {/* Equity Curve + Upcoming Volatility News */}
                            <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap', alignItems: 'stretch' }}>
                                <div style={{ ...cardStyle, flex: '2 1 560px', minWidth: 0 }}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                                        <h3 style={{ margin: 0, color: 'var(--text-primary)' }}>Cumulative Equity Curve</h3>
                                        <div style={{ display: 'flex', gap: '0.2rem', background: 'var(--bg-color)', padding: '3px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                                            {periodBtn('trade', 'By Trade')}
                                            {periodBtn('daily', 'Daily')}
                                            {periodBtn('weekly', 'Weekly')}
                                            {periodBtn('monthly', 'Monthly')}
                                        </div>
                                    </div>
                                    {activeCurve.length > 0 ? (
                                        <div style={{ width: '100%', height: 340 }}>
                                            <ResponsiveContainer>
                                                <AreaChart data={activeCurve} margin={{ top: 5, right: 16, bottom: 5, left: 0 }}>
                                                    <defs>
                                                        <linearGradient id="eqFill" x1="0" y1="0" x2="0" y2="1">
                                                            <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.32} />
                                                            <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.0} />
                                                        </linearGradient>
                                                    </defs>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="label" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} tickFormatter={(v) => v.split(' ')[0]} />
                                                    <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <ReferenceLine y={0} stroke="var(--border-color)" strokeDasharray="4 4" />
                                                    <RechartsTooltip
                                                        contentStyle={tooltipStyle}
                                                        formatter={(val, name) => [fmtSignedUsd(val), name === 'cumulative_pnl' ? 'Cumulative P&L' : 'Period P&L']}
                                                    />
                                                    <Area type="monotone" dataKey="cumulative_pnl" stroke="var(--accent)" strokeWidth={2.5} fill="url(#eqFill)" dot={activeCurve.length <= 40 ? { r: 3, fill: 'var(--accent)' } : false} />
                                                </AreaChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : (
                                        <p style={{ color: 'var(--text-muted)', textAlign: 'center', marginTop: '4rem' }}>No realized data for this period.</p>
                                    )}
                                </div>

                                <NewsPanel />
                            </div>

                            {/* Gross Profit vs Loss & Costs + Long vs Short */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Gross Profit vs. Loss &amp; Trading Costs</h3>
                                    <div style={{ width: '100%', height: 240 }}>
                                        <ResponsiveContainer>
                                            <BarChart data={grossVsCostsData} margin={{ top: 5, right: 12, bottom: 5, left: 0 }}>
                                                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                <XAxis dataKey="name" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                <ReferenceLine y={0} stroke="var(--border-color)" />
                                                <RechartsTooltip contentStyle={tooltipStyle} formatter={(val) => [fmtSignedUsd(val), 'Amount']} />
                                                <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                                                    {grossVsCostsData.map((entry, idx) => <Cell key={idx} fill={entry.fill} />)}
                                                </Bar>
                                            </BarChart>
                                        </ResponsiveContainer>
                                    </div>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem', marginTop: '0.75rem', fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                                        <span>Commissions: <strong style={{ color: '#f59e0b' }}>{fmtUsd(s.commissions)}</strong></span>
                                        <span>Swaps: <strong style={{ color: (s.swaps || 0) >= 0 ? '#22c55e' : '#ef4444' }}>{fmtSignedUsd(s.swaps)}</strong></span>
                                        <span>Spread: <strong style={{ color: '#fb923c' }}>{fmtUsd(s.spread_usd)}</strong></span>
                                        <span>Cost Drag: <strong style={{ color: 'var(--text-primary)' }}>{s.cost_drag_pct !== null && s.cost_drag_pct !== undefined ? `${s.cost_drag_pct}% of risk` : '—'}</strong></span>
                                    </div>
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Long vs. Short Breakdown</h3>
                                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1rem' }}>
                                        <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '6px', borderLeft: '4px solid #22c55e' }}>
                                            <div style={{ fontSize: '0.75rem', color: '#4ade80', fontWeight: 'bold', textTransform: 'uppercase' }}>Long Trades</div>
                                            <div style={{ fontSize: '1.35rem', fontWeight: 'bold', color: (d.long?.net_pnl || 0) >= 0 ? '#22c55e' : '#ef4444', margin: '0.3rem 0' }}>
                                                {fmtSignedUsd(d.long?.net_pnl || 0)}
                                            </div>
                                            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                                                {d.long?.trades || 0} trades · Win Rate: <strong>{d.long?.win_rate || 0}%</strong>
                                            </div>
                                            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                                                Avg: {fmtSignedUsd(d.long?.avg_pnl || 0)} · PF: {d.long?.profit_factor ?? '—'}
                                            </div>
                                        </div>

                                        <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '6px', borderLeft: '4px solid #ef4444' }}>
                                            <div style={{ fontSize: '0.75rem', color: '#f87171', fontWeight: 'bold', textTransform: 'uppercase' }}>Short Trades</div>
                                            <div style={{ fontSize: '1.35rem', fontWeight: 'bold', color: (d.short?.net_pnl || 0) >= 0 ? '#22c55e' : '#ef4444', margin: '0.3rem 0' }}>
                                                {fmtSignedUsd(d.short?.net_pnl || 0)}
                                            </div>
                                            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                                                {d.short?.trades || 0} trades · Win Rate: <strong>{d.short?.win_rate || 0}%</strong>
                                            </div>
                                            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                                                Avg: {fmtSignedUsd(d.short?.avg_pnl || 0)} · PF: {d.short?.profit_factor ?? '—'}
                                            </div>
                                        </div>
                                    </div>

                                    {/* Visual share bar */}
                                    {(d.long?.trades || 0) + (d.short?.trades || 0) > 0 && (() => {
                                        const tot = (d.long?.trades || 0) + (d.short?.trades || 0);
                                        const longPct = Math.round(((d.long?.trades || 0) / tot) * 100);
                                        return (
                                            <div>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>
                                                    <span>Long {longPct}%</span>
                                                    <span>Short {100 - longPct}%</span>
                                                </div>
                                                <div style={{ height: '10px', borderRadius: '999px', overflow: 'hidden', display: 'flex', background: 'var(--bg-color)' }}>
                                                    <div style={{ width: `${longPct}%`, background: '#22c55e' }} />
                                                    <div style={{ width: `${100 - longPct}%`, background: '#ef4444' }} />
                                                </div>
                                            </div>
                                        );
                                    })()}
                                </div>
                            </div>
                        </div>
                    )}

                    {/* ==================== TAB 2: EDGE & PROFITABILITY ==================== */}
                    {activeTab === 'edge' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                                <StatCard title="Expectancy ($)" value={fmtSignedUsd(stats.expectancy)} sub={`Avg P&L / trade: ${fmtSignedUsd(s.avg_pnl)}`} color={stats.expectancy >= 0 ? '#22c55e' : '#ef4444'} />
                                <StatCard title="Expectancy (R)" value={s.expectancy_r !== null && s.expectancy_r !== undefined ? `${s.expectancy_r > 0 ? '+' : ''}${s.expectancy_r}R` : '—'} sub={`Avg Win: ${s.avg_win_r ?? '—'}R · Avg Loss: -${s.avg_loss_r ?? '—'}R`} color={(s.expectancy_r || 0) >= 0.2 ? '#22c55e' : 'var(--text-primary)'} />
                                <StatCard title="Avg Winner vs Loser" value={fmtUsd(s.avg_win)} sub={`Avg Loss: -${fmtUsd(s.avg_loss)} · Payoff: ${s.payoff_ratio ? `${s.payoff_ratio}x` : '—'}`} color="#22c55e" />
                                <StatCard title="Profit Factor" value={stats.profit_factor !== null ? stats.profit_factor : '∞'} sub={`Gross +${fmtUsd(s.gross_profit)} / -${fmtUsd(s.gross_loss)}`} />
                                <StatCard title="Cost Drag" value={s.cost_drag_pct !== null && s.cost_drag_pct !== undefined ? `${s.cost_drag_pct}%` : '—'} sub={`Net friction: ${fmtUsd(s.total_costs)}`} color={(s.cost_drag_pct || 0) > 15 ? '#ef4444' : 'var(--text-primary)'} />
                            </div>

                            {/* Best Trade vs Worst Trade */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1rem' }}>
                                <div style={{ ...cardStyle, borderLeft: '4px solid #22c55e' }}>
                                    <div style={{ fontSize: '0.75rem', color: '#4ade80', textTransform: 'uppercase', fontWeight: 'bold' }}>Best Trade</div>
                                    {stats.best_trade ? (
                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '0.4rem' }}>
                                            <div>
                                                <Link to={`/journal/${stats.best_trade.trade_id}`} style={{ color: 'var(--accent)', fontWeight: 'bold', textDecoration: 'none', fontSize: '1.05rem' }}>
                                                    {stats.best_trade.symbol} ({stats.best_trade.direction.toUpperCase()}) →
                                                </Link>
                                                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>{stats.best_trade.closed_at}</div>
                                            </div>
                                            <div style={{ textAlign: 'right' }}>
                                                <div style={{ fontSize: '1.35rem', fontWeight: 'bold', color: '#22c55e' }}>{fmtSignedUsd(stats.best_trade.pnl)}</div>
                                                {stats.best_trade.r_multiple !== null && <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>+{stats.best_trade.r_multiple}R</div>}
                                            </div>
                                        </div>
                                    ) : <div style={{ color: 'var(--text-muted)', marginTop: '0.5rem' }}>—</div>}
                                </div>

                                <div style={{ ...cardStyle, borderLeft: '4px solid #ef4444' }}>
                                    <div style={{ fontSize: '0.75rem', color: '#f87171', textTransform: 'uppercase', fontWeight: 'bold' }}>Worst Trade</div>
                                    {stats.worst_trade ? (
                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '0.4rem' }}>
                                            <div>
                                                <Link to={`/journal/${stats.worst_trade.trade_id}`} style={{ color: 'var(--accent)', fontWeight: 'bold', textDecoration: 'none', fontSize: '1.05rem' }}>
                                                    {stats.worst_trade.symbol} ({stats.worst_trade.direction.toUpperCase()}) →
                                                </Link>
                                                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>{stats.worst_trade.closed_at}</div>
                                            </div>
                                            <div style={{ textAlign: 'right' }}>
                                                <div style={{ fontSize: '1.35rem', fontWeight: 'bold', color: '#ef4444' }}>{fmtSignedUsd(stats.worst_trade.pnl)}</div>
                                                {stats.worst_trade.r_multiple !== null && <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{stats.worst_trade.r_multiple}R</div>}
                                            </div>
                                        </div>
                                    ) : <div style={{ color: 'var(--text-muted)', marginTop: '0.5rem' }}>—</div>}
                                </div>
                            </div>

                            {/* Rolling Expectancy & R-Distribution */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>
                                        Rolling {e.rolling_window_size || 20}-Trade Expectancy ($)
                                    </h3>
                                    {e.rolling_series?.length > 0 ? (
                                        <div style={{ width: '100%', height: 260 }}>
                                            <ResponsiveContainer>
                                                <LineChart data={e.rolling_series}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="trade_num" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <ReferenceLine y={0} stroke="var(--border-color)" strokeDasharray="4 4" />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v) => [fmtSignedUsd(v), 'Rolling Expectancy']} labelFormatter={(l) => `Trade #${l}`} />
                                                    <Line type="monotone" dataKey="rolling_expectancy_usd" stroke="var(--accent)" strokeWidth={2.5} dot={false} />
                                                </LineChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : (
                                        <p style={{ color: 'var(--text-muted)', textAlign: 'center', margin: '3rem 0' }}>Need at least 5 closed trades for rolling expectancy.</p>
                                    )}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>R-Multiple Distribution</h3>
                                    {e.r_distribution?.some(b => b.count > 0) ? (
                                        <div style={{ width: '100%', height: 260 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={e.r_distribution}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="bucket" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 10 }} />
                                                    <YAxis allowDecimals={false} stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <RechartsTooltip contentStyle={tooltipStyle} />
                                                    <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                                                        {e.r_distribution.map((entry, idx) => (
                                                            <Cell key={idx} fill={entry.bucket.startsWith('+') || entry.bucket.startsWith('>') ? '#22c55e' : (entry.bucket.startsWith('0R (BE)') ? '#94a3b8' : '#ef4444')} />
                                                        ))}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : (
                                        <p style={{ color: 'var(--text-muted)', textAlign: 'center', margin: '3rem 0' }}>Log Stop Loss on trades to populate R-Multiple distribution.</p>
                                    )}
                                </div>
                            </div>
                        </div>
                    )}

                    {/* ==================== TAB 3: RISK & SURVIVAL ==================== */}
                    {activeTab === 'risk' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                                <StatCard title="Max Drawdown ($)" value={`-${fmtUsd(r.max_drawdown_usd)}`} sub={`Peak-to-trough: -${r.max_drawdown_pct || 0}% · -${r.max_drawdown_r || 0}R`} color="#ef4444" />
                                <StatCard title="Recovery Factor" value={r.recovery_factor !== null && r.recovery_factor !== undefined ? r.recovery_factor : '—'} sub="Target: > 1.5 healthy, > 3.0 strong" color={(r.recovery_factor || 0) >= 2 ? '#22c55e' : 'var(--text-primary)'} />
                                <StatCard title="Sharpe Ratio" value={r.sharpe_ratio !== null && r.sharpe_ratio !== undefined ? r.sharpe_ratio : '—'} sub="Annualized daily return / volatility" color={(r.sharpe_ratio || 0) >= 1 ? '#22c55e' : 'var(--text-primary)'} />
                                <StatCard title="Max Deposit Load" value={r.max_deposit_load_pct !== null && r.max_deposit_load_pct !== undefined ? `${r.max_deposit_load_pct}%` : '—'} sub={r.max_deposit_load_note || 'Add initial deposit to track margin load'} color={(r.max_deposit_load_pct || 0) > 30 ? '#ef4444' : 'var(--accent)'} />
                                <StatCard title="Daily Limit Breaches" value={r.daily_limit_breaches || 0} sub="Trades taken after daily loss cap (Target: 0)" color={(r.daily_limit_breaches || 0) === 0 ? '#22c55e' : '#ef4444'} />
                            </div>

                            {/* Consecutive Streaks (4-Cell Grid) + Planned vs Actual Risk */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Consecutive Streaks (Count &amp; Money)</h3>
                                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.85rem' }}>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.9rem', borderRadius: '6px', borderLeft: '3px solid #22c55e' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>MAX CONSECUTIVE WINS</div>
                                            <div style={{ fontSize: '1.4rem', fontWeight: 'bold', color: '#22c55e' }}>{r.max_consecutive_wins || 0} trades</div>
                                        </div>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.9rem', borderRadius: '6px', borderLeft: '3px solid #ef4444' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>MAX CONSECUTIVE LOSSES</div>
                                            <div style={{ fontSize: '1.4rem', fontWeight: 'bold', color: '#ef4444' }}>{r.max_consecutive_losses || 0} trades</div>
                                        </div>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.9rem', borderRadius: '6px', borderLeft: '3px solid #22c55e' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>MAX STREAK PROFIT</div>
                                            <div style={{ fontSize: '1.3rem', fontWeight: 'bold', color: '#22c55e' }}>+{fmtUsd(r.max_consecutive_profit || 0)}</div>
                                        </div>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.9rem', borderRadius: '6px', borderLeft: '3px solid #ef4444' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>MAX STREAK LOSS</div>
                                            <div style={{ fontSize: '1.3rem', fontWeight: 'bold', color: '#ef4444' }}>-{fmtUsd(r.max_consecutive_loss || 0)}</div>
                                        </div>
                                    </div>
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Risk Sizing &amp; Correlated Exposure</h3>
                                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '0.75rem', marginBottom: '1rem' }}>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Avg Planned Risk</div>
                                            <div style={{ fontWeight: 'bold', color: 'var(--text-primary)', marginTop: '0.2rem' }}>{fmtUsd(r.avg_planned_risk_usd)}</div>
                                        </div>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Max Planned Risk</div>
                                            <div style={{ fontWeight: 'bold', color: '#eab308', marginTop: '0.2rem' }}>{fmtUsd(r.max_planned_risk_usd)}</div>
                                        </div>
                                        <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Avg Actual Loss</div>
                                            <div style={{ fontWeight: 'bold', color: '#ef4444', marginTop: '0.2rem' }}>{r.avg_actual_loss_usd ? `-${fmtUsd(r.avg_actual_loss_usd)}` : '—'}</div>
                                        </div>
                                    </div>

                                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.4rem', fontWeight: 'bold' }}>
                                        Overlapping Correlated Positions
                                    </div>
                                    {r.correlated_overlaps?.length > 0 ? (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', maxHeight: '125px', overflowY: 'auto' }}>
                                            {r.correlated_overlaps.map((ov, i) => (
                                                <div key={i} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', padding: '0.35rem 0.6rem', background: 'var(--bg-color)', borderRadius: '4px' }}>
                                                    <span><strong style={{ color: '#eab308' }}>{ov.currency}</strong> · {ov.pair_combo}</span>
                                                    <span style={{ color: 'var(--text-muted)' }}>{ov.overlap_count}×</span>
                                                </div>
                                            ))}
                                        </div>
                                    ) : (
                                        <div style={{ fontSize: '0.82rem', color: '#4ade80' }}>No overlapping correlated currency exposures detected.</div>
                                    )}
                                </div>
                            </div>

                            {/* Underwater Drawdown Chart */}
                            <div style={cardStyle}>
                                <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Underwater Drawdown Curve ($)</h3>
                                {r.drawdown_curve?.length > 0 ? (
                                    <div style={{ width: '100%', height: 240 }}>
                                        <ResponsiveContainer>
                                            <AreaChart data={r.drawdown_curve}>
                                                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                <XAxis dataKey="date" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} tickFormatter={v => v.split(' ')[0]} />
                                                <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                <ReferenceLine y={0} stroke="var(--border-color)" />
                                                <RechartsTooltip contentStyle={tooltipStyle} formatter={(v) => [fmtSignedUsd(v), 'Drawdown']} />
                                                <Area type="monotone" dataKey="drawdown_usd" stroke="#ef4444" fill="rgba(239, 68, 68, 0.22)" strokeWidth={2} />
                                            </AreaChart>
                                        </ResponsiveContainer>
                                    </div>
                                ) : (
                                    <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No drawdown data yet.</p>
                                )}
                            </div>
                        </div>
                    )}

                    {/* ==================== TAB 4: SYMBOLS & TIME ==================== */}
                    {activeTab === 'time' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                            {/* Time KPIs */}
                            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                                <StatCard title="Trades / Week" value={tm.trades_per_week || 0} sub={`${tm.weekly_volume?.length || 0} active week(s)`} />
                                <StatCard title="Avg Hold Time" value={fmtDuration(tm.avg_hold_mins)} sub="Across all closed trades" />
                                <StatCard title="Avg Winner Hold" value={fmtDuration(tm.avg_win_hold_mins)} sub="Profitable trades" color="#22c55e" />
                                <StatCard title="Avg Loser Hold" value={fmtDuration(tm.avg_loss_hold_mins)} sub="Watch if losers held > winners" color={(tm.avg_loss_hold_mins || 0) > (tm.avg_win_hold_mins || 0) ? '#ef4444' : 'var(--text-primary)'} />
                            </div>

                            {/* Interactive Session / IST Time Heatmap */}
                            <div style={cardStyle}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
                                    <div>
                                        <h3 style={{ margin: 0, color: 'var(--text-primary)' }}>Performance Heatmap (Day × Session / IST Time)</h3>
                                        <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>Green = strong edge, Red = leak. Hover any cell for exact breakdown.</div>
                                    </div>
                                    <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                                        <div style={{ display: 'flex', background: 'var(--bg-color)', padding: '3px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                                            {[['session', 'Forex Sessions'], ['ist_block', 'IST Time Blocks']].map(([m, lbl]) => (
                                                <button key={m} type="button" onClick={() => setHeatmapMode(m)} style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: heatmapMode === m ? 'bold' : 'normal', background: heatmapMode === m ? 'var(--accent)' : 'transparent', color: heatmapMode === m ? '#0f172a' : 'var(--text-muted)' }}>
                                                    {lbl}
                                                </button>
                                            ))}
                                        </div>
                                        <div style={{ display: 'flex', background: 'var(--bg-color)', padding: '3px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                                            {[['pnl', 'Net $'], ['win_rate', 'Win %']].map(([m, lbl]) => (
                                                <button key={m} type="button" onClick={() => setHeatmapMetric(m)} style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: heatmapMetric === m ? 'bold' : 'normal', background: heatmapMetric === m ? 'var(--accent)' : 'transparent', color: heatmapMetric === m ? '#0f172a' : 'var(--text-muted)' }}>
                                                    {lbl}
                                                </button>
                                            ))}
                                        </div>
                                    </div>
                                </div>
                                <HeatmapGrid
                                    cells={heatmapMode === 'session' ? tm.session_heatmap : tm.ist_block_heatmap}
                                    columns={heatmapMode === 'session' ? SESSION_COLS : IST_BLOCK_COLS}
                                    metric={heatmapMetric}
                                />
                            </div>

                            {/* Symbols Table + Session Bar Chart */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Profit &amp; Pips by Symbol</h3>
                                    {stats.symbol_stats?.length > 0 ? (
                                        <div style={{ overflowX: 'auto' }}>
                                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
                                                <thead>
                                                    <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                                                        <th style={{ padding: '0.5rem 0.4rem' }}>Symbol</th>
                                                        <th style={{ padding: '0.5rem 0.4rem' }}>Trades</th>
                                                        <th style={{ padding: '0.5rem 0.4rem' }}>Win %</th>
                                                        <th style={{ padding: '0.5rem 0.4rem' }}>Pips</th>
                                                        <th style={{ padding: '0.5rem 0.4rem' }}>Avg R</th>
                                                        <th style={{ padding: '0.5rem 0.4rem', textAlign: 'right' }}>Net P&amp;L</th>
                                                    </tr>
                                                </thead>
                                                <tbody>
                                                    {stats.symbol_stats.map(row => (
                                                        <tr key={row.symbol} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                                            <td style={{ padding: '0.55rem 0.4rem', fontWeight: 'bold', color: 'var(--accent)' }}>{row.symbol}</td>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>{row.trades}</td>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>{row.win_rate}%</td>
                                                            <td style={{ padding: '0.55rem 0.4rem', color: row.total_pips >= 0 ? '#4ade80' : '#f87171' }}>
                                                                {row.total_pips > 0 ? '+' : ''}{row.total_pips}
                                                            </td>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>{row.avg_r !== null ? `${row.avg_r}R` : '—'}</td>
                                                            <td style={{ padding: '0.55rem 0.4rem', textAlign: 'right', fontWeight: 'bold', color: row.net_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                                                                {fmtSignedUsd(row.net_pnl)}
                                                            </td>
                                                        </tr>
                                                    ))}
                                                </tbody>
                                            </table>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)' }}>No symbol data yet.</p>}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Performance by Forex Session (DST-Aware)</h3>
                                    {tm.session_stats?.length > 0 ? (
                                        <div style={{ width: '100%', height: 260 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={tm.session_stats}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="session" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} tickFormatter={v => v.replace(/_/g, ' ')} />
                                                    <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <ReferenceLine y={0} stroke="var(--border-color)" />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `Win Rate: ${props.payload.win_rate}% (${props.payload.trades} trades)`]} />
                                                    <Bar dataKey="net_pnl" radius={[4, 4, 0, 0]}>
                                                        {tm.session_stats.map((entry, idx) => <Cell key={idx} fill={entry.net_pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)' }}>No session data yet.</p>}
                                </div>
                            </div>

                            {/* Period P&L Bars + Weekly Trade Volume vs Expectancy */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                                        <h3 style={{ margin: 0, color: 'var(--text-primary)' }}>Period P&amp;L ({periodMode === 'trade' ? 'Daily' : periodMode.toUpperCase()})</h3>
                                        <div style={{ display: 'flex', gap: '0.2rem', background: 'var(--bg-color)', padding: '3px', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                                            {periodBtn('daily', 'Day')}
                                            {periodBtn('weekly', 'Week')}
                                            {periodBtn('monthly', 'Month')}
                                        </div>
                                    </div>
                                    {(() => {
                                        const barData = tm.period_curves?.[periodMode === 'trade' ? 'daily' : periodMode] || [];
                                        return barData.length > 0 ? (
                                            <div style={{ width: '100%', height: 240 }}>
                                                <ResponsiveContainer>
                                                    <BarChart data={barData}>
                                                        <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                        <XAxis dataKey="label" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                        <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                        <ReferenceLine y={0} stroke="var(--border-color)" />
                                                        <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `${props.payload.trades} trade(s)`]} />
                                                        <Bar dataKey="period_pnl" radius={[4, 4, 0, 0]}>
                                                            {barData.map((entry, idx) => <Cell key={idx} fill={entry.period_pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                                                        </Bar>
                                                    </BarChart>
                                                </ResponsiveContainer>
                                            </div>
                                        ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No period data yet.</p>;
                                    })()}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Weekly Trade Volume vs. Expectancy</h3>
                                    {tm.weekly_volume?.length > 0 ? (
                                        <div style={{ width: '100%', height: 240 }}>
                                            <ResponsiveContainer>
                                                <ComposedChart data={tm.weekly_volume}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="week" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis yAxisId="left" allowDecimals={false} stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis yAxisId="right" orientation="right" stroke="var(--accent)" tick={{ fill: 'var(--accent)', fontSize: 11 }} />
                                                    <RechartsTooltip contentStyle={tooltipStyle} />
                                                    <Legend />
                                                    <Bar yAxisId="left" dataKey="trades" name="Trades" fill="rgba(148, 163, 184, 0.45)" radius={[4, 4, 0, 0]} />
                                                    <Line yAxisId="right" type="monotone" dataKey="expectancy" name="Expectancy ($)" stroke="var(--accent)" strokeWidth={2.5} />
                                                </ComposedChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No weekly volume yet.</p>}
                                </div>
                            </div>
                        </div>
                    )}

                    {/* ==================== TAB 5: BEHAVIOR & REVIEW ==================== */}
                    {activeTab === 'behavior' && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                            {/* In-Plan vs Out-of-Plan + Checklist Compliance */}
                            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                                <StatCard
                                    title="In-Plan Trades"
                                    value={fmtSignedUsd(bh.in_plan?.net_pnl || 0)}
                                    sub={`${bh.in_plan?.trades || 0} trades · Win: ${bh.in_plan?.win_rate || 0}% · Exp: ${fmtSignedUsd(bh.in_plan?.expectancy || 0)}`}
                                    color={(bh.in_plan?.net_pnl || 0) >= 0 ? '#22c55e' : '#ef4444'}
                                />
                                <StatCard
                                    title="Out-of-Plan Trades"
                                    value={fmtSignedUsd(bh.out_of_plan?.net_pnl || 0)}
                                    sub={`${bh.out_of_plan?.trades || 0} trades · Win: ${bh.out_of_plan?.win_rate || 0}% · Exp: ${fmtSignedUsd(bh.out_of_plan?.expectancy || 0)}`}
                                    color={(bh.out_of_plan?.net_pnl || 0) >= 0 ? '#eab308' : '#ef4444'}
                                />
                                <StatCard
                                    title="Checklist Compliance"
                                    value={bh.avg_checklist_compliance_pct !== null && bh.avg_checklist_compliance_pct !== undefined ? `${bh.avg_checklist_compliance_pct}%` : '—'}
                                    sub="Average required strategy rules passed"
                                    color="var(--accent)"
                                />
                            </div>

                            {bh.rule_stats?.length > 0 && (
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 0.25rem 0', color: 'var(--text-primary)' }}>CESTR Playbook Rule Edge</h3>
                                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                                        Compare Win % and Net P&amp;L when each playbook rule was Passed vs. Failed/Skipped on closed trades.
                                    </div>
                                    <div style={{ overflowX: 'auto' }}>
                                        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
                                            <thead>
                                                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                                                    <th style={{ padding: '0.5rem 0.4rem' }}>Pillar</th>
                                                    <th style={{ padding: '0.5rem 0.4rem' }}>Rule</th>
                                                    <th style={{ padding: '0.5rem 0.4rem' }}>Condition</th>
                                                    <th style={{ padding: '0.5rem 0.4rem' }}>When Passed</th>
                                                    <th style={{ padding: '0.5rem 0.4rem', textAlign: 'right' }}>Passed P&amp;L</th>
                                                    <th style={{ padding: '0.5rem 0.4rem' }}>When Failed</th>
                                                    <th style={{ padding: '0.5rem 0.4rem', textAlign: 'right' }}>Failed P&amp;L</th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {bh.rule_stats.map(row => {
                                                    const pm = getPillarMeta(row.rule_type);
                                                    return (
                                                        <tr key={row.rule_id} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>
                                                                <span style={{ padding: '0.15rem 0.45rem', borderRadius: '4px', fontSize: '0.7rem', fontWeight: 'bold', background: pm.bg, color: pm.text }}>
                                                                    {pm.code} · {pm.label}
                                                                </span>
                                                            </td>
                                                            <td style={{ padding: '0.55rem 0.4rem', fontWeight: 600, color: 'var(--text-primary)' }}>{row.label}</td>
                                                            <td style={{ padding: '0.55rem 0.4rem', color: 'var(--text-muted)' }}>{row.spec}</td>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>
                                                                {row.passed_trades > 0 ? `${row.passed_trades} (${row.passed_win_rate}%)` : '—'}
                                                            </td>
                                                            <td style={{ padding: '0.55rem 0.4rem', textAlign: 'right', fontWeight: 'bold', color: row.passed_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                                                                {row.passed_trades > 0 ? fmtSignedUsd(row.passed_pnl) : '—'}
                                                            </td>
                                                            <td style={{ padding: '0.55rem 0.4rem' }}>
                                                                {row.failed_trades > 0 ? `${row.failed_trades} (${row.failed_win_rate}%)` : '—'}
                                                            </td>
                                                            <td style={{ padding: '0.55rem 0.4rem', textAlign: 'right', fontWeight: 'bold', color: row.failed_pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                                                                {row.failed_trades > 0 ? fmtSignedUsd(row.failed_pnl) : '—'}
                                                            </td>
                                                        </tr>
                                                    );
                                                })}
                                            </tbody>
                                        </table>
                                    </div>
                                </div>
                            )}

                            {/* Trade-Count Decay + Execution Grades */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 0.25rem 0', color: 'var(--text-primary)' }}>Trade-Count Decay (IST Day Sequence)</h3>
                                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>Expectancy for your 1st, 2nd, 3rd, and 4th+ trade of the day.</div>
                                    {bh.trade_count_decay?.length > 0 ? (
                                        <div style={{ width: '100%', height: 230 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={bh.trade_count_decay}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="slot" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <ReferenceLine y={0} stroke="var(--border-color)" />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `Win: ${props.payload.win_rate}% (${props.payload.trades} trades)`]} />
                                                    <Bar dataKey="expectancy" radius={[4, 4, 0, 0]}>
                                                        {bh.trade_count_decay.map((entry, idx) => <Cell key={idx} fill={entry.expectancy >= 0 ? 'var(--accent)' : '#ef4444'} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No closed trades yet.</p>}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 0.25rem 0', color: 'var(--text-primary)' }}>P&amp;L by Execution Grade (A–F)</h3>
                                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>Populated from Post-Trade Analysis on each trade.</div>
                                    {bh.grade_stats?.length > 0 ? (
                                        <div style={{ width: '100%', height: 230 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={bh.grade_stats}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="name" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <ReferenceLine y={0} stroke="var(--border-color)" />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `Win: ${props.payload.win_rate}% (${props.payload.trades} trades)`]} />
                                                    <Bar dataKey="pnl" radius={[4, 4, 0, 0]}>
                                                        {bh.grade_stats.map((entry, idx) => <Cell key={idx} fill={entry.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center', marginTop: '3rem' }}>Grade trades in Post-Trade Analysis to populate.</p>}
                                </div>
                            </div>

                            {/* Post-Trade Reasons + Rule Violations per Week */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Post-Trade Reasons</h3>
                                    {bh.reason_stats?.length > 0 ? (
                                        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
                                            <thead>
                                                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                                                    <th style={{ padding: '0.45rem 0.35rem' }}>Reason</th>
                                                    <th style={{ padding: '0.45rem 0.35rem' }}>Trades</th>
                                                    <th style={{ padding: '0.45rem 0.35rem' }}>Win %</th>
                                                    <th style={{ padding: '0.45rem 0.35rem', textAlign: 'right' }}>Net P&amp;L</th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {bh.reason_stats.map(row => (
                                                    <tr key={row.name} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                                        <td style={{ padding: '0.5rem 0.35rem', color: 'var(--text-primary)' }}>{row.name}</td>
                                                        <td style={{ padding: '0.5rem 0.35rem' }}>{row.trades}</td>
                                                        <td style={{ padding: '0.5rem 0.35rem' }}>{row.win_rate}%</td>
                                                        <td style={{ padding: '0.5rem 0.35rem', textAlign: 'right', fontWeight: 'bold', color: row.pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                                                            {fmtSignedUsd(row.pnl)}
                                                        </td>
                                                    </tr>
                                                ))}
                                            </tbody>
                                        </table>
                                    ) : <p style={{ color: 'var(--text-muted)' }}>Log Post-Trade Analysis reasons on closed trades to uncover leaks.</p>}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Rule Violations per Week</h3>
                                    {bh.violations_per_week?.length > 0 ? (
                                        <div style={{ width: '100%', height: 220 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={bh.violations_per_week}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                                    <XAxis dataKey="week" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <YAxis allowDecimals={false} stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                                    <RechartsTooltip contentStyle={tooltipStyle} />
                                                    <Bar dataKey="violations" name="Violations" fill="#ef4444" radius={[4, 4, 0, 0]} />
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)' }}>No rule violations logged.</p>}
                                </div>
                            </div>

                            {/* Emotion & Setup Tag Charts */}
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>P&amp;L by Emotion</h3>
                                    {stats.emotion_stats?.length > 0 ? (
                                        <div style={{ width: '100%', height: 240 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={stats.emotion_stats} layout="vertical" margin={{ top: 0, right: 12, bottom: 0, left: 28 }}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" horizontal={false} />
                                                    <XAxis type="number" stroke="var(--text-muted)" />
                                                    <YAxis dataKey="name" type="category" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 12 }} />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `Win Rate: ${props.payload.win_rate}% (${props.payload.trades})`]} />
                                                    <Bar dataKey="pnl" radius={[0, 4, 4, 0]}>
                                                        {stats.emotion_stats.map((entry, idx) => <Cell key={idx} fill={entry.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No emotion data logged.</p>}
                                </div>

                                <div style={cardStyle}>
                                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>P&amp;L by Setup Tag</h3>
                                    {stats.tag_stats?.length > 0 ? (
                                        <div style={{ width: '100%', height: 240 }}>
                                            <ResponsiveContainer>
                                                <BarChart data={stats.tag_stats} layout="vertical" margin={{ top: 0, right: 12, bottom: 0, left: 20 }}>
                                                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" horizontal={false} />
                                                    <XAxis type="number" stroke="var(--text-muted)" />
                                                    <YAxis dataKey="name" type="category" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 12 }} />
                                                    <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [fmtSignedUsd(v), `Win Rate: ${props.payload.win_rate}% (${props.payload.trades})`]} />
                                                    <Bar dataKey="pnl" radius={[0, 4, 4, 0]}>
                                                        {stats.tag_stats.map((entry, idx) => <Cell key={idx} fill={entry.pnl >= 0 ? 'var(--accent)' : '#ef4444'} />)}
                                                    </Bar>
                                                </BarChart>
                                            </ResponsiveContainer>
                                        </div>
                                    ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No setup tags logged.</p>}
                                </div>
                            </div>
                        </div>
                    )}
                </>
            )}
        </div>
    );
}
