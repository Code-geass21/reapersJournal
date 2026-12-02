import React, { useState, useEffect } from 'react';
import api, { cachedGet, getCached } from '../utils/api';

const CATEGORY_COLORS = {
    Trade:      { bg: 'rgba(34, 211, 238, 0.14)', text: '#22d3ee' },
    Strategy:   { bg: 'rgba(168, 85, 247, 0.16)', text: '#c084fc' },
    Funding:    { bg: 'rgba(34, 197, 94, 0.16)',  text: '#4ade80' },
    Rule:       { bg: 'rgba(59, 130, 246, 0.16)', text: '#60a5fa' },
    Instrument: { bg: 'rgba(245, 158, 11, 0.16)', text: '#fbbf24' },
    Study:      { bg: 'rgba(14, 165, 233, 0.16)', text: '#38bdf8' },
    Account:    { bg: 'rgba(236, 72, 153, 0.16)', text: '#f472b6' },
    Export:     { bg: 'rgba(20, 184, 166, 0.16)', text: '#2dd4bf' },
    System:     { bg: 'rgba(148, 163, 184, 0.16)', text: '#94a3b8' },
};

const LEVEL_COLORS = {
    ERROR:   { bg: 'rgba(239, 68, 68, 0.16)',  text: '#ef4444' },
    WARNING: { bg: 'rgba(234, 179, 8, 0.16)',  text: '#eab308' },
    INFO:    { bg: 'rgba(34, 211, 238, 0.14)', text: 'var(--accent)' },
};

const formatISTTime = (iso) => {
    if (!iso) return '—';
    return new Date(iso).toLocaleString('en-IN', {
        timeZone: 'Asia/Kolkata',
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: true,
    });
};

export default function Logs() {
    const defaultLogsUrl = '/logs/?limit=200&view=friendly';
    const [logs, setLogs] = useState(() => getCached(defaultLogsUrl) || []);
    const [loading, setLoading] = useState(() => !getCached(defaultLogsUrl));
    const [error, setError] = useState('');

    // Filters & View Mode
    const [levelFilter, setLevelFilter] = useState('');
    const [entityFilter, setEntityFilter] = useState('');
    const [searchText, setSearchText] = useState('');
    const [devView, setDevView] = useState(false);
    const [expandedLog, setExpandedLog] = useState(null);
    const [showRawForRow, setShowRawForRow] = useState({});

    const fetchLogs = async () => {
        const params = new URLSearchParams({
            limit: '200',
            view: devView ? 'raw' : 'friendly',
        });
        if (levelFilter) params.append('level', levelFilter);
        if (entityFilter) params.append('entity_type', entityFilter);
        if (searchText.trim()) params.append('search', searchText.trim());

        const url = `/logs/?${params.toString()}`;
        const cached = getCached(url);
        if (cached) {
            setLogs(cached);
            setLoading(false);
        } else {
            setLoading(true);
        }

        try {
            const res = await cachedGet(url);
            setLogs(res.data);
            setError('');
        } catch (err) {
            setError('Failed to load activity logs.');
            console.error(err);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (!searchText.trim()) {
            fetchLogs();
            return;
        }
        const timer = setTimeout(fetchLogs, 200);
        return () => clearTimeout(timer);
    }, [levelFilter, entityFilter, searchText, devView]);

    const toggleExpand = (id) => {
        setExpandedLog(expandedLog === id ? null : id);
    };

    return (
        <div style={{ padding: '2rem', maxWidth: '1200px', margin: '0 auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
                <div>
                    <h2 style={{ margin: 0, color: 'var(--text-primary)' }}>
                        {devView ? 'System Audit Logs (Developer View)' : 'Activity History'}
                    </h2>
                    <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                        {devView
                            ? 'Showing unmerged raw API, worker, and Postgres trigger events.'
                            : 'Human-readable timeline of every trade, strategy, guardrail, and funding change. Click any row to see what changed.'}
                    </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <label style={{
                        display: 'flex', alignItems: 'center', gap: '0.45rem',
                        fontSize: '0.82rem', color: 'var(--text-secondary)',
                        background: 'var(--bg-panel)', padding: '0.45rem 0.75rem',
                        borderRadius: '4px', border: '1px solid var(--border-color)', cursor: 'pointer'
                    }}>
                        <input
                            type="checkbox"
                            checked={devView}
                            onChange={(e) => { setDevView(e.target.checked); setExpandedLog(null); }}
                        />
                        Developer View
                    </label>

                    <button
                        onClick={fetchLogs}
                        style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 1rem', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
                    >
                        ↻ Refresh
                    </button>
                </div>
            </div>

            {/* Filter Bar */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem', marginBottom: '1.5rem', background: 'var(--bg-panel)', padding: '1rem', borderRadius: '8px' }}>
                <div>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Search</label>
                    <input
                        type="text"
                        placeholder="Search pair, strategy, field..."
                        value={searchText}
                        onChange={(e) => setSearchText(e.target.value)}
                        style={{ width: '100%', padding: '0.5rem' }}
                    />
                </div>
                <div>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Category</label>
                    <select
                        value={entityFilter}
                        onChange={(e) => setEntityFilter(e.target.value)}
                        style={{ width: '100%', padding: '0.5rem' }}
                    >
                        <option value="">All Activity</option>
                        <option value="trade">Trades</option>
                        <option value="strategy">Strategies, Rules &amp; Guardrails</option>
                        <option value="funding">Deposits &amp; Withdrawals</option>
                        <option value="instrument">Currency Pairs</option>
                        <option value="study">Behaviour Studies</option>
                        <option value="export">Exports</option>
                        <option value="user">Account / Users</option>
                        <option value="system">System / Worker</option>
                    </select>
                </div>
                <div>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Severity</label>
                    <select
                        value={levelFilter}
                        onChange={(e) => setLevelFilter(e.target.value)}
                        style={{ width: '100%', padding: '0.5rem' }}
                    >
                        <option value="">All Severities</option>
                        <option value="INFO">Normal (Info)</option>
                        <option value="WARNING">Warnings</option>
                        <option value="ERROR">Errors</option>
                    </select>
                </div>
            </div>

            {error && <div style={{ color: '#ef4444', marginBottom: '1rem' }}>{error}</div>}

            {/* Activity Table */}
            <div style={{ background: 'var(--bg-panel)', borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--border-color)' }}>
                {loading ? (
                    <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>Loading activity...</div>
                ) : logs.length === 0 ? (
                    <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>No activity matches your filters.</div>
                ) : (
                    <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '0.875rem' }}>
                        <thead>
                            <tr style={{ background: 'var(--bg-color)', borderBottom: '1px solid var(--border-color)' }}>
                                <th style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontWeight: '600', whiteSpace: 'nowrap' }}>Time (IST)</th>
                                <th style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontWeight: '600' }}>Category</th>
                                <th style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontWeight: '600' }}>What Happened</th>
                                <th style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontWeight: '600' }}>Item</th>
                                {devView && <th style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontWeight: '600' }}>Source</th>}
                            </tr>
                        </thead>
                        <tbody>
                            {logs.map((log) => {
                                const catColors = CATEGORY_COLORS[log.category] || CATEGORY_COLORS.System;
                                const lvlColors = LEVEL_COLORS[(log.level || 'INFO').toUpperCase()] || LEVEL_COLORS.INFO;
                                const isExpanded = expandedLog === log.id;
                                const hasChanges = Array.isArray(log.changes) && log.changes.length > 0;
                                const showRaw = devView || Boolean(showRawForRow[log.id]);

                                return (
                                    <React.Fragment key={log.id}>
                                        <tr
                                            onClick={() => toggleExpand(log.id)}
                                            style={{
                                                borderBottom: '1px solid var(--border-color)',
                                                cursor: 'pointer',
                                                background: isExpanded ? 'rgba(148, 163, 184, 0.1)' : 'transparent',
                                            }}
                                        >
                                            <td style={{ padding: '0.9rem 1rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap', fontSize: '0.8rem' }}>
                                                {formatISTTime(log.ts)}
                                            </td>
                                            <td style={{ padding: '0.9rem 1rem', whiteSpace: 'nowrap' }}>
                                                <span style={{
                                                    background: catColors.bg, color: catColors.text,
                                                    padding: '0.2rem 0.55rem', borderRadius: '4px',
                                                    fontSize: '0.72rem', fontWeight: 'bold', textTransform: 'uppercase'
                                                }}>
                                                    {log.category || 'System'}
                                                </span>
                                                {log.level && log.level !== 'INFO' && (
                                                    <span style={{
                                                        marginLeft: '0.4rem',
                                                        background: lvlColors.bg, color: lvlColors.text,
                                                        padding: '0.2rem 0.45rem', borderRadius: '4px',
                                                        fontSize: '0.7rem', fontWeight: 'bold'
                                                    }}>
                                                        {log.level}
                                                    </span>
                                                )}
                                            </td>
                                            <td style={{ padding: '0.9rem 1rem' }}>
                                                <div style={{ color: 'var(--text-primary)', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                                                    <span>{devView ? log.action : (log.title || log.action)}</span>
                                                    {hasChanges && (
                                                        <span style={{ fontSize: '0.7rem', padding: '0.1rem 0.45rem', borderRadius: '999px', background: 'var(--bg-color)', color: 'var(--accent)', border: '1px solid var(--border-color)' }}>
                                                            {log.changes.length} {log.changes.length === 1 ? 'change' : 'changes'}
                                                        </span>
                                                    )}
                                                </div>
                                                {log.summary && (
                                                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                                                        {log.summary}
                                                    </div>
                                                )}
                                            </td>
                                            <td style={{ padding: '0.9rem 1rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                                                <div>{log.entity_label || '—'}</div>
                                                {log.actor && (
                                                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>by {log.actor}</div>
                                                )}
                                            </td>
                                            {devView && (
                                                <td style={{ padding: '0.9rem 1rem', color: 'var(--text-muted)', fontSize: '0.78rem' }}>
                                                    {log.source}
                                                </td>
                                            )}
                                        </tr>

                                        {isExpanded && (
                                            <tr style={{ borderBottom: '1px solid var(--border-color)', background: 'var(--bg-color)' }}>
                                                <td colSpan={devView ? 5 : 4} style={{ padding: '1.25rem 1.5rem' }}>
                                                    {/* Friendly Field-by-Field Diff Table */}
                                                    {hasChanges && (
                                                        <div style={{ marginBottom: '1rem' }}>
                                                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.8rem', color: 'var(--accent)', textTransform: 'uppercase' }}>
                                                                What Changed
                                                            </h4>
                                                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', background: 'var(--bg-panel)', borderRadius: '6px', overflow: 'hidden' }}>
                                                                <thead>
                                                                    <tr style={{ borderBottom: '1px solid var(--border-color)' }}>
                                                                        <th style={{ padding: '0.55rem 0.85rem', color: 'var(--text-muted)', width: '30%' }}>Field</th>
                                                                        <th style={{ padding: '0.55rem 0.85rem', color: 'var(--text-muted)', width: '35%' }}>Previous</th>
                                                                        <th style={{ padding: '0.55rem 0.85rem', color: 'var(--text-muted)', width: '35%' }}>Updated To</th>
                                                                    </tr>
                                                                </thead>
                                                                <tbody>
                                                                    {log.changes.map((ch, idx) => (
                                                                        <tr key={idx} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                                                            <td style={{ padding: '0.55rem 0.85rem', color: 'var(--text-primary)', fontWeight: '600' }}>{ch.field}</td>
                                                                            <td style={{ padding: '0.55rem 0.85rem', color: '#f87171' }}>{ch.before}</td>
                                                                            <td style={{ padding: '0.55rem 0.85rem', color: '#4ade80', fontWeight: '600' }}>{ch.after}</td>
                                                                        </tr>
                                                                    ))}
                                                                </tbody>
                                                            </table>
                                                        </div>
                                                    )}

                                                    {log.error_text && (
                                                        <div style={{ marginBottom: '1rem' }}>
                                                            <h4 style={{ margin: '0 0 0.5rem 0', color: '#ef4444', fontSize: '0.8rem', textTransform: 'uppercase' }}>Error Details</h4>
                                                            <pre style={{ margin: 0, padding: '0.9rem', background: 'rgba(239, 68, 68, 0.14)', color: '#fca5a5', borderRadius: '4px', overflowX: 'auto', fontSize: '0.78rem' }}>
                                                                {log.error_text}
                                                            </pre>
                                                        </div>
                                                    )}

                                                    {!hasChanges && !log.error_text && !showRaw && (
                                                        <div style={{ color: 'var(--text-muted)', fontSize: '0.82rem', marginBottom: '0.75rem' }}>
                                                            {log.summary || 'Action recorded with no field modifications.'}
                                                        </div>
                                                    )}

                                                    {/* Optional Raw Technical Details Toggle */}
                                                    {!devView && (log.before || log.after || log.request_id) && (
                                                        <button
                                                            type="button"
                                                            onClick={(e) => {
                                                                e.stopPropagation();
                                                                setShowRawForRow(prev => ({ ...prev, [log.id]: !prev[log.id] }));
                                                            }}
                                                            style={{ background: 'transparent', border: '1px solid var(--border-color)', color: 'var(--text-muted)', fontSize: '0.75rem', padding: '0.25rem 0.6rem', borderRadius: '4px', cursor: 'pointer' }}
                                                        >
                                                            {showRaw ? 'Hide Technical Details' : 'Show Technical Details (JSON)'}
                                                        </button>
                                                    )}

                                                    {showRaw && (
                                                        <div style={{ marginTop: '0.85rem' }}>
                                                            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.5rem' }}>
                                                                Action: <code>{log.action}</code> · Source: <code>{log.source}</code>
                                                                {log.request_id && <> · Request ID: <code>{log.request_id}</code></>}
                                                            </div>
                                                            <div style={{ display: 'flex', gap: '1.25rem', flexWrap: 'wrap' }}>
                                                                {log.before && (
                                                                    <div style={{ flex: '1 1 300px', minWidth: 0 }}>
                                                                        <h4 style={{ margin: '0 0 0.4rem 0', color: '#ef4444', fontSize: '0.78rem' }}>Before (Raw JSON)</h4>
                                                                        <pre style={{ margin: 0, padding: '0.85rem', background: 'var(--bg-panel)', borderRadius: '4px', color: 'var(--text-secondary)', overflowX: 'auto', fontSize: '0.75rem' }}>
                                                                            {JSON.stringify(log.before, null, 2)}
                                                                        </pre>
                                                                    </div>
                                                                )}
                                                                {log.after && (
                                                                    <div style={{ flex: '1 1 300px', minWidth: 0 }}>
                                                                        <h4 style={{ margin: '0 0 0.4rem 0', color: '#22c55e', fontSize: '0.78rem' }}>After (Raw JSON)</h4>
                                                                        <pre style={{ margin: 0, padding: '0.85rem', background: 'var(--bg-panel)', borderRadius: '4px', color: 'var(--text-secondary)', overflowX: 'auto', fontSize: '0.75rem' }}>
                                                                            {JSON.stringify(log.after, null, 2)}
                                                                        </pre>
                                                                    </div>
                                                                )}
                                                            </div>
                                                        </div>
                                                    )}
                                                </td>
                                            </tr>
                                        )}
                                    </React.Fragment>
                                );
                            })}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    );
}
