import React, { useState, useEffect, useRef } from 'react';
import { NavLink } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { useAuth } from '../hooks/useAuth';
import api from '../utils/api';

function ReaperShadowBackdrop({ isDark }) {
    return (
        <svg
            viewBox="0 0 64 64"
            aria-hidden="true"
            style={{
                position: 'absolute',
                left: '50%',
                top: '0px',
                transform: 'translateX(-50%)',
                width: '120px',
                height: '120px',
                opacity: isDark ? 0.52 : 0.24,
                pointerEvents: 'none',
                zIndex: 0,
                filter: isDark
                    ? 'drop-shadow(0 0 12px rgba(34, 211, 238, 0.5))'
                    : 'drop-shadow(0 2px 6px rgba(15, 23, 42, 0.3))'
            }}
        >
            {/* Scythe staff */}
            <path
                d="M54 8 L12 60"
                stroke="var(--accent)"
                strokeWidth="2.4"
                strokeLinecap="round"
            />
            {/* Curved scythe blade */}
            <path
                d="M54 8 C40 1 20 3 7 15 C19 10 36 10 49 17 Z"
                fill="var(--accent)"
            />
            {/* Hoodie & shoulders silhouette */}
            <path
                d="M30 14 C21 14 15 22 14 33 L10 50 C9 55 12 60 16 62 L44 62 C48 60 51 55 50 50 L46 33 C45 22 39 14 30 14 Z"
                fill={isDark ? '#020617' : '#0f172a'}
                stroke="var(--accent)"
                strokeWidth="1.2"
            />
            {/* Deep shadowed hood cavity */}
            <path
                d="M30 19 C24.5 19 21 24.5 21 31 C21 36.5 24.5 40.5 30 40.5 C35.5 40.5 39 36.5 39 31 C39 24.5 35.5 19 30 19 Z"
                fill="#020617"
            />
            {/* Sharp glowing eyes */}
            <path d="M23.5 28.5 L28.5 30.2 L26.2 31.8 Z" fill="var(--accent)" />
            <path d="M36.5 28.5 L31.5 30.2 L33.8 31.8 Z" fill="var(--accent)" />
            {/* Hoodie drawstrings */}
            <path
                d="M26 42 L25 50 M34 42 L35 50"
                stroke="var(--accent)"
                strokeWidth="1.2"
                strokeLinecap="round"
                opacity="0.7"
            />
        </svg>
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
    const [profile, setProfile] = useState(null);
    const [avatarUrl, setAvatarUrl] = useState(null);
    const avatarUrlRef = useRef(null);

    const loadProfile = async () => {
        try {
            if (!localStorage.getItem('token')) return;

            const res = await api.get('/users/me');
            setProfile(res.data);

            if (res.data.avatar_attachment_id) {
                const timestamp = new Date().getTime();
                const avatarRes = await api.get(
                    `/attachments/${res.data.avatar_attachment_id}/file?t=${timestamp}`,
                    { responseType: 'blob' }
                );

                if (avatarUrlRef.current) {
                    URL.revokeObjectURL(avatarUrlRef.current);
                }

                const nextUrl = URL.createObjectURL(avatarRes.data);
                avatarUrlRef.current = nextUrl;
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
            {/* Brand Header with Reaper Rising Clear Above Title */}
            <div style={{
                position: 'relative',
                height: '116px',
                display: 'flex',
                alignItems: 'flex-end',
                justifyContent: 'center',
                paddingBottom: '4px',
                marginBottom: '1.25rem',
                overflow: 'visible'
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
                        ? '0 2px 10px rgba(2, 6, 23, 0.98), 0 0 18px rgba(2, 6, 23, 0.95)'
                        : '0 1px 6px rgba(255, 255, 255, 0.95)'
                }}>
                    Reaper's Journal
                </h2>
            </div>

            <nav style={{ flex: 1 }}>
                <NavLink to="/" style={linkStyle}>Dashboard</NavLink>
                <NavLink to="/journal" style={linkStyle}>Journal</NavLink>
                <NavLink to="/strategies" style={linkStyle}>Strategies</NavLink>
                <NavLink to="/logs" style={linkStyle}>Logs</NavLink>
                <NavLink to="/settings" style={linkStyle}>Settings</NavLink>
                <NavLink to="/help" style={linkStyle}>Help</NavLink>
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
