// frontend/src/pages/Dashboard.jsx

import { useState, useEffect } from 'react';
import api, { cachedGet, getCached } from '../utils/api';
import {
    LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, ResponsiveContainer,
    BarChart, Bar, Cell
} from 'recharts';
import NewsPanel from '../components/NewsPanel';
import StrategyPicker from '../components/StrategyPicker';
import { DateRangePicker } from '../components/DatePicker';

const buildPerfUrl = (strats, start, end) => {
    const params = new URLSearchParams();

    if (strats.length > 0) params.append('strategy_ids', strats.join(','));

    if (start) params.append('start_date', `${start}T00:00:00+05:30`);
    if (end) params.append('end_date', `${end}T23:59:59.999+05:30`);

    return '/dashboard/performance?' + params.toString();
};

export default function Dashboard() {
    const cachedPrefs = getCached('/settings/preferences');
    const initialStrats = cachedPrefs?.default_strategy_ids || [];
    const initialPerfUrl = buildPerfUrl(initialStrats, '', '');

    const [stats, setStats] = useState(() => getCached(initialPerfUrl));
    const [loadingStats, setLoadingStats] = useState(() => !getCached(initialPerfUrl));
    const [error, setError] = useState('');

    const [selectedStrats, setSelectedStrats] = useState(initialStrats);
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');
    const [isReady, setIsReady] = useState(Boolean(cachedPrefs));

    useEffect(() => {
        cachedGet('/settings/preferences')
            .then(res => {
                const defaults = res.data.default_strategy_ids || [];
                setSelectedStrats(prev => {
                    if (prev.length === defaults.length && prev.every((v, i) => v === defaults[i])) {
                        return prev;
                    }
                    return defaults;
                });
            })
            .catch(err => console.error("Failed to fetch defaults", err))
            .finally(() => setIsReady(true));
    }, []);

    useEffect(() => {
        if (!isReady) return;

        const fetchPerformance = async () => {
            const fullUrl = buildPerfUrl(selectedStrats, startDate, endDate);
            const cached = getCached(fullUrl);
            if (cached) {
                setStats(cached);
            } else {
                setLoadingStats(true);
            }

            try {
                const res = await cachedGet(fullUrl);
                setStats(res.data);
                setError('');
            } catch (err) {
                setError('Failed to load performance statistics.');
                console.error(err);
            } finally {
                setLoadingStats(false);
            }
        };

        fetchPerformance();
    }, [selectedStrats, startDate, endDate, isReady]);

    if (loadingStats && !stats) return <div style={{ padding: '2rem' }}>Loading Dashboard...</div>;
    if (error) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error}</div>;

    const StatCard = ({ title, value, prefix = '', suffix = '', isCurrency = false }) => {
        const isPositive = parseFloat(value) >= 0;
        const color = isCurrency ? (isPositive ? '#22c55e' : '#ef4444') : 'var(--text-primary)';
        return (
            <div style={{ background: 'var(--bg-panel)', padding: '1.5rem', borderRadius: '8px', flex: 1, minWidth: '150px' }}>
                <h3 style={{ margin: '0 0 0.5rem 0', fontSize: '0.875rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>{title}</h3>
                <div style={{ fontSize: '1.75rem', fontWeight: 'bold', color: color }}>{prefix}{value}{suffix}</div>
            </div>
        );
    };

    const CustomTooltip = ({ active, payload, label }) => {
        if (active && payload && payload.length) {
            const val = payload[0].value;
            return (
                <div style={{ background: 'var(--bg-color)', padding: '1rem', border: '1px solid var(--border-color)', borderRadius: '4px' }}>
                    <p style={{ color: 'var(--text-muted)', margin: '0 0 0.5rem 0' }}>{label}</p>
                    <p style={{ color: val >= 0 ? '#22c55e' : '#ef4444', margin: 0, fontWeight: 'bold' }}>
                        P&amp;L: {val > 0 ? '+' : ''}{val}
                    </p>
                </div>
            );
        }
        return null;
    };

    return (
        <div style={{ padding: '2rem', maxWidth: '1200px', margin: '0 auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem', flexWrap: 'wrap', gap: '1rem' }}>
                <h2 style={{ margin: 0, color: 'var(--text-primary)' }}>Performance Dashboard</h2>

                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.75rem',
                    background: 'var(--bg-panel)',
                    padding: '0.6rem 0.85rem',
                    borderRadius: '8px',
                    border: '1px solid var(--border-color)',
                    flexWrap: 'wrap'
                }}>
                    <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>Strategies:</span>
                    <StrategyPicker selectedIds={selectedStrats} onChange={setSelectedStrats} />

                    <div style={{ width: '1px', height: '24px', background: 'var(--border-color)', margin: '0 0.25rem' }} />

                    <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>Period:</span>
                    <DateRangePicker
                        startDate={startDate}
                        endDate={endDate}
                        onChange={({ startDate: s, endDate: e }) => { setStartDate(s); setEndDate(e); }}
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

            {stats && (
                <>
                    <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap', marginBottom: '3rem' }}>
                        <StatCard title="Net Funding" value={stats.net_funding} isCurrency={true} />
                        <StatCard title="Realized P&L" value={stats.total_pnl} prefix={stats.total_pnl > 0 ? '+' : ''} isCurrency={true} />
                        <StatCard title="Win Rate" value={stats.win_rate} suffix="%" />
                        <StatCard title="Profit Factor" value={stats.profit_factor !== null ? stats.profit_factor : '∞'} />
                        <StatCard title="Expectancy" value={stats.expectancy} prefix="$" />
                        <StatCard title="Max Drawdown" value={stats.max_drawdown} prefix="-$" />
                    </div>

                    <div style={{ display: 'flex', gap: '2rem', flexWrap: 'wrap', alignItems: 'stretch' }}>
                        <div style={{ background: 'var(--bg-panel)', padding: '2rem', borderRadius: '8px', minHeight: '400px', flex: 2, minWidth: '0' }}>
                            <h3 style={{ margin: '0 0 2rem 0', color: 'var(--text-primary)' }}>Cumulative Equity Curve</h3>
                            {stats.equity_curve?.length > 0 ? (
                                <div style={{ width: '100%', height: 350 }}>
                                    <ResponsiveContainer>
                                        <LineChart data={stats.equity_curve} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                            <XAxis dataKey="date" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)' }} tickFormatter={(tick) => tick.split(' ')[0]} />
                                            <YAxis stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)' }} />
                                            <RechartsTooltip content={<CustomTooltip />} />
                                            <Line type="monotone" dataKey="cumulative_pnl" stroke="var(--accent)" strokeWidth={3} dot={{ r: 4, fill: 'var(--accent)', strokeWidth: 0 }} activeDot={{ r: 6, fill: 'var(--text-primary)' }} />
                                        </LineChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : (
                                <p style={{ color: 'var(--text-muted)', textAlign: 'center', marginTop: '4rem' }}>No data to generate an equity curve for this period.</p>
                            )}
                        </div>
                        <NewsPanel />
                    </div>

                    <div style={{ display: 'flex', gap: '2rem', flexWrap: 'wrap', marginTop: '2rem' }}>
                        <div style={{ background: 'var(--bg-panel)', padding: '2rem', borderRadius: '8px', flex: 1, minWidth: '300px' }}>
                            <h3 style={{ margin: '0 0 1.5rem 0', color: 'var(--text-primary)' }}>P&amp;L by Emotion</h3>
                            {stats.emotion_stats?.length > 0 ? (
                                <div style={{ width: '100%', height: 250 }}>
                                    <ResponsiveContainer>
                                        <BarChart data={stats.emotion_stats} layout="vertical" margin={{ top: 0, right: 0, bottom: 0, left: 30 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" horizontal={false} />
                                            <XAxis type="number" stroke="var(--text-muted)" />
                                            <YAxis dataKey="name" type="category" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 12 }} />
                                            <RechartsTooltip contentStyle={{ background: 'var(--bg-color)', border: '1px solid var(--border-color)', borderRadius: '4px' }} itemStyle={{ color: 'var(--text-primary)', fontWeight: 'bold' }} formatter={(value, name, props) => [`$${value}`, `Win Rate: ${props.payload.win_rate}%`]} />
                                            <Bar dataKey="pnl" radius={[0, 4, 4, 0]}>
                                                {stats.emotion_stats.map((entry, idx) => <Cell key={`cell-${idx}`} fill={entry.pnl >= 0 ? '#22c55e' : '#ef4444'} />)}
                                            </Bar>
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No emotion data logged.</p>}
                        </div>

                        <div style={{ background: 'var(--bg-panel)', padding: '2rem', borderRadius: '8px', flex: 1, minWidth: '300px' }}>
                            <h3 style={{ margin: '0 0 1.5rem 0', color: 'var(--text-primary)' }}>P&amp;L by Setup Tag</h3>
                            {stats.tag_stats?.length > 0 ? (
                                <div style={{ width: '100%', height: 250 }}>
                                    <ResponsiveContainer>
                                        <BarChart data={stats.tag_stats} layout="vertical" margin={{ top: 0, right: 0, bottom: 0, left: 20 }}>
                                            <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" horizontal={false} />
                                            <XAxis type="number" stroke="var(--text-muted)" />
                                            <YAxis dataKey="name" type="category" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 12 }} />
                                            <RechartsTooltip contentStyle={{ background: 'var(--bg-color)', border: '1px solid var(--border-color)', borderRadius: '4px' }} itemStyle={{ color: 'var(--text-primary)', fontWeight: 'bold' }} formatter={(value, name, props) => [`$${value}`, `Win Rate: ${props.payload.win_rate}%`]} />
                                            <Bar dataKey="pnl" radius={[0, 4, 4, 0]}>
                                                {stats.tag_stats.map((entry, idx) => <Cell key={`cell-${idx}`} fill={entry.pnl >= 0 ? 'var(--accent)' : '#ef4444'} />)}
                                            </Bar>
                                        </BarChart>
                                    </ResponsiveContainer>
                                </div>
                            ) : <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>No setup tags logged.</p>}
                        </div>
                    </div>
                </>
            )}
        </div>
    );
}
