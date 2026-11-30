import React, { useState, useEffect } from 'react';
import { cachedGet, getCached } from '../utils/api';

const NEWS_URL = '/dashboard/news';

export default function NewsPanel() {
    const cached = getCached(NEWS_URL);
    const [events, setEvents] = useState(() => cached?.events || []);
    const [loading, setLoading] = useState(() => !cached);
    const [error, setError] = useState('');

    useEffect(() => {
        let isMounted = true;
        cachedGet(NEWS_URL)
            .then(res => {
                if (!isMounted) return;
                setEvents(res.data?.events || []);
                setError('');
            })
            .catch(err => {
                if (!isMounted) return;
                if (!cached) setError('Failed to load calendar events.');
                console.error(err);
            })
            .finally(() => {
                if (isMounted) setLoading(false);
            });

        return () => {
            isMounted = false;
        };
    }, []);

    return (
        <div style={{
            background: 'var(--bg-panel)',
            padding: '1.25rem',
            borderRadius: '8px',
            border: '1px solid var(--border-color)',
            flex: '1 1 320px',
            minWidth: '300px',
            display: 'flex',
            flexDirection: 'column',
        }}>
            <h3 style={{ margin: '0 0 1rem 0', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <span style={{ fontSize: '1.2rem' }}>📅</span> Upcoming Volatility
            </h3>

            {loading ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                    {[1, 2, 3].map(n => (
                        <div key={n} style={{
                            height: '44px',
                            borderRadius: '6px',
                            background: 'var(--bg-color)',
                            border: '1px solid var(--border-color)',
                            opacity: 0.6,
                        }} />
                    ))}
                </div>
            ) : error ? (
                <div style={{ color: '#ef4444', fontSize: '0.875rem' }}>{error}</div>
            ) : events.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', margin: 0, fontSize: '0.875rem' }}>
                    No major economic events in the next 48 hours.
                </p>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
                    {events.map((e, idx) => {
                        const eventDate = new Date(e.time);
                        const isHigh = e.impact === 'High';

                        return (
                            <div
                                key={`${e.time}-${e.title}-${idx}`}
                                style={{
                                    display: 'flex',
                                    gap: '0.85rem',
                                    alignItems: 'center',
                                    borderBottom: idx < events.length - 1 ? '1px solid var(--border-color)' : 'none',
                                    paddingBottom: idx < events.length - 1 ? '0.75rem' : 0,
                                }}
                            >
                                <div style={{
                                    padding: '0.2rem 0.5rem',
                                    borderRadius: '4px',
                                    fontSize: '0.72rem',
                                    fontWeight: 'bold',
                                    background: isHigh ? 'rgba(239, 68, 68, 0.16)' : 'rgba(245, 158, 11, 0.16)',
                                    color: isHigh ? '#ef4444' : '#f59e0b',
                                    minWidth: '58px',
                                    textAlign: 'center',
                                    flexShrink: 0,
                                }}>
                                    {e.impact.toUpperCase()}
                                </div>

                                <div style={{ flex: 1, minWidth: 0 }}>
                                    <div style={{ fontWeight: 'bold', color: 'var(--text-primary)', fontSize: '0.875rem' }}>
                                        {e.country} - {e.title}
                                    </div>
                                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                                        {eventDate.toLocaleString('en-IN', {
                                            timeZone: 'Asia/Kolkata',
                                            weekday: 'short',
                                            month: 'short',
                                            day: 'numeric',
                                            hour: '2-digit',
                                            minute: '2-digit',
                                            hour12: true,
                                        })} IST
                                    </div>
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
