import React, { useState, useEffect } from 'react';
import { NavLink } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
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
                width: '58px',
                height: '58px',
                opacity: isDark ? 0.28 : 0.16,
                pointerEvents: 'none',
                zIndex: 0,
                filter: isDark
                    ? 'drop-shadow(0 0 6px rgba(34, 211, 238, 0.55))'
                    : 'drop-shadow(0 2px 4px rgba(15, 23, 42, 0.35))'
            }}
        >
            {/* Scythe staff */}
            <path
                d="M52 10 L14 60"
                stroke="var(--accent)"
                strokeWidth="2.6"
                strokeLinecap="round"
            />
            {/* Curved scythe blade */}
            <path
                d="M52 10 C40 3 22 5 9 16 C21 12 36 12 47 18 Z"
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

export default function Sidebar() {
    const { theme, toggleTheme } = useTheme();
    const [profile, setProfile] = useState(null);
    const [avatarUrl, setAvatarUrl] = useState(null);

    // FIX FOR BUG 27: Extract loading logic into a reusable function
    const loadProfile = async () => {
        try {
            if (!localStorage.getItem('token')) return;

            const res = await api.get('/users/me');
            setProfile(res.data);

            if (res.data.avatar_attachment_id) {
                // Ensure we don't cache the old image by appending a timestamp query
                const timestamp = new Date().getTime();

                const avatarRes = await api.get(
                    `/attachments/${res.data.avatar_attachment_id}/file?t=${timestamp}`,
                    { responseType: 'blob' }
                );

                // Cleanup old object URL to prevent memory leaks
                if (avatarUrl) {
                    URL.revokeObjectURL(avatarUrl);
                }

                setAvatarUrl(URL.createObjectURL(avatarRes.data));
            }
        } catch (err) {
            console.error("Failed to load profile", err);
        }
    };

    useEffect(() => {
        loadProfile();

        // Listen for a custom event emitted by the Settings page
        const handleAvatarUpdate = () => {
            loadProfile();
        };

        window.addEventListener('avatar-updated', handleAvatarUpdate);

        return () => {
            window.removeEventListener('avatar-updated', handleAvatarUpdate);

            // Final cleanup of the blob URL
            if (avatarUrl) URL.revokeObjectURL(avatarUrl);
        };
    }, []);

    // Keep linkStyle exactly as it is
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

    return (
        <aside style={{
            width: '250px',
            flexShrink: 0,
            background: 'var(--bg-panel)',
            padding: '2rem 1rem',
            display: 'flex',
            flexDirection: 'column',
            borderRight: '1px solid var(--border-color)',
            height: '100vh',
            boxSizing: 'border-box'
        }}>
            {/* Header with DP + Brand over Shadowed Reaper */}
            <div style={{
                display: 'flex',
                alignItems: 'center',
                gap: '0.65rem',
                marginBottom: '2rem',
                padding: '0 0.25rem'
            }}>
                {avatarUrl ? (
                    <img
                        src={avatarUrl}
                        alt="Avatar"
                        style={{
                            width: '36px',
                            height: '36px',
                            flexShrink: 0,
                            borderRadius: '50%',
                            objectFit: 'cover',
                            position: 'relative',
                            zIndex: 1
                        }}
                    />
                ) : (
                    <div style={{
                        width: '36px',
                        height: '36px',
                        flexShrink: 0,
                        borderRadius: '50%',
                        background: 'var(--border-color)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: 'var(--text-primary)',
                        fontWeight: 'bold',
                        position: 'relative',
                        zIndex: 1
                    }}>
                        {profile?.display_name?.charAt(0) ||
                            profile?.username?.charAt(0) || 'U'}
                    </div>
                )}

                <div style={{
                    position: 'relative',
                    flex: 1,
                    minHeight: '44px',
                    display: 'flex',
                    alignItems: 'center'
                }}>
                    <ReaperShadowBackdrop isDark={theme === 'dark'} />
                    <h2 style={{
                        position: 'relative',
                        zIndex: 1,
                        color: 'var(--accent)',
                        margin: 0,
                        fontSize: '1.125rem',
                        whiteSpace: 'nowrap',
                        textShadow: theme === 'dark'
                            ? '0 2px 8px rgba(2, 6, 23, 0.95)'
                            : '0 1px 4px rgba(255, 255, 255, 0.9)'
                    }}>
                        Reaper's Journal
                    </h2>
                </div>
            </div>

            <nav style={{ flex: 1 }}>
                <NavLink to="/" style={linkStyle}>Dashboard</NavLink>
                <NavLink to="/journal" style={linkStyle}>Journal</NavLink>
                <NavLink to="/strategies" style={linkStyle}>Strategies</NavLink>
                <NavLink to="/logs" style={linkStyle}>Logs</NavLink>
                <NavLink to="/settings" style={linkStyle}>Settings</NavLink>
                <NavLink to="/help" style={linkStyle}>Help</NavLink>
            </nav>

            <div style={{
                marginTop: 'auto',
                borderTop: '1px solid var(--border-color)',
                paddingTop: '1rem',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between'
            }}>
                <span style={{
                    color: 'var(--text-muted)',
                    fontSize: '0.875rem'
                }}>
                    Theme
                </span>

                <button
                    onClick={toggleTheme}
                    style={{
                        background: 'var(--border-color)',
                        border: 'none',
                        color: 'var(--text-primary)',
                        padding: '0.25rem 0.5rem',
                        borderRadius: '4px',
                        cursor: 'pointer'
                    }}
                >
                    {theme === 'dark' ? '🌙' : '☀️'}
                </button>
            </div>
        </aside>
    );
}
