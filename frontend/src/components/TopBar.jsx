import React, { useState, useEffect } from 'react';
import ClockIST from './ClockIST';
import MiniPerformance from './MiniPerformance';
import api from '../utils/api';

export default function TopBar() {
    const [alerts, setAlerts] = useState([]);
    const [isAlertsOpen, setIsAlertsOpen] = useState(false);

    useEffect(() => {
        let isMounted = true;
        const fetchAlerts = async () => {
            try {
                if (!localStorage.getItem('token')) return;
                const res = await api.get('/alerts/');
                if (isMounted) setAlerts(res.data);
            } catch (err) {
                console.error("Failed to fetch alerts", err);
            }
        };

        fetchAlerts();
        const intervalId = setInterval(fetchAlerts, 30000);
        return () => {
            isMounted = false;
            clearInterval(intervalId);
        };
    }, []);

    const handleDismiss = async (alertId) => {
        try {
            await api.post(`/alerts/${alertId}/dismiss`);
            setAlerts(alerts.filter(a => a.id !== alertId));
        } catch (err) {
            console.error("Failed to dismiss alert", err);
        }
    };

    const handleConfirmClose = async (alertId) => {
        try {
            await api.post(`/alerts/${alertId}/confirm-close`);
            setAlerts(alerts.filter(a => a.id !== alertId));
        } catch (err) {
            alert(err.response?.data?.detail || 'Failed to confirm trade closure. It may already be closed.');
        }
    };

    const newAlertsCount = alerts.filter(a => a.status === 'new').length;

    return (
        <header style={{
            background: 'var(--bg-panel)',
            padding: '1rem 2rem',
            display: 'flex',
            justifyContent: 'flex-end',
            alignItems: 'center',
            borderBottom: '1px solid var(--border-color)'
        }}>
            <div style={{ display: 'flex', gap: '2rem', alignItems: 'center' }}>
                <div style={{ paddingRight: '2rem', borderRight: '1px solid var(--border-color)' }}>
                    <MiniPerformance />
                </div>

                <div style={{ position: 'relative' }}>
                    <button
                        onClick={() => setIsAlertsOpen(!isAlertsOpen)}
                        style={{ background: 'transparent', border: 'none', cursor: 'pointer', position: 'relative', fontSize: '1.5rem' }}
                    >
                        🔔
                        {newAlertsCount > 0 && (
                            <span style={{
                                position: 'absolute', top: 0, right: 0,
                                background: '#ef4444', color: 'white',
                                borderRadius: '50%', width: '16px', height: '16px',
                                fontSize: '0.6rem', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 'bold'
                            }}>
                                {newAlertsCount}
                            </span>
                        )}
                    </button>

                    {isAlertsOpen && (
                        <div style={{
                            position: 'absolute', top: '100%', right: 0, marginTop: '0.5rem',
                            background: 'var(--bg-color)', border: '1px solid var(--border-color)', borderRadius: '8px',
                            width: '320px', maxHeight: '400px', overflowY: 'auto', zIndex: 100,
                            boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.5)'
                        }}>
                            <div style={{ padding: '1rem', borderBottom: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                <h4 style={{ margin: 0, color: 'var(--text-primary)' }}>Active Alerts</h4>
                                <button onClick={() => setIsAlertsOpen(false)} style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}>✕</button>
                            </div>
                            {alerts.length === 0 ? (
                                <div style={{ padding: '1rem', color: 'var(--text-muted)', textAlign: 'center' }}>No active alerts.</div>
                            ) : (
                                <div style={{ display: 'flex', flexDirection: 'column' }}>
                                    {alerts.map(alert => (
                                        <div key={alert.id} style={{ padding: '1rem', borderBottom: '1px solid var(--border-color)' }}>
                                            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                                                <span style={{ fontSize: '0.75rem', fontWeight: 'bold', color: alert.kind === 'sl_hit' ? '#ef4444' : '#22c55e', textTransform: 'uppercase' }}>
                                                    {alert.kind.replace('_', ' ')}
                                                </span>
                                                <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                                                    {new Date(alert.created_at).toLocaleTimeString()}
                                                </span>
                                            </div>
                                            <p style={{ margin: '0 0 1rem 0', fontSize: '0.875rem', color: 'var(--text-primary)' }}>{alert.message}</p>
                                            <div style={{ display: 'flex', gap: '0.5rem' }}>
                                                {(alert.kind === 'sl_hit' || alert.kind === 'tp_hit') && alert.trade_id && (
                                                    <button
                                                        onClick={() => handleConfirmClose(alert.id)}
                                                        style={{ flex: 1, background: '#eab308', color: 'var(--bg-color)', border: 'none', padding: '0.4rem', borderRadius: '4px', fontWeight: 'bold', cursor: 'pointer', fontSize: '0.8rem' }}
                                                    >
                                                        Confirm Close
                                                    </button>
                                                )}
                                                <button
                                                    onClick={() => handleDismiss(alert.id)}
                                                    style={{ flex: 1, background: 'var(--border-color)', color: 'var(--text-primary)', border: 'none', padding: '0.4rem', borderRadius: '4px', cursor: 'pointer', fontSize: '0.8rem' }}
                                                >
                                                    Dismiss
                                                </button>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>
                    )}
                </div>

                <ClockIST />
            </div>
        </header>
    );
}
