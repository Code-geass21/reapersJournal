export const CESTR_PILLARS = [
    {
        id: 'condition',
        code: 'C',
        label: 'Condition',
        hint: 'Market context before setup (200 MA crossover, New LL, Fib 50–61.8%, Break >= 30%)',
        bg: 'rgba(168, 85, 247, 0.16)',
        text: '#c084fc',
        solid: '#9333ea',
    },
{
    id: 'entry',
    code: 'E',
    label: 'Entry',
    hint: 'Execution trigger (Engulfing, Directional Pressure, Liquidity Sweep, FVG)',
    bg: 'rgba(34, 197, 94, 0.16)',
    text: '#4ade80',
    solid: '#16a34a',
},
{
    id: 'stop',
    code: 'S',
    label: 'Stop',
    hint: 'Invalidation & SL placement (Below Swing Low, Behind OB, SL Buffer >= 5 pips)',
    bg: 'rgba(245, 158, 11, 0.16)',
    text: '#fbbf24',
    solid: '#d97706',
},
{
    id: 'target',
    code: 'T',
    label: 'Target',
    hint: 'Take profit & exit plan (External Liquidity, Key S/R, Min Target >= 2.5R)',
    bg: 'rgba(34, 211, 238, 0.16)',
    text: '#22d3ee',
    solid: '#0891b2',
},
{
    id: 'risk',
    code: 'R',
    label: 'Risk',
    hint: 'Setup-specific risk check (Spread <= 1.5 pips, No correlated pair open)',
    bg: 'rgba(239, 68, 68, 0.16)',
    text: '#f87171',
    solid: '#dc2626',
},
];

export const DATA_TYPES = [
    { id: 'boolean', label: 'Checkbox / True–False (or Custom Word)' },
    { id: 'percent', label: 'Percent (%)' },
    { id: 'number',  label: 'Number (with optional unit: pips, R, ATR...)' },
    { id: 'choice',  label: 'Choice / Pattern List (Dropdown / Pills)' },
    { id: 'text',    label: 'Custom Text / Keyword' },
];

export const NUMERIC_OPERATORS = [
    { id: '>=',      label: '>= (At least)' },
    { id: '<=',      label: '<= (At most)' },
    { id: '>',       label: '> (Greater than)' },
    { id: '<',       label: '< (Less than)' },
    { id: '=',       label: '= (Exactly)' },
    { id: 'between', label: 'Between (Min – Max)' },
];

export const TEXT_OPERATORS = [
    { id: 'equals',   label: 'Matches exact word' },
{ id: 'contains', label: 'Contains keyword' },
{ id: 'any',      label: 'Any non-empty note/word' },
];

export function canonicalPillar(ruleType) {
    const rt = String(ruleType || 'condition').toLowerCase();
    if (rt === 'filter') return 'condition';
    if (rt === 'exit') return 'target';
    return CESTR_PILLARS.some(p => p.id === rt) ? rt : 'condition';
}

export function getPillarMeta(ruleType) {
    const id = canonicalPillar(ruleType);
    return CESTR_PILLARS.find(p => p.id === id) || CESTR_PILLARS[0];
}

export function getRuleDataType(rule) {
    return rule?.params?.data_type || 'boolean';
}

export function formatRuleSpec(rule) {
    const p = rule?.params || {};
    const dt = p.data_type;
    if (!dt) {
        const legacyKeys = Object.keys(p);
        if (legacyKeys.length > 0) {
            return legacyKeys.map(k => `${k}: ${JSON.stringify(p[k])}`).join(' · ');
        }
        return 'Checkbox';
    }
    if (dt === 'boolean') {
        const t = p.true_label || 'True';
        const f = p.false_label || 'False';
        return p.true_label || p.false_label ? `${t} / ${f}` : 'Checkbox (True / False)';
    }
    if (dt === 'percent' || dt === 'number') {
        const unit = dt === 'percent' ? '%' : (p.unit || '');
        const suffix = unit === '%' ? '%' : (unit ? ` ${unit}` : '');
        const op = p.operator || '>=';
        if (op === 'between') {
            return `Between ${p.target_value}${suffix} and ${p.target_max}${suffix}`;
        }
        return `${op} ${p.target_value}${suffix}`;
    }
    if (dt === 'choice') {
        const opts = p.options || [];
        if (p.match_mode === 'exact' && p.target_value) return `Must be: ${p.target_value}`;
        return `Options: ${opts.join(' · ')}`;
    }
    if (dt === 'text') {
        const op = p.operator || 'any';
        if (op === 'equals') return `Word = "${p.target_value || ''}"`;
        if (op === 'contains') return `Contains "${p.target_value || ''}"`;
        return 'Any custom word / note';
    }
    return '';
}

export function evaluateRuleClient(rule, actualValue, passedFlag) {
    const p = rule?.params || {};
    const dt = p.data_type || 'boolean';
    const clean = actualValue !== null && actualValue !== undefined ? String(actualValue).trim() : '';

    if (dt === 'boolean') {
        return { passed: Boolean(passedFlag), hasInput: Boolean(passedFlag) || clean !== '' };
    }

    if (dt === 'percent' || dt === 'number') {
        if (!clean) return { passed: false, hasInput: false };
        const stripped = clean.replace(/%$/, '').trim();
        const num = Number(stripped);
        if (!Number.isFinite(num)) return { passed: false, hasInput: true };
        const op = p.operator || '>=';
        const tv = Number(p.target_value);
        const tmax = p.target_max !== undefined && p.target_max !== null ? Number(p.target_max) : tv;
        let ok = false;
        if (op === '>=') ok = num >= tv;
        else if (op === '<=') ok = num <= tv;
        else if (op === '>') ok = num > tv;
        else if (op === '<') ok = num < tv;
        else if (op === '=') ok = Math.abs(num - tv) < 1e-9;
        else if (op === 'between') ok = num >= tv && num <= tmax;
        return { passed: ok, hasInput: true };
    }

    if (dt === 'choice') {
        if (!clean) return { passed: false, hasInput: false };
        const opts = (p.options || []).map(o => String(o).trim().toLowerCase());
        const low = clean.toLowerCase();
        const ok = (p.match_mode === 'exact' && p.target_value)
        ? low === String(p.target_value).trim().toLowerCase()
        : opts.includes(low);
        return { passed: ok, hasInput: true };
    }

    if (dt === 'text') {
        if (!clean) return { passed: false, hasInput: false };
        const op = p.operator || 'any';
        const tv = String(p.target_value || '').trim().toLowerCase();
        let ok = false;
        if (op === 'equals') ok = clean.toLowerCase() === tv;
        else if (op === 'contains') ok = clean.toLowerCase().includes(tv);
        else ok = clean.length > 0;
        return { passed: ok, hasInput: true };
    }

    return { passed: Boolean(passedFlag), hasInput: Boolean(passedFlag) };
}
