import React, { useState, useEffect, useRef } from 'react';
import api from '../utils/api';
import {
    CESTR_PILLARS, canonicalPillar, getRuleDataType, formatRuleSpec, evaluateRuleClient
} from '../utils/cestr';

export default function ConditionChecklist({ strategyId, initialChecks = [], onChecksChange }) {
    const [rules, setRules] = useState([]);
    const [stateByRule, setStateByRule] = useState({});
    const initialChecksRef = useRef(initialChecks);
    initialChecksRef.current = initialChecks;

    const emitChecks = (ruleList, nextMap) => {
        const payload = ruleList.map(r => {
            const st = nextMap[r.id] || { passed: false, actual_value: '' };
            const ev = evaluateRuleClient(r, st.actual_value, st.passed);
            const cleanVal = st.actual_value !== null && st.actual_value !== undefined && String(st.actual_value).trim() !== ''
                ? String(st.actual_value).trim()
                : null;
            return {
                rule_id: r.id,
                passed: ev.passed,
                actual_value: cleanVal,
            };
        });
        onChecksChange(payload);
    };

    useEffect(() => {
        if (!strategyId) {
            setRules([]);
            setStateByRule({});
            onChecksChange([]);
            return;
        }

        let cancelled = false;
        api.get(`/strategies/${strategyId}/rules`)
            .then(res => {
                if (cancelled) return;
                const fetched = res.data || [];
                setRules(fetched);

                const savedMap = {};
                (initialChecksRef.current || []).forEach(c => {
                    savedMap[c.rule_id] = c;
                });

                const initMap = {};
                fetched.forEach(r => {
                    const prev = savedMap[r.id];
                    initMap[r.id] = {
                        passed: prev ? Boolean(prev.passed) : false,
                        actual_value: prev?.actual_value != null ? String(prev.actual_value) : '',
                    };
                });

                setStateByRule(initMap);
                emitChecks(fetched, initMap);
            })
            .catch(err => console.error('Failed to load rules', err));

        return () => { cancelled = true; };
    }, [strategyId]);

    const updateRuleState = (ruleId, patch) => {
        const nextMap = {
            ...stateByRule,
            [ruleId]: { ...(stateByRule[ruleId] || { passed: false, actual_value: '' }), ...patch },
        };
        setStateByRule(nextMap);
        emitChecks(rules, nextMap);
    };

    const checkAllBooleans = () => {
        const nextMap = { ...stateByRule };
        rules.forEach(r => {
            if (getRuleDataType(r) === 'boolean') {
                const trueLbl = r.params?.true_label || '';
                nextMap[r.id] = { passed: true, actual_value: trueLbl };
            }
        });
        setStateByRule(nextMap);
        emitChecks(rules, nextMap);
    };

    if (rules.length === 0) return null;

    const requiredRules = rules.filter(r => r.is_required);
    const passedRequired = requiredRules.filter(r => {
        const st = stateByRule[r.id] || { passed: false, actual_value: '' };
        return evaluateRuleClient(r, st.actual_value, st.passed).passed;
    }).length;
    const hasBooleanRule = rules.some(r => getRuleDataType(r) === 'boolean');

    return (
        <div style={{ background: 'var(--bg-color)', padding: '1.1rem 1.25rem', borderRadius: '6px', border: '1px solid var(--border-color)', marginTop: '0.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
                    <h4 style={{ margin: 0, color: 'var(--accent)' }}>CESTR Playbook Checklist</h4>
                    {requiredRules.length > 0 && (
                        <span style={{
                            fontSize: '0.74rem', fontWeight: 'bold', padding: '0.15rem 0.55rem', borderRadius: '999px',
                            background: passedRequired === requiredRules.length ? 'rgba(34, 197, 94, 0.16)' : 'rgba(234, 179, 8, 0.16)',
                            color: passedRequired === requiredRules.length ? '#4ade80' : '#facc15',
                        }}>
                            Required: {passedRequired}/{requiredRules.length} Passed
                        </span>
                    )}
                </div>

                {hasBooleanRule && (
                    <button
                        type="button"
                        onClick={checkAllBooleans}
                        style={{
                            background: 'transparent',
                            border: '1px solid var(--border-color)',
                            color: 'var(--text-secondary)',
                            fontSize: '0.74rem',
                            padding: '0.25rem 0.6rem',
                            borderRadius: '4px',
                            cursor: 'pointer',
                        }}
                    >
                        ✓ Check All Yes/No Rules
                    </button>
                )}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                {CESTR_PILLARS.map(pillar => {
                    const group = rules.filter(r => canonicalPillar(r.rule_type) === pillar.id);
                    if (group.length === 0) return null;

                    return (
                        <div key={pillar.id}>
                            <div style={{ fontSize: '0.72rem', fontWeight: 'bold', color: pillar.text, textTransform: 'uppercase', letterSpacing: '0.4px', marginBottom: '0.45rem' }}>
                                {pillar.code} — {pillar.label}
                            </div>

                            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                                {group.map(rule => {
                                    const dt = getRuleDataType(rule);
                                    const st = stateByRule[rule.id] || { passed: false, actual_value: '' };
                                    const ev = evaluateRuleClient(rule, st.actual_value, st.passed);
                                    const p = rule.params || {};

                                    const statusBadge = ev.passed ? (
                                        <span style={{ fontSize: '0.72rem', fontWeight: 'bold', padding: '0.18rem 0.5rem', borderRadius: '4px', background: 'rgba(34, 197, 94, 0.18)', color: '#4ade80', flexShrink: 0 }}>
                                            ✓ PASS
                                        </span>
                                    ) : ev.hasInput ? (
                                        <span style={{ fontSize: '0.72rem', fontWeight: 'bold', padding: '0.18rem 0.5rem', borderRadius: '4px', background: 'rgba(239, 68, 68, 0.18)', color: '#f87171', flexShrink: 0 }}>
                                            ✗ FAIL
                                        </span>
                                    ) : (
                                        <span style={{ fontSize: '0.72rem', padding: '0.18rem 0.5rem', borderRadius: '4px', background: 'var(--bg-panel)', color: 'var(--text-muted)', flexShrink: 0 }}>
                                            {rule.is_required ? 'Pending' : 'Optional'}
                                        </span>
                                    );

                                    return (
                                        <div
                                            key={rule.id}
                                            style={{
                                                background: 'var(--bg-panel)',
                                                padding: '0.75rem 0.9rem',
                                                borderRadius: '6px',
                                                border: `1px solid ${ev.passed ? 'rgba(34, 197, 94, 0.45)' : (ev.hasInput ? 'rgba(239, 68, 68, 0.45)' : 'var(--border-color)')}`,
                                                display: 'flex',
                                                flexDirection: 'column',
                                                gap: '0.5rem',
                                            }}
                                        >
                                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
                                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                                                    <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: '0.88rem' }}>
                                                        {rule.label}
                                                        {rule.is_required && <span style={{ color: '#ef4444', marginLeft: '0.25rem' }}>*</span>}
                                                    </span>
                                                    <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                                                        ({formatRuleSpec(rule)})
                                                    </span>
                                                </div>
                                                {statusBadge}
                                            </div>

                                            {/* 1. Boolean / Custom Word Toggle */}
                                            {dt === 'boolean' && (() => {
                                                const hasCustomWords = Boolean(p.true_label || p.false_label);
                                                const tLbl = p.true_label || 'True';
                                                const fLbl = p.false_label || 'False';
                                                if (!hasCustomWords) {
                                                    return (
                                                        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.84rem', color: 'var(--text-secondary)', cursor: 'pointer', width: 'fit-content' }}>
                                                            <input
                                                                type="checkbox"
                                                                checked={Boolean(st.passed)}
                                                                onChange={e => updateRuleState(rule.id, { passed: e.target.checked, actual_value: e.target.checked ? 'True' : '' })}
                                                                style={{ width: '16px', height: '16px', cursor: 'pointer' }}
                                                            />
                                                            Condition Met
                                                        </label>
                                                    );
                                                }
                                                return (
                                                    <div style={{ display: 'flex', gap: '0.45rem' }}>
                                                        <button
                                                            type="button"
                                                            onClick={() => updateRuleState(rule.id, { passed: true, actual_value: tLbl })}
                                                            style={{
                                                                padding: '0.32rem 0.75rem', borderRadius: '4px', fontSize: '0.8rem', cursor: 'pointer',
                                                                fontWeight: st.passed ? 'bold' : 'normal',
                                                                border: `1px solid ${st.passed ? '#22c55e' : 'var(--border-color)'}`,
                                                                background: st.passed ? 'rgba(34, 197, 94, 0.18)' : 'var(--bg-color)',
                                                                color: st.passed ? '#4ade80' : 'var(--text-secondary)',
                                                            }}
                                                        >
                                                            ✓ {tLbl}
                                                        </button>
                                                        <button
                                                            type="button"
                                                            onClick={() => updateRuleState(rule.id, { passed: false, actual_value: fLbl })}
                                                            style={{
                                                                padding: '0.32rem 0.75rem', borderRadius: '4px', fontSize: '0.8rem', cursor: 'pointer',
                                                                fontWeight: (!st.passed && st.actual_value === fLbl) ? 'bold' : 'normal',
                                                                border: `1px solid ${(!st.passed && st.actual_value === fLbl) ? '#ef4444' : 'var(--border-color)'}`,
                                                                background: (!st.passed && st.actual_value === fLbl) ? 'rgba(239, 68, 68, 0.18)' : 'var(--bg-color)',
                                                                color: (!st.passed && st.actual_value === fLbl) ? '#f87171' : 'var(--text-secondary)',
                                                            }}
                                                        >
                                                            ✗ {fLbl}
                                                        </button>
                                                    </div>
                                                );
                                            })()}

                                            {/* 2. Percent or Number Input */}
                                            {(dt === 'percent' || dt === 'number') && (
                                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                                                    <input
                                                        type="number"
                                                        step="any"
                                                        value={st.actual_value}
                                                        onChange={e => updateRuleState(rule.id, { actual_value: e.target.value })}
                                                        placeholder={`Enter observed value (${formatRuleSpec(rule)})`}
                                                        style={{ width: '220px', padding: '0.4rem 0.6rem', fontSize: '0.85rem' }}
                                                    />
                                                    {(dt === 'percent' || p.unit) && (
                                                        <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)', fontWeight: 'bold' }}>
                                                            {dt === 'percent' ? '%' : p.unit}
                                                        </span>
                                                    )}
                                                </div>
                                            )}

                                            {/* 3. Choice Pills */}
                                            {dt === 'choice' && (
                                                <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                                                    {(p.options || []).map(opt => {
                                                        const active = st.actual_value.toLowerCase() === String(opt).toLowerCase();
                                                        return (
                                                            <button
                                                                key={opt}
                                                                type="button"
                                                                onClick={() => updateRuleState(rule.id, { actual_value: active ? '' : opt })}
                                                                style={{
                                                                    padding: '0.3rem 0.7rem',
                                                                    borderRadius: '999px',
                                                                    fontSize: '0.8rem',
                                                                    cursor: 'pointer',
                                                                    border: `1px solid ${active ? 'var(--accent)' : 'var(--border-color)'}`,
                                                                    background: active ? 'rgba(34, 211, 238, 0.16)' : 'var(--bg-color)',
                                                                    color: active ? 'var(--accent)' : 'var(--text-secondary)',
                                                                    fontWeight: active ? 'bold' : 'normal',
                                                                }}
                                                            >
                                                                {opt}
                                                            </button>
                                                        );
                                                    })}
                                                    <button
                                                        type="button"
                                                        onClick={() => updateRuleState(rule.id, { actual_value: 'Not Met' })}
                                                        style={{
                                                            padding: '0.3rem 0.65rem',
                                                            borderRadius: '999px',
                                                            fontSize: '0.78rem',
                                                            cursor: 'pointer',
                                                            border: `1px solid ${st.actual_value === 'Not Met' ? '#ef4444' : 'var(--border-color)'}`,
                                                            background: st.actual_value === 'Not Met' ? 'rgba(239, 68, 68, 0.16)' : 'transparent',
                                                            color: st.actual_value === 'Not Met' ? '#f87171' : 'var(--text-muted)',
                                                        }}
                                                    >
                                                        None / Not Met
                                                    </button>
                                                </div>
                                            )}

                                            {/* 4. Text / Custom Word Input */}
                                            {dt === 'text' && (
                                                <input
                                                    type="text"
                                                    value={st.actual_value}
                                                    onChange={e => updateRuleState(rule.id, { actual_value: e.target.value })}
                                                    placeholder={p.target_value ? `Type observed word (expected: ${p.target_value})` : 'Type observed condition / word...'}
                                                    style={{ width: '100%', maxWidth: '380px', padding: '0.4rem 0.6rem', fontSize: '0.85rem' }}
                                                />
                                            )}
                                        </div>
                                    );
                                })}
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
