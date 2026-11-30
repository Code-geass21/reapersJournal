import React, { useState, useEffect, useRef } from 'react';
import { cachedGet, getCached } from '../utils/api';

export default function StrategyPicker({ selectedIds = [], onChange, align = 'left' }) {
    const [strategies, setStrategies] = useState(() => getCached('/strategies/') || []);
    const [isOpen, setIsOpen] = useState(false);
    const [search, setSearch] = useState('');
    const containerRef = useRef(null);
    const allCheckboxRef = useRef(null);

    useEffect(() => {
        cachedGet('/strategies/')
            .then(res => setStrategies(res.data || []))
            .catch(console.error);
    }, []);

    // Close dropdown on outside click or Escape
    useEffect(() => {
        if (!isOpen) return;
        const handleClickOutside = (e) => {
            if (containerRef.current && !containerRef.current.contains(e.target)) {
                setIsOpen(false);
            }
        };
        const handleKeyDown = (e) => {
            if (e.key === 'Escape') setIsOpen(false);
        };
        document.addEventListener('mousedown', handleClickOutside);
        document.addEventListener('keydown', handleKeyDown);
        return () => {
            document.removeEventListener('mousedown', handleClickOutside);
            document.removeEventListener('keydown', handleKeyDown);
        };
    }, [isOpen]);

    // Active strategies first, archived at bottom
    const sortedStrategies = [...strategies].sort((a, b) => {
        if (a.is_active !== b.is_active) return a.is_active ? -1 : 1;
        return a.name.localeCompare(b.name);
    });

    const allIds = sortedStrategies.map(s => s.id);
    const validSelected = selectedIds.filter(id => allIds.includes(id));

    // Empty array ([]) is the canonical "All Strategies" default
    const isAllSelected =
        allIds.length === 0 ||
        validSelected.length === 0 ||
        validSelected.length === allIds.length;

    const isPartiallySelected = !isAllSelected && validSelected.length > 0;

    useEffect(() => {
        if (allCheckboxRef.current) {
            allCheckboxRef.current.indeterminate = isPartiallySelected;
        }
    }, [isPartiallySelected, isOpen]);

    const isStrategyChecked = (id) => isAllSelected || validSelected.includes(id);

    const toggleAll = () => {
        // Always resets cleanly to All Strategies ([])
        onChange([]);
    };

    const toggleStrategy = (id) => {
        if (allIds.length <= 1) {
            onChange([]);
            return;
        }

        if (isAllSelected) {
            // Unchecking one item from "All" selects every other strategy
            onChange(allIds.filter(sId => sId !== id));
            return;
        }

        if (validSelected.includes(id)) {
            const next = validSelected.filter(sId => sId !== id);
            // If user unchecks the final remaining strategy, snap back to All Strategies
            onChange(next.length === 0 ? [] : next);
        } else {
            const next = [...validSelected, id];
            // Normalize full manual selection back to [] ("All Strategies")
            onChange(next.length === allIds.length ? [] : next);
        }
    };

    const selectOnly = (id, e) => {
        e.stopPropagation();
        onChange(allIds.length <= 1 ? [] : [id]);
    };

    // Compact trigger label
    let buttonLabel = 'All Strategies';
    let buttonTooltip = 'All Strategies selected';
    if (sortedStrategies.length === 0) {
        buttonLabel = 'No Strategies';
        buttonTooltip = 'No strategies created yet';
    } else if (isAllSelected) {
        buttonLabel = `All Strategies (${sortedStrategies.length})`;
        buttonTooltip = sortedStrategies.map(s => s.name).join(', ');
    } else if (validSelected.length === 1) {
        const one = sortedStrategies.find(s => s.id === validSelected[0]);
        buttonLabel = one ? one.name : '1 Strategy';
        buttonTooltip = buttonLabel;
    } else {
        buttonLabel = `${validSelected.length} of ${sortedStrategies.length} Strategies`;
        buttonTooltip = sortedStrategies
            .filter(s => validSelected.includes(s.id))
            .map(s => s.name)
            .join(', ');
    }

    const filteredStrategies = search.trim()
        ? sortedStrategies.filter(s => s.name.toLowerCase().includes(search.trim().toLowerCase()))
        : sortedStrategies;

    return (
        <div ref={containerRef} style={{ position: 'relative', display: 'inline-block', minWidth: '195px', maxWidth: '240px' }}>
            {/* Compact Dropdown Trigger */}
            <button
                type="button"
                title={buttonTooltip}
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
                    color: 'var(--text-primary)',
                    border: `1px solid ${isOpen ? 'var(--accent)' : 'var(--border-color)'}`,
                    borderRadius: '4px',
                    cursor: 'pointer',
                    fontSize: '0.875rem',
                    fontWeight: 500,
                }}
            >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {buttonLabel}
                </span>
                <span style={{
                    fontSize: '0.7rem',
                    color: 'var(--text-muted)',
                    transform: isOpen ? 'rotate(180deg)' : 'rotate(0deg)',
                    transition: 'transform 0.15s ease',
                    flexShrink: 0,
                }}>
                    ▼
                </span>
            </button>

            {/* Dropdown Checkbox Popover */}
            {isOpen && (
                <div style={{
                    position: 'absolute',
                    top: 'calc(100% + 6px)',
                    [align === 'right' ? 'right' : 'left']: 0,
                    minWidth: '260px',
                    maxWidth: '320px',
                    background: 'var(--bg-panel)',
                    border: '1px solid var(--border-color)',
                    borderRadius: '8px',
                    boxShadow: '0 10px 28px rgba(0, 0, 0, 0.45)',
                    zIndex: 200,
                    overflow: 'hidden',
                }}>
                    {/* Optional Search when > 5 strategies */}
                    {sortedStrategies.length > 5 && (
                        <div style={{ padding: '0.5rem', borderBottom: '1px solid var(--border-color)' }}>
                            <input
                                type="text"
                                value={search}
                                onChange={e => setSearch(e.target.value)}
                                placeholder="Filter strategies..."
                                autoFocus
                                style={{ width: '100%', padding: '0.35rem 0.5rem', fontSize: '0.8rem' }}
                            />
                        </div>
                    )}

                    {/* Select All Header Row */}
                    {sortedStrategies.length > 0 && (
                        <label style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            padding: '0.6rem 0.75rem',
                            background: 'var(--bg-color)',
                            borderBottom: '1px solid var(--border-color)',
                            cursor: 'pointer',
                            fontSize: '0.82rem',
                            fontWeight: 'bold',
                            color: 'var(--accent)',
                        }}>
                            <span style={{ display: 'flex', alignItems: 'center', gap: '0.55rem' }}>
                                <input
                                    ref={allCheckboxRef}
                                    type="checkbox"
                                    checked={isAllSelected}
                                    onChange={toggleAll}
                                    style={{ accentColor: 'var(--accent)', cursor: 'pointer' }}
                                />
                                All Strategies
                            </span>
                            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', fontWeight: 'normal' }}>
                                {isAllSelected ? sortedStrategies.length : validSelected.length}/{sortedStrategies.length}
                            </span>
                        </label>
                    )}

                    {/* Scrollable Strategy Checkboxes */}
                    <div style={{ maxHeight: '240px', overflowY: 'auto' }}>
                        {filteredStrategies.length === 0 ? (
                            <div style={{ padding: '0.85rem', textAlign: 'center', fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                                {sortedStrategies.length === 0 ? 'No strategies yet.' : 'No matching strategies.'}
                            </div>
                        ) : (
                            filteredStrategies.map(s => {
                                const checked = isStrategyChecked(s.id);
                                return (
                                    <div
                                        key={s.id}
                                        onClick={() => toggleStrategy(s.id)}
                                        style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'space-between',
                                            gap: '0.5rem',
                                            padding: '0.55rem 0.75rem',
                                            cursor: 'pointer',
                                            borderBottom: '1px solid var(--border-color)',
                                            background: checked ? 'rgba(34, 211, 238, 0.06)' : 'transparent',
                                        }}
                                    >
                                        <span style={{ display: 'flex', alignItems: 'center', gap: '0.55rem', minWidth: 0, flex: 1 }}>
                                            <input
                                                type="checkbox"
                                                checked={checked}
                                                onChange={() => {}}
                                                style={{ accentColor: 'var(--accent)', cursor: 'pointer', flexShrink: 0 }}
                                            />
                                            <span
                                                title={s.name}
                                                style={{
                                                    fontSize: '0.84rem',
                                                    color: s.is_active ? 'var(--text-primary)' : 'var(--text-muted)',
                                                    overflow: 'hidden',
                                                    textOverflow: 'ellipsis',
                                                    whiteSpace: 'nowrap',
                                                }}
                                            >
                                                {s.name}
                                                {!s.is_active && <span style={{ fontSize: '0.72rem' }}> (Archived)</span>}
                                            </span>
                                        </span>

                                        {sortedStrategies.length > 1 && (
                                            <button
                                                type="button"
                                                onClick={(e) => selectOnly(s.id, e)}
                                                title={`Show only ${s.name}`}
                                                style={{
                                                    background: 'transparent',
                                                    border: '1px solid var(--border-color)',
                                                    color: 'var(--text-muted)',
                                                    borderRadius: '4px',
                                                    padding: '0.12rem 0.4rem',
                                                    fontSize: '0.7rem',
                                                    cursor: 'pointer',
                                                    flexShrink: 0,
                                                }}
                                            >
                                                Only
                                            </button>
                                        )}
                                    </div>
                                );
                            })
                        )}
                    </div>
                </div>
            )}
        </div>
    );
}
