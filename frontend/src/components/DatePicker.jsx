import React, { useState, useEffect, useRef } from 'react';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const FULL_MONTHS = [
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'
];
const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'];

function getNowISTParts() {
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Kolkata',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    }).formatToParts(new Date());
    const get = (t) => parseInt(parts.find(p => p.type === t)?.value || '0', 10);
    const rawH = get('hour');
    return {
        year: get('year'),
        month: get('month') - 1, // 0-11
        day: get('day'),
        hour: rawH === 24 ? 0 : rawH,
        minute: get('minute'),
    };
}

const pad2 = (n) => String(n).padStart(2, '0');

function formatDateYMD(year, month0, day) {
    return `${year}-${pad2(month0 + 1)}-${pad2(day)}`;
}

function parseYMD(ymd) {
    if (!ymd || typeof ymd !== 'string') return null;
    const [datePart] = ymd.split('T');
    const [y, m, d] = datePart.split('-').map(Number);
    if (!y || !m || !d) return null;
    return { year: y, month: m - 1, day: d };
}

function parseDateTimeValue(val) {
    if (!val || typeof val !== 'string') return null;
    const [datePart, timePart] = val.split('T');
    const d = parseYMD(datePart);
    if (!d) return null;
    if (!timePart) return { ...d, hour: 0, minute: 0 };
    const [hh, mm] = timePart.split(':').map(Number);
    return {
        ...d,
        hour: Number.isFinite(hh) ? hh : 0,
        minute: Number.isFinite(mm) ? mm : 0,
    };
}

function formatDisplayDate(ymd) {
    const p = parseYMD(ymd);
    if (!p) return '';
    return `${pad2(p.day)} ${MONTHS[p.month]} ${p.year}`;
}

function formatDisplayDateTime(val) {
    const p = parseDateTimeValue(val);
    if (!p) return '';
    const period = p.hour >= 12 ? 'PM' : 'AM';
    const h12 = p.hour % 12 === 0 ? 12 : p.hour % 12;
    return `${pad2(p.day)} ${MONTHS[p.month]} ${p.year}, ${pad2(h12)}:${pad2(p.minute)} ${period}`;
}

function CalendarIcon() {
    return (
        <svg
            width="15"
            height="15"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            style={{ flexShrink: 0, color: 'var(--accent)' }}
        >
            <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
            <line x1="16" y1="2" x2="16" y2="6" />
            <line x1="8" y1="2" x2="8" y2="6" />
            <line x1="3" y1="10" x2="21" y2="10" />
        </svg>
    );
}

function CalendarGrid({ viewYear, viewMonth, selectedYMD, todayYMD, onSelectDay, onChangeMonth }) {
    const firstWeekday = (new Date(Date.UTC(viewYear, viewMonth, 1)).getUTCDay() + 6) % 7; // 0 = Mon
    const daysInMonth = new Date(Date.UTC(viewYear, viewMonth + 1, 0)).getUTCDate();

    const cells = [];
    for (let i = 0; i < firstWeekday; i++) cells.push(null);
    for (let d = 1; d <= daysInMonth; d++) cells.push(d);

    const prevMonth = () => {
        if (viewMonth === 0) onChangeMonth(viewYear - 1, 11);
        else onChangeMonth(viewYear, viewMonth - 1);
    };

    const nextMonth = () => {
        if (viewMonth === 11) onChangeMonth(viewYear + 1, 0);
        else onChangeMonth(viewYear, viewMonth + 1);
    };

    const navBtn = {
        background: 'var(--bg-color)',
        border: '1px solid var(--border-color)',
        color: 'var(--text-primary)',
        width: '28px',
        height: '28px',
        borderRadius: '4px',
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontWeight: 'bold',
        fontSize: '0.9rem',
    };

    const currentYear = getNowISTParts().year;
    const years = [];
    for (let y = currentYear - 10; y <= currentYear + 2; y++) years.push(y);

    return (
        <div>
            {/* Month / Year Header */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem', marginBottom: '0.65rem' }}>
                <button type="button" onClick={prevMonth} style={navBtn} title="Previous Month">‹</button>
                <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center' }}>
                    <select
                        value={viewMonth}
                        onChange={e => onChangeMonth(viewYear, parseInt(e.target.value, 10))}
                        style={{ padding: '0.22rem 0.4rem', fontSize: '0.8rem', fontWeight: 'bold' }}
                    >
                        {FULL_MONTHS.map((m, idx) => (
                            <option key={m} value={idx}>{m}</option>
                        ))}
                    </select>
                    <select
                        value={viewYear}
                        onChange={e => onChangeMonth(parseInt(e.target.value, 10), viewMonth)}
                        style={{ padding: '0.22rem 0.4rem', fontSize: '0.8rem', fontWeight: 'bold' }}
                    >
                        {years.map(y => (
                            <option key={y} value={y}>{y}</option>
                        ))}
                    </select>
                </div>
                <button type="button" onClick={nextMonth} style={navBtn} title="Next Month">›</button>
            </div>

            {/* Weekday Header */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: '2px', marginBottom: '4px' }}>
                {WEEKDAYS.map(w => (
                    <div key={w} style={{ textAlign: 'center', fontSize: '0.7rem', fontWeight: 'bold', color: 'var(--text-muted)', padding: '2px 0' }}>
                        {w}
                    </div>
                ))}
            </div>

            {/* Days Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: '3px' }}>
                {cells.map((day, idx) => {
                    if (!day) return <div key={`empty-${idx}`} />;
                    const ymd = formatDateYMD(viewYear, viewMonth, day);
                    const isSelected = ymd === selectedYMD;
                    const isToday = ymd === todayYMD;
                    return (
                        <button
                            key={ymd}
                            type="button"
                            onClick={() => onSelectDay(ymd)}
                            style={{
                                height: '30px',
                                borderRadius: '5px',
                                border: isToday && !isSelected ? '1px solid var(--accent)' : '1px solid transparent',
                                background: isSelected ? 'var(--accent)' : 'transparent',
                                color: isSelected ? '#0f172a' : (isToday ? 'var(--accent)' : 'var(--text-primary)'),
                                fontWeight: (isSelected || isToday) ? 'bold' : 'normal',
                                fontSize: '0.8rem',
                                cursor: 'pointer',
                                padding: 0,
                            }}
                        >
                            {day}
                        </button>
                    );
                })}
            </div>
        </div>
    );
}

/**
 * Single Date Picker (YYYY-MM-DD)
 */
export function DatePicker({
    value = '',
    onChange,
    placeholder = 'Select date',
    clearable = false,
    disabled = false,
    align = 'left',
    height = '38px',
}) {
    const nowIST = getNowISTParts();
    const parsed = parseYMD(value);
    const [isOpen, setIsOpen] = useState(false);
    const [viewYear, setViewYear] = useState(parsed?.year ?? nowIST.year);
    const [viewMonth, setViewMonth] = useState(parsed?.month ?? nowIST.month);
    const containerRef = useRef(null);

    useEffect(() => {
        const p = parseYMD(value);
        if (p) {
            setViewYear(p.year);
            setViewMonth(p.month);
        }
    }, [value]);

    useEffect(() => {
        if (!isOpen) return;
        const onDocClick = (e) => {
            if (containerRef.current && !containerRef.current.contains(e.target)) setIsOpen(false);
        };
        const onKey = (e) => {
            if (e.key === 'Escape') setIsOpen(false);
        };
        document.addEventListener('mousedown', onDocClick);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDocClick);
            document.removeEventListener('keydown', onKey);
        };
    }, [isOpen]);

    const todayYMD = formatDateYMD(nowIST.year, nowIST.month, nowIST.day);

    return (
        <div ref={containerRef} style={{ position: 'relative', width: '100%' }}>
            <button
                type="button"
                disabled={disabled}
                onClick={() => !disabled && setIsOpen(o => !o)}
                style={{
                    width: '100%',
                    height,
                    padding: '0 0.65rem',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '0.45rem',
                    background: 'var(--bg-color)',
                    color: value ? 'var(--text-primary)' : 'var(--text-muted)',
                    border: `1px solid ${isOpen ? 'var(--accent)' : 'var(--border-color)'}`,
                    borderRadius: '4px',
                    cursor: disabled ? 'not-allowed' : 'pointer',
                    opacity: disabled ? 0.6 : 1,
                    fontSize: '0.875rem',
                }}
            >
                <span style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', minWidth: 0 }}>
                    <CalendarIcon />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {value ? formatDisplayDate(value) : placeholder}
                    </span>
                </span>
                {clearable && value && !disabled ? (
                    <span
                        onClick={(e) => { e.stopPropagation(); onChange(''); }}
                        title="Clear date"
                        style={{ color: 'var(--text-muted)', fontSize: '1rem', lineHeight: 1, padding: '0 2px' }}
                    >
                        ×
                    </span>
                ) : (
                    <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>▼</span>
                )}
            </button>

            {isOpen && (
                <div style={{
                    position: 'absolute',
                    top: 'calc(100% + 6px)',
                    [align === 'right' ? 'right' : 'left']: 0,
                    width: '272px',
                    padding: '0.85rem',
                    background: 'var(--bg-panel)',
                    border: '1px solid var(--border-color)',
                    borderRadius: '8px',
                    boxShadow: '0 12px 30px rgba(0, 0, 0, 0.5)',
                    zIndex: 250,
                }}>
                    <CalendarGrid
                        viewYear={viewYear}
                        viewMonth={viewMonth}
                        selectedYMD={value}
                        todayYMD={todayYMD}
                        onChangeMonth={(y, m) => { setViewYear(y); setViewMonth(m); }}
                        onSelectDay={(ymd) => {
                            onChange(ymd);
                            setIsOpen(false);
                        }}
                    />

                    <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '0.65rem', paddingTop: '0.55rem', borderTop: '1px solid var(--border-color)' }}>
                        <button
                            type="button"
                            onClick={() => {
                                const t = getNowISTParts();
                                const ymd = formatDateYMD(t.year, t.month, t.day);
                                setViewYear(t.year);
                                setViewMonth(t.month);
                                onChange(ymd);
                                setIsOpen(false);
                            }}
                            style={{ background: 'transparent', border: 'none', color: 'var(--accent)', fontSize: '0.78rem', fontWeight: 'bold', cursor: 'pointer', padding: 0 }}
                        >
                            Today (IST)
                        </button>
                        {clearable && value && (
                            <button
                                type="button"
                                onClick={() => { onChange(''); setIsOpen(false); }}
                                style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', fontSize: '0.78rem', cursor: 'pointer', padding: 0 }}
                            >
                                Clear
                            </button>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
}

/**
 * IST Date & Time Picker (YYYY-MM-DDTHH:mm)
 */
export function DateTimePicker({
    value = '',
    onChange,
    disabled = false,
    align = 'left',
    height = '38px',
}) {
    const nowIST = getNowISTParts();
    const parsed = parseDateTimeValue(value) || nowIST;
    const [isOpen, setIsOpen] = useState(false);
    const [viewYear, setViewYear] = useState(parsed.year);
    const [viewMonth, setViewMonth] = useState(parsed.month);
    const containerRef = useRef(null);

    useEffect(() => {
        const p = parseDateTimeValue(value);
        if (p) {
            setViewYear(p.year);
            setViewMonth(p.month);
        }
    }, [value]);

    useEffect(() => {
        if (!isOpen) return;
        const onDocClick = (e) => {
            if (containerRef.current && !containerRef.current.contains(e.target)) setIsOpen(false);
        };
        const onKey = (e) => {
            if (e.key === 'Escape') setIsOpen(false);
        };
        document.addEventListener('mousedown', onDocClick);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDocClick);
            document.removeEventListener('keydown', onKey);
        };
    }, [isOpen]);

    const current = parseDateTimeValue(value) || nowIST;
    const selectedYMD = formatDateYMD(current.year, current.month, current.day);
    const todayYMD = formatDateYMD(nowIST.year, nowIST.month, nowIST.day);

    const period = current.hour >= 12 ? 'PM' : 'AM';
    const hour12 = current.hour % 12 === 0 ? 12 : current.hour % 12;

    const emitDateTime = (ymd, h24, min) => {
        onChange(`${ymd}T${pad2(h24)}:${pad2(min)}`);
    };

    const handleHour12Change = (newH12) => {
        let h24 = newH12 % 12;
        if (period === 'PM') h24 += 12;
        emitDateTime(selectedYMD, h24, current.minute);
    };

    const handlePeriodChange = (newPeriod) => {
        if (newPeriod === period) return;
        const h24 = newPeriod === 'PM' ? (current.hour + 12) % 24 : (current.hour + 12) % 24;
        emitDateTime(selectedYMD, h24, current.minute);
    };

    const hours12List = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
    const minutesList = Array.from({ length: 60 }, (_, i) => i);

    return (
        <div ref={containerRef} style={{ position: 'relative', width: '100%' }}>
            <button
                type="button"
                disabled={disabled}
                onClick={() => !disabled && setIsOpen(o => !o)}
                style={{
                    width: '100%',
                    height,
                    padding: '0 0.65rem',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '0.45rem',
                    background: 'var(--bg-color)',
                    color: value ? 'var(--text-primary)' : 'var(--text-muted)',
                    border: `1px solid ${isOpen ? 'var(--accent)' : 'var(--border-color)'}`,
                    borderRadius: '4px',
                    cursor: disabled ? 'not-allowed' : 'pointer',
                    opacity: disabled ? 0.6 : 1,
                    fontSize: '0.85rem',
                }}
            >
                <span style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', minWidth: 0 }}>
                    <CalendarIcon />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {value ? formatDisplayDateTime(value) : 'Select date & time'}
                    </span>
                </span>
                <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>▼</span>
            </button>

            {isOpen && (
                <div style={{
                    position: 'absolute',
                    top: 'calc(100% + 6px)',
                    [align === 'right' ? 'right' : 'left']: 0,
                    width: '286px',
                    padding: '0.85rem',
                    background: 'var(--bg-panel)',
                    border: '1px solid var(--border-color)',
                    borderRadius: '8px',
                    boxShadow: '0 12px 30px rgba(0, 0, 0, 0.5)',
                    zIndex: 250,
                }}>
                    <CalendarGrid
                        viewYear={viewYear}
                        viewMonth={viewMonth}
                        selectedYMD={selectedYMD}
                        todayYMD={todayYMD}
                        onChangeMonth={(y, m) => { setViewYear(y); setViewMonth(m); }}
                        onSelectDay={(ymd) => emitDateTime(ymd, current.hour, current.minute)}
                    />

                    {/* IST Time Selector */}
                    <div style={{
                        marginTop: '0.7rem',
                        paddingTop: '0.65rem',
                        borderTop: '1px solid var(--border-color)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '0.4rem',
                    }}>
                        <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', fontWeight: 'bold' }}>Time (IST)</span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
                            <select
                                value={hour12}
                                onChange={e => handleHour12Change(parseInt(e.target.value, 10))}
                                style={{ padding: '0.28rem 0.35rem', fontSize: '0.82rem', fontWeight: 'bold' }}
                            >
                                {hours12List.map(h => (
                                    <option key={h} value={h}>{pad2(h)}</option>
                                ))}
                            </select>
                            <span style={{ color: 'var(--text-muted)', fontWeight: 'bold' }}>:</span>
                            <select
                                value={current.minute}
                                onChange={e => emitDateTime(selectedYMD, current.hour, parseInt(e.target.value, 10))}
                                style={{ padding: '0.28rem 0.35rem', fontSize: '0.82rem', fontWeight: 'bold' }}
                            >
                                {minutesList.map(m => (
                                    <option key={m} value={m}>{pad2(m)}</option>
                                ))}
                            </select>
                            <div style={{ display: 'flex', border: '1px solid var(--border-color)', borderRadius: '4px', overflow: 'hidden' }}>
                                {['AM', 'PM'].map(p => (
                                    <button
                                        key={p}
                                        type="button"
                                        onClick={() => handlePeriodChange(p)}
                                        style={{
                                            padding: '0.28rem 0.45rem',
                                            fontSize: '0.72rem',
                                            fontWeight: 'bold',
                                            border: 'none',
                                            cursor: 'pointer',
                                            background: period === p ? 'var(--accent)' : 'var(--bg-color)',
                                            color: period === p ? '#0f172a' : 'var(--text-muted)',
                                        }}
                                    >
                                        {p}
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>

                    {/* Footer: Now (IST) + Done */}
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '0.65rem', paddingTop: '0.55rem', borderTop: '1px solid var(--border-color)' }}>
                        <button
                            type="button"
                            onClick={() => {
                                const t = getNowISTParts();
                                const ymd = formatDateYMD(t.year, t.month, t.day);
                                setViewYear(t.year);
                                setViewMonth(t.month);
                                emitDateTime(ymd, t.hour, t.minute);
                            }}
                            style={{ background: 'transparent', border: 'none', color: 'var(--accent)', fontSize: '0.78rem', fontWeight: 'bold', cursor: 'pointer', padding: 0 }}
                        >
                            Now (IST)
                        </button>
                        <button
                            type="button"
                            onClick={() => setIsOpen(false)}
                            style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', borderRadius: '4px', padding: '0.28rem 0.75rem', fontSize: '0.78rem', fontWeight: 'bold', cursor: 'pointer' }}
                        >
                            Done
                        </button>
                    </div>
                </div>
            )}
        </div>
    );
}

/**
 * Compact Dashboard Date Range Picker with IST Quick Presets
 */
export function DateRangePicker({ startDate = '', endDate = '', onChange, align = 'right' }) {
    const [isOpen, setIsOpen] = useState(false);
    const containerRef = useRef(null);

    useEffect(() => {
        if (!isOpen) return;
        const onDocClick = (e) => {
            if (containerRef.current && !containerRef.current.contains(e.target)) setIsOpen(false);
        };
        const onKey = (e) => {
            if (e.key === 'Escape') setIsOpen(false);
        };
        document.addEventListener('mousedown', onDocClick);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDocClick);
            document.removeEventListener('keydown', onKey);
        };
    }, [isOpen]);

    const applyPreset = (preset) => {
        const t = getNowISTParts();
        const todayStr = formatDateYMD(t.year, t.month, t.day);
        if (preset === 'all') {
            onChange({ startDate: '', endDate: '' });
            setIsOpen(false);
        } else if (preset === 'today') {
            onChange({ startDate: todayStr, endDate: todayStr });
            setIsOpen(false);
        } else if (preset === '7d') {
            const d = new Date(Date.UTC(t.year, t.month, t.day - 6));
            onChange({ startDate: formatDateYMD(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()), endDate: todayStr });
            setIsOpen(false);
        } else if (preset === 'month') {
            onChange({ startDate: formatDateYMD(t.year, t.month, 1), endDate: todayStr });
            setIsOpen(false);
        } else if (preset === '30d') {
            const d = new Date(Date.UTC(t.year, t.month, t.day - 29));
            onChange({ startDate: formatDateYMD(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()), endDate: todayStr });
            setIsOpen(false);
        }
    };

    let triggerLabel = 'All Time';
    if (startDate && endDate) {
        triggerLabel = startDate === endDate
            ? formatDisplayDate(startDate)
            : `${formatDisplayDate(startDate)} – ${formatDisplayDate(endDate)}`;
    } else if (startDate) {
        triggerLabel = `From ${formatDisplayDate(startDate)}`;
    } else if (endDate) {
        triggerLabel = `Until ${formatDisplayDate(endDate)}`;
    }

    const presetBtn = {
        padding: '0.28rem 0.55rem',
        fontSize: '0.74rem',
        borderRadius: '4px',
        background: 'var(--bg-color)',
        border: '1px solid var(--border-color)',
        color: 'var(--text-secondary)',
        cursor: 'pointer',
    };

    return (
        <div ref={containerRef} style={{ position: 'relative', display: 'inline-block', minWidth: '185px' }}>
            <button
                type="button"
                onClick={() => setIsOpen(o => !o)}
                style={{
                    width: '100%',
                    height: '36px',
                    padding: '0 0.7rem',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '0.5rem',
                    background: 'var(--bg-color)',
                    color: (startDate || endDate) ? 'var(--text-primary)' : 'var(--text-secondary)',
                    border: `1px solid ${isOpen ? 'var(--accent)' : 'var(--border-color)'}`,
                    borderRadius: '4px',
                    cursor: 'pointer',
                    fontSize: '0.85rem',
                    fontWeight: 500,
                }}
            >
                <span style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', minWidth: 0 }}>
                    <CalendarIcon />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{triggerLabel}</span>
                </span>
                <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>▼</span>
            </button>

            {isOpen && (
                <div style={{
                    position: 'absolute',
                    top: 'calc(100% + 6px)',
                    [align === 'right' ? 'right' : 'left']: 0,
                    width: '330px',
                    padding: '0.9rem',
                    background: 'var(--bg-panel)',
                    border: '1px solid var(--border-color)',
                    borderRadius: '8px',
                    boxShadow: '0 12px 30px rgba(0, 0, 0, 0.5)',
                    zIndex: 250,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.8rem',
                }}>
                    {/* Quick IST Presets */}
                    <div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '0.35rem', textTransform: 'uppercase' }}>
                            Quick Ranges (IST)
                        </div>
                        <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                            <button type="button" onClick={() => applyPreset('all')} style={presetBtn}>All Time</button>
                            <button type="button" onClick={() => applyPreset('today')} style={presetBtn}>Today</button>
                            <button type="button" onClick={() => applyPreset('7d')} style={presetBtn}>Last 7D</button>
                            <button type="button" onClick={() => applyPreset('month')} style={presetBtn}>This Month</button>
                            <button type="button" onClick={() => applyPreset('30d')} style={presetBtn}>Last 30D</button>
                        </div>
                    </div>

                    {/* Custom From / To Pickers */}
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.65rem' }}>
                        <div>
                            <label style={{ display: 'block', fontSize: '0.74rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>From (IST)</label>
                            <DatePicker
                                value={startDate}
                                onChange={(val) => onChange({ startDate: val, endDate })}
                                placeholder="Start date"
                                clearable
                                height="34px"
                            />
                        </div>
                        <div>
                            <label style={{ display: 'block', fontSize: '0.74rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>To (IST)</label>
                            <DatePicker
                                value={endDate}
                                onChange={(val) => onChange({ startDate, endDate: val })}
                                placeholder="End date"
                                clearable
                                align="right"
                                height="34px"
                            />
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
