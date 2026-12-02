import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import api from '../utils/api';
import { DatePicker } from '../components/DatePicker';
import { useConfirm } from '../components/ConfirmModal';
import {
    CESTR_PILLARS, DATA_TYPES, NUMERIC_OPERATORS, TEXT_OPERATORS,
    canonicalPillar, getPillarMeta, formatRuleSpec
} from '../utils/cestr';

function DualUnitInput({
    label,
    value,
    unit,
    capitalBase,
    pctPlaceholder = 'e.g. 1.0',
    usdPlaceholder = 'e.g. 100',
    onChange,
}) {
    const handleUnitSwitch = (nextUnit) => {
        if (nextUnit === unit) return;
        let nextVal = value;
        const num = parseFloat(value);
        if (!isNaN(num) && num > 0 && capitalBase > 0) {
            if (nextUnit === 'usd') {
                nextVal = ((capitalBase * num) / 100).toFixed(2);
            } else {
                nextVal = ((num / capitalBase) * 100).toFixed(2);
            }
        }
        onChange({ value: nextVal, unit: nextUnit });
    };

    const num = parseFloat(value);
    let hint = null;
    if (!isNaN(num) && num > 0) {
        if (capitalBase > 0) {
            hint = unit === 'pct'
                ? `≈ $${((capitalBase * num) / 100).toFixed(2)} of $${capitalBase.toFixed(2)}`
                : `≈ ${((num / capitalBase) * 100).toFixed(2)}% of $${capitalBase.toFixed(2)}`;
        } else {
            hint = unit === 'pct'
                ? 'Add a deposit to preview $ value'
                : 'Add a deposit to preview % value';
        }
    }

    const segBtn = (active) => ({
        padding: '0.45rem 0.55rem',
        fontSize: '0.75rem',
        fontWeight: 'bold',
        border: 'none',
        cursor: 'pointer',
        background: active ? 'var(--accent)' : 'transparent',
        color: active ? '#0f172a' : 'var(--text-muted)',
        lineHeight: 1,
    });

    return (
        <div>
            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                {label}
            </label>
            <div style={{
                display: 'flex',
                alignItems: 'stretch',
                background: 'var(--bg-color)',
                border: '1px solid var(--border-color)',
                borderRadius: '4px',
                overflow: 'hidden'
            }}>
                <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    max={unit === 'pct' ? '100' : undefined}
                    value={value}
                    onChange={e => onChange({ value: e.target.value, unit })}
                    placeholder={unit === 'pct' ? pctPlaceholder : usdPlaceholder}
                    style={{
                        flex: 1,
                        minWidth: 0,
                        padding: '0.45rem 0.5rem',
                        background: 'transparent',
                        color: 'var(--text-primary)',
                        border: 'none',
                        outline: 'none'
                    }}
                />
                <div style={{ display: 'flex', borderLeft: '1px solid var(--border-color)', flexShrink: 0 }}>
                    <button type="button" onClick={() => handleUnitSwitch('pct')} style={segBtn(unit === 'pct')} title="Percentage of capital">
                        %
                    </button>
                    <button type="button" onClick={() => handleUnitSwitch('usd')} style={segBtn(unit === 'usd')} title="Fixed USD amount">
                        $
                    </button>
                </div>
            </div>
            {hint && (
                <div style={{ fontSize: '0.7rem', color: capitalBase > 0 ? 'var(--accent)' : 'var(--text-muted)', marginTop: '2px' }}>
                    {hint}
                </div>
            )}
        </div>
    );
}

export default function StrategyDetail() {
    const confirm = useConfirm();
    const { id } = useParams();
    const [strategy, setStrategy] = useState(null);
    const [rules, setRules] = useState([]);
    const [deposits, setDeposits] = useState([]);
    const [balanceData, setBalanceData] = useState({
        net_funding: 0, realized_pnl: 0, total_balance: 0,
        deposit_count: 0, withdrawal_count: 0,
        total_deposited: 0, total_withdrawn: 0,
        last_deposit_date: null, last_withdrawal_date: null,
    });

    const CONTACT_MODES = ['Live Chat', 'Email', 'Phone', 'WhatsApp', 'Telegram', 'Support Ticket'];
    const [isBrokerOpen, setIsBrokerOpen] = useState(false);
    const [savingBroker, setSavingBroker] = useState(false);
    const [brokerForm, setBrokerForm] = useState({
        broker_name: '',
        account_type: '',
        leverage: '',
        trading_platform: '',
        server_name: '',
        account_currency: 'USD',
        login_id: '',
        portal_email: '',
        regulated_in: '',
        license_number: '',
        trust_score: '',
        trust_score_source: '',
        avg_withdrawal_time: '',
        prior_deposit_count: '0',
        prior_withdrawal_count: '0',
        website_url: '',
        support_phone: '',
        support_email: '',
        support_address: '',
        contact_modes: [],
        extra_notes: '',
        new_broker_password: '',
    });
    const [revealedPassword, setRevealedPassword] = useState(null);
    const [revealPromptOpen, setRevealPromptOpen] = useState(false);
    const [revealAccountPwd, setRevealAccountPwd] = useState('');
    const [revealing, setRevealing] = useState(false);

    const [riskStatus, setRiskStatus] = useState(null);
    const [isRiskOpen, setIsRiskOpen] = useState(false);
    const [savingRisk, setSavingRisk] = useState(false);
    const [riskForm, setRiskForm] = useState({
        capital_base: 'current_balance',
        enforcement_mode: 'warn',
        max_risk_per_trade: { value: '', unit: 'pct' },
        requires_sl: false,
        min_rr: '',
        max_lot_size: '',
        max_open_risk: { value: '', unit: 'pct' },
        max_concurrent_trades: '',
        max_open_lots: '',
        max_open_trades_per_pair: '',
        max_trades_per_day: '',
        max_daily_loss: { value: '', unit: 'usd' },
        max_weekly_loss: { value: '', unit: 'usd' },
        daily_profit_cap: { value: '', unit: 'usd' },
        max_consecutive_losses: '',
        cooldown_after_loss_mins: '',
        allowed_sessions: [],
        news_buffer_mins: '',
        max_drawdown: { value: '', unit: 'pct' },
    });

    const SESSIONS = ['Tokyo', 'London', 'London_NY_Overlap', 'New_York', 'Sydney'];

    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    const EMPTY_RULE_FORM = {
        rule_type: 'condition',
        label: '',
        is_required: true,
        data_type: 'boolean',
        operator: '>=',
        target_value: '',
        target_max: '',
        unit: '',
        options_text: '',
        match_mode: 'any',
        true_label: '',
        false_label: '',
    };

    const [isRuleFormOpen, setIsRuleFormOpen] = useState(false);
    const [editingRuleId, setEditingRuleId] = useState(null);
    const [ruleForm, setRuleForm] = useState(EMPTY_RULE_FORM);

    const [isDepositFormOpen, setIsDepositFormOpen] = useState(false);
    const [newDeposit, setNewDeposit] = useState({
        amount: '',
        kind: 'deposit',
        date: new Date().toISOString().split('T')[0],
        note: ''
    });

    const fetchData = async () => {
        try {
            const [stratRes, rulesRes, depositsRes, balanceRes, riskRes] = await Promise.all([
                api.get(`/strategies/`),
                api.get(`/strategies/${id}/rules`),
                api.get(`/strategies/${id}/deposits`),
                api.get(`/strategies/${id}/balance`),
                api.get(`/strategies/${id}/risk-status`)
            ]);

            const foundStrategy = stratRes.data.find(s => s.id === parseInt(id));
            if (!foundStrategy) throw new Error("Strategy not found");

            setStrategy(foundStrategy);
            setRules(rulesRes.data);
            setDeposits(depositsRes.data);
            setBalanceData(balanceRes.data);
            setRiskStatus(riskRes.data);

            const rc = foundStrategy.risk_config || {};
            const strVal = (v) => (v === null || v === undefined ? '' : String(v));
            const hydrateDual = (pctVal, usdVal, defaultUnit) => {
                if (pctVal !== null && pctVal !== undefined) return { value: String(pctVal), unit: 'pct' };
                if (usdVal !== null && usdVal !== undefined) return { value: String(usdVal), unit: 'usd' };
                return { value: '', unit: defaultUnit };
            };

            setRiskForm({
                capital_base: rc.capital_base || 'current_balance',
                enforcement_mode: rc.enforcement_mode || 'warn',
                max_risk_per_trade: hydrateDual(rc.max_risk_pct_per_trade, rc.max_risk_usd_per_trade, 'pct'),
                requires_sl: Boolean(rc.requires_sl),
                min_rr: strVal(rc.min_rr),
                max_lot_size: strVal(rc.max_lot_size),
                max_open_risk: hydrateDual(rc.max_open_risk_pct, rc.max_open_risk_usd, 'pct'),
                max_concurrent_trades: strVal(rc.max_concurrent_trades),
                max_open_lots: strVal(rc.max_open_lots),
                max_open_trades_per_pair: strVal(rc.max_open_trades_per_pair),
                max_trades_per_day: strVal(rc.max_trades_per_day),
                max_daily_loss: hydrateDual(rc.max_daily_loss_pct, rc.max_daily_loss_usd, 'usd'),
                max_weekly_loss: hydrateDual(rc.max_weekly_loss_pct, rc.max_weekly_loss_usd, 'usd'),
                daily_profit_cap: hydrateDual(rc.daily_profit_cap_pct, rc.daily_profit_cap_usd, 'usd'),
                max_consecutive_losses: strVal(rc.max_consecutive_losses),
                cooldown_after_loss_mins: strVal(rc.cooldown_after_loss_mins),
                allowed_sessions: Array.isArray(rc.allowed_sessions) ? rc.allowed_sessions : [],
                news_buffer_mins: strVal(rc.news_buffer_mins),
                max_drawdown: hydrateDual(rc.max_drawdown_pct, rc.max_drawdown_usd, 'pct'),
            });

            const bd = foundStrategy.broker_details || {};
            setBrokerForm({
                broker_name: bd.broker_name || '',
                account_type: bd.account_type || '',
                leverage: bd.leverage || '',
                trading_platform: bd.trading_platform || '',
                server_name: bd.server_name || '',
                account_currency: bd.account_currency || 'USD',
                login_id: bd.login_id || '',
                portal_email: bd.portal_email || '',
                regulated_in: bd.regulated_in || '',
                license_number: bd.license_number || '',
                trust_score: bd.trust_score !== null && bd.trust_score !== undefined ? String(bd.trust_score) : '',
                trust_score_source: bd.trust_score_source || '',
                avg_withdrawal_time: bd.avg_withdrawal_time || '',
                prior_deposit_count: String(bd.prior_deposit_count ?? 0),
                prior_withdrawal_count: String(bd.prior_withdrawal_count ?? 0),
                website_url: bd.website_url || '',
                support_phone: bd.support_phone || '',
                support_email: bd.support_email || '',
                support_address: bd.support_address || '',
                contact_modes: Array.isArray(bd.contact_modes) ? bd.contact_modes : [],
                extra_notes: bd.extra_notes || '',
                new_broker_password: '',
            });
        } catch (err) {
            setError('Failed to load strategy details.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchData();
    }, [id]);

    const resetRuleForm = () => {
        setIsRuleFormOpen(false);
        setEditingRuleId(null);
        setRuleForm(EMPTY_RULE_FORM);
    };

    const handleEditRuleClick = (rule) => {
        const p = rule.params || {};
        const dt = p.data_type || 'boolean';
        setRuleForm({
            rule_type: canonicalPillar(rule.rule_type),
            label: rule.label,
            is_required: rule.is_required,
            data_type: dt,
            operator: p.operator || (dt === 'text' ? 'equals' : '>='),
            target_value: p.target_value !== undefined && p.target_value !== null ? String(p.target_value) : '',
            target_max: p.target_max !== undefined && p.target_max !== null ? String(p.target_max) : '',
            unit: p.unit || '',
            options_text: Array.isArray(p.options) ? p.options.join(', ') : '',
            match_mode: p.match_mode || 'any',
            true_label: p.true_label || '',
            false_label: p.false_label || '',
        });
        setEditingRuleId(rule.id);
        setIsRuleFormOpen(true);
    };

    const handleSaveRule = async (e) => {
        e.preventDefault();
        try {
            let params = { data_type: ruleForm.data_type };

            if (ruleForm.data_type === 'boolean') {
                if (ruleForm.true_label.trim()) params.true_label = ruleForm.true_label.trim();
                if (ruleForm.false_label.trim()) params.false_label = ruleForm.false_label.trim();
            } else if (ruleForm.data_type === 'percent' || ruleForm.data_type === 'number') {
                params.operator = ruleForm.operator;
                params.target_value = parseFloat(ruleForm.target_value);
                if (ruleForm.operator === 'between') {
                    params.target_max = parseFloat(ruleForm.target_max);
                }
                if (ruleForm.data_type === 'percent') {
                    params.unit = '%';
                } else if (ruleForm.unit.trim()) {
                    params.unit = ruleForm.unit.trim();
                }
            } else if (ruleForm.data_type === 'choice') {
                const opts = ruleForm.options_text
                    .split(',')
                    .map(s => s.trim())
                    .filter(Boolean);
                if (opts.length === 0) {
                    alert('Enter at least one option separated by commas (e.g., Engulfing, Directional Pressure, Liquidity Sweep).');
                    return;
                }
                params.options = opts;
                params.match_mode = ruleForm.match_mode || 'any';
                if (params.match_mode === 'exact') {
                    params.target_value = ruleForm.target_value.trim() || opts[0];
                }
            } else if (ruleForm.data_type === 'text') {
                params.operator = ruleForm.operator || 'equals';
                if (params.operator !== 'any' && ruleForm.target_value.trim()) {
                    params.target_value = ruleForm.target_value.trim();
                }
            }

            const payload = {
                rule_type: ruleForm.rule_type,
                label: ruleForm.label.trim(),
                is_required: Boolean(ruleForm.is_required),
                params,
            };

            if (editingRuleId) {
                await api.put(`/strategies/${id}/rules/${editingRuleId}`, payload);
            } else {
                payload.sort_order = rules.length;
                await api.post(`/strategies/${id}/rules`, payload);
            }
            resetRuleForm();
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to save rule');
        }
    };

    const handleDeleteRule = async (ruleId) => {
        const ok = await confirm({
            title: 'Delete Rule',
            message: 'Delete this rule? Any historical pass/fail checks logged against it will also be removed.',
            confirmLabel: 'Delete Rule',
            danger: true,
        });
        if (!ok) return;
        try {
            await api.delete(`/strategies/${id}/rules/${ruleId}`);
            fetchData();
        } catch (err) {
            alert('Failed to delete rule');
        }
    };

    const handleCreateDeposit = async (e) => {
        e.preventDefault();
        try {
            const payload = { ...newDeposit, amount: parseFloat(newDeposit.amount) };
            await api.post(`/strategies/${id}/deposits`, payload);
            setIsDepositFormOpen(false);
            setNewDeposit({ amount: '', kind: 'deposit', date: new Date().toISOString().split('T')[0], note: '' });
            fetchData();
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to log transaction');
        }
    };

    const handleDeleteDeposit = async (depositId) => {
        const ok = await confirm({
            title: 'Delete Transaction',
            message: 'Delete this funding transaction? Strategy balance and drawdown will recalculate.',
            confirmLabel: 'Delete',
            danger: true,
        });
        if (!ok) return;
        try {
            await api.delete(`/strategies/${id}/deposits/${depositId}`);
            fetchData();
        } catch (err) {
            alert('Failed to delete transaction');
        }
    };

    const handleSaveRiskConfig = async (e) => {
        e.preventDefault();
        setSavingRisk(true);
        const toFloat = (v) => (v === '' || v === null || v === undefined ? null : parseFloat(v));
        const toInt = (v) => (v === '' || v === null || v === undefined ? null : parseInt(v, 10));
        const splitDual = (field) => {
            const num = toFloat(field?.value);
            if (num === null) return [null, null];
            return field.unit === 'pct' ? [num, null] : [null, num];
        };

        const [maxRiskPct, maxRiskUsd] = splitDual(riskForm.max_risk_per_trade);
        const [maxOpenPct, maxOpenUsd] = splitDual(riskForm.max_open_risk);
        const [dailyLossPct, dailyLossUsd] = splitDual(riskForm.max_daily_loss);
        const [weeklyLossPct, weeklyLossUsd] = splitDual(riskForm.max_weekly_loss);
        const [profitCapPct, profitCapUsd] = splitDual(riskForm.daily_profit_cap);
        const [maxDdPct, maxDdUsd] = splitDual(riskForm.max_drawdown);

        try {
            const payload = {
                capital_base: riskForm.capital_base,
                enforcement_mode: riskForm.enforcement_mode,
                max_risk_pct_per_trade: maxRiskPct,
                max_risk_usd_per_trade: maxRiskUsd,
                requires_sl: Boolean(riskForm.requires_sl),
                min_rr: toFloat(riskForm.min_rr),
                max_lot_size: toFloat(riskForm.max_lot_size),
                max_open_risk_pct: maxOpenPct,
                max_open_risk_usd: maxOpenUsd,
                max_concurrent_trades: toInt(riskForm.max_concurrent_trades),
                max_open_lots: toFloat(riskForm.max_open_lots),
                max_open_trades_per_pair: toInt(riskForm.max_open_trades_per_pair),
                max_trades_per_day: toInt(riskForm.max_trades_per_day),
                max_daily_loss_pct: dailyLossPct,
                max_daily_loss_usd: dailyLossUsd,
                max_weekly_loss_pct: weeklyLossPct,
                max_weekly_loss_usd: weeklyLossUsd,
                daily_profit_cap_pct: profitCapPct,
                daily_profit_cap_usd: profitCapUsd,
                max_consecutive_losses: toInt(riskForm.max_consecutive_losses),
                cooldown_after_loss_mins: toInt(riskForm.cooldown_after_loss_mins),
                allowed_sessions: riskForm.allowed_sessions,
                news_buffer_mins: toInt(riskForm.news_buffer_mins),
                max_drawdown_pct: maxDdPct,
                max_drawdown_usd: maxDdUsd,
            };
            await api.put(`/strategies/${id}/risk-config`, payload);
            await fetchData();
            alert('Risk & psychology guardrails saved.');
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to save risk guardrails');
        } finally {
            setSavingRisk(false);
        }
    };

    const toggleSession = (sess) => {
        setRiskForm(prev => ({
            ...prev,
            allowed_sessions: prev.allowed_sessions.includes(sess)
                ? prev.allowed_sessions.filter(s => s !== sess)
                : [...prev.allowed_sessions, sess]
        }));
    };

    const toggleContactMode = (mode) => {
        setBrokerForm(prev => ({
            ...prev,
            contact_modes: prev.contact_modes.includes(mode)
                ? prev.contact_modes.filter(m => m !== mode)
                : [...prev.contact_modes, mode]
        }));
    };

    const handleSaveBrokerDetails = async (e, clearPwd = false) => {
        if (e) e.preventDefault();
        setSavingBroker(true);
        const cleanStr = (v) => (v && String(v).trim() ? String(v).trim() : null);
        try {
            const payload = {
                broker_details: {
                    broker_name: cleanStr(brokerForm.broker_name),
                    account_type: cleanStr(brokerForm.account_type),
                    leverage: cleanStr(brokerForm.leverage),
                    trading_platform: cleanStr(brokerForm.trading_platform),
                    server_name: cleanStr(brokerForm.server_name),
                    account_currency: cleanStr(brokerForm.account_currency) || 'USD',
                    login_id: cleanStr(brokerForm.login_id),
                    portal_email: cleanStr(brokerForm.portal_email),
                    regulated_in: cleanStr(brokerForm.regulated_in),
                    license_number: cleanStr(brokerForm.license_number),
                    trust_score: brokerForm.trust_score !== '' ? parseFloat(brokerForm.trust_score) : null,
                    trust_score_source: cleanStr(brokerForm.trust_score_source),
                    avg_withdrawal_time: cleanStr(brokerForm.avg_withdrawal_time),
                    prior_deposit_count: Math.max(0, parseInt(brokerForm.prior_deposit_count || '0', 10) || 0),
                    prior_withdrawal_count: Math.max(0, parseInt(brokerForm.prior_withdrawal_count || '0', 10) || 0),
                    website_url: cleanStr(brokerForm.website_url),
                    support_phone: cleanStr(brokerForm.support_phone),
                    support_email: cleanStr(brokerForm.support_email),
                    support_address: cleanStr(brokerForm.support_address),
                    contact_modes: brokerForm.contact_modes,
                    extra_notes: cleanStr(brokerForm.extra_notes),
                },
                clear_broker_password: clearPwd,
            };
            if (!clearPwd && brokerForm.new_broker_password) {
                payload.broker_password = brokerForm.new_broker_password;
            }
            await api.put(`/strategies/${id}/broker-details`, payload);
            setRevealedPassword(null);
            await fetchData();
            alert(clearPwd ? 'Stored broker password cleared.' : 'Broker & account details saved.');
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to save broker details');
        } finally {
            setSavingBroker(false);
        }
    };

    const handleRevealBrokerPassword = async (e) => {
        e.preventDefault();
        setRevealing(true);
        try {
            const res = await api.post(`/strategies/${id}/broker-credentials/reveal`, {
                account_password: revealAccountPwd,
            });
            setRevealedPassword(res.data.password);
            setRevealPromptOpen(false);
            setRevealAccountPwd('');
            // Auto-hide after 30 seconds for safety
            setTimeout(() => setRevealedPassword(null), 30000);
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to reveal broker password');
        } finally {
            setRevealing(false);
        }
    };

    const totalDepositsCount = (balanceData.deposit_count || 0) + (parseInt(brokerForm.prior_deposit_count || '0', 10) || 0);
    const totalWithdrawalsCount = (balanceData.withdrawal_count || 0) + (parseInt(brokerForm.prior_withdrawal_count || '0', 10) || 0);
    const trustNum = brokerForm.trust_score !== '' ? parseFloat(brokerForm.trust_score) : null;
    const trustColor = trustNum === null ? 'var(--text-muted)' : (trustNum >= 8 ? '#22c55e' : trustNum >= 5 ? '#eab308' : '#ef4444');

    const activeCapitalBase = riskForm.capital_base === 'net_funding'
        ? (balanceData?.net_funding || 0)
        : (balanceData?.total_balance || 0);

    const fmtUsd = (v) => (v === null || v === undefined ? '—' : `$${Number(v).toFixed(2)}`);
    const fmtPct = (v) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(2)}%`);
    const fmtDual = (usd, pct) => `${fmtUsd(usd)} (${fmtPct(pct)})`;

    if (loading) return <div style={{ padding: '2rem' }}>Loading...</div>;
    if (error) return <div style={{ padding: '2rem', color: '#ef4444' }}>{error}</div>;

    return (
        <div style={{ padding: '2rem', maxWidth: '800px', margin: '0 auto' }}>
            <div style={{ marginBottom: '2rem', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                    <Link to="/strategies" style={{ color: 'var(--text-muted)', textDecoration: 'none', marginBottom: '1rem', display: 'inline-block' }}>
                        ← Back to Strategies
                    </Link>
                    <h2 style={{ margin: '0 0 0.5rem 0', color: 'var(--accent)' }}>{strategy.name}</h2>
                    {strategy.description && <p style={{ color: 'var(--text-secondary)', marginTop: 0 }}>{strategy.description}</p>}
                </div>

                <div style={{ textAlign: 'right', background: 'var(--bg-panel)', padding: '1rem', borderRadius: '8px' }}>
                    <div style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>Total Strategy Balance</div>
                    <div style={{ fontSize: '1.5rem', fontWeight: 'bold', color: balanceData.total_balance >= 0 ? '#22c55e' : '#ef4444', marginBottom: '0.5rem' }}>
                        ${balanceData.total_balance.toFixed(2)}
                    </div>
                    <div style={{ fontSize: '0.75rem', color: '#64748b' }}>
                        Net Funding: ${balanceData.net_funding.toFixed(2)}<br />
                        Realized P&L: <span style={{ color: balanceData.realized_pnl >= 0 ? '#22c55e' : '#ef4444' }}>${balanceData.realized_pnl.toFixed(2)}</span>
                    </div>
                </div>
            </div>

            {/* Live Risk & Exposure Snapshot ($ and %) */}
            {riskStatus && (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem', marginBottom: '1.5rem' }}>
                    <div style={{ background: 'var(--bg-panel)', padding: '0.9rem 1rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Live Open Exposure</div>
                        <div style={{ fontSize: '1.05rem', fontWeight: 'bold', color: 'var(--accent)', marginTop: '0.2rem' }}>
                            {fmtDual(riskStatus.exposure.open_risk_usd, riskStatus.exposure.open_risk_pct)}
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            {riskStatus.exposure.open_trades_count} open · {riskStatus.exposure.open_lots_total} lots
                        </div>
                    </div>
                    <div style={{ background: 'var(--bg-panel)', padding: '0.9rem 1rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Today (IST) Loss / P&amp;L</div>
                        <div style={{ fontSize: '1.05rem', fontWeight: 'bold', color: riskStatus.daily.loss_usd > 0 ? '#ef4444' : '#22c55e', marginTop: '0.2rem' }}>
                            {riskStatus.daily.loss_usd > 0
                                ? `-${fmtDual(riskStatus.daily.loss_usd, riskStatus.daily.loss_pct)}`
                                : `+${fmtDual(riskStatus.daily.profit_usd, riskStatus.daily.profit_pct)}`}
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            Trades today: {riskStatus.daily.trades_today}{riskStatus.risk_config.max_trades_per_day ? ` / ${riskStatus.risk_config.max_trades_per_day}` : ''}
                        </div>
                    </div>
                    <div style={{ background: 'var(--bg-panel)', padding: '0.9rem 1rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Strategy Drawdown</div>
                        <div style={{ fontSize: '1.05rem', fontWeight: 'bold', color: riskStatus.psychology.drawdown_usd > 0 ? '#ef4444' : 'var(--text-primary)', marginTop: '0.2rem' }}>
                            -{fmtDual(riskStatus.psychology.drawdown_usd, riskStatus.psychology.drawdown_pct)}
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            Max DD: -{fmtDual(riskStatus.psychology.max_drawdown_usd, riskStatus.psychology.max_drawdown_pct)} · Peak P&amp;L: {fmtUsd(riskStatus.capital.peak_realized_pnl_usd)}
                        </div>
                    </div>
                    <div style={{ background: 'var(--bg-panel)', padding: '0.9rem 1rem', borderRadius: '8px', border: '1px solid var(--border-color)' }}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Psychology Status</div>
                        <div style={{ fontSize: '1.05rem', fontWeight: 'bold', color: riskStatus.psychology.cooldown_remaining_mins > 0 ? '#eab308' : 'var(--text-primary)', marginTop: '0.2rem' }}>
                            {riskStatus.psychology.consecutive_losses} Loss Streak
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                            Session: {riskStatus.psychology.current_session}
                            {riskStatus.psychology.cooldown_remaining_mins > 0 ? ` · Cooldown ${riskStatus.psychology.cooldown_remaining_mins}m` : ''}
                        </div>
                    </div>
                </div>
            )}

            {/* Broker, Account & Reliability Profile */}
            <div style={{ background: 'var(--bg-panel)', padding: '1.25rem 1.5rem', borderRadius: '8px', marginBottom: '1.5rem', border: '1px solid var(--border-color)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
                    <div>
                        <h3 style={{ margin: 0, color: 'var(--accent)', display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
                            <span>Broker, Account &amp; Reliability</span>
                            {brokerForm.broker_name && (
                                <span style={{ fontSize: '0.8rem', padding: '0.15rem 0.55rem', borderRadius: '4px', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)' }}>
                                    {brokerForm.broker_name}
                                    {brokerForm.account_type ? ` · ${brokerForm.account_type}` : ''}
                                    {brokerForm.leverage ? ` · ${brokerForm.leverage}` : ''}
                                </span>
                            )}
                            {trustNum !== null && (
                                <span style={{ fontSize: '0.78rem', padding: '0.15rem 0.55rem', borderRadius: '4px', background: 'var(--bg-color)', color: trustColor, border: `1px solid ${trustColor}` }}>
                                    Trust: {trustNum.toFixed(1)} / 10
                                </span>
                            )}
                        </h3>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.3rem', display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                            <span>Deposits: <strong style={{ color: '#22c55e' }}>{totalDepositsCount}</strong> ({fmtUsd(balanceData.total_deposited)})</span>
                            <span>Withdrawals: <strong style={{ color: 'var(--accent)' }}>{totalWithdrawalsCount}</strong> ({fmtUsd(balanceData.total_withdrawn)})</span>
                            {brokerForm.trading_platform && <span>Platform: <strong>{brokerForm.trading_platform}</strong></span>}
                            {brokerForm.regulated_in && <span>Regulated: <strong>{brokerForm.regulated_in}</strong></span>}
                            {brokerForm.website_url && (
                                <a
                                    href={brokerForm.website_url.startsWith('http') ? brokerForm.website_url : `https://${brokerForm.website_url}`}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    style={{ color: 'var(--accent)', textDecoration: 'none' }}
                                >
                                    Broker Portal ↗
                                </a>
                            )}
                        </div>
                    </div>

                    <button
                        type="button"
                        onClick={() => setIsBrokerOpen(!isBrokerOpen)}
                        style={{ background: 'var(--border-color)', color: 'var(--text-primary)', border: 'none', padding: '0.4rem 0.8rem', borderRadius: '4px', cursor: 'pointer' }}
                    >
                        {isBrokerOpen ? 'Collapse' : (brokerForm.broker_name ? 'View / Edit Broker' : '+ Add Broker Details')}
                    </button>
                </div>

                {isBrokerOpen && (
                    <form onSubmit={(e) => handleSaveBrokerDetails(e, false)} style={{ marginTop: '1.25rem', display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
                        {/* 1. Broker & Account Setup */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.82rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>1. Broker &amp; Account Setup</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Broker Name</label>
                                    <input value={brokerForm.broker_name} onChange={e => setBrokerForm({ ...brokerForm, broker_name: e.target.value })} placeholder="e.g. IC Markets, Exness" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Account Type</label>
                                    <input value={brokerForm.account_type} onChange={e => setBrokerForm({ ...brokerForm, account_type: e.target.value })} placeholder="e.g. Raw Spread, ECN, Standard" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Leverage</label>
                                    <input value={brokerForm.leverage} onChange={e => setBrokerForm({ ...brokerForm, leverage: e.target.value })} placeholder="e.g. 1:100, 1:500" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Trading Platform</label>
                                    <input value={brokerForm.trading_platform} onChange={e => setBrokerForm({ ...brokerForm, trading_platform: e.target.value })} placeholder="e.g. MT5, cTrader, TradingView" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Server Name</label>
                                    <input value={brokerForm.server_name} onChange={e => setBrokerForm({ ...brokerForm, server_name: e.target.value })} placeholder="e.g. ICMarketsSC-Live25" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Account Currency</label>
                                    <input value={brokerForm.account_currency} onChange={e => setBrokerForm({ ...brokerForm, account_currency: e.target.value.toUpperCase() })} placeholder="USD" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                            </div>
                        </div>

                        {/* 2. Login Credentials (Encrypted at Rest) */}
                        <div style={{ padding: '0.9rem', background: 'var(--bg-color)', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                                <h4 style={{ margin: 0, fontSize: '0.82rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
                                    2. Account Credentials (Encrypted in Local DB)
                                </h4>
                                {strategy.has_broker_password && (
                                    <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                                        <span style={{ fontSize: '0.72rem', color: '#22c55e', fontWeight: 'bold' }}>🔒 Password Saved</span>
                                        <button
                                            type="button"
                                            onClick={() => {
                                                if (revealedPassword) {
                                                    setRevealedPassword(null);
                                                } else {
                                                    setRevealPromptOpen(v => !v);
                                                }
                                            }}
                                            style={{ background: 'transparent', border: '1px solid var(--accent)', color: 'var(--accent)', fontSize: '0.72rem', padding: '0.2rem 0.55rem', borderRadius: '4px', cursor: 'pointer' }}
                                        >
                                            {revealedPassword ? 'Hide' : 'Reveal Password'}
                                        </button>
                                        <button
                                            type="button"
                                            onClick={async () => {
                                                const ok = await confirm({
                                                    title: 'Clear Broker Password',
                                                    message: 'Remove the saved encrypted broker password from this strategy?',
                                                    confirmLabel: 'Clear Password',
                                                    danger: true,
                                                });
                                                if (ok) {
                                                    handleSaveBrokerDetails(null, true);
                                                }
                                            }}
                                            style={{ background: 'transparent', border: '1px solid #ef4444', color: '#ef4444', fontSize: '0.72rem', padding: '0.2rem 0.55rem', borderRadius: '4px', cursor: 'pointer' }}
                                        >
                                            Clear
                                        </button>
                                    </div>
                                )}
                            </div>

                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Trading Login ID / Account #</label>
                                    <input value={brokerForm.login_id} onChange={e => setBrokerForm({ ...brokerForm, login_id: e.target.value })} placeholder="e.g. 51209481" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Portal Email / Username</label>
                                    <input value={brokerForm.portal_email} onChange={e => setBrokerForm({ ...brokerForm, portal_email: e.target.value })} placeholder="you@email.com" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        {strategy.has_broker_password ? 'Replace Broker Password' : 'Broker / Trading Password'}
                                    </label>
                                    <input
                                        type="password"
                                        autoComplete="new-password"
                                        value={brokerForm.new_broker_password}
                                        onChange={e => setBrokerForm({ ...brokerForm, new_broker_password: e.target.value })}
                                        placeholder={strategy.has_broker_password ? 'Leave blank to keep existing' : 'Encrypted before saving'}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                            </div>

                            {revealPromptOpen && (
                                <div style={{ marginTop: '0.75rem', display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                                    <input
                                        type="password"
                                        value={revealAccountPwd}
                                        onChange={e => setRevealAccountPwd(e.target.value)}
                                        placeholder="Enter your Reaper's Journal password to unlock..."
                                        style={{ flex: '1 1 240px', padding: '0.45rem' }}
                                    />
                                    <button
                                        type="button"
                                        disabled={revealing || !revealAccountPwd}
                                        onClick={handleRevealBrokerPassword}
                                        style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', padding: '0.45rem 0.9rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer' }}
                                    >
                                        {revealing ? 'Unlocking...' : 'Unlock'}
                                    </button>
                                </div>
                            )}

                            {revealedPassword && (
                                <div style={{ marginTop: '0.75rem', padding: '0.6rem 0.8rem', background: 'rgba(34, 211, 238, 0.1)', border: '1px solid var(--accent)', borderRadius: '4px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
                                    <span style={{ fontFamily: 'monospace', color: 'var(--text-primary)' }}>{revealedPassword}</span>
                                    <div style={{ display: 'flex', gap: '0.5rem' }}>
                                        <button
                                            type="button"
                                            onClick={() => navigator.clipboard?.writeText(revealedPassword)}
                                            style={{ background: 'var(--accent)', color: '#0f172a', border: 'none', padding: '0.25rem 0.6rem', borderRadius: '4px', fontSize: '0.75rem', fontWeight: 'bold', cursor: 'pointer' }}
                                        >
                                            Copy
                                        </button>
                                        <button
                                            type="button"
                                            onClick={() => setRevealedPassword(null)}
                                            style={{ background: 'transparent', color: 'var(--text-muted)', border: '1px solid var(--border-color)', padding: '0.25rem 0.6rem', borderRadius: '4px', fontSize: '0.75rem', cursor: 'pointer' }}
                                        >
                                            Hide
                                        </button>
                                    </div>
                                </div>
                            )}
                        </div>

                        {/* 3. Regulation & Reliability */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.82rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>3. Regulation &amp; Reliability</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Regulated In / Regulator</label>
                                    <input value={brokerForm.regulated_in} onChange={e => setBrokerForm({ ...brokerForm, regulated_in: e.target.value })} placeholder="e.g. ASIC (AU), FCA (UK), FSA" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>License / Reg Number</label>
                                    <input value={brokerForm.license_number} onChange={e => setBrokerForm({ ...brokerForm, license_number: e.target.value })} placeholder="e.g. AFSL 335692" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Trust Score (0 – 10)</label>
                                    <input type="number" step="0.1" min="0" max="10" value={brokerForm.trust_score} onChange={e => setBrokerForm({ ...brokerForm, trust_score: e.target.value })} placeholder="e.g. 8.5" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Trust Score Source</label>
                                    <input value={brokerForm.trust_score_source} onChange={e => setBrokerForm({ ...brokerForm, trust_score_source: e.target.value })} placeholder="e.g. Personal / Trustpilot / WikiFX" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Avg Withdrawal Speed</label>
                                    <input value={brokerForm.avg_withdrawal_time} onChange={e => setBrokerForm({ ...brokerForm, avg_withdrawal_time: e.target.value })} placeholder="e.g. Instant / 2 hrs / 1-2 days" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label title="Deposits logged in Funding History are counted automatically; add prior count only if you deposited before using Reaper's Journal" style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        Prior Deposits (Journal: {balanceData.deposit_count || 0})
                                    </label>
                                    <input type="number" min="0" value={brokerForm.prior_deposit_count} onChange={e => setBrokerForm({ ...brokerForm, prior_deposit_count: e.target.value })} style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label title="Withdrawals logged in Funding History are counted automatically; add prior count only if you withdrew before using Reaper's Journal" style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        Prior Withdrawals (Journal: {balanceData.withdrawal_count || 0})
                                    </label>
                                    <input type="number" min="0" value={brokerForm.prior_withdrawal_count} onChange={e => setBrokerForm({ ...brokerForm, prior_withdrawal_count: e.target.value })} style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                            </div>
                        </div>

                        {/* 4. Support & Contact Info */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.82rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>4. Support, Contact &amp; Extra Info</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '0.75rem', marginBottom: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Website / Portal Link</label>
                                    <input type="url" value={brokerForm.website_url} onChange={e => setBrokerForm({ ...brokerForm, website_url: e.target.value })} placeholder="https://..." style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Customer Support Phone</label>
                                    <input value={brokerForm.support_phone} onChange={e => setBrokerForm({ ...brokerForm, support_phone: e.target.value })} placeholder="+44 20 ..." style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Support Email</label>
                                    <input type="email" value={brokerForm.support_email} onChange={e => setBrokerForm({ ...brokerForm, support_email: e.target.value })} placeholder="support@broker.com" style={{ width: '100%', padding: '0.45rem' }} />
                                </div>
                            </div>

                            <div style={{ marginBottom: '0.75rem' }}>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Registered / Support Address</label>
                                <input value={brokerForm.support_address} onChange={e => setBrokerForm({ ...brokerForm, support_address: e.target.value })} placeholder="Full office / registered address" style={{ width: '100%', padding: '0.45rem' }} />
                            </div>

                            <div style={{ marginBottom: '0.75rem' }}>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>Available Contact Modes</label>
                                <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                                    {CONTACT_MODES.map(mode => (
                                        <label key={mode} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem', padding: '0.3rem 0.6rem', background: 'var(--bg-color)', borderRadius: '4px', border: '1px solid var(--border-color)', cursor: 'pointer' }}>
                                            <input type="checkbox" checked={brokerForm.contact_modes.includes(mode)} onChange={() => toggleContactMode(mode)} />
                                            {mode}
                                        </label>
                                    ))}
                                </div>
                            </div>

                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Other Information / Reliability Notes</label>
                                <textarea
                                    value={brokerForm.extra_notes}
                                    onChange={e => setBrokerForm({ ...brokerForm, extra_notes: e.target.value })}
                                    placeholder="Slippage notes, weekend spreads, KYC status, account manager name, withdrawal quirks..."
                                    style={{ width: '100%', minHeight: '75px', padding: '0.5rem' }}
                                />
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={savingBroker}
                            style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.65rem 1.25rem', fontWeight: 'bold', border: 'none', borderRadius: '4px', cursor: 'pointer', width: 'fit-content' }}
                        >
                            {savingBroker ? 'Saving...' : 'Save Broker & Account Details'}
                        </button>
                    </form>
                )}
            </div>

            {/* Editable Risk & Psychology Guardrails Panel */}
            <div style={{ background: 'var(--bg-panel)', padding: '1.25rem 1.5rem', borderRadius: '8px', marginBottom: '2rem', border: '1px solid var(--border-color)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div>
                        <h3 style={{ margin: 0, color: 'var(--accent)' }}>Risk &amp; Psychology Guardrails</h3>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                            Leave any field blank to disable that limit. All % and $ values auto-calculate off your selected capital base ({fmtUsd(activeCapitalBase)}).
                        </div>
                    </div>
                    <button
                        type="button"
                        onClick={() => setIsRiskOpen(!isRiskOpen)}
                        style={{ background: 'var(--border-color)', color: 'var(--text-primary)', border: 'none', padding: '0.4rem 0.8rem', borderRadius: '4px', cursor: 'pointer' }}
                    >
                        {isRiskOpen ? 'Collapse' : 'Edit Guardrails'}
                    </button>
                </div>

                {isRiskOpen && (
                    <form onSubmit={handleSaveRiskConfig} style={{ marginTop: '1.25rem', display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
                        {/* Mode & Capital Base Toggles */}
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem', padding: '0.9rem', background: 'var(--bg-color)', borderRadius: '6px' }}>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Capital Base for % Risk</label>
                                <select
                                    value={riskForm.capital_base}
                                    onChange={e => setRiskForm({ ...riskForm, capital_base: e.target.value })}
                                    style={{ width: '100%', padding: '0.5rem', background: 'var(--bg-panel)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px' }}
                                >
                                    <option value="current_balance">Current Strategy Balance (${(balanceData?.total_balance || 0).toFixed(2)})</option>
                                    <option value="net_funding">Net Deposited Capital (${(balanceData?.net_funding || 0).toFixed(2)})</option>
                                </select>
                            </div>
                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>Enforcement Mode</label>
                                <select
                                    value={riskForm.enforcement_mode}
                                    onChange={e => setRiskForm({ ...riskForm, enforcement_mode: e.target.value })}
                                    style={{ width: '100%', padding: '0.5rem', background: 'var(--bg-panel)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px' }}
                                >
                                    <option value="warn">Soft Warning (Log Violations &amp; Alert)</option>
                                    <option value="block">Hard Block (Reject Breaching Trades)</option>
                                </select>
                            </div>
                        </div>

                        {/* 1. Per-Trade Risk */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.85rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>1. Per-Trade Risk</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <DualUnitInput
                                    label="Max Risk / Trade"
                                    value={riskForm.max_risk_per_trade.value}
                                    unit={riskForm.max_risk_per_trade.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 1.0"
                                    usdPlaceholder="e.g. 100"
                                    onChange={val => setRiskForm({ ...riskForm, max_risk_per_trade: val })}
                                />
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Min Planned R:R</label>
                                    <input type="number" step="0.1" min="0.1" value={riskForm.min_rr} onChange={e => setRiskForm({ ...riskForm, min_rr: e.target.value })} placeholder="e.g. 2.0" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Lot Size</label>
                                    <input type="number" step="0.01" min="0.01" value={riskForm.max_lot_size} onChange={e => setRiskForm({ ...riskForm, max_lot_size: e.target.value })} placeholder="e.g. 1.0" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.82rem', color: 'var(--text-primary)', paddingTop: '1.1rem', cursor: 'pointer' }}>
                                    <input type="checkbox" checked={riskForm.requires_sl} onChange={e => setRiskForm({ ...riskForm, requires_sl: e.target.checked })} />
                                    Require Stop Loss
                                </label>
                            </div>
                        </div>

                        {/* 2. Live Market Exposure */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.85rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>2. Total Market Exposure</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <DualUnitInput
                                    label="Max Open Risk"
                                    value={riskForm.max_open_risk.value}
                                    unit={riskForm.max_open_risk.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 3.0"
                                    usdPlaceholder="e.g. 300"
                                    onChange={val => setRiskForm({ ...riskForm, max_open_risk: val })}
                                />
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Concurrent Trades</label>
                                    <input type="number" min="1" value={riskForm.max_concurrent_trades} onChange={e => setRiskForm({ ...riskForm, max_concurrent_trades: e.target.value })} placeholder="e.g. 3" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Total Open Lots</label>
                                    <input type="number" step="0.01" min="0.01" value={riskForm.max_open_lots} onChange={e => setRiskForm({ ...riskForm, max_open_lots: e.target.value })} placeholder="e.g. 2.5" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Open Trades / Pair</label>
                                    <input type="number" min="1" value={riskForm.max_open_trades_per_pair} onChange={e => setRiskForm({ ...riskForm, max_open_trades_per_pair: e.target.value })} placeholder="e.g. 1" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                            </div>
                        </div>

                        {/* 3. Overtrading & Daily / Weekly Limits */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.85rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>3. Daily &amp; Weekly Limits (IST)</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Trades / Day</label>
                                    <input type="number" min="1" value={riskForm.max_trades_per_day} onChange={e => setRiskForm({ ...riskForm, max_trades_per_day: e.target.value })} placeholder="e.g. 3" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <DualUnitInput
                                    label="Max Daily Loss"
                                    value={riskForm.max_daily_loss.value}
                                    unit={riskForm.max_daily_loss.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 3.0"
                                    usdPlaceholder="e.g. 300"
                                    onChange={val => setRiskForm({ ...riskForm, max_daily_loss: val })}
                                />
                                <DualUnitInput
                                    label="Max Weekly Loss"
                                    value={riskForm.max_weekly_loss.value}
                                    unit={riskForm.max_weekly_loss.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 6.0"
                                    usdPlaceholder="e.g. 600"
                                    onChange={val => setRiskForm({ ...riskForm, max_weekly_loss: val })}
                                />
                                <DualUnitInput
                                    label="Daily Profit Walk-Away"
                                    value={riskForm.daily_profit_cap.value}
                                    unit={riskForm.daily_profit_cap.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 5.0"
                                    usdPlaceholder="e.g. 500"
                                    onChange={val => setRiskForm({ ...riskForm, daily_profit_cap: val })}
                                />
                            </div>
                        </div>

                        {/* 4. Psychology & Anti-Tilt */}
                        <div>
                            <h4 style={{ margin: '0 0 0.6rem 0', fontSize: '0.85rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>4. Psychology &amp; Anti-Tilt</h4>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem', marginBottom: '0.75rem' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Max Consecutive Losses</label>
                                    <input type="number" min="1" value={riskForm.max_consecutive_losses} onChange={e => setRiskForm({ ...riskForm, max_consecutive_losses: e.target.value })} placeholder="e.g. 3" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Post-Loss Cooldown (Mins)</label>
                                    <input type="number" min="1" value={riskForm.cooldown_after_loss_mins} onChange={e => setRiskForm({ ...riskForm, cooldown_after_loss_mins: e.target.value })} placeholder="e.g. 60" style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }} />
                                </div>
                                <div>
                                    <label
                                        title="No-trade buffer before and after High-Impact ForexFactory news on the pair's currencies"
                                        style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.2rem', whiteSpace: 'nowrap' }}
                                    >
                                        News Buffer (Mins)
                                    </label>
                                    <input
                                        type="number"
                                        min="1"
                                        value={riskForm.news_buffer_mins}
                                        onChange={e => setRiskForm({ ...riskForm, news_buffer_mins: e.target.value })}
                                        placeholder="e.g. 30"
                                        style={{ width: '100%', padding: '0.45rem', background: 'var(--bg-color)', color: 'var(--text-primary)', border: '1px solid var(--border-color)', borderRadius: '4px', boxSizing: 'border-box' }}
                                    />
                                </div>
                                <DualUnitInput
                                    label="Max Strategy Drawdown"
                                    value={riskForm.max_drawdown.value}
                                    unit={riskForm.max_drawdown.unit}
                                    capitalBase={activeCapitalBase}
                                    pctPlaceholder="e.g. 10.0"
                                    usdPlaceholder="e.g. 1000"
                                    onChange={val => setRiskForm({ ...riskForm, max_drawdown: val })}
                                />
                            </div>

                            <div>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>
                                    Allowed Forex Sessions (leave all unchecked to allow 24/5)
                                </label>
                                <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
                                    {SESSIONS.map(sess => (
                                        <label key={sess} style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem', padding: '0.3rem 0.6rem', background: 'var(--bg-color)', borderRadius: '4px', border: '1px solid var(--border-color)', cursor: 'pointer' }}>
                                            <input
                                                type="checkbox"
                                                checked={riskForm.allowed_sessions.includes(sess)}
                                                onChange={() => toggleSession(sess)}
                                            />
                                            {sess.replace(/_/g, ' ')}
                                        </label>
                                    ))}
                                </div>
                            </div>
                        </div>

                        <button
                            type="submit"
                            disabled={savingRisk}
                            style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.65rem 1.25rem', fontWeight: 'bold', border: 'none', borderRadius: '4px', cursor: 'pointer', width: 'fit-content' }}
                        >
                            {savingRisk ? 'Saving...' : 'Save Risk & Psychology Guardrails'}
                        </button>
                    </form>
                )}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                <div>
                    <h3 style={{ margin: 0, color: 'var(--accent)' }}>CESTR Playbook Rules</h3>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                        Condition · Entry · Stop · Target · Risk — typed rules with auto-evaluation on trade entry.
                    </div>
                </div>
                <button
                    onClick={() => isRuleFormOpen ? resetRuleForm() : setIsRuleFormOpen(true)}
                    style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 1rem', border: 'none', cursor: 'pointer', borderRadius: '4px', fontWeight: 'bold' }}
                >
                    {isRuleFormOpen ? 'Cancel' : '+ Add CESTR Rule'}
                </button>
            </div>

            {isRuleFormOpen && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.5rem', borderRadius: '8px', marginBottom: '1.75rem', border: '1px solid var(--border-color)' }}>
                    <form onSubmit={handleSaveRule} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                        {/* CESTR Pillar Selector */}
                        <div>
                            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>
                                CESTR Pillar
                            </label>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '0.45rem' }}>
                                {CESTR_PILLARS.map(p => {
                                    const active = ruleForm.rule_type === p.id;
                                    return (
                                        <button
                                            key={p.id}
                                            type="button"
                                            onClick={() => setRuleForm({ ...ruleForm, rule_type: p.id })}
                                            style={{
                                                padding: '0.5rem 0.35rem',
                                                borderRadius: '6px',
                                                border: `1px solid ${active ? p.text : 'var(--border-color)'}`,
                                                background: active ? p.bg : 'var(--bg-color)',
                                                color: active ? p.text : 'var(--text-secondary)',
                                                fontWeight: active ? 'bold' : 'normal',
                                                cursor: 'pointer',
                                                fontSize: '0.8rem',
                                            }}
                                        >
                                            {p.label}
                                        </button>
                                    );
                                })}
                            </div>
                            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.3rem' }}>
                                {getPillarMeta(ruleForm.rule_type).hint}
                            </div>
                        </div>

                        {/* Rule Name + Required */}
                        <div style={{ display: 'flex', gap: '1rem', alignItems: 'flex-end', flexWrap: 'wrap' }}>
                            <div style={{ flex: '1 1 280px' }}>
                                <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                                    Rule Name
                                </label>
                                <input
                                    placeholder="e.g., Market Structure Break, 200 MA Crossover, Liquidity Sweep"
                                    value={ruleForm.label}
                                    onChange={e => setRuleForm({ ...ruleForm, label: e.target.value })}
                                    required
                                    style={{ width: '100%', padding: '0.5rem' }}
                                />
                            </div>
                            <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-secondary)', paddingBottom: '0.45rem', cursor: 'pointer', fontSize: '0.85rem' }}>
                                <input
                                    type="checkbox"
                                    checked={ruleForm.is_required}
                                    onChange={e => setRuleForm({ ...ruleForm, is_required: e.target.checked })}
                                />
                                Required (flags violation if failed)
                            </label>
                        </div>

                        {/* Data Type Selector */}
                        <div>
                            <label style={{ display: 'block', fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: '0.25rem' }}>
                                Data Type &amp; Evaluation
                            </label>
                            <select
                                value={ruleForm.data_type}
                                onChange={e => {
                                    const nextDt = e.target.value;
                                    setRuleForm(prev => ({
                                        ...prev,
                                        data_type: nextDt,
                                        operator: nextDt === 'text' ? 'equals' : '>=',
                                        target_value: '',
                                        target_max: '',
                                    }));
                                }}
                                style={{ width: '100%', padding: '0.5rem' }}
                            >
                                {DATA_TYPES.map(dt => (
                                    <option key={dt.id} value={dt.id}>{dt.label}</option>
                                ))}
                            </select>
                        </div>

                        {/* Type-Specific Condition Inputs */}
                        {ruleForm.data_type === 'boolean' && (
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', padding: '0.85rem', background: 'var(--bg-color)', borderRadius: '6px' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        Custom Pass Word (optional, default: True)
                                    </label>
                                    <input
                                        placeholder="e.g., Confirmed, Met, Yes"
                                        value={ruleForm.true_label}
                                        onChange={e => setRuleForm({ ...ruleForm, true_label: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        Custom Fail Word (optional, default: False)
                                    </label>
                                    <input
                                        placeholder="e.g., Not Met, Skipped, No"
                                        value={ruleForm.false_label}
                                        onChange={e => setRuleForm({ ...ruleForm, false_label: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                            </div>
                        )}

                        {(ruleForm.data_type === 'percent' || ruleForm.data_type === 'number') && (
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))', gap: '0.75rem', padding: '0.85rem', background: 'var(--bg-color)', borderRadius: '6px' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Condition</label>
                                    <select
                                        value={ruleForm.operator}
                                        onChange={e => setRuleForm({ ...ruleForm, operator: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    >
                                        {NUMERIC_OPERATORS.map(op => <option key={op.id} value={op.id}>{op.label}</option>)}
                                    </select>
                                </div>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        {ruleForm.operator === 'between' ? 'Min Value' : 'Target Value'} {ruleForm.data_type === 'percent' ? '(%)' : ''}
                                    </label>
                                    <input
                                        type="number"
                                        step="any"
                                        required
                                        placeholder={ruleForm.data_type === 'percent' ? 'e.g. 30' : 'e.g. 200'}
                                        value={ruleForm.target_value}
                                        onChange={e => setRuleForm({ ...ruleForm, target_value: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                                {ruleForm.operator === 'between' && (
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                            Max Value {ruleForm.data_type === 'percent' ? '(%)' : ''}
                                        </label>
                                        <input
                                            type="number"
                                            step="any"
                                            required
                                            placeholder={ruleForm.data_type === 'percent' ? 'e.g. 61.8' : 'e.g. 500'}
                                            value={ruleForm.target_max}
                                            onChange={e => setRuleForm({ ...ruleForm, target_max: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        />
                                    </div>
                                )}
                                {ruleForm.data_type === 'number' && (
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Unit (optional)</label>
                                        <input
                                            placeholder="e.g. pips, R, ATR, MA"
                                            value={ruleForm.unit}
                                            onChange={e => setRuleForm({ ...ruleForm, unit: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        />
                                    </div>
                                )}
                            </div>
                        )}

                        {ruleForm.data_type === 'choice' && (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', padding: '0.85rem', background: 'var(--bg-color)', borderRadius: '6px' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>
                                        Valid Playbook Options (comma-separated)
                                    </label>
                                    <input
                                        required
                                        placeholder="e.g., Engulfing, Directional Pressure, Liquidity Sweep"
                                        value={ruleForm.options_text}
                                        onChange={e => setRuleForm({ ...ruleForm, options_text: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    />
                                </div>
                                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Pass Condition</label>
                                        <select
                                            value={ruleForm.match_mode}
                                            onChange={e => setRuleForm({ ...ruleForm, match_mode: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        >
                                            <option value="any">Any listed option passes</option>
                                            <option value="exact">Must match one specific option</option>
                                        </select>
                                    </div>
                                    {ruleForm.match_mode === 'exact' && (
                                        <div>
                                            <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Required Option</label>
                                            <select
                                                value={ruleForm.target_value}
                                                onChange={e => setRuleForm({ ...ruleForm, target_value: e.target.value })}
                                                style={{ width: '100%', padding: '0.45rem' }}
                                            >
                                                <option value="">-- Select --</option>
                                                {ruleForm.options_text.split(',').map(s => s.trim()).filter(Boolean).map(opt => (
                                                    <option key={opt} value={opt}>{opt}</option>
                                                ))}
                                            </select>
                                        </div>
                                    )}
                                </div>
                            </div>
                        )}

                        {ruleForm.data_type === 'text' && (
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', padding: '0.85rem', background: 'var(--bg-color)', borderRadius: '6px' }}>
                                <div>
                                    <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Match Rule</label>
                                    <select
                                        value={ruleForm.operator}
                                        onChange={e => setRuleForm({ ...ruleForm, operator: e.target.value })}
                                        style={{ width: '100%', padding: '0.45rem' }}
                                    >
                                        {TEXT_OPERATORS.map(op => <option key={op.id} value={op.id}>{op.label}</option>)}
                                    </select>
                                </div>
                                {ruleForm.operator !== 'any' && (
                                    <div>
                                        <label style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.2rem' }}>Expected Word / Phrase</label>
                                        <input
                                            required
                                            placeholder="e.g., New LL, Bullish BOS"
                                            value={ruleForm.target_value}
                                            onChange={e => setRuleForm({ ...ruleForm, target_value: e.target.value })}
                                            style={{ width: '100%', padding: '0.45rem' }}
                                        />
                                    </div>
                                )}
                            </div>
                        )}

                        <button type="submit" style={{ background: 'var(--accent)', color: '#0f172a', padding: '0.6rem 1.25rem', fontWeight: 'bold', border: 'none', cursor: 'pointer', borderRadius: '4px', width: 'fit-content' }}>
                            {editingRuleId ? 'Update Rule' : 'Save CESTR Rule'}
                        </button>
                    </form>
                </div>
            )}

            {rules.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', marginBottom: '2.5rem' }}>
                    No CESTR rules configured yet. Add your Condition, Entry, Stop, Target, and Risk rules above.
                </p>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '1.1rem', marginBottom: '3rem' }}>
                    {CESTR_PILLARS.map(pillar => {
                        const group = rules.filter(r => canonicalPillar(r.rule_type) === pillar.id);
                        if (group.length === 0) return null;
                        return (
                            <div key={pillar.id}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.5rem' }}>
                                    <span style={{
                                        padding: '0.15rem 0.5rem', borderRadius: '4px', fontSize: '0.72rem', fontWeight: 'bold',
                                        background: pillar.bg, color: pillar.text, textTransform: 'uppercase'
                                    }}>
                                        {pillar.label}
                                    </span>
                                    <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>({group.length})</span>
                                </div>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
                                    {group.map(rule => (
                                        <div key={rule.id} style={{
                                            display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem',
                                            background: 'var(--bg-panel)', padding: '0.85rem 1rem', borderRadius: '6px',
                                            borderLeft: `3px solid ${pillar.solid}`
                                        }}>
                                            <div style={{ minWidth: 0, flex: 1 }}>
                                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
                                                    <strong style={{ color: 'var(--text-primary)' }}>{rule.label}</strong>
                                                    {rule.is_required ? (
                                                        <span style={{ fontSize: '0.68rem', padding: '0.12rem 0.45rem', borderRadius: '999px', background: 'rgba(239, 68, 68, 0.14)', color: '#f87171', fontWeight: 'bold' }}>
                                                            Required
                                                        </span>
                                                    ) : (
                                                        <span style={{ fontSize: '0.68rem', padding: '0.12rem 0.45rem', borderRadius: '999px', background: 'var(--bg-color)', color: 'var(--text-muted)', border: '1px solid var(--border-color)' }}>
                                                            Optional
                                                        </span>
                                                    )}
                                                    <span style={{ fontSize: '0.74rem', padding: '0.15rem 0.5rem', borderRadius: '4px', background: 'var(--bg-color)', color: 'var(--accent)', border: '1px solid var(--border-color)' }}>
                                                        {formatRuleSpec(rule)}
                                                    </span>
                                                </div>
                                            </div>
                                            <div style={{ display: 'flex', gap: '0.85rem', flexShrink: 0 }}>
                                                <button onClick={() => handleEditRuleClick(rule)} style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: '0.85rem' }}>Edit</button>
                                                <button onClick={() => handleDeleteRule(rule.id)} style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.2rem', lineHeight: 1 }}>×</button>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}

            <hr style={{ borderColor: 'var(--border-color)', margin: '2rem 0' }} />

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                <h3 style={{ margin: 0 }}>Funding History</h3>
                <button
                    onClick={() => setIsDepositFormOpen(!isDepositFormOpen)}
                    style={{ background: 'var(--border-color)', color: 'var(--text-primary)', padding: '0.5rem 1rem', border: 'none', cursor: 'pointer', borderRadius: '4px' }}
                >
                    {isDepositFormOpen ? 'Cancel' : '+ Log Transaction'}
                </button>
            </div>

            {isDepositFormOpen && (
                <div style={{ background: 'var(--bg-panel)', padding: '1.5rem', borderRadius: '8px', marginBottom: '2rem' }}>
                    <form onSubmit={handleCreateDeposit} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                        <div style={{ display: 'flex', gap: '1rem' }}>
                            <select
                                value={newDeposit.kind}
                                onChange={e => setNewDeposit({ ...newDeposit, kind: e.target.value })}
                                style={{ padding: '0.5rem', flex: 1 }}
                            >
                                <option value="deposit">Deposit</option>
                                <option value="withdrawal">Withdrawal</option>
                            </select>
                            <div style={{ flex: 1 }}>
                                <DatePicker
                                    value={newDeposit.date}
                                    onChange={val => setNewDeposit({ ...newDeposit, date: val })}
                                    align="right"
                                />
                            </div>
                        </div>
                        <input
                            type="number"
                            step="0.01"
                            placeholder="Amount"
                            value={newDeposit.amount}
                            onChange={e => setNewDeposit({ ...newDeposit, amount: e.target.value })}
                            required
                            style={{ padding: '0.5rem' }}
                        />
                        <input
                            placeholder="Notes (optional)"
                            value={newDeposit.note}
                            onChange={e => setNewDeposit({ ...newDeposit, note: e.target.value })}
                            style={{ padding: '0.5rem' }}
                        />
                        <button type="submit" style={{ background: 'var(--accent)', color: 'var(--bg-color)', padding: '0.5rem', fontWeight: 'bold', border: 'none', cursor: 'pointer', borderRadius: '4px' }}>
                            Save Transaction
                        </button>
                    </form>
                </div>
            )}

            {deposits.length === 0 ? (
                <p style={{ color: 'var(--text-muted)' }}>No funding history.</p>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '3rem' }}>
                    {deposits.map(dep => (
                        <div key={dep.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', background: 'var(--bg-panel)', padding: '1rem', borderRadius: '4px', borderLeft: `4px solid ${dep.kind === 'deposit' ? '#22c55e' : '#ef4444'}` }}>
                            <div>
                                <div style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>{dep.date}</div>
                                <div style={{ color: 'var(--text-primary)', fontWeight: 'bold' }}>
                                    {dep.kind === 'deposit' ? '+' : '-'}${parseFloat(dep.amount).toFixed(2)}
                                </div>
                                {dep.note && <div style={{ color: 'var(--text-secondary)', fontSize: '0.875rem', marginTop: '0.25rem' }}>{dep.note}</div>}
                            </div>
                            <button onClick={() => handleDeleteDeposit(dep.id)} style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', fontSize: '1.2rem' }}>×</button>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
