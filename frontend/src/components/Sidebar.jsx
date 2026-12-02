import React, { useState, useEffect, useRef } from 'react';
import { NavLink } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { useAuth } from '../hooks/useAuth';
import api, { cachedGet, getCached } from '../utils/api';

const prefetchRoute = (path) => {
    const map = {
        '/journal': ['/trades/', '/strategies/', '/instruments/?include_inactive=true'],
        '/strategies': ['/strategies/'],
        '/studies': ['/studies/', '/instruments/?include_inactive=true'],
        '/logs': ['/logs/?limit=200&view=friendly'],
        '/settings': ['/users/me', '/instruments/', '/settings/preferences'],
        '/help': ['/help/'],
    };
    (map[path] || []).forEach((url) => {
        if (!getCached(url)) cachedGet(url).catch(() => {});
    });
};

function ReaperShadowBackdrop({ isDark }) {
    const mask = 'radial-gradient(ellipse 46% 48% at 50% 48%, rgba(0, 0, 0, 1) 62%, rgba(0, 0, 0, 0) 94%)';

    return (
        <img
            src="/favicon.png?v=2"
            alt=""
            aria-hidden="true"
            style={{
                position: 'absolute',
                left: '50%',
                top: '-14px',
                transform: 'translateX(-50%)',
                width: '156px',
                height: '156px',
                objectFit: 'contain',
                pointerEvents: 'none',
                userSelect: 'none',
                zIndex: 0,
                opacity: isDark ? 0.62 : 0.22,
                mixBlendMode: isDark ? 'lighten' : 'multiply',
                filter: isDark
                    ? 'drop-shadow(0 0 10px rgba(34, 211, 238, 0.35))'
                    : 'grayscale(1) invert(1) contrast(2) brightness(1.12)',
                WebkitMaskImage: mask,
                maskImage: mask
            }}
        />
    );
}

function ExitDoorIcon() {
    return (
        <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            style={{ display: 'block' }}
        >
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
            <polyline points="16 17 21 12 16 7" />
            <line x1="21" y1="12" x2="9" y2="12" />
        </svg>
    );
}

export default function Sidebar() {
    const { theme, toggleTheme } = useTheme();
    const { logout } = useAuth();
    const [profile, setProfile] = useState(() => getCached('/users/me'));
    const [avatarUrl, setAvatarUrl] = useState(null);
    const avatarUrlRef = useRef(null);
    const loadedAvatarIdRef = useRef(null);

    const loadProfile = async () => {
        try {
            if (!localStorage.getItem('token')) return;

            const res = await cachedGet('/users/me');
            setProfile(res.data);

            const nextAvatarId = res.data.avatar_attachment_id;
            if (nextAvatarId && loadedAvatarIdRef.current !== nextAvatarId) {
                const avatarRes = await api.get(
                    `/attachments/${nextAvatarId}/file`,
                    { responseType: 'blob' }
                );

                if (avatarUrlRef.current) {
                    URL.revokeObjectURL(avatarUrlRef.current);
                }

                const nextUrl = URL.createObjectURL(avatarRes.data);
                avatarUrlRef.current = nextUrl;
                loadedAvatarIdRef.current = nextAvatarId;
                setAvatarUrl(nextUrl);
            }
        } catch (err) {
            console.error("Failed to load profile", err);
        }
    };

    useEffect(() => {
        loadProfile();

        const handleProfileRefresh = () => {
            loadProfile();
        };

        window.addEventListener('avatar-updated', handleProfileRefresh);
        window.addEventListener('profile-updated', handleProfileRefresh);

        return () => {
            window.removeEventListener('avatar-updated', handleProfileRefresh);
            window.removeEventListener('profile-updated', handleProfileRefresh);
            if (avatarUrlRef.current) {
                URL.revokeObjectURL(avatarUrlRef.current);
            }
        };
    }, []);

    const linkStyle = ({ isActive }) => ({
        display: 'block',
        padding: '0.75rem 1rem',
        color: isActive ? 'var(--accent)' : 'var(--text-secondary)',
        textDecoration: 'none',
        fontWeight: isActive ? 'bold' : 'normal',
        background: isActive ? 'var(--border-color)' : 'transparent',
        borderRadius: '4px',
        marginBottom: '0.5rem',
        transition: 'background 0.2s, color 0.2s'
    });

    const displayName = profile?.display_name?.trim() || profile?.username || 'User';

    return (
        <aside style={{
            width: '250px',
            flexShrink: 0,
            background: 'var(--bg-panel)',
            padding: '1rem 1rem 1.25rem',
            display: 'flex',
            flexDirection: 'column',
            borderRight: '1px solid var(--border-color)',
            height: '100vh',
            boxSizing: 'border-box'
        }}>
            {/* Brand Header with Reaper Shadow Rising Above Title */}
            <div style={{
                position: 'relative',
                height: '132px',
                display: 'flex',
                alignItems: 'flex-end',
                justifyContent: 'center',
                paddingBottom: '6px',
                marginBottom: '1.25rem',
                overflow: 'hidden'
            }}>
                <ReaperShadowBackdrop isDark={theme === 'dark'} />
                <h2 style={{
                    position: 'relative',
                    zIndex: 1,
                    color: 'var(--accent)',
                    margin: 0,
                    fontSize: '1.25rem',
                    lineHeight: 1.2,
                    letterSpacing: '0.4px',
                    whiteSpace: 'nowrap',
                    textShadow: theme === 'dark'
                        ? '0 2px 10px rgba(15, 23, 42, 0.98), 0 0 16px rgba(15, 23, 42, 0.95)'
                        : '0 1px 6px rgba(255, 255, 255, 0.95)'
                }}>
                    Reaper's Journal
                </h2>
            </div>

            <nav style={{ flex: 1 }}>
                <NavLink to="/" style={linkStyle}>Dashboard</NavLink>
                <NavLink to="/journal" style={linkStyle} onMouseEnter={() => prefetchRoute('/journal')}>Journal</NavLink>
                <NavLink to="/strategies" style={linkStyle} onMouseEnter={() => prefetchRoute('/strategies')}>Strategies</NavLink>
                <NavLink to="/studies" style={linkStyle} onMouseEnter={() => prefetchRoute('/studies')}>Behaviour Study</NavLink>
                <NavLink to="/logs" style={linkStyle} onMouseEnter={() => prefetchRoute('/logs')}>Logs</NavLink>
                <NavLink to="/settings" style={linkStyle} onMouseEnter={() => prefetchRoute('/settings')}>Settings</NavLink>
                <NavLink to="/help" style={linkStyle} onMouseEnter={() => prefetchRoute('/help')}>Help</NavLink>
            </nav>

            {/* Footer: Profile + Theme + Logout */}
            <div style={{
                marginTop: 'auto',
                borderTop: '1px solid var(--border-color)',
                paddingTop: '1rem',
                display: 'flex',
                flexDirection: 'column',
                gap: '0.75rem'
            }}>
                {/* Profile Picture + Display Name */}
                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.75rem',
                    padding: '0.45rem 0.5rem',
                    background: 'var(--bg-color)',
                    borderRadius: '6px',
                    border: '1px solid var(--border-color)'
                }}>
                    {avatarUrl ? (
                        <img
                            src={avatarUrl}
                            alt="Avatar"
                            style={{
                                width: '34px',
                                height: '34px',
                                flexShrink: 0,
                                borderRadius: '50%',
                                objectFit: 'cover'
                            }}
                        />
                    ) : (
                        <div style={{
                            width: '34px',
                            height: '34px',
                            flexShrink: 0,
                            borderRadius: '50%',
                            background: 'var(--border-color)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            color: 'var(--text-primary)',
                            fontWeight: 'bold',
                            fontSize: '0.9rem'
                        }}>
                            {displayName.charAt(0).toUpperCase()}
                        </div>
                    )}
                    <div style={{ minWidth: 0, flex: 1 }}>
                        <div
                            title={displayName}
                            style={{
                                color: 'var(--text-primary)',
                                fontWeight: 'bold',
                                fontSize: '0.875rem',
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis'
                            }}
                        >
                            {displayName}
                        </div>
                        {profile?.display_name && profile?.username && (
                            <div style={{
                                color: 'var(--text-muted)',
                                fontSize: '0.72rem',
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis'
                            }}>
                                @{profile.username}
                            </div>
                        )}
                    </div>
                </div>

                {/* Theme Toggle Row */}
                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '0 0.25rem'
                }}>
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>
                        Theme
                    </span>
                    <button
                        type="button"
                        onClick={toggleTheme}
                        title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
                        style={{
                            width: '34px',
                            height: '30px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            background: 'var(--border-color)',
                            border: 'none',
                            color: 'var(--text-primary)',
                            borderRadius: '4px',
                            cursor: 'pointer'
                        }}
                    >
                        {theme === 'dark' ? '🌙' : '☀️'}
                    </button>
                </div>

                {/* Logout Row (Exit Door right below Theme Toggle) */}
                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '0 0.25rem'
                }}>
                    <span style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>
                        Logout
                    </span>
                    <button
                        type="button"
                        onClick={logout}
                        title="Logout"
                        aria-label="Logout"
                        style={{
                            width: '34px',
                            height: '30px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            background: 'rgba(239, 68, 68, 0.14)',
                            border: '1px solid rgba(239, 68, 68, 0.4)',
                            color: '#ef4444',
                            borderRadius: '4px',
                            cursor: 'pointer'
                        }}
                    >
                        <ExitDoorIcon />
                    </button>
                </div>
            </div>
        </aside>
    );
}
