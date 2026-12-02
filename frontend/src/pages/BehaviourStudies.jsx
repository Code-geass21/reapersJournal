import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import api, { cachedGet, getCached } from '../utils/api';
import { useConfirm } from '../components/ConfirmModal';
import {
    STUDY_TEMPLATES, STUDY_CATEGORIES, TIMEFRAMES, METRIC_DATA_TYPES
} from '../utils/studyTemplates';

const EMPTY_STUDY = {
    instrument_id: '',
    name: '',
    category: 'Custom',
    description: '',
    timeframes: ['H1', 'H4'],
    primary_label: '',
    primary_data_type: 'percent',
    primary_unit: '%',
    primary_options_text: '',
    primary_bucket_size: '',
    extra_fields: [],
};

export default function BehaviourStudies() {
    const confirm = useConfirm();
    const navigate = useNavigate();
    const [studies, setStudies] = useState(() => getCached('/studies/') || []);
    const [instruments, setInstruments] = useState(() => getCached('/instruments/?include_inactive=true') || []);
    const [loading, setLoading] = useState(() => !getCached('/studies/'));
    const [filterInst, setFilterInst] = useState('');
    const [error, setError] = useState('');

    const [isCreateOpen, setIsCreateOpen] = useState(false);
    const [saving, setSaving] = useState(false);
    const [form, setForm] = useState(EMPTY_STUDY);

    const fetchAll = async () => {
        try {
            const [studiesRes, instRes] = await Promise.all([
                cachedGet('/studies/'),
                cachedGet('/instruments/?include_inactive=true'),
            ]);
            setStudies(studiesRes.data || []);
            setInstruments(instRes.data || []);
            const activeInsts = (instRes.data || []).filter(i => i.is_active);
            if (activeInsts.length > 0) {
                setForm(prev => (prev.instrument_id ? prev : { ...prev, instrument_id: String(activeInsts[0].id) }));
            }
            setError('');
        } catch {
            setError('Failed to load behaviour studies.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchAll();
    }, []);

    const applyTemplate = (tpl) => {
        const activeInsts = instruments.filter(i => i.is_active);
        setForm({
            instrument_id: form.instrument_id || (activeInsts[0] ? String(activeInsts[0].id) : ''),
            name: tpl.name,
            category: tpl.category,
            description: tpl.description,
            timeframes: [...tpl.timeframes],
            primary_label: tpl.primary_metric.label,
            primary_data_type: tpl.primary_metric.data_type,
            primary_unit: tpl.primary_metric.unit || '',
            primary_options_text: (tpl.primary_metric.options || []).join(', '),
            primary_bucket_size: tpl.primary_metric.bucket_size ? String(tpl.primary_metric.bucket_size) : '',
            extra_fields: (tpl.extra_fields || []).map(ef => ({
                key: ef.key,
                label: ef.label,
                data_type: ef.data_type,
                unit: ef.unit || '',
                options_text: (ef.options || []).join(', '),
            })),
        });
        setIsCreateOpen(true);
    };

    const toggleTimeframe = (tf) => {
        setForm(prev => ({
            ...prev,
            timeframes: prev.timeframes.includes(tf)
                ? prev.timeframes.filter(x => x !== tf)
                : [...prev.timeframes, tf],
        }));
    };

    const addExtraField = () => {
        setForm(prev => ({
            ...prev,
            extra_fields: [
                ...prev.extra_fields,
                { key: '', label: '', data_type: 'choice', unit: '', options_text: '' },
            ],
        }));
    };

    const updateExtraField = (idx, patch) => {
        setForm(prev => ({
            ...prev,
            extra_fields: prev.extra_fields.map((f, i) => (i === idx ? { ...f, ...patch } : f)),
        }));
    };

    const removeExtraField = (idx) => {
        setForm(prev => ({
            ...prev,
            extra_fields: prev.extra_fields.filter((_, i) => i !== idx),
        }));
    };

    const handleCreate = async (e) => {
        e.preventDefault();
        if (!form.instrument_id) return alert('Select an instrument first.');
        setSaving(true);
        try {
            const primaryMetric = {
                label: form.primary_label.trim(),
                data_type: form.primary_data_type,
                unit: form.primary_data_type === 'percent' ? '%' : (form.primary_unit.trim() || null),
                options: form.primary_data_type === 'choice'
                    ? form.primary_options_text.split(',').map(s => s.trim()).filter(Boolean)
                    : [],
                bucket_size: (form.primary_data_type === 'percent' || form.primary_data_type === 'number') && form.primary_bucket_size !== ''
                    ? parseFloat(form.primary_bucket_size)
                    : null,
            };

            const extraFields = form.extra_fields
                .filter(ef => ef.label.trim())
                .map((ef, idx) => ({
                    key: (ef.key || ef.label).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || `extra_${idx + 1}`,
                    label: ef.label.trim(),
                    data_type: ef.data_type,
                    unit: ef.data_type === 'percent' ? '%' : (ef.unit?.trim() || null),
                    options: ef.data_type === 'choice'
                        ? (ef.options_text || '').split(',').map(s => s.trim()).filter(Boolean)
                        : [],
                }));

            const res = await api.post('/studies/', {
                instrument_id: parseInt(form.instrument_id, 10),
                name: form.name.trim(),
                category: form.category,
                description: form.description.trim() || null,
                timeframes: form.timeframes,
                primary_metric: primaryMetric,
                extra_fields: extraFields,
            });
            setIsCreateOpen(false);
            setForm({ ...EMPTY_STUDY, instrument_id: form.instrument_id });
            navigate(`/studies/${res.data.id}`);
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to create study.');
        } finally {
            setSaving(false);
        }
    };

    const handleDeleteStudy = async (study) => {
        const ok = await confirm({
            title: 'Delete Behaviour Study',
            message: `Delete "${study.name}" and all ${study.sample_count} recorded sample(s)? This cannot be undone.`,
            confirmLabel: 'Delete Study',
            danger: true,
        });
        if (!ok) return;
        try {
            await api.delete(`/studies/${study.id}`);
            fetchAll();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to delete study.');
        }
    };

    const activeInstruments = instruments.filter(i => i.is_active);
    const visibleStudies = filterInst
        ? studies.filter(s => String(s.instrument_id) === String(filterInst))
        : studies;

    // Group visible studies by instrument symbol
    const groupedBySymbol = {};
    visibleStudies.forEach(s => {
        const key = s.instrument_symbol || `Instrument #${s.instrument_id}`;
        if (!groupedBySymbol[key]) groupedBySymbol[key] = [];
        groupedBySymbol[key].push(s);
    });

    if (loading) return <div style={{ padding: '2rem', color: 'var(--text-muted)' }}>Loading Behaviour Studies...</div>;

    return (
        <div style={{ padding: '2rem', maxWidth: '1050px', margin: '0 auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
                <div>
                    <h2 style={{ margin: 0, color: 'var(--text-primary)' }}>Instrument Behaviour Study</h2>
                    <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                        Study how each currency pair behaves across timeframes and sessions — build statistical proof before designing strategies.
                    </div>
                </div>
                <button
                    type="button"
                    onClick={() => setIsCreateOpen(v => !v)}
                    style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.55rem 1.1rem', border: 'none', fontWeight: 'bold', borderRadius: '4px', cursor: 'pointer' }}
                >
                    {isCreateOpen ? 'Cancel' : '+ New Behaviour Study'}
                </button>
            </div>

            {error && <div style={{ color: '#ef4444', marginBottom: '1rem' }}>{error}</div>}

            {activeInstruments.length === 0 && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.25rem', borderRadius: '8px', border: '1px solid #ef4444', marginBottom: '1.5rem', fontSize: '0.9rem' }}>
                    Add at least one currency pair in <Link to="/settings" style={{ color: 'var(--accent)' }}>Settings → Instruments</Link> before creating a behaviour study.
                </div>
            )}

            {/* Starter Templates Shelf (always handy when creating or when empty) */}
            {(isCreateOpen || studies.length === 0) && activeInstruments.length > 0 && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.25rem 1.5rem', borderRadius: '8px', border: '1px solid var(--border-color)', marginBottom: '1.5rem' }}>
                    <div style={{ fontSize: '0.8rem', fontWeight: 'bold', color: 'var(--accent)', textTransform: 'uppercase', marginBottom: '0.65rem' }}>
                        1-Click Starter Templates (Click any to pre-fill, or customize freely below)
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '0.75rem' }}>
                        {STUDY_TEMPLATES.map(tpl => (
                            <button
                                key={tpl.id}
                                type="button"
                                onClick={() => applyTemplate(tpl)}
                                style={{
                                    textAlign: 'left',
                                    background: 'var(--bg-color)',
                                    border: '1px solid var(--border-color)',
                                    borderRadius: '6px',
                                    padding: '0.85rem',
                                    cursor: 'pointer',
                                    color: 'var(--text-primary)',
                                }}
                            >
                                <div style={{ fontSize: '0.7rem', color: 'var(--accent)', fontWeight: 'bold', textTransform: 'uppercase', marginBottom: '0.25rem' }}>
                                    {tpl.category}
                                </div>
                                <div style={{ fontWeight: 'bold', fontSize: '0.9rem', marginBottom: '0.3rem' }}>{tpl.name}</div>
                                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', lineHeight: 1.4 }}>{tpl.description}</div>
                            </button>
                        ))}
                    </div>
                </div>
            )}

            {/* Create Custom Study Builder */}
            {isCreateOpen && activeInstruments.length > 0 && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.5rem', borderRadius: '8px', border: '1px solid var(--border-color)', marginBottom: '2rem' }}>
                    <h3 style={{ margin: '0 0 1rem 0', color: 'var(--accent)' }}>Configure New Behaviour Study</h3>
                    <form onSubmit={handleCreate} style={{ display: 'flex', flexDirection: 'column', gap: '1.1rem' }}>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '1rem' }}>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Instrument</label>
                                <select
                                    value={form.instrument_id}
                                    onChange={e => setForm({ ...form, instrument_id: e.target.value })}
                                    required
                                    style={{ width: '100%', padding: '0.5rem' }}
                                >
                                    <option value="">-- Select Pair --</option>
                                    {activeInstruments.map(i => <option key={i.id} value={i.id}>{i.symbol}</option>)}
                                </select>
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Category</label>
                                <select
                                    value={form.category}
                                    onChange={e => setForm({ ...form, category: e.target.value })}
                                    style={{ width: '100%', padding: '0.5rem' }}
                                >
                                    {STUDY_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                                </select>
                            </div>
                        </div>

                        <div>
                            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Study Name</label>
                            <input
                                required
                                placeholder="e.g., EUR/USD Trending Fib Pullback Depth"
                                value={form.name}
                                onChange={e => setForm({ ...form, name: e.target.value })}
                                style={{ width: '100%', padding: '0.5rem' }}
                            />
                        </div>

                        <div>
                            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Hypothesis / What You Are Testing (optional)</label>
                            <textarea
                                placeholder="e.g., In clean H4 uptrends, how far does EUR/USD retrace before continuing to a new HH?"
                                value={form.description}
                                onChange={e => setForm({ ...form, description: e.target.value })}
                                style={{ width: '100%', minHeight: '60px', padding: '0.5rem' }}
                            />
                        </div>

                        <div>
                            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>Target Timeframes</label>
                            <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                                {TIMEFRAMES.map(tf => {
                                    const active = form.timeframes.includes(tf);
                                    return (
                                        <button
                                            key={tf}
                                            type="button"
                                            onClick={() => toggleTimeframe(tf)}
                                            style={{
                                                padding: '0.3rem 0.65rem', borderRadius: '4px', fontSize: '0.78rem', cursor: 'pointer',
                                                border: `1px solid ${active ? 'var(--accent)' : 'var(--border-color)'}`,
                                                background: active ? 'rgba(34, 211, 238, 0.16)' : 'var(--bg-color)',
                                                color: active ? 'var(--accent)' : 'var(--text-secondary)',
                                                fontWeight: active ? 'bold' : 'normal',
                                            }}
                                        >
                                            {tf}
                                        </button>
                                    );
                                })}
                            </div>
                        </div>

                        {/* Primary Measured Metric */}
                        <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                            <div style={{ fontSize: '0.78rem', fontWeight: 'bold', color: 'var(--accent)', textTransform: 'uppercase', marginBottom: '0.65rem' }}>
                                Primary Metric (Charted in Distribution &amp; Percentiles)
                            </div>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Metric Name</label>
                                    <input
                                        required
                                        placeholder="e.g., Retracement Depth, SL Overshoot"
                                        value={form.primary_label}
                                        onChange={e => setForm({ ...form, primary_label: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Data Type</label>
                                    <select
                                        value={form.primary_data_type}
                                        onChange={e => setForm({
                                            ...form,
                                            primary_data_type: e.target.value,
                                            primary_unit: e.target.value === 'percent' ? '%' : '',
                                        })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    >
                                        {METRIC_DATA_TYPES.map(m => <option key={m.id} value={m.id}>{m.label}</option>)}
                                    </select>
                                </div>
                                {form.primary_data_type === 'number' && (
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Unit (optional)</label>
                                        <input
                                            placeholder="e.g., pips, ATR, sweeps, bars"
                                            value={form.primary_unit}
                                            onChange={e => setForm({ ...form, primary_unit: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        />
                                    </div>
                                )}
                                {(form.primary_data_type === 'percent' || form.primary_data_type === 'number') && (
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Histogram Step (optional)</label>
                                        <input
                                            type="number"
                                            step="any"
                                            min="0.01"
                                            placeholder={form.primary_data_type === 'percent' ? 'e.g., 10' : 'Auto'}
                                            value={form.primary_bucket_size}
                                            onChange={e => setForm({ ...form, primary_bucket_size: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        />
                                    </div>
                                )}
                            </div>
                            {form.primary_data_type === 'choice' && (
                                <div style={{ marginTop: '0.75rem' }}>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Options (comma-separated)</label>
                                    <input
                                        required
                                        placeholder="e.g., 38.2%, 50%, 61.8%, 78.6%"
                                        value={form.primary_options_text}
                                        onChange={e => setForm({ ...form, primary_options_text: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                            )}
                        </div>

                        {/* Optional Extra Context Fields */}
                        <div style={{ background: 'var(--bg-color)', padding: '1rem', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
                                <span style={{ fontSize: '0.78rem', fontWeight: 'bold', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
                                    Extra Context Fields (Optional — e.g., Outcome, Duration, ATR)
                                </span>
                                <button
                                    type="button"
                                    onClick={addExtraField}
                                    style={{ background: 'var(--border-color)', color: 'var(--text-primary)', border: 'none', padding: '0.28rem 0.65rem', borderRadius: '4px', fontSize: '0.76rem', cursor: 'pointer' }}
                                >
                                    + Add Field
                                </button>
                            </div>
                            {form.extra_fields.length === 0 ? (
                                <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                                    No extra fields added. Timeframe, Chart Date/Time, Forex Session, and Market Regime are already built-in automatically.
                                </div>
                            ) : (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                                    {form.extra_fields.map((ef, idx) => (
                                        <div key={idx} style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr 1.2fr auto', gap: '0.5rem', alignItems: 'center' }}>
                                            <input
                                                placeholder="Field Label (e.g., Outcome)"
                                                value={ef.label}
                                                onChange={e => updateExtraField(idx, { label: e.target.value })}
                                                style={{ padding: '0.4rem' }}
                                            />
                                            <select
                                                value={ef.data_type}
                                                onChange={e => updateExtraField(idx, { data_type: e.target.value })}
                                                style={{ padding: '0.4rem' }}
                                            >
                                                {METRIC_DATA_TYPES.map(m => <option key={m.id} value={m.id}>{m.id}</option>)}
                                            </select>
                                            {ef.data_type === 'choice' ? (
                                                <input
                                                    placeholder="Comma options (A, B, C)"
                                                    value={ef.options_text || ''}
                                                    onChange={e => updateExtraField(idx, { options_text: e.target.value })}
                                                    style={{ padding: '0.4rem' }}
                                                />
                                            ) : ef.data_type === 'number' ? (
                                                <input
                                                    placeholder="Unit (pips, bars...)"
                                                    value={ef.unit || ''}
                                                    onChange={e => updateExtraField(idx, { unit: e.target.value })}
                                                    style={{ padding: '0.4rem' }}
                                                />
                                            ) : (
                                                <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>—</span>
                                            )}
                                            <button
                                                type="button"
                                                onClick={() => removeExtraField(idx)}
                                                style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.1rem' }}
                                            >
                                                ×
                                            </button>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>

                        <button
                            type="submit"
                            disabled={saving}
                            style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.65rem 1.4rem', fontWeight: 'bold', border: 'none', borderRadius: '4px', cursor: 'pointer', width: 'fit-content' }}
                        >
                            {saving ? 'Creating...' : 'Create Study & Start Logging'}
                        </button>
                    </form>
                </div>
            )}

            {/* Instrument Filter Bar */}
            {studies.length > 0 && (
                <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap' }}>
                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Filter by Pair:</span>
                    <button
                        type="button"
                        onClick={() => setFilterInst('')}
                        style={{
                            padding: '0.3rem 0.7rem', borderRadius: '999px', fontSize: '0.8rem', cursor: 'pointer',
                            border: '1px solid var(--border-color)',
                            background: !filterInst ? 'var(--accent)' : 'var(--bg-panel)',
                            color: !filterInst ? '#0f172a' : 'var(--text-secondary)',
                            fontWeight: !filterInst ? 'bold' : 'normal',
                        }}
                    >
                        All Pairs ({studies.length})
                    </button>
                    {Array.from(new Set(studies.map(s => s.instrument_id))).map(iid => {
                        const sym = studies.find(s => s.instrument_id === iid)?.instrument_symbol || `#${iid}`;
                        const cnt = studies.filter(s => s.instrument_id === iid).length;
                        const active = String(filterInst) === String(iid);
                        return (
                            <button
                                key={iid}
                                type="button"
                                onClick={() => setFilterInst(String(iid))}
                                style={{
                                    padding: '0.3rem 0.7rem', borderRadius: '999px', fontSize: '0.8rem', cursor: 'pointer',
                                    border: `1px solid ${active ? 'var(--accent)' : 'var(--border-color)'}`,
                                    background: active ? 'rgba(34, 211, 238, 0.16)' : 'var(--bg-panel)',
                                    color: active ? 'var(--accent)' : 'var(--text-secondary)',
                                    fontWeight: active ? 'bold' : 'normal',
                                }}
                            >
                                {sym} ({cnt})
                            </button>
                        );
                    })}
                </div>
            )}

            {/* Studies Grouped by Instrument */}
            {visibleStudies.length === 0 ? (
                <p style={{ color: 'var(--text-muted)' }}>
                    No behaviour studies created yet. Pick a starter template above or click <strong>+ New Behaviour Study</strong>.
                </p>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '1.75rem' }}>
                    {Object.entries(groupedBySymbol).map(([sym, list]) => (
                        <div key={sym}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.75rem' }}>
                                <span style={{ padding: '0.2rem 0.65rem', borderRadius: '4px', background: 'rgba(34, 211, 238, 0.16)', color: 'var(--accent)', fontWeight: 'bold', fontSize: '0.9rem' }}>
                                    {sym}
                                </span>
                                <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                                    {list.length} {list.length === 1 ? 'study' : 'studies'}
                                </span>
                            </div>

                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(310px, 1fr))', gap: '1rem' }}>
                                {list.map(st => (
                                    <div
                                        key={st.id}
                                        style={{
                                            background: 'var(--bg-panel)',
                                            padding: '1.25rem',
                                            borderRadius: '8px',
                                            border: '1px solid var(--border-color)',
                                            borderLeft: '4px solid var(--accent)',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: '0.6rem',
                                        }}
                                    >
                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.5rem' }}>
                                            <div>
                                                <div style={{ fontSize: '0.7rem', color: 'var(--accent)', textTransform: 'uppercase', fontWeight: 'bold' }}>
                                                    {st.category}
                                                </div>
                                                <Link to={`/studies/${st.id}`} style={{ color: 'var(--text-primary)', textDecoration: 'none', fontWeight: 'bold', fontSize: '1.02rem' }}>
                                                    {st.name} →
                                                </Link>
                                            </div>
                                            <button
                                                type="button"
                                                onClick={() => handleDeleteStudy(st)}
                                                title="Delete study"
                                                style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.15rem', lineHeight: 1 }}
                                            >
                                                ×
                                            </button>
                                        </div>

                                        {st.description && (
                                            <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', lineHeight: 1.4 }}>
                                                {st.description}
                                            </div>
                                        )}

                                        <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', display: 'flex', flexWrap: 'wrap', gap: '0.6rem', marginTop: 'auto', paddingTop: '0.4rem', borderTop: '1px solid var(--border-color)' }}>
                                            <span>Samples: <strong style={{ color: 'var(--text-primary)' }}>{st.sample_count}</strong></span>
                                            <span>Metric: <strong style={{ color: 'var(--text-primary)' }}>{st.primary_metric?.label}</strong></span>
                                            {st.date_from_ist && (
                                                <span>Range: <strong>{st.date_from_ist}</strong> → <strong>{st.date_to_ist}</strong></span>
                                            )}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
