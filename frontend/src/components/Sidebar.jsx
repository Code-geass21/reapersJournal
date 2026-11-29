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
                top: '50%',
                transform: 'translate(-50%, -52%)',
                width: '92px',
                height: '92px',
                opacity: isDark ? 0.36 : 0.18,
                pointerEvents: 'none',
                zIndex: 0,
                filter: isDark
                    ? 'drop-shadow(0 0 10px rgba(34, 211, 238, 0.55))'
                    : 'drop-shadow(0 2px 6px rgba(15, 23, 42, 0.35))'
            }}
        >
            {/* Scythe staff */}
            <path
                d="M53 9 L13 61"
                stroke="var(--accent)"
                strokeWidth="2.6"
                strokeLinecap="round"
            />
            {/* Curved scythe blade */}
            <path
                d="M53 9 C40 2 21 4 8 16 C20 11 36 11 48 18 Z"
                fill="var(--accent)"
            />
            {/* Hoodie & shoulders silhouette */}
            <path
                d="M30 15 C21 15 16 23 15 33 L12 48 C11 53 13 58 17 61 L43 61 C47 58 49 53 48 48 L45 33 C44 23 39 15 30 15 Z"
                fill={isDark ? '#020617' : '#0f172a'}
                stroke="var(--accent)"
                strokeWidth="1.2"
            />
            {/* Deep shadowed hood cavity */}
            <path
                d="M30 21 C25 21 22 26 22 32 C22 37 25 41 30 41 C35 41 38 37 38 32 C38 26 35 21 30 21 Z"
                fill="#020617"
            />
            {/* Subtle glowing eyes */}
            <path d="M25.5 30 L28.5 31" stroke="var(--accent)" strokeWidth="1.6" strokeLinecap="round" />
            <path d="M34.5 30 L31.5 31" stroke="var(--accent)" strokeWidth="1.6" strokeLinecap="round" />
            {/* Hoodie drawstrings */}
            <path d="M26 42 L25 51 M34 42 L35 51" stroke="var(--accent)" strokeWidth="1.2" strokeLinecap="round" opacity="0.8" />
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
            padding: '1.5rem 1rem 1.25rem',
            display: 'flex',
            flexDirection: 'column',
            borderRight: '1px solid var(--border-color)',
            height: '100vh',
            boxSizing: 'border-box'
        }}>
            {/* Brand Header over Larger Shadowed Reaper */}
            <div style={{
                position: 'relative',
                minHeight: '84px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                marginBottom: '1.5rem',
                overflow: 'visible'
            }}>
                <ReaperShadowBackdrop isDark={theme === 'dark'} />
                <h2 style={{
                    position: 'relative',
                    zIndex: 1,
                    color: 'var(--accent)',
                    margin: 0,
                    fontSize: '1.22rem',
                    letterSpacing: '0.4px',
                    whiteSpace: 'nowrap',
                    textShadow: theme === 'dark'
                        ? '0 2px 10px rgba(2, 6, 23, 0.98)'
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
