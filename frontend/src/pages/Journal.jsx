import { useState, useEffect } from 'react';
import api, { cachedGet, getCached } from '../utils/api';
import { Link } from 'react-router-dom';
import LivePriceBadge from '../components/LivePriceBadge';
import { useLivePrices } from '../hooks/useLivePrices';
import { SESSION_COLORS } from '../utils/sessions';
import { useConfirm } from '../components/ConfirmModal';

export default function Journal() {
    const confirm = useConfirm();
    const [trades, setTrades] = useState(() => getCached('/trades/') || []);
    const [strategies, setStrategies] = useState(() => getCached('/strategies/') || []);
    const [instruments, setInstruments] = useState(() => getCached('/instruments/?include_inactive=true') || []);
    const [loading, setLoading] = useState(() => !getCached('/trades/'));
    const [error, setError] = useState('');

    // Filters
    const [filterStrategy, setFilterStrategy] = useState('');
    const [filterStatus, setFilterStatus] = useState('');
    const [filterSession, setFilterSession] = useState('');

    // Bulk Import State
    const [showImport, setShowImport] = useState(false);
    const [importStrategyId, setImportStrategyId] = useState(() => {
        const cachedStrats = getCached('/strategies/') || [];
        const firstActive = cachedStrats.find(s => s.is_active);
        return firstActive ? String(firstActive.id) : '';
    });
    const [importFile, setImportFile] = useState(null);
    const [overrideGuardrails, setOverrideGuardrails] = useState(true);
    const [importing, setImporting] = useState(false);
    const [importResult, setImportResult] = useState(null);
    const [importError, setImportError] = useState('');
    const [refreshKey, setRefreshKey] = useState(0);

    const { liveData } = useLivePrices();

    // Fetch master data once
    useEffect(() => {
        const loadInitialData = async () => {
            try {
                const [stratRes, instRes] = await Promise.all([
                    cachedGet('/strategies/'),
                    cachedGet('/instruments/?include_inactive=true')
                ]);
                setStrategies(stratRes.data);
                setInstruments(instRes.data);
                const firstActive = stratRes.data.find(s => s.is_active);
                if (firstActive) setImportStrategyId(prev => prev || String(firstActive.id));
            } catch (err) {
                console.error("Failed to load core data", err);
            }
        };
        loadInitialData();
    }, []);

    // Fetch trades dynamically based on filters
    useEffect(() => {
        const fetchTrades = async () => {
            let url = '/trades/';
            const params = new URLSearchParams();
            if (filterStrategy) params.append('strategy_id', filterStrategy);
            if (filterStatus) params.append('status', filterStatus);
            if (filterSession) params.append('session', filterSession);
            if (params.toString()) url += `?${params.toString()}`;

            const cached = getCached(url);
            if (cached) {
                setTrades(cached);
            } else {
                setLoading(true);
            }

            try {
                const tradesRes = await cachedGet(url);
                setTrades(tradesRes.data);
                setError('');
            } catch (err) {
                setError('Failed to load journal data.');
            } finally {
                setLoading(false);
            }
        };
        fetchTrades();
    }, [filterStrategy, filterStatus, filterSession, refreshKey]);

    const handleDelete = async (tradeId) => {
        const ok = await confirm({
            title: 'Delete Trade',
            message: 'Delete this trade? This cannot be undone.',
            confirmLabel: 'Delete',
            danger: true,
        });
        if (!ok) return;
        try {
            await api.delete(`/trades/${tradeId}`);
            setTrades(trades.filter(t => t.id !== tradeId));
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to delete trade');
        }
    };

    const handleDownloadTemplate = async () => {
        if (!importStrategyId) return alert('Select a strategy first.');
        try {
            const res = await api.get('/trades/import-template', {
                params: { strategy_id: importStrategyId },
                responseType: 'blob'
            });
            let filename = `reapers_import_template_${importStrategyId}.xlsx`;
            const disp = res.headers['content-disposition'];
            if (disp) {
                const m = disp.match(/filename="?([^"]+)"?/i);
                if (m && m[1]) filename = m[1];
            }
            const url = window.URL.createObjectURL(new Blob([res.data]));
            const link = document.createElement('a');
            link.href = url;
            link.setAttribute('download', filename);
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to download Excel template');
        }
    };

    const handleBulkImport = async (e) => {
        e.preventDefault();
        if (!importStrategyId) return setImportError('Select a strategy first.');
        if (!importFile) return setImportError('Select a filled .xlsx file first.');

        setImporting(true);
        setImportError('');
        setImportResult(null);

        const formData = new FormData();
        formData.append('strategy_id', importStrategyId);
        formData.append('override_guardrails', overrideGuardrails ? 'true' : 'false');
        formData.append('file', importFile);

        try {
            const res = await api.post('/trades/import', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });
            setImportResult(res.data);
            setImportFile(null);
            setRefreshKey(k => k + 1);
        } catch (err) {
            setImportError(err.response?.data?.detail || 'Bulk import failed.');
        } finally {
            setImporting(false);
        }
    };

    return (
        <div style={{ padding: '2rem', maxWidth: '1000px', margin: '0 auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', gap: '0.75rem', flexWrap: 'wrap' }}>
                <h2 style={{ margin: 0 }}>Trading Journal</h2>
                <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
                    <button
                        type="button"
                        onClick={() => { setShowImport(s => !s); setImportError(''); setImportResult(null); }}
                        style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 1rem', border: 'none', fontWeight: 'bold', borderRadius: '4px', cursor: 'pointer' }}
                    >
                        {showImport ? 'Close Import' : '↑ Bulk Import (.xlsx)'}
                    </button>
                    <Link
                        to="/journal/new"
                        style={{ background: 'var(--accent)', color: 'var(--bg-color)', padding: '0.5rem 1rem', textDecoration: 'none', fontWeight: 'bold', borderRadius: '4px' }}
                    >
                        + New Trade
                    </Link>
                </div>
            </div>

            {showImport && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.25rem 1.5rem', borderRadius: '8px', marginBottom: '1.5rem', border: '1px solid var(--border-color)' }}>
                    <h3 style={{ margin: '0 0 0.5rem 0', color: 'var(--accent)' }}>Bulk Upload Historical Trades (.xlsx)</h3>
                    <p style={{ margin: '0 0 1rem 0', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                        Download the strategy-specific Excel template (pre-loaded with your active pairs and that strategy's checklist rules), fill your trades in IST time, and upload.
                    </p>

                    <form onSubmit={handleBulkImport} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                        <div style={{ display: 'flex', gap: '1rem', alignItems: 'flex-end', flexWrap: 'wrap' }}>
                            <div style={{ flex: '1 1 260px' }}>
                                <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>
                                    Target Strategy
                                </label>
                                <select
                                    value={importStrategyId}
                                    onChange={e => setImportStrategyId(e.target.value)}
                                    style={{ width: '100%', padding: '0.5rem' }}
                                    required
                                >
                                    <option value="">-- Select Strategy --</option>
                                    {strategies.filter(s => s.is_active).map(s => (
                                        <option key={s.id} value={s.id}>{s.name}</option>
                                    ))}
                                </select>
                            </div>

                            <button
                                type="button"
                                onClick={handleDownloadTemplate}
                                disabled={!importStrategyId}
                                style={{
                                    background: 'transparent',
                                    color: 'var(--accent)',
                                    border: '1px solid var(--accent)',
                                    padding: '0.5rem 1rem',
                                    borderRadius: '4px',
                                    fontWeight: 'bold',
                                    cursor: importStrategyId ? 'pointer' : 'not-allowed'
                                }}
                            >
                                ↓ Download Strategy Template (.xlsx)
                            </button>
                        </div>

                        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
                            <input
                                type="file"
                                accept=".xlsx"
                                onChange={e => setImportFile(e.target.files[0] || null)}
                                style={{ flex: '1 1 260px', padding: '0.45rem', background: 'var(--bg-color)', border: '1px solid var(--border-color)', borderRadius: '4px', color: 'var(--text-primary)' }}
                            />
                            <label style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.82rem', color: 'var(--text-secondary)', cursor: 'pointer' }}>
                                <input
                                    type="checkbox"
                                    checked={overrideGuardrails}
                                    onChange={e => setOverrideGuardrails(e.target.checked)}
                                />
                                Override daily limits &amp; risk hard-blocks (historical upload)
                            </label>
                        </div>

                        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
                            <button
                                type="submit"
                                disabled={importing || !importFile || !importStrategyId}
                                style={{
                                    background: 'var(--accent)',
                                    color: '#0f172a',
                                    padding: '0.55rem 1.25rem',
                                    border: 'none',
                                    borderRadius: '4px',
                                    fontWeight: 'bold',
                                    cursor: (importing || !importFile || !importStrategyId) ? 'not-allowed' : 'pointer',
                                    opacity: (importing || !importFile || !importStrategyId) ? 0.6 : 1
                                }}
                            >
                                {importing ? 'Importing Trades...' : 'Upload & Import Trades'}
                            </button>
                        </div>
                    </form>

                    {importResult && (
                        <div style={{ marginTop: '1rem', padding: '0.75rem 1rem', background: '#22c55e20', border: '1px solid #22c55e', borderRadius: '6px', color: '#86efac', fontSize: '0.85rem' }}>
                            Imported <strong>{importResult.imported_count}</strong> trade(s) ({importResult.closed_count} closed, {importResult.open_count} open).
                        </div>
                    )}

                    {importError && (
                        <pre style={{ marginTop: '1rem', padding: '0.75rem 1rem', background: '#ef444420', border: '1px solid #ef4444', borderRadius: '6px', color: '#fca5a5', fontSize: '0.8rem', whiteSpace: 'pre-wrap' }}>
                            {importError}
                        </pre>
                    )}
                </div>
            )}

            {/* Filter Bar */}
            <div style={{ display: 'flex', gap: '1rem', marginBottom: '2rem', background: 'var(--bg-panel)', padding: '1rem', borderRadius: '8px', flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: '180px' }}>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Strategy</label>
                    <select value={filterStrategy} onChange={e => setFilterStrategy(e.target.value)} style={{ width: '100%', padding: '0.5rem', background: 'var(--bg-color)', border: '1px solid var(--border-color)', color: 'var(--text-primary)', borderRadius: '4px' }}>
                        <option value="">All Strategies</option>
                        {strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </select>
                </div>
                <div style={{ flex: 1, minWidth: '180px' }}>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Status</label>
                    <select value={filterStatus} onChange={e => setFilterStatus(e.target.value)} style={{ width: '100%', padding: '0.5rem', background: 'var(--bg-color)', border: '1px solid var(--border-color)', color: 'var(--text-primary)', borderRadius: '4px' }}>
                        <option value="">All Statuses</option>
                        <option value="open">Open</option>
                        <option value="closed">Closed</option>
                        <option value="cancelled">Cancelled</option>
                    </select>
                </div>
                <div style={{ flex: 1, minWidth: '180px' }}>
                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.25rem', textTransform: 'uppercase' }}>Session</label>
                    <select value={filterSession} onChange={e => setFilterSession(e.target.value)} style={{ width: '100%', padding: '0.5rem', background: 'var(--bg-color)', border: '1px solid var(--border-color)', color: 'var(--text-primary)', borderRadius: '4px' }}>
                        <option value="">All Sessions</option>
                        <option value="Tokyo">Tokyo</option>
                        <option value="London">London</option>
                        <option value="London_NY_Overlap">London NY Overlap</option>
                        <option value="New_York">New York</option>
                        <option value="Sydney">Sydney</option>
                    </select>
                </div>
            </div>

            {error && <div style={{ color: '#ef4444', marginBottom: '1rem' }}>{error}</div>}

            {loading ? (
                <div style={{ color: 'var(--text-muted)' }}>Loading trades...</div>
            ) : trades.length === 0 ? (
                <p style={{ color: 'var(--text-muted)' }}>No trades match your filters.</p>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                    {trades.map(trade => {
                        const strat = strategies.find(s => s.id === trade.strategy_id);
                        const inst = instruments.find(i => i.id === trade.instrument_id);
                        const isLong = trade.direction === 'long';
                        const tradeLiveData = liveData[trade.id];

                        const exitedLots = (trade.executions || [])
                            .filter(ex => ex.execution_type === 'exit' || ex.execution_type === 'scale_out')
                            .reduce((sum, ex) => sum + Number(ex.size || 0), 0);
                        const openLots = trade.status === 'open'
                            ? Math.max(0, Number((Number(trade.size) - exitedLots).toFixed(2)))
                            : 0;
                        const hasPartialExit = trade.status === 'open' && exitedLots > 0;

                        return (
                            <div key={trade.id} style={{ background: 'var(--bg-panel)', padding: '1.25rem', borderRadius: '8px', borderLeft: `4px solid ${isLong ? '#22c55e' : '#ef4444'}` }}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '1rem' }}>
                                    <div>
                                        <h3 style={{ margin: '0 0 0.25rem 0', display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                                            <Link to={`/journal/${trade.id}`} style={{ color: 'var(--accent)', textDecoration: 'none' }}>
                                                {inst?.symbol || 'Unknown'} →
                                            </Link>
                                            <span style={{ fontSize: '0.75rem', padding: '0.2rem 0.5rem', borderRadius: '4px', background: isLong ? '#22c55e20' : '#ef444420', color: isLong ? '#22c55e' : '#ef4444', textTransform: 'uppercase' }}>
                                                {trade.direction}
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
                                            {trade.status === 'open' && (
                                                <LivePriceBadge liveData={tradeLiveData} isLong={isLong} />
                                            )}
                                        </h3>
                                        <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>{strat?.name || 'Unknown Strategy'} • Opened: {new Date(trade.opened_at).toLocaleString()}</div>
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
                                        <span style={{ fontSize: '0.875rem', padding: '0.2rem 0.5rem', borderRadius: '4px', background: trade.status === 'open' ? '#eab30820' : 'var(--border-color)', color: trade.status === 'open' ? '#eab308' : 'var(--text-primary)', textTransform: 'uppercase' }}>
                                            {trade.status}
                                        </span>
                                        <button onClick={() => handleDelete(trade.id)} style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.2rem', padding: 0 }} title="Delete Trade">
                                            ×
                                        </button>
                                    </div>
                                </div>
                                <div style={{ display: 'flex', gap: '2rem', fontSize: '0.875rem', flexWrap: 'wrap' }}>
                                    <div><span style={{ color: 'var(--text-muted)' }}>Entry:</span> {trade.entry_price}</div>
                                    <div>
                                        <span style={{ color: 'var(--text-muted)' }}>{hasPartialExit ? 'Open Size:' : 'Size:'}</span>{' '}
                                        {hasPartialExit ? `${openLots} / ${trade.size}` : trade.size}
                                    </div>
                                    {trade.stop_loss && <div><span style={{ color: 'var(--text-muted)' }}>SL:</span> {trade.stop_loss}</div>}
                                    {trade.take_profit && <div><span style={{ color: 'var(--text-muted)' }}>TP:</span> {trade.take_profit}</div>}
                                    {(hasPartialExit || trade.status === 'closed') && trade.pnl_realized !== null && trade.pnl_realized !== undefined && (
                                        <div>
                                            <span style={{ color: 'var(--text-muted)' }}>{hasPartialExit ? 'Partial Realized:' : 'Realized P&L:'}</span>{' '}
                                            <span style={{ fontWeight: 'bold', color: Number(trade.pnl_realized) >= 0 ? '#22c55e' : '#ef4444' }}>
                                                {Number(trade.pnl_realized) > 0 ? '+' : ''}${Number(trade.pnl_realized).toFixed(2)}
                                            </span>
                                        </div>
                                    )}
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
