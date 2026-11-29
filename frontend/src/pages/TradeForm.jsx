import React, { useState, useEffect } from 'react';
import { useNavigate, useParams, Link } from 'react-router-dom';
import api from '../utils/api';
import ConditionChecklist from '../components/ConditionChecklist';
import MarketPicker from '../components/MarketPicker';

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

export default function TradeForm() {
    const navigate = useNavigate();
    const { id } = useParams();
    const [strategies, setStrategies] = useState([]);
    const [instruments, setInstruments] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [conditionChecks, setConditionChecks] = useState([]);

    const [trade, setTrade] = useState({
        strategy_id: '',
        instrument_id: '',
        market: 'FOREX',
        direction: 'long',
        opened_at: toISTDateTimeLocal(),
        entry_price: '',
        size: '',
        stop_loss: '',
        take_profit: '',
        notes: '',
        tags: '',
        emotion: ''
    });

    const [riskPreview, setRiskPreview] = useState(null);

    useEffect(() => {
        if (!trade.strategy_id) {
            setRiskPreview(null);
            return;
        }
        const timer = setTimeout(async () => {
            try {
                const params = new URLSearchParams();
                if (trade.instrument_id) params.append('instrument_id', trade.instrument_id);
                if (trade.direction) params.append('direction', trade.direction);
                if (trade.entry_price) params.append('entry_price', trade.entry_price);
                if (trade.stop_loss) params.append('stop_loss', trade.stop_loss);
                if (trade.take_profit) params.append('take_profit', trade.take_profit);
                if (trade.size) params.append('size', trade.size);
                if (id) params.append('exclude_trade_id', id);

                const res = await api.get(`/strategies/${trade.strategy_id}/risk-status?${params.toString()}`);
                setRiskPreview(res.data);
            } catch {
                setRiskPreview(null);
            }
        }, 250);
        return () => clearTimeout(timer);
    }, [trade.strategy_id, trade.instrument_id, trade.direction, trade.entry_price, trade.stop_loss, trade.take_profit, trade.size, id]);

    useEffect(() => {
        const fetchData = async () => {
            try {
                const [stratRes, instRes] = await Promise.all([
                    api.get('/strategies/'),
                    api.get('/instruments/?include_inactive=true')
                ]);
                setStrategies(stratRes.data);
                setInstruments(instRes.data);

                if (id) {
                    const tradeRes = await api.get(`/trades/${id}`);
                    const t = tradeRes.data;

                    // Look up the market based on the instrument_id
                    const inst = instRes.data.find(i => i.id === t.instrument_id);
                    const marketCode = inst ? inst.market_code : 'FOREX';

                    setTrade({
                        ...t,
                        market: marketCode,
                        opened_at: t.opened_at ? toISTDateTimeLocal(t.opened_at) : toISTDateTimeLocal(),
                        tags: t.tags ? t.tags.join(', ') : '',
                        stop_loss: t.stop_loss || '',
                        take_profit: t.take_profit || '',
                        notes: t.notes || '',
                        emotion: t.emotion || ''
                    });
                    setConditionChecks(t.condition_checks || []);
                } else {
                    const activeStrats = stratRes.data.filter(s => s.is_active);
                    const activeForexInsts = instRes.data.filter(i => i.is_active && i.market_code === 'FOREX');
                    setTrade(prev => ({
                        ...prev,
                        strategy_id: activeStrats.length > 0 ? activeStrats[0].id : '',
                        instrument_id: activeForexInsts.length > 0 ? activeForexInsts[0].id : ''
                    }));
                }
            } catch (err) {
                setError('Failed to load form data.');
            } finally {
                setLoading(false);
            }
        };
        fetchData();
    }, [id]);

    const handleSubmit = async (e) => {
        e.preventDefault();
        try {
            const payload = {
                strategy_id: parseInt(trade.strategy_id),
                instrument_id: parseInt(trade.instrument_id),
                direction: trade.direction,
                entry_price: parseFloat(trade.entry_price),
                size: parseFloat(trade.size),
                stop_loss: trade.stop_loss ? parseFloat(trade.stop_loss) : null,
                take_profit: trade.take_profit ? parseFloat(trade.take_profit) : null,
                notes: trade.notes || null,
                tags: trade.tags ? trade.tags.split(',').map(t => t.trim()).filter(Boolean) : [],
                emotion: trade.emotion || null,
            };

            if (trade.opened_at && trade.status !== 'closed') {
                payload.opened_at = `${trade.opened_at}:00+05:30`;
            }

            if (id) {
                await api.put(`/trades/${id}`, payload);
            } else {
                payload.condition_checks = conditionChecks;
                await api.post('/trades/', payload);
            }
            navigate('/journal');
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to save trade');
        }
    };

    if (loading) return <div style={{ padding: '2rem' }}>Loading...</div>;
    if (error) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error}</div>;

    const filteredInstruments = instruments.filter(
        i => i.market_code === trade.market && (i.is_active || (id && i.id === parseInt(trade.instrument_id)))
    );

    const isSubmitDisabled = filteredInstruments.length === 0 || (!id && Boolean(riskPreview?.proposed?.is_blocked));

    return (
        <div style={{ padding: '2rem', maxWidth: '800px', margin: '0 auto' }}>
            <h2 style={{ marginBottom: '2rem' }}>{id ? 'Edit Trade' : 'Log New Trade'}</h2>

            <form onSubmit={handleSubmit} style={{ background: 'var(--bg-panel)', padding: '2rem', borderRadius: '8px', display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                <div style={{ display: 'flex', gap: '1rem' }}>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Market</label>
                        <MarketPicker value={trade.market} onChange={val => setTrade({ ...trade, market: val })} />
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Instrument</label>
                        {filteredInstruments.length === 0 ? (
                            <div style={{ padding: '0.5rem', background: 'var(--bg-color)', border: '1px solid #ef4444', borderRadius: '4px', fontSize: '0.8rem', color: '#fca5a5' }}>
                                No pairs added. <Link to="/settings" style={{ color: 'var(--accent)' }}>Add in Settings →</Link>
                            </div>
                        ) : (
                            <select
                                value={trade.instrument_id}
                                onChange={e => setTrade({ ...trade, instrument_id: e.target.value })}
                                style={{ width: '100%', padding: '0.5rem' }}
                                required
                            >
                                {filteredInstruments.map(i => (
                                    <option key={i.id} value={i.id}>
                                        {i.symbol}{!i.is_active ? ' (Archived)' : ''}
                                    </option>
                                ))}
                            </select>
                        )}
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Strategy</label>
                        <select
                            value={trade.strategy_id}
                            onChange={e => setTrade({ ...trade, strategy_id: e.target.value })}
                            style={{ width: '100%', padding: '0.5rem' }}
                            required
                        >
                            {strategies.filter(s => s.is_active).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                        </select>
                    </div>
                </div>

                <div style={{ display: 'flex', gap: '1rem' }}>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Direction</label>
                        <select
                            value={trade.direction}
                            onChange={e => setTrade({ ...trade, direction: e.target.value })}
                            style={{ width: '100%', padding: '0.5rem' }}
                        >
                            <option value="long">Long</option>
                            <option value="short">Short</option>
                        </select>
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Opened At (IST)</label>
                        <input
                            type="datetime-local"
                            value={trade.opened_at}
                            onChange={e => setTrade({ ...trade, opened_at: e.target.value })}
                            required
                            disabled={trade.status === 'closed'}
                            style={{ width: '100%', padding: '0.5rem' }}
                        />
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Entry Price</label>
                        <input type="number" step="any" value={trade.entry_price} onChange={e => setTrade({ ...trade, entry_price: e.target.value })} required disabled={trade.status === 'closed'} style={{ width: '100%', padding: '0.5rem' }} />
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Position Size (Lots)</label>
                        <input type="number" step="any" value={trade.size} onChange={e => setTrade({ ...trade, size: e.target.value })} required disabled={trade.status === 'closed'} style={{ width: '100%', padding: '0.5rem' }} />
                    </div>
                </div>

                <div style={{ display: 'flex', gap: '1rem' }}>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Stop Loss</label>
                        <input type="number" step="any" value={trade.stop_loss} onChange={e => setTrade({ ...trade, stop_loss: e.target.value })} disabled={trade.status === 'closed'} style={{ width: '100%', padding: '0.5rem' }} />
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Take Profit</label>
                        <input type="number" step="any" value={trade.take_profit} onChange={e => setTrade({ ...trade, take_profit: e.target.value })} disabled={trade.status === 'closed'} style={{ width: '100%', padding: '0.5rem' }} />
                    </div>
                </div>

                {riskPreview && (
                    <div style={{
                        background: 'var(--bg-color)',
                        padding: '1rem 1.25rem',
                        borderRadius: '6px',
                        border: `1px solid ${Object.keys(riskPreview.violations || {}).length > 0 ? (riskPreview.proposed?.is_blocked ? '#ef4444' : '#eab308') : 'var(--border-color)'}`
                    }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                            <strong style={{ color: 'var(--accent)', fontSize: '0.88rem' }}>
                                Pre-Trade Risk &amp; Exposure Monitor ({riskPreview.capital.capital_base_mode === 'net_funding' ? 'Net Funding' : 'Current Balance'}: ${(riskPreview.capital.capital_base_usd || 0).toFixed(2)})
                            </strong>
                            <span style={{
                                fontSize: '0.72rem', fontWeight: 'bold', padding: '0.2rem 0.5rem', borderRadius: '4px',
                                background: riskPreview.risk_config.enforcement_mode === 'block' ? '#ef444425' : '#eab30825',
                                color: riskPreview.risk_config.enforcement_mode === 'block' ? '#ef4444' : '#eab308'
                            }}>
                                {riskPreview.risk_config.enforcement_mode === 'block' ? 'HARD BLOCK MODE' : 'SOFT WARN MODE'}
                            </span>
                        </div>

                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem', fontSize: '0.8rem' }}>
                            <div>
                                <div style={{ color: 'var(--text-muted)' }}>This Trade Risk</div>
                                <div style={{ fontWeight: 'bold', color: 'var(--text-primary)' }}>
                                    {riskPreview.proposed?.risk_usd != null
                                        ? `$${riskPreview.proposed.risk_usd.toFixed(2)} (${riskPreview.proposed.risk_pct != null ? `${riskPreview.proposed.risk_pct.toFixed(2)}%` : '—'})`
                                        : 'Enter Entry, SL & Lots'}
                                </div>
                                {riskPreview.proposed?.suggested_max_lots != null && (
                                    <button
                                        type="button"
                                        onClick={() => setTrade(prev => ({ ...prev, size: String(riskPreview.proposed.suggested_max_lots) }))}
                                        style={{ marginTop: '4px', background: 'transparent', border: '1px solid var(--accent)', color: 'var(--accent)', fontSize: '0.72rem', padding: '2px 6px', borderRadius: '4px', cursor: 'pointer' }}
                                    >
                                        Use Max Lots: {riskPreview.proposed.suggested_max_lots}
                                    </button>
                                )}
                            </div>

                            <div>
                                <div style={{ color: 'var(--text-muted)' }}>Total Open Exposure (After)</div>
                                <div style={{ fontWeight: 'bold', color: 'var(--text-primary)' }}>
                                    ${(riskPreview.exposure.open_risk_usd || 0).toFixed(2)} ({riskPreview.exposure.open_risk_pct != null ? `${riskPreview.exposure.open_risk_pct.toFixed(2)}%` : '—'})
                                    {' → '}
                                    ${(riskPreview.proposed?.projected_open_risk_usd ?? riskPreview.exposure.open_risk_usd ?? 0).toFixed(2)}
                                    {' '}
                                    ({riskPreview.proposed?.projected_open_risk_pct != null ? `${riskPreview.proposed.projected_open_risk_pct.toFixed(2)}%` : '—'})
                                </div>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                                    Open Trades: {riskPreview.exposure.open_trades_count} → {riskPreview.proposed?.projected_open_trades ?? riskPreview.exposure.open_trades_count}
                                </div>
                            </div>

                            <div>
                                <div style={{ color: 'var(--text-muted)' }}>Today (IST)</div>
                                <div style={{ fontWeight: 'bold', color: riskPreview.daily.loss_usd > 0 ? '#ef4444' : '#22c55e' }}>
                                    {riskPreview.daily.loss_usd > 0
                                        ? `-$${riskPreview.daily.loss_usd.toFixed(2)} (-${riskPreview.daily.loss_pct != null ? `${riskPreview.daily.loss_pct.toFixed(2)}%` : '—'})`
                                        : `+$${riskPreview.daily.profit_usd.toFixed(2)} (+${riskPreview.daily.profit_pct != null ? `${riskPreview.daily.profit_pct.toFixed(2)}%` : '—'})`}
                                </div>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                                    Trades: {riskPreview.daily.trades_today}{riskPreview.risk_config.max_trades_per_day ? ` / ${riskPreview.risk_config.max_trades_per_day}` : ''}
                                    {riskPreview.proposed?.planned_rr != null ? ` · R:R ${riskPreview.proposed.planned_rr}` : ''}
                                </div>
                            </div>

                            <div>
                                <div style={{ color: 'var(--text-muted)' }}>Drawdown &amp; Tilt</div>
                                <div style={{ fontWeight: 'bold', color: riskPreview.psychology.drawdown_usd > 0 ? '#ef4444' : 'var(--text-primary)' }}>
                                    -${(riskPreview.psychology.drawdown_usd || 0).toFixed(2)} (-{(riskPreview.psychology.drawdown_pct || 0).toFixed(2)}%)
                                </div>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                                    Loss Streak: {riskPreview.psychology.consecutive_losses} · {riskPreview.psychology.current_session}
                                </div>
                            </div>
                        </div>

                        {Object.keys(riskPreview.violations || {}).length > 0 ? (
                            <ul style={{ margin: '0.75rem 0 0 0', paddingLeft: '1.25rem', color: riskPreview.proposed?.is_blocked ? '#fca5a5' : '#fde047', fontSize: '0.8rem' }}>
                                {Object.entries(riskPreview.violations).map(([k, msg]) => (
                                    <li key={k}>{msg}</li>
                                ))}
                            </ul>
                        ) : (
                            <div style={{ marginTop: '0.6rem', fontSize: '0.78rem', color: '#22c55e' }}>
                                All active risk &amp; psychology guardrails passed.
                            </div>
                        )}
                    </div>
                )}

                <div style={{ display: 'flex', gap: '1rem' }}>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Tags (comma separated)</label>
                        <input type="text" value={trade.tags} onChange={e => setTrade({ ...trade, tags: e.target.value })} placeholder="e.g., FOMC, trendline bounce" style={{ width: '100%', padding: '0.5rem' }} />
                    </div>
                    <div style={{ flex: 1 }}>
                        <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Emotion</label>
                        <select value={trade.emotion} onChange={e => setTrade({ ...trade, emotion: e.target.value })} style={{ width: '100%', padding: '0.5rem' }}>
                            <option value="">-- Select --</option>
                            <option value="calm">Calm / Neutral</option>
                            <option value="anxious">Anxious</option>
                            <option value="fomo">FOMO</option>
                            <option value="overconfident">Overconfident</option>
                            <option value="frustrated">Frustrated / Revenge</option>
                        </select>
                    </div>
                </div>

                <div>
                    <label style={{ display: 'block', fontSize: '0.875rem', marginBottom: '0.25rem', color: 'var(--text-muted)' }}>Notes</label>
                    <textarea value={trade.notes} onChange={e => setTrade({ ...trade, notes: e.target.value })} style={{ width: '100%', padding: '0.5rem', minHeight: '100px' }} />
                </div>

                {!id && (
                    <ConditionChecklist strategyId={trade.strategy_id} onChecksChange={setConditionChecks} />
                )}

                <div style={{ display: 'flex', gap: '1rem', marginTop: '1rem' }}>
                    <button
                        type="submit"
                        disabled={isSubmitDisabled}
                        style={{
                            background: 'var(--accent)',
                            color: 'var(--bg-color)',
                            padding: '0.75rem 1.5rem',
                            fontWeight: 'bold',
                            border: 'none',
                            cursor: isSubmitDisabled ? 'not-allowed' : 'pointer',
                            borderRadius: '4px',
                            opacity: isSubmitDisabled ? 0.6 : 1
                        }}
                    >
                        {id ? 'Update Trade' : 'Log Trade'}
                    </button>
                    <button type="button" onClick={() => navigate('/journal')} style={{ background: 'transparent', color: 'var(--text-muted)', padding: '0.75rem 1.5rem', border: '1px solid var(--border-color)', cursor: 'pointer', borderRadius: '4px' }}>
                        Cancel
                    </button>
                </div>
            </form>
        </div>
    );
}
