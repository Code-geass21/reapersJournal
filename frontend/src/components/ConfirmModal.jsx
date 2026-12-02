import React, { createContext, useContext, useState, useCallback, useEffect, useRef } from 'react';

const ConfirmContext = createContext(null);

export function ConfirmProvider({ children }) {
    const [dialog, setDialog] = useState(null);
    const resolverRef = useRef(null);

    const closeWith = useCallback((result) => {
        if (resolverRef.current) {
            resolverRef.current(result);
            resolverRef.current = null;
        }
        setDialog(null);
    }, []);

    const confirm = useCallback((options) => {
        // Cancel any previous pending dialog cleanly
        if (resolverRef.current) {
            resolverRef.current(false);
            resolverRef.current = null;
        }
        const normalized = typeof options === 'string'
    ? { title: 'Confirm Action', message: options }
    : options;

    return new Promise((resolve) => {
        resolverRef.current = resolve;
        setDialog({
            title: normalized.title || 'Confirm Action',
            message: normalized.message || 'Are you sure you want to proceed?',
            confirmLabel: normalized.confirmLabel || 'Confirm',
            cancelLabel: normalized.cancelLabel || 'Cancel',
            danger: normalized.danger !== false,
        });
    });
    }, []);

    useEffect(() => {
        if (!dialog) return;
        const onKeyDown = (e) => {
            if (e.key === 'Escape') {
                e.preventDefault();
                closeWith(false);
            }
        };
        document.addEventListener('keydown', onKeyDown);
        return () => document.removeEventListener('keydown', onKeyDown);
    }, [dialog, closeWith]);

    return (
        <ConfirmContext.Provider value={confirm}>
        {children}

        {dialog && (
            <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="rj-confirm-title"
            onClick={() => closeWith(false)}
            style={{
                position: 'fixed',
                inset: 0,
                background: 'rgba(0, 0, 0, 0.65)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    padding: '1rem',
                    zIndex: 1200,
            }}
            >
            <div
            onClick={(e) => e.stopPropagation()}
            style={{
                background: 'var(--bg-panel)',
                    border: '1px solid var(--border-color)',
                    borderTop: `3px solid ${dialog.danger ? '#ef4444' : 'var(--accent)'}`,
                    borderRadius: '8px',
                    maxWidth: '420px',
                    width: '100%',
                    padding: '1.5rem',
                    boxShadow: '0 16px 40px rgba(0, 0, 0, 0.55)',
            }}
            >
            <h3
            id="rj-confirm-title"
            style={{
                margin: '0 0 0.65rem 0',
                color: dialog.danger ? '#ef4444' : 'var(--accent)',
                    fontSize: '1.05rem',
            }}
            >
            {dialog.title}
            </h3>

            <p style={{ margin: '0 0 1.4rem 0', color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.5 }}>
            {dialog.message}
            </p>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
            <button
            type="button"
            onClick={() => closeWith(false)}
            style={{
                padding: '0.5rem 1rem',
                background: 'transparent',
                border: '1px solid var(--border-color)',
                    color: 'var(--text-primary)',
                    borderRadius: '4px',
                    cursor: 'pointer',
                    fontSize: '0.875rem',
            }}
            >
            {dialog.cancelLabel}
            </button>
            <button
            type="button"
            autoFocus
            onClick={() => closeWith(true)}
            style={{
                padding: '0.5rem 1.1rem',
                background: dialog.danger ? '#ef4444' : 'var(--accent)',
                    border: 'none',
                    color: dialog.danger ? '#ffffff' : '#0f172a',
                    fontWeight: 'bold',
                    borderRadius: '4px',
                    cursor: 'pointer',
                    fontSize: '0.875rem',
            }}
            >
            {dialog.confirmLabel}
            </button>
            </div>
            </div>
            </div>
        )}
        </ConfirmContext.Provider>
    );
}

export function useConfirm() {
    const fn = useContext(ConfirmContext);
    if (!fn) {
        throw new Error('useConfirm must be used inside ConfirmProvider');
    }
    return fn;
}
