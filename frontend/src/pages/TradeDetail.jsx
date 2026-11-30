import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import api from '../utils/api';
import LivePriceBadge from '../components/LivePriceBadge';
import { useLivePrices } from '../hooks/useLivePrices';
import { SESSION_COLORS } from '../utils/sessions';

const toISTDateTimeLocal = (input = new Date()) => {
    const dt = typeof input === 'string' ? new Date(input) : input;
    if (Number.isNaN(dt.getTime())) return '';
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Kolkata',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    }).formatToParts(dt);
    const get = (t) => parts.find(p => p.type === t)?.value || '00';
    const hh = get('hour') === '24' ? '00' : get('hour');
    return `${get('year')}-${get('month')}-${get('day')}T${hh}:${get('minute')}`;
};

const todayISTDate = () => toISTDateTimeLocal().slice(0, 10);

export default function TradeDetail() {
    const { id } = useParams();
    const [trade, setTrade] = useState(null);
    const [strategy, setStrategy] = useState(null);
    const [instrument, setInstrument] = useState(null);
    const [rules, setRules] = useState([]);
    const [attachments, setAttachments] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const { liveData } = useLivePrices(3);
    const tradeLiveData = liveData[id];

    // Execution / Closure State
    const [isClosing, setIsClosing] = useState(false);
    const [exitPrice, setExitPrice] = useState('');
    const [exitSize, setExitSize] = useState('');
    const [exitDateTime, setExitDateTime] = useState(toISTDateTimeLocal());
    const [exitSwap, setExitSwap] = useState('');
    const [exitNote, setExitNote] = useState('');

    // Overnight Swap Ledger State
    const [isAddingSwap, setIsAddingSwap] = useState(false);
    const [swapDate, setSwapDate] = useState(todayISTDate());
    const [swapAmount, setSwapAmount] = useState('');
    const [swapNote, setSwapNote] = useState('');

    const [isEditingNotes, setIsEditingNotes] = useState(false);
    const [notesText, setNotesText] = useState('');
    const [uploading, setUploading] = useState(false);

    const fetchData = async () => {
        try {
            const tradeRes = await api.get(`/trades/${id}`);
            const t = tradeRes.data;
            setTrade(t);
            setNotesText(t.notes || '');

            const [stratRes, instRes, rulesRes, attachRes] = await Promise.all([
                api.get(`/strategies/`),
                api.get(`/instruments/?include_inactive=true`),
                api.get(`/strategies/${t.strategy_id}/rules`),
                api.get(`/attachments/trade/${id}`)
            ]);

            setStrategy(stratRes.data.find(s => s.id === t.strategy_id));
            setInstrument(instRes.data.find(i => i.id === t.instrument_id));
            setRules(rulesRes.data);
            setAttachments(attachRes.data);

        } catch (err) {
            setError('Failed to load trade details.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchData();
    }, [id]);

    const handleExitExecution = async (e) => {
        e.preventDefault();
        try {
            const payload = {
                execution_type: 'exit',
                price: parseFloat(exitPrice),
                size: parseFloat(exitSize),
                note: exitNote || null,
            };
            if (exitDateTime) {
                payload.executed_at = `${exitDateTime}:00+05:30`;
            }
            if (exitSwap !== '' && !Number.isNaN(parseFloat(exitSwap))) {
                payload.swap_amount = parseFloat(exitSwap);
            }
            await api.post(`/trades/${id}/executions`, payload);
            setIsClosing(false);
            setExitPrice('');
            setExitSwap('');
            setExitNote('');
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to log execution');
        }
    };

    const handleAddSwap = async (e) => {
        e.preventDefault();
        try {
            await api.post(`/trades/${id}/swaps`, {
                date: swapDate,
                amount: parseFloat(swapAmount),
                note: swapNote || null,
            });
            setSwapAmount('');
            setSwapNote('');
            setIsAddingSwap(false);
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to add swap entry');
        }
    };

    const handleDeleteSwap = async (swapId) => {
        if (!window.confirm('Delete this swap entry?')) return;
        try {
            await api.delete(`/trades/${id}/swaps/${swapId}`);
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to delete swap entry');
        }
    };

    const handleSaveNotes = async () => {
        try {
            await api.put(`/trades/${id}`, { notes: notesText });
            setIsEditingNotes(false);
            fetchData();
        } catch (err) {
            alert('Failed to save notes');
        }
    };

    const handleFileUpload = async (e) => {
        const file = e.target.files[0];
        if (!file) return;

        setUploading(true);
        const formData = new FormData();
        formData.append('file', file);
        formData.append('owner_type', 'trade');
        formData.append('owner_id', id);

        try {
            await api.post('/attachments/', formData, { headers: { 'Content-Type': 'multipart/form-data' } });
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Upload failed');
        } finally {
            setUploading(false);
            e.target.value = '';
        }
    };

    const handleDeleteAttachment = async (attachmentId) => {
        if (!window.confirm("Delete this screenshot?")) return;
        try {
            await api.delete(`/attachments/${attachmentId}`);
            fetchData();
        } catch (err) {
            alert('Failed to delete attachment');
        }
    };

    if (loading) return <div style={{ padding: '2rem' }}>Loading trade...</div>;
    if (error) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error}</div>;
    if (!trade) return null;

    const isLong = trade.direction === 'long';
    const hasViolations = trade.rule_violations && Object.keys(trade.rule_violations).length > 0;

    const exitedSize = (trade.executions || [])
        .filter(ex => ex.execution_type === 'exit' || ex.execution_type === 'scale_out')
        .reduce((sum, ex) => sum + Number(ex.size || 0), 0);
    const remainingOpenSize = trade.status === 'open'
        ? Math.max(0, Number((Number(trade.size) - exitedSize).toFixed(2)))
        : 0;

    return (
        <div style={{ padding: '2rem', maxWidth: '800px', margin: '0 auto' }}>
            <Link to="/journal" style={{ color: 'var(--text-muted)', textDecoration: 'none', marginBottom: '2rem', display: 'inline-block' }}>
                ← Back to Journal
            </Link>

            {/* Header Section */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '2rem', padding: '1.5rem', background: 'var(--bg-panel)', borderRadius: '8px', borderLeft: `4px solid ${isLong ? '#22c55e' : '#ef4444'}` }}>
                <div>
                    <h2 style={{ margin: '0 0 0.5rem 0', display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
                        {instrument?.symbol}
                        <span style={{ fontSize: '0.875rem', padding: '0.2rem 0.5rem', borderRadius: '4px', background: isLong ? '#22c55e20' : '#ef444420', color: isLong ? '#22c55e' : '#ef4444', textTransform: 'uppercase' }}>
                            {trade.direction}
                        </span>
                        <span style={{ fontSize: '0.875rem', padding: '0.2rem 0.5rem', borderRadius: '4px', background: trade.status === 'open' ? '#eab30820' : 'var(--border-color)', color: trade.status === 'open' ? '#eab308' : 'var(--text-primary)', textTransform: 'uppercase' }}>
                            {trade.status}
                        </span>
                        {trade.forex_session && (
                            <span style={{
                                fontSize: '0.7rem', padding: '0.18rem 0.5rem', borderRadius: '4px', fontWeight: 'bold',
                                background: (SESSION_COLORS[trade.forex_session] || SESSION_COLORS.London).bg,
                                color: (SESSION_COLORS[trade.forex_session] || SESSION_COLORS.London).text,
                            }}>
                                {trade.forex_session.replace(/_/g, ' ')}
                            </span>
                        )}
                        {trade.status === 'open' && <LivePriceBadge liveData={tradeLiveData} isLong={isLong} />}
                    </h2>
                    <div style={{ color: 'var(--text-muted)' }}>{strategy?.name} • Opened: {new Date(trade.opened_at).toLocaleString()}</div>
                </div>

                <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>Realized P&amp;L</div>
                    <div style={{ fontSize: '1.5rem', fontWeight: 'bold', color: trade.pnl_realized >= 0 ? '#22c55e' : '#ef4444' }}>
                        {trade.pnl_realized > 0 ? '+' : ''}{trade.pnl_realized !== null ? trade.pnl_realized : '0.00'}
                    </div>
                    {trade.status === 'closed' ? (
                        trade.r_multiple !== null && trade.r_multiple !== undefined && (
                            <div style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>{trade.r_multiple} R</div>
                        )
                    ) : (
                        <Link to={`/journal/${trade.id}/edit`} style={{ display: 'inline-block', marginTop: '0.5rem', background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.4rem 0.75rem', textDecoration: 'none', borderRadius: '4px', fontSize: '0.75rem' }}>
                            Edit Setup
                        </Link>
                    )}
                </div>
            </div>

            {/* Core Metrics Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem', marginBottom: '2rem' }}>
                <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Entry Price</div>
                    <div style={{ fontSize: '1.125rem', color: 'var(--text-primary)' }}>{trade.entry_price}</div>
                </div>
                <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px', border: trade.status === 'open' ? '1px solid var(--accent)' : 'none' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                        {trade.status === 'open' ? 'Open Size (Lots)' : 'Total Size (Lots)'}
                    </div>
                    <div style={{ fontSize: '1.125rem', color: 'var(--text-primary)', fontWeight: 'bold' }}>
                        {trade.status === 'open' ? remainingOpenSize : trade.size}
                    </div>
                    {trade.status === 'open' && exitedSize > 0 && (
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                            Exited: {Number(exitedSize.toFixed(2))} / {trade.size} lots
                        </div>
                    )}
                </div>
                <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Stop Loss</div>
                    <div style={{ fontSize: '1.125rem', color: 'var(--text-primary)' }}>{trade.stop_loss || '—'}</div>
                </div>
                <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '8px' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Take Profit</div>
                    <div style={{ fontSize: '1.125rem', color: 'var(--text-primary)' }}>{trade.take_profit || '—'}</div>
                </div>
            </div>

            {hasViolations && (
                <div style={{ marginBottom: '2rem', padding: '1.5rem', background: '#451a1a', borderRadius: '8px', borderLeft: '4px solid #ef4444' }}>
                    <h3 style={{ margin: '0 0 1rem 0', color: '#fca5a5', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>⚠️ Strategy Rule Violations</h3>
                    <ul style={{ margin: 0, paddingLeft: '1.5rem', color: 'var(--text-primary)', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                        {Object.entries(trade.rule_violations).map(([key, message]) => <li key={key}>{message}</li>)}
                    </ul>
                </div>
            )}

            {/* Trade Closure / Scaling Action */}
            {trade.status === 'open' && (
                <div style={{ marginBottom: '2rem', padding: '1.5rem', background: 'var(--bg-panel)', border: '1px solid var(--border-color)', borderRadius: '8px' }}>
                    {!isClosing ? (
                        <button
                            onClick={() => {
                                setIsClosing(true);
                                setExitSize(String(remainingOpenSize));
                                setExitDateTime(toISTDateTimeLocal());
                                setExitSwap('');
                            }}
                            style={{ background: '#eab308', color: '#0f172a', padding: '0.75rem 1.5rem', border: 'none', fontWeight: 'bold', cursor: 'pointer', borderRadius: '4px' }}
                        >
                            Log Exit / Scale Out
                        </button>
                    ) : (
                        <form onSubmit={handleExitExecution} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '1rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.8rem', marginBottom: '0.35rem', color: 'var(--text-muted)' }}>Exit Price</label>
                                    <input type="number" step="any" value={exitPrice} onChange={e => setExitPrice(e.target.value)} required style={{ width: '100%', padding: '0.6rem', color: 'var(--text-primary)' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.8rem', marginBottom: '0.35rem', color: 'var(--text-muted)' }}>Size to Close (Max {remainingOpenSize})</label>
                                    <input type="number" step="0.01" min="0.01" max={remainingOpenSize} value={exitSize} onChange={e => setExitSize(e.target.value)} required style={{ width: '100%', padding: '0.6rem', color: 'var(--text-primary)' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.8rem', marginBottom: '0.35rem', color: 'var(--text-muted)' }}>Closed / Executed At (IST)</label>
                                    <input type="datetime-local" value={exitDateTime} onChange={e => setExitDateTime(e.target.value)} required style={{ width: '100%', padding: '0.6rem', color: 'var(--text-primary)' }} />
                                </div>
                                <div>
                                    <label title="Optional rollover swap to add on exit (- fee, + credit)" style={{ display: 'block', fontSize: '0.8rem', marginBottom: '0.35rem', color: 'var(--text-muted)' }}>Add Swap ($, optional)</label>
                                    <input type="number" step="0.01" value={exitSwap} onChange={e => setExitSwap(e.target.value)} placeholder="e.g. -1.20 or +0.50" style={{ width: '100%', padding: '0.6rem', color: 'var(--text-primary)' }} />
                                </div>
                            </div>

                            <div style={{ display: 'flex', gap: '1rem', alignItems: 'flex-end', flexWrap: 'wrap' }}>
                                <div style={{ flex: 1, minWidth: '220px' }}>
                                    <label style={{ display: 'block', fontSize: '0.8rem', marginBottom: '0.35rem', color: 'var(--text-muted)' }}>Note (Optional)</label>
                                    <input type="text" value={exitNote} onChange={e => setExitNote(e.target.value)} placeholder="e.g. Scaled out at resistance / closed at TP" style={{ width: '100%', padding: '0.6rem', color: 'var(--text-primary)' }} />
                                </div>
                                <button type="submit" style={{ background: '#22c55e', color: '#0f172a', padding: '0.65rem 1.4rem', border: 'none', fontWeight: 'bold', cursor: 'pointer', borderRadius: '4px' }}>
                                    Execute Exit
                                </button>
                                <button type="button" onClick={() => setIsClosing(false)} style={{ background: 'transparent', color: 'var(--text-secondary)', padding: '0.65rem 1rem', border: '1px solid var(--border-color)', borderRadius: '4px', cursor: 'pointer' }}>
                                    Cancel
                                </button>
                            </div>
                        </form>
                    )}
                </div>
            )}

            {/* Execution History */}
            {trade.executions && trade.executions.length > 0 && (
                <div style={{ marginBottom: '2rem', background: 'var(--bg-panel)', borderRadius: '8px', overflow: 'hidden' }}>
                    <h3 style={{ margin: 0, padding: '1.25rem 1.5rem', borderBottom: '1px solid var(--border-color)', color: 'var(--text-primary)' }}>Execution History</h3>
                    <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '0.875rem' }}>
                        <thead>
                            <tr style={{ background: 'var(--bg-color)' }}>
                                <th style={{ padding: '1rem 1.5rem', color: 'var(--text-muted)' }}>Time</th>
                                <th style={{ padding: '1rem', color: 'var(--text-muted)' }}>Type</th>
                                <th style={{ padding: '1rem', color: 'var(--text-muted)' }}>Price</th>
                                <th style={{ padding: '1rem', color: 'var(--text-muted)' }}>Lots</th>
                                <th style={{ padding: '1rem 1.5rem', color: 'var(--text-muted)' }}>Note</th>
                            </tr>
                        </thead>
                        <tbody>
                            {trade.executions.map(ex => (
                                <tr key={ex.id} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                    <td style={{ padding: '1rem 1.5rem', color: 'var(--text-secondary)' }}>{new Date(ex.executed_at).toLocaleString()}</td>
                                    <td style={{ padding: '1rem' }}>
                                        <span style={{ padding: '0.2rem 0.5rem', borderRadius: '4px', background: ex.execution_type === 'entry' ? '#3b82f620' : '#eab30820', color: ex.execution_type === 'entry' ? '#3b82f6' : '#eab308', textTransform: 'uppercase', fontSize: '0.75rem', fontWeight: 'bold' }}>
                                            {ex.execution_type}
                                        </span>
                                    </td>
                                    <td style={{ padding: '1rem', color: 'var(--text-primary)', fontWeight: 'bold' }}>{ex.price}</td>
                                    <td style={{ padding: '1rem', color: 'var(--text-primary)' }}>{ex.size}</td>
                                    <td style={{ padding: '1rem 1.5rem', color: 'var(--text-muted)' }}>{ex.note || '—'}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            {/* Costs & Overnight Swap Ledger */}
            <div style={{ marginBottom: '2rem', background: 'var(--bg-panel)', borderRadius: '8px', padding: '1.25rem 1.5rem', border: '1px solid var(--border-color)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
                    <h3 style={{ margin: 0, color: 'var(--text-primary)' }}>Trading Costs &amp; Overnight Swap</h3>
                    {trade.status !== 'cancelled' && (
                        <button
                            type="button"
                            onClick={() => { setIsAddingSwap(v => !v); setSwapDate(todayISTDate()); }}
                            style={{ background: 'var(--border-color)', color: 'var(--text-primary)', border: 'none', padding: '0.4rem 0.9rem', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold', fontSize: '0.82rem' }}
                        >
                            {isAddingSwap ? 'Cancel' : '+ Add Swap'}
                        </button>
                    )}
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.75rem', marginBottom: '1rem' }}>
                    <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Commission</div>
                        <div style={{ fontWeight: 'bold', color: Number(trade.commission || 0) > 0 ? '#ef4444' : 'var(--text-primary)' }}>
                            ${Number(trade.commission || 0).toFixed(2)}
                        </div>
                    </div>
                    <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                            Spread {trade.deduct_spread ? '(Deducted)' : '(Tracked Only)'}
                        </div>
                        <div style={{ fontWeight: 'bold', color: 'var(--text-primary)' }}>
                            {trade.spread_value !== null && trade.spread_value !== undefined
                                ? (trade.spread_unit === 'pips'
                                    ? `${Number(trade.spread_value)} pips ($${Number(trade.spread_usd || 0).toFixed(2)})`
                                    : `$${Number(trade.spread_usd || 0).toFixed(2)}`)
                                : '—'}
                        </div>
                    </div>
                    <div style={{ background: 'var(--bg-color)', padding: '0.75rem', borderRadius: '6px' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Total Swap (Net)</div>
                        <div style={{ fontWeight: 'bold', color: Number(trade.swap || 0) > 0 ? '#22c55e' : (Number(trade.swap || 0) < 0 ? '#ef4444' : 'var(--text-primary)') }}>
                            {Number(trade.swap || 0) > 0 ? '+' : ''}${Number(trade.swap || 0).toFixed(2)}
                        </div>
                    </div>
                </div>

                {isAddingSwap && (
                    <form onSubmit={handleAddSwap} style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', alignItems: 'flex-end', padding: '0.9rem', background: 'var(--bg-color)', borderRadius: '6px', marginBottom: '1rem' }}>
                        <div style={{ flex: '0 1 160px' }}>
                            <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Rollover Date (IST)</label>
                            <input type="date" value={swapDate} onChange={e => setSwapDate(e.target.value)} required style={{ width: '100%', padding: '0.45rem' }} />
                        </div>
                        <div style={{ flex: '0 1 170px' }}>
                            <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Swap ($: - fee / + credit)</label>
                            <input type="number" step="0.01" value={swapAmount} onChange={e => setSwapAmount(e.target.value)} placeholder="-1.25 or +0.50" required style={{ width: '100%', padding: '0.45rem' }} />
                        </div>
                        <div style={{ flex: '1 1 180px' }}>
                            <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Note (Optional)</label>
                            <input type="text" value={swapNote} onChange={e => setSwapNote(e.target.value)} placeholder="e.g. Wed 3x swap" style={{ width: '100%', padding: '0.45rem' }} />
                        </div>
                        <button type="submit" style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', padding: '0.5rem 1rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}>
                            Save Swap
                        </button>
                    </form>
                )}

                {(trade.swap_entries || []).length > 0 && (
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem', textAlign: 'left' }}>
                        <thead>
                            <tr style={{ background: 'var(--bg-color)' }}>
                                <th style={{ padding: '0.6rem 0.8rem', color: 'var(--text-muted)' }}>Date (IST)</th>
                                <th style={{ padding: '0.6rem 0.8rem', color: 'var(--text-muted)' }}>Amount (USD)</th>
                                <th style={{ padding: '0.6rem 0.8rem', color: 'var(--text-muted)' }}>Note</th>
                                <th style={{ padding: '0.6rem 0.8rem', color: 'var(--text-muted)', textAlign: 'right' }}></th>
                            </tr>
                        </thead>
                        <tbody>
                            {trade.swap_entries.map(sw => (
                                <tr key={sw.id} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                    <td style={{ padding: '0.6rem 0.8rem', color: 'var(--text-secondary)' }}>{sw.date}</td>
                                    <td style={{ padding: '0.6rem 0.8rem', fontWeight: 'bold', color: sw.amount >= 0 ? '#22c55e' : '#ef4444' }}>
                                        {sw.amount > 0 ? '+' : ''}${Number(sw.amount).toFixed(2)}
                                    </td>
                                    <td style={{ padding: '0.6rem 0.8rem', color: 'var(--text-muted)' }}>{sw.note || '—'}</td>
                                    <td style={{ padding: '0.6rem 0.8rem', textAlign: 'right' }}>
                                        <button
                                            type="button"
                                            onClick={() => handleDeleteSwap(sw.id)}
                                            title="Delete swap entry"
                                            style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1rem' }}
                                        >
                                            ×
                                        </button>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )}
            </div>

            {/* Checklist */}
            <div style={{ marginBottom: '2rem' }}>
                <h3 style={{ margin: '0 0 1rem 0' }}>Strategy Checklist</h3>
                {rules.length === 0 ? (
                    <p style={{ color: 'var(--text-muted)' }}>No rules defined for this strategy.</p>
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                        {rules.map(rule => {
                            const check = trade.condition_checks.find(c => c.rule_id === rule.id);
                            return (
                                <div key={rule.id} style={{ display: 'flex', alignItems: 'center', gap: '1rem', padding: '1rem', background: 'var(--bg-panel)', borderRadius: '4px' }}>
                                    <div style={{ width: '24px', height: '24px', borderRadius: '4px', background: check ? (check.passed ? '#22c55e' : '#ef4444') : 'var(--border-color)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'white', fontSize: '0.8rem' }}>
                                        {check ? (check.passed ? '✓' : '✗') : '?'}
                                    </div>
                                    <div style={{ flex: 1 }}>
                                        <div style={{ color: 'var(--text-primary)' }}>{rule.label}</div>
                                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>{rule.rule_type} {rule.is_required ? '(Required)' : ''}</div>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}
            </div>

            {/* Notes Section */}
            <div style={{ marginBottom: '2rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                    <h3 style={{ margin: 0 }}>Trade Notes</h3>
                    {!isEditingNotes && (
                        <button onClick={() => setIsEditingNotes(true)} style={{ background: 'transparent', color: 'var(--accent)', border: '1px solid var(--accent)', padding: '0.25rem 0.75rem', borderRadius: '4px', cursor: 'pointer' }}>
                            Edit
                        </button>
                    )}
                </div>
                {isEditingNotes ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                        <textarea value={notesText} onChange={e => setNotesText(e.target.value)} style={{ width: '100%', minHeight: '150px', padding: '1rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px' }} />
                        <div style={{ display: 'flex', gap: '1rem' }}>
                            <button onClick={handleSaveNotes} style={{ background: 'var(--accent)', color: 'var(--bg-color)', padding: '0.5rem 1.5rem', border: 'none', fontWeight: 'bold', cursor: 'pointer', borderRadius: '4px' }}>Save Notes</button>
                            <button onClick={() => { setIsEditingNotes(false); setNotesText(trade.notes || ''); }} style={{ background: 'transparent', color: 'var(--text-muted)', border: 'none', cursor: 'pointer' }}>Cancel</button>
                        </div>
                    </div>
                ) : (
                    <div style={{ padding: '1.5rem', background: 'var(--bg-panel)', borderRadius: '8px', minHeight: '100px', whiteSpace: 'pre-wrap', color: trade.notes ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                        {trade.notes || "No notes recorded for this trade."}
                    </div>
                )}
            </div>

            {/* Screenshots Section */}
            <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                    <h3 style={{ margin: 0 }}>Screenshots</h3>
                    <div>
                        <label style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 1rem', border: 'none', cursor: 'pointer', borderRadius: '4px', display: 'inline-block' }}>
                            {uploading ? 'Uploading...' : '+ Add Image'}
                            <input type="file" accept="image/*" onChange={handleFileUpload} style={{ display: 'none' }} disabled={uploading} />
                        </label>
                    </div>
                </div>
                {attachments.length === 0 ? (
                    <p style={{ color: 'var(--text-muted)' }}>No screenshots attached.</p>
                ) : (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '1rem' }}>
                        {attachments.map(att => <AuthImage key={att.id} attachmentId={att.id} onDelete={() => handleDeleteAttachment(att.id)} />)}
                    </div>
                )}
            </div>
        </div>
    );
}

function AuthImage({ attachmentId, onDelete }) {
    const [imgSrc, setImgSrc] = useState(null);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        const fetchImage = async () => {
            try {
                const response = await api.get(`/attachments/${attachmentId}/file`, { responseType: 'blob' });
                const url = URL.createObjectURL(response.data);
                setImgSrc(url);
            } catch (error) {
                console.error("Failed to load image", error);
            } finally {
                setLoading(false);
            }
        };
        fetchImage();
        return () => { if (imgSrc) URL.revokeObjectURL(imgSrc); };
    }, [attachmentId]);

    if (loading) return <div style={{ background: 'var(--border-color)', padding: '2rem', textAlign: 'center', borderRadius: '8px' }}>Loading...</div>;
    if (!imgSrc) return <div style={{ background: 'var(--border-color)', padding: '2rem', textAlign: 'center', borderRadius: '8px', color: '#ef4444' }}>Error</div>;

    return (
        <div style={{ position: 'relative', background: 'var(--bg-panel)', padding: '0.5rem', borderRadius: '8px' }}>
            <img src={imgSrc} alt="Trade setup" style={{ width: '100%', height: 'auto', borderRadius: '4px', display: 'block', cursor: 'pointer' }} onClick={() => window.open(imgSrc, '_blank')} />
            <button onClick={onDelete} style={{ position: 'absolute', top: '10px', right: '10px', background: 'rgba(0,0,0,0.7)', color: '#ef4444', border: 'none', borderRadius: '50%', width: '28px', height: '28px', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>×</button>
        </div>
    );
}
