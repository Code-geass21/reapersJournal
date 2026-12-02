import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
    ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid,
    Tooltip as RechartsTooltip, Cell
} from 'recharts';
import api from '../utils/api';
import { DateTimePicker } from '../components/DatePicker';
import { useConfirm } from '../components/ConfirmModal';
import { TIMEFRAMES, MARKET_REGIMES } from '../utils/studyTemplates';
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

function SampleThumbnails({ sampleId }) {
    const [images, setImages] = useState([]);

    useEffect(() => {
        let urls = [];
        let cancelled = false;
        api.get(`/attachments/study-sample/${sampleId}`)
            .then(async res => {
                const list = res.data || [];
                const loaded = await Promise.all(list.map(async att => {
                    const blobRes = await api.get(`/attachments/${att.id}/file`, { responseType: 'blob' });
                    const url = URL.createObjectURL(blobRes.data);
                    urls.push(url);
                    return { id: att.id, url, caption: att.caption };
                }));
                if (!cancelled) setImages(loaded);
            })
            .catch(() => {});

        return () => {
            cancelled = true;
            urls.forEach(u => URL.revokeObjectURL(u));
        };
    }, [sampleId]);

    if (images.length === 0) return null;
    return (
        <div style={{ display: 'flex', gap: '0.4rem', marginTop: '0.35rem', flexWrap: 'wrap' }}>
            {images.map(img => (
                <img
                    key={img.id}
                    src={img.url}
                    alt={img.caption || 'Chart'}
                    onClick={() => window.open(img.url, '_blank')}
                    style={{ width: '56px', height: '38px', objectFit: 'cover', borderRadius: '4px', border: '1px solid var(--border-color)', cursor: 'pointer' }}
                />
            ))}
        </div>
    );
}

export default function StudyDetail() {
    const confirm = useConfirm();
    const { id } = useParams();
    const [study, setStudy] = useState(null);
    const [summary, setSummary] = useState(null);
    const [samples, setSamples] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    // Filters
    const [filterTf, setFilterTf] = useState('');
    const [filterSession, setFilterSession] = useState('');
    const [filterRegime, setFilterRegime] = useState('');

    // Quick-Log Sample Form
    const [showSampleForm, setShowSampleForm] = useState(false);
    const [savingSample, setSavingSample] = useState(false);
    const [sampleForm, setSampleForm] = useState({
        observed_at: toISTDateTimeLocal(),
        timeframe: 'H1',
        market_regime: 'Trending',
        primary_value: '',
        extra_values: {},
        notes: '',
        file: null,
    });

    // Bulk Excel Import
    const [showImport, setShowImport] = useState(false);
    const [importFile, setImportFile] = useState(null);
    const [importing, setImporting] = useState(false);
    const [importMsg, setImportMsg] = useState('');
    const [importErr, setImportErr] = useState('');

    // Playbook Takeaways
    const [editingTakeaways, setEditingTakeaways] = useState(false);
    const [takeawaysText, setTakeawaysText] = useState('');

    const fetchStudyAndData = async () => {
        try {
            const params = new URLSearchParams();
            if (filterTf) params.append('timeframe', filterTf);
            if (filterSession) params.append('session', filterSession);
            if (filterRegime) params.append('regime', filterRegime);
            const qs = params.toString() ? `?${params.toString()}` : '';

            const [stRes, sumRes, sampRes] = await Promise.all([
                api.get(`/studies/${id}`),
                api.get(`/studies/${id}/summary${qs}`),
                api.get(`/studies/${id}/samples${qs}`),
            ]);
            setStudy(stRes.data);
            setSummary(sumRes.data);
            setSamples(sampRes.data || []);
            setTakeawaysText(stRes.data.conclusions || '');
            if (stRes.data.timeframes?.length > 0) {
                setSampleForm(prev => ({ ...prev, timeframe: prev.timeframe || stRes.data.timeframes[0] }));
            }
            setError('');
        } catch {
            setError('Failed to load study.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchStudyAndData();
    }, [id, filterTf, filterSession, filterRegime]);

    const handleLogSample = async (e) => {
        e.preventDefault();
        setSavingSample(true);
        try {
            const payload = {
                observed_at: sampleForm.observed_at ? `${sampleForm.observed_at}:00+05:30` : null,
                timeframe: sampleForm.timeframe,
                market_regime: sampleForm.market_regime || null,
                primary_value: String(sampleForm.primary_value),
                extra_values: sampleForm.extra_values,
                notes: sampleForm.notes || null,
            };
            const res = await api.post(`/studies/${id}/samples`, payload);

            if (sampleForm.file) {
                const fd = new FormData();
                fd.append('file', sampleForm.file);
                fd.append('owner_type', 'study_sample');
                fd.append('owner_id', String(res.data.id));
                await api.post('/attachments/', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
            }

            setSampleForm(prev => ({
                ...prev,
                primary_value: '',
                extra_values: {},
                notes: '',
                file: null,
            }));
            fetchStudyAndData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to log sample.');
        } finally {
            setSavingSample(false);
        }
    };

    const handleDeleteSample = async (sampleId) => {
        const ok = await confirm({
            title: 'Delete Observation',
            message: 'Delete this recorded observation and any attached chart screenshot?',
            confirmLabel: 'Delete',
            danger: true,
        });
        if (!ok) return;
        try {
            await api.delete(`/studies/${id}/samples/${sampleId}`);
            fetchStudyAndData();
        } catch {
            alert('Failed to delete sample.');
        }
    };

    const handleSaveTakeaways = async () => {
        try {
            await api.put(`/studies/${id}`, { conclusions: takeawaysText });
            setEditingTakeaways(false);
            fetchStudyAndData();
        } catch {
            alert('Failed to save playbook takeaways.');
        }
    };

    const downloadBlob = async (url, fallbackName) => {
        const res = await api.get(url, { responseType: 'blob' });
        let fname = fallbackName;
        const disp = res.headers['content-disposition'];
        if (disp) {
            const m = disp.match(/filename="?([^"]+)"?/i);
            if (m && m[1]) fname = m[1];
        }
        const blobUrl = URL.createObjectURL(new Blob([res.data]));
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
    };

    const handleBulkImport = async (e) => {
        e.preventDefault();
        if (!importFile) return;
        setImporting(true);
        setImportErr('');
        setImportMsg('');
        const fd = new FormData();
        fd.append('file', importFile);
        try {
            const res = await api.post(`/studies/${id}/import`, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
            setImportMsg(`Imported ${res.data.imported_count} observation(s) cleanly.`);
            setImportFile(null);
            fetchStudyAndData();
        } catch (err) {
            setImportErr(err.response?.data?.detail || 'Import failed.');
        } finally {
            setImporting(false);
        }
    };

    if (loading) return <div style={{ padding: '2rem', color: 'var(--text-muted)' }}>Loading Study...</div>;
    if (error || !study) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error || 'Study not found.'}</div>;

    const metric = study.primary_metric || { label: 'Value', data_type: 'number' };
    const unit = summary?.unit || '';
    const unitSuffix = unit === '%' ? '%' : (unit ? ` ${unit}` : '');
    const tfChoices = study.timeframes?.length > 0 ? study.timeframes : TIMEFRAMES;
    const ns = summary?.numeric_stats;

    return (
        <div style={{ padding: '2rem', maxWidth: '1150px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            {/* Top Header */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
                <div>
                    <Link to="/studies" style={{ color: 'var(--text-muted)', textDecoration: 'none', fontSize: '0.85rem', display: 'inline-block', marginBottom: '0.5rem' }}>
                        ← Back to Behaviour Studies
                    </Link>
                    <h2 style={{ margin: '0 0 0.35rem 0', display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
                        <span style={{ padding: '0.2rem 0.6rem', borderRadius: '4px', background: 'rgba(34, 211, 238, 0.16)', color: 'var(--accent)', fontSize: '0.95rem' }}>
                            {study.instrument_symbol}
                        </span>
                        <span>{study.name}</span>
                    </h2>
                    {study.description && <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>{study.description}</div>}
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.4rem', display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                        <span>Coverage: <strong style={{ color: 'var(--text-primary)' }}>{summary?.date_from_ist ? `${summary.date_from_ist} → ${summary.date_to_ist}` : 'No observations yet'}</strong></span>
                        <span>Samples (N): <strong style={{ color: 'var(--accent)' }}>{summary?.sample_count || 0}</strong></span>
                        <span>Metric: <strong style={{ color: 'var(--text-primary)' }}>{metric.label} ({metric.data_type})</strong></span>
                    </div>
                </div>

                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                    <button
                        type="button"
                        onClick={() => setShowSampleForm(v => !v)}
                        style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.5rem 1rem', border: 'none', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}
                    >
                        {showSampleForm ? 'Close Form' : '+ Log Observation'}
                    </button>
                    <button
                        type="button"
                        onClick={() => { setShowImport(v => !v); setImportMsg(''); setImportErr(''); }}
                        style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 0.9rem', border: 'none', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}
                    >
                        ↑ Bulk Excel
                    </button>
                    <button
                        type="button"
                        onClick={() => downloadBlob(`/studies/${id}/export`, `study_${id}.xlsx`)}
                        style={{ background: 'transparent', color: 'var(--accent)', border: '1px solid var(--accent)', padding: '0.5rem 0.9rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}
                    >
                        ↓ Export .xlsx
                    </button>
                </div>
            </div>

            {/* Bulk Excel Import Panel */}
            {showImport && (
                <div style={cardStyle}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                        <h4 style={{ margin: 0, color: 'var(--accent)' }}>Bulk Upload Observations (.xlsx)</h4>
                        <button
                            type="button"
                            onClick={() => downloadBlob(`/studies/${id}/import-template`, `study_template_${id}.xlsx`)}
                            style={{ background: 'transparent', border: '1px solid var(--accent)', color: 'var(--accent)', padding: '0.35rem 0.8rem', borderRadius: '4px', fontSize: '0.8rem', fontWeight: 'bold', cursor: 'pointer' }}
                        >
                            ↓ Download Pre-Formatted Template (.xlsx)
                        </button>
                    </div>
                    <form onSubmit={handleBulkImport} style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap' }}>
                        <input type="file" accept=".xlsx" onChange={e => setImportFile(e.target.files[0] || null)} style={{ flex: '1 1 240px', padding: '0.4rem', background: 'var(--bg-color)', border: '1px solid var(--border-color)', borderRadius: '4px' }} />
                        <button type="submit" disabled={importing || !importFile} style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', padding: '0.5rem 1.1rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}>
                            {importing ? 'Importing...' : 'Upload & Import'}
                        </button>
                    </form>
                    {importMsg && <div style={{ marginTop: '0.6rem', color: '#4ade80', fontSize: '0.82rem' }}>{importMsg}</div>}
                    {importErr && <pre style={{ marginTop: '0.6rem', color: '#fca5a5', fontSize: '0.78rem', whiteSpace: 'pre-wrap' }}>{importErr}</pre>}
                </div>
            )}

            {/* Quick-Log Observation Form */}
            {showSampleForm && (
                <div style={cardStyle}>
                    <h4 style={{ margin: '0 0 0.85rem 0', color: 'var(--accent)' }}>Log Chart Observation</h4>
                    <form onSubmit={handleLogSample} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.85rem' }}>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Chart Date &amp; Time (IST)</label>
                                <DateTimePicker value={sampleForm.observed_at} onChange={v => setSampleForm({ ...sampleForm, observed_at: v })} />
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Timeframe</label>
                                <select value={sampleForm.timeframe} onChange={e => setSampleForm({ ...sampleForm, timeframe: e.target.value })} style={{ width: '100%', padding: '0.5rem' }}>
                                    {tfChoices.map(tf => <option key={tf} value={tf}>{tf}</option>)}
                                </select>
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Market Regime</label>
                                <select value={sampleForm.market_regime} onChange={e => setSampleForm({ ...sampleForm, market_regime: e.target.value })} style={{ width: '100%', padding: '0.5rem' }}>
                                    <option value="">-- Any --</option>
                                    {MARKET_REGIMES.map(r => <option key={r} value={r}>{r}</option>)}
                                </select>
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--accent)', fontWeight: 'bold', marginBottom: '0.25rem' }}>
                                    {metric.label} {unitSuffix ? `(${unit})` : ''} *
                                </label>
                                {(metric.data_type === 'percent' || metric.data_type === 'number') ? (
                                    <input
                                        type="number"
                                        step="any"
                                        required
                                        placeholder={metric.data_type === 'percent' ? 'e.g., 55' : 'e.g., 0.35'}
                                        value={sampleForm.primary_value}
                                        onChange={e => setSampleForm({ ...sampleForm, primary_value: e.target.value })}
                                        style={{ width: '100%', padding: '0.5rem' }}
                                    />
                                ) : metric.data_type === 'choice' ? (
                                    <select
                                        required
                                        value={sampleForm.primary_value}
                                        onChange={e => setSampleForm({ ...sampleForm, primary_value: e.target.value })}
                                        style={{ width: '100%', padding: '0.5rem' }}
                                    >
                                        <option value="">-- Select --</option>
                                        {(metric.options || []).map(o => <option key={o} value={o}>{o}</option>)}
                                    </select>
                                ) : metric.data_type === 'boolean' ? (
                                    <select
                                        required
                                        value={sampleForm.primary_value}
                                        onChange={e => setSampleForm({ ...sampleForm, primary_value: e.target.value })}
                                        style={{ width: '100%', padding: '0.5rem' }}
                                    >
                                        <option value="">-- Select --</option>
                                        <option value="Yes">Yes</option>
                                        <option value="No">No</option>
                                    </select>
                                ) : (
                                    <input
                                        required
                                        value={sampleForm.primary_value}
                                        onChange={e => setSampleForm({ ...sampleForm, primary_value: e.target.value })}
                                        style={{ width: '100%', padding: '0.5rem' }}
                                    />
                                )}
                            </div>
                        </div>

                        {(study.extra_fields || []).length > 0 && (
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.85rem' }}>
                                {study.extra_fields.map(ef => {
                                    const val = sampleForm.extra_values[ef.key] || '';
                                    const setEv = (v) => setSampleForm(prev => ({ ...prev, extra_values: { ...prev.extra_values, [ef.key]: v } }));
                                    return (
                                        <div key={ef.key}>
                                            <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                                                {ef.label}{ef.unit ? ` (${ef.unit})` : ''}
                                            </label>
                                            {ef.data_type === 'choice' ? (
                                                <select value={val} onChange={e => setEv(e.target.value)} style={{ width: '100%', padding: '0.45rem' }}>
                                                    <option value="">-- Optional --</option>
                                                    {(ef.options || []).map(o => <option key={o} value={o}>{o}</option>)}
                                                </select>
                                            ) : ef.data_type === 'boolean' ? (
                                                <select value={val} onChange={e => setEv(e.target.value)} style={{ width: '100%', padding: '0.45rem' }}>
                                                    <option value="">-- Optional --</option>
                                                    <option value="Yes">Yes</option>
                                                    <option value="No">No</option>
                                                </select>
                                            ) : (
                                                <input
                                                    type={ef.data_type === 'number' || ef.data_type === 'percent' ? 'number' : 'text'}
                                                    step="any"
                                                    value={val}
                                                    onChange={e => setEv(e.target.value)}
                                                    style={{ width: '100%', padding: '0.45rem' }}
                                                />
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        )}

                        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '0.85rem', alignItems: 'end' }}>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Observation Notes (optional)</label>
                                <input
                                    placeholder="Context, liquidity level, news nearby..."
                                    value={sampleForm.notes}
                                    onChange={e => setSampleForm({ ...sampleForm, notes: e.target.value })}
                                    style={{ width: '100%', padding: '0.48rem' }}
                                />
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Chart Screenshot (optional)</label>
                                <input
                                    type="file"
                                    accept="image/*"
                                    onChange={e => setSampleForm({ ...sampleForm, file: e.target.files[0] || null })}
                                    style={{ width: '100%', fontSize: '0.8rem' }}
                                />
                            </div>
                        </div>

                        <button type="submit" disabled={savingSample} style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.55rem 1.25rem', border: 'none', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer', width: 'fit-content' }}>
                            {savingSample ? 'Saving...' : 'Save Observation'}
                        </button>
                    </form>
                </div>
            )}

            {/* Filter Bar */}
            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', alignItems: 'center', background: 'var(--bg-panel)', padding: '0.75rem 1rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)', fontWeight: 'bold' }}>Slice Study:</span>
                <select value={filterTf} onChange={e => setFilterTf(e.target.value)} style={{ padding: '0.4rem 0.6rem', fontSize: '0.82rem' }}>
                    <option value="">All Timeframes</option>
                    {TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf}</option>)}
                </select>
                <select value={filterSession} onChange={e => setFilterSession(e.target.value)} style={{ padding: '0.4rem 0.6rem', fontSize: '0.82rem' }}>
                    <option value="">All Sessions</option>
                    {Object.keys(SESSION_COLORS).map(s => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}
                </select>
                <select value={filterRegime} onChange={e => setFilterRegime(e.target.value)} style={{ padding: '0.4rem 0.6rem', fontSize: '0.82rem' }}>
                    <option value="">All Regimes</option>
                    {MARKET_REGIMES.map(r => <option key={r} value={r}>{r}</option>)}
                </select>
                {(filterTf || filterSession || filterRegime) && (
                    <button type="button" onClick={() => { setFilterTf(''); setFilterSession(''); setFilterRegime(''); }} style={{ background: 'transparent', border: '1px solid var(--border-color)', color: 'var(--text-muted)', padding: '0.35rem 0.65rem', borderRadius: '4px', cursor: 'pointer', fontSize: '0.78rem' }}>
                        Reset
                    </button>
                )}
            </div>

            {/* KPI Strip */}
            {summary && summary.sample_count > 0 && (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(165px, 1fr))', gap: '0.85rem' }}>
                    <div style={cardStyle}>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Most Common (Mode)</div>
                        <div style={{ fontSize: '1.25rem', fontWeight: 'bold', color: 'var(--accent)', marginTop: '0.25rem' }}>
                            {summary.peak_bucket ? summary.peak_bucket.bucket : '—'}
                        </div>
                        {summary.peak_bucket && (
                            <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                                {summary.peak_bucket.count} of {summary.sample_count} ({summary.peak_bucket.pct}%)
                            </div>
                        )}
                    </div>

                    {ns && (
                        <>
                            <div style={cardStyle}>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Median (P50)</div>
                                <div style={{ fontSize: '1.25rem', fontWeight: 'bold', color: '#22c55e', marginTop: '0.25rem' }}>
                                    {ns.median}{unitSuffix}
                                </div>
                                <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>Mean: {ns.mean}{unitSuffix}</div>
                            </div>
                            <div style={cardStyle}>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>75th Percentile</div>
                                <div style={{ fontSize: '1.25rem', fontWeight: 'bold', color: 'var(--text-primary)', marginTop: '0.25rem' }}>
                                    {ns.p75}{unitSuffix}
                                </div>
                                <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>75% of observations ≤ this</div>
                            </div>
                            <div style={cardStyle}>
                                <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>85th / 90th Tail</div>
                                <div style={{ fontSize: '1.25rem', fontWeight: 'bold', color: '#eab308', marginTop: '0.25rem' }}>
                                    {ns.p85}{unitSuffix} / {ns.p90}{unitSuffix}
                                </div>
                                <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>Min {ns.min} · Max {ns.max}</div>
                            </div>
                        </>
                    )}
                </div>
            )}

            {/* Distribution Histogram */}
            <div style={cardStyle}>
                <h3 style={{ margin: '0 0 0.25rem 0', color: 'var(--text-primary)' }}>
                    Distribution — {metric.label}
                </h3>
                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                    Peak bar highlighted in aqua shows the highest-probability zone across your recorded samples.
                </div>
                {summary?.histogram?.length > 0 ? (
                    <div style={{ width: '100%', height: 270 }}>
                        <ResponsiveContainer>
                            <BarChart data={summary.histogram} margin={{ top: 8, right: 16, bottom: 5, left: 0 }}>
                                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" vertical={false} />
                                <XAxis dataKey="bucket" stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                <YAxis allowDecimals={false} stroke="var(--text-muted)" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                                <RechartsTooltip contentStyle={tooltipStyle} formatter={(v, _, props) => [`${v} samples (${props.payload.pct}%)`, metric.label]} />
                                <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                                    {summary.histogram.map((entry, idx) => (
                                        <Cell
                                            key={idx}
                                            fill={summary.peak_bucket && entry.bucket === summary.peak_bucket.bucket ? '#22d3ee' : 'rgba(59, 130, 246, 0.7)'}
                                        />
                                    ))}
                                </Bar>
                            </BarChart>
                        </ResponsiveContainer>
                    </div>
                ) : (
                    <p style={{ color: 'var(--text-muted)', textAlign: 'center', margin: '2.5rem 0' }}>
                        Log observations above (or upload an Excel sheet) to generate your distribution curve.
                    </p>
                )}
            </div>

            {/* Timeframe & Session Cross-Breakdowns */}
            {summary && summary.sample_count > 0 && (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.25rem' }}>
                    {[
                        ['Breakdown by Timeframe', summary.timeframe_breakdown],
                        ['Breakdown by Forex Session', summary.session_breakdown],
                    ].map(([title, rows]) => (
                        <div key={title} style={cardStyle}>
                            <h4 style={{ margin: '0 0 0.85rem 0', color: 'var(--text-primary)' }}>{title}</h4>
                            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
                                <thead>
                                    <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                                        <th style={{ padding: '0.45rem 0.35rem' }}>Group</th>
                                        <th style={{ padding: '0.45rem 0.35rem' }}>N</th>
                                        {summary.is_numeric ? (
                                            <>
                                                <th style={{ padding: '0.45rem 0.35rem' }}>Median</th>
                                                <th style={{ padding: '0.45rem 0.35rem' }}>Mean</th>
                                                <th style={{ padding: '0.45rem 0.35rem' }}>P85</th>
                                            </>
                                        ) : (
                                            <th style={{ padding: '0.45rem 0.35rem' }}>Most Common</th>
                                        )}
                                    </tr>
                                </thead>
                                <tbody>
                                    {(rows || []).map(row => (
                                        <tr key={row.group} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                            <td style={{ padding: '0.5rem 0.35rem', fontWeight: 600, color: 'var(--accent)' }}>{row.group.replace(/_/g, ' ')}</td>
                                            <td style={{ padding: '0.5rem 0.35rem' }}>{row.count} ({row.share_pct}%)</td>
                                            {summary.is_numeric ? (
                                                <>
                                                    <td style={{ padding: '0.5rem 0.35rem', fontWeight: 'bold' }}>{row.median}{unitSuffix}</td>
                                                    <td style={{ padding: '0.5rem 0.35rem' }}>{row.mean}{unitSuffix}</td>
                                                    <td style={{ padding: '0.5rem 0.35rem', color: '#eab308' }}>{row.p85}{unitSuffix}</td>
                                                </>
                                            ) : (
                                                <td style={{ padding: '0.5rem 0.35rem' }}>{row.top_value} ({row.top_share_pct}%)</td>
                                            )}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    ))}
                </div>
            )}

            {/* Extra Context Field Summaries */}
            {summary?.extra_field_summaries?.length > 0 && (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '1rem' }}>
                    {summary.extra_field_summaries.map(ef => (
                        <div key={ef.key} style={cardStyle}>
                            <div style={{ fontSize: '0.78rem', fontWeight: 'bold', color: 'var(--accent)', textTransform: 'uppercase', marginBottom: '0.5rem' }}>
                                {ef.label} (n={ef.count})
                            </div>
                            {ef.breakdown ? (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', fontSize: '0.82rem' }}>
                                    {ef.breakdown.map(b => (
                                        <div key={b.value} style={{ display: 'flex', justifyContent: 'space-between' }}>
                                            <span>{b.value}</span>
                                            <strong style={{ color: 'var(--text-primary)' }}>{b.count} ({b.pct}%)</strong>
                                        </div>
                                    ))}
                                </div>
                            ) : (
                                <div style={{ fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                                    Median: <strong>{ef.median}{ef.unit ? ` ${ef.unit}` : ''}</strong> · Mean: <strong>{ef.mean}</strong> · P85: <strong style={{ color: '#eab308' }}>{ef.p85}</strong>
                                </div>
                            )}
                        </div>
                    ))}
                </div>
            )}

            {/* Playbook Takeaways / Finalized Rule Conclusion */}
            <div style={{ ...cardStyle, borderLeft: '4px solid var(--accent)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
                    <h4 style={{ margin: 0, color: 'var(--accent)' }}>Playbook Takeaways &amp; Optimal Parameters</h4>
                    {!editingTakeaways && (
                        <button type="button" onClick={() => setEditingTakeaways(true)} style={{ background: 'transparent', border: '1px solid var(--accent)', color: 'var(--accent)', padding: '0.25rem 0.7rem', borderRadius: '4px', cursor: 'pointer', fontSize: '0.78rem' }}>
                            {study.conclusions ? 'Edit Takeaways' : '+ Add Takeaways'}
                        </button>
                    )}
                </div>
                {editingTakeaways ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                        <textarea
                            value={takeawaysText}
                            onChange={e => setTakeawaysText(e.target.value)}
                            placeholder="Write the exact rule you derived from this study (e.g., Optimal Fib limit at 55%; SL buffer = 0.45 ATR during London H1)..."
                            style={{ width: '100%', minHeight: '90px', padding: '0.65rem' }}
                        />
                        <div style={{ display: 'flex', gap: '0.6rem' }}>
                            <button type="button" onClick={handleSaveTakeaways} style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', padding: '0.45rem 1rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}>Save</button>
                            <button type="button" onClick={() => setEditingTakeaways(false)} style={{ background: 'transparent', border: '1px solid var(--border-color)', color: 'var(--text-muted)', padding: '0.45rem 0.9rem', borderRadius: '4px', cursor: 'pointer' }}>Cancel</button>
                        </div>
                    </div>
                ) : (
                    <div style={{ fontSize: '0.88rem', color: study.conclusions ? 'var(--text-primary)' : 'var(--text-muted)', whiteSpace: 'pre-wrap' }}>
                        {study.conclusions || 'Once you have 30+ samples, summarize the exact levels or thresholds here to feed into your CESTR strategy rules.'}
                    </div>
                )}
            </div>

            {/* Recorded Observations Ledger */}
            <div style={cardStyle}>
                <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)' }}>Recorded Observations ({samples.length})</h3>
                {samples.length === 0 ? (
                    <p style={{ color: 'var(--text-muted)', margin: 0 }}>No observations logged for the active filters.</p>
                ) : (
                    <div style={{ overflowX: 'auto' }}>
                        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem', textAlign: 'left' }}>
                            <thead>
                                <tr style={{ borderBottom: '1px solid var(--border-color)', color: 'var(--text-muted)' }}>
                                    <th style={{ padding: '0.55rem 0.45rem' }}>Chart Time (IST)</th>
                                    <th style={{ padding: '0.55rem 0.45rem' }}>TF</th>
                                    <th style={{ padding: '0.55rem 0.45rem' }}>Session</th>
                                    <th style={{ padding: '0.55rem 0.45rem' }}>Regime</th>
                                    <th style={{ padding: '0.55rem 0.45rem', color: 'var(--accent)' }}>{metric.label}</th>
                                    {(study.extra_fields || []).map(ef => (
                                        <th key={ef.key} style={{ padding: '0.55rem 0.45rem' }}>{ef.label}</th>
                                    ))}
                                    <th style={{ padding: '0.55rem 0.45rem' }}>Notes / Chart</th>
                                    <th style={{ padding: '0.55rem 0.45rem', textAlign: 'right' }}></th>
                                </tr>
                            </thead>
                            <tbody>
                                {samples.map(s => {
                                    const sc = SESSION_COLORS[s.forex_session] || SESSION_COLORS.London;
                                    return (
                                        <tr key={s.id} style={{ borderBottom: '1px solid var(--border-color)' }}>
                                            <td style={{ padding: '0.6rem 0.45rem', whiteSpace: 'nowrap', color: 'var(--text-secondary)' }}>
                                                {new Date(s.observed_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: true })}
                                            </td>
                                            <td style={{ padding: '0.6rem 0.45rem', fontWeight: 'bold' }}>{s.timeframe}</td>
                                            <td style={{ padding: '0.6rem 0.45rem' }}>
                                                {s.forex_session && (
                                                    <span style={{ padding: '0.12rem 0.45rem', borderRadius: '4px', fontSize: '0.7rem', fontWeight: 'bold', background: sc.bg, color: sc.text }}>
                                                        {s.forex_session.replace(/_/g, ' ')}
                                                    </span>
                                                )}
                                            </td>
                                            <td style={{ padding: '0.6rem 0.45rem', color: 'var(--text-secondary)' }}>{s.market_regime || '—'}</td>
                                            <td style={{ padding: '0.6rem 0.45rem', fontWeight: 'bold', color: 'var(--accent)' }}>
                                                {s.primary_value}{unitSuffix}
                                            </td>
                                            {(study.extra_fields || []).map(ef => (
                                                <td key={ef.key} style={{ padding: '0.6rem 0.45rem', color: 'var(--text-secondary)' }}>
                                                    {(s.extra_values || {})[ef.key] || '—'}
                                                </td>
                                            ))}
                                            <td style={{ padding: '0.6rem 0.45rem', color: 'var(--text-muted)', maxWidth: '220px' }}>
                                                <div>{s.notes || '—'}</div>
                                                {s.attachment_count > 0 && <SampleThumbnails sampleId={s.id} />}
                                            </td>
                                            <td style={{ padding: '0.6rem 0.45rem', textAlign: 'right' }}>
                                                <button type="button" onClick={() => handleDeleteSample(s.id)} title="Delete observation" style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.1rem' }}>
                                                    ×
                                                </button>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>
        </div>
    );
}
