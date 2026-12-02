import axios from 'axios';
import { getCached, setCached, invalidateCachePrefix, clearApiCache } from './cache';

const api = axios.create({
    baseURL: '/api',
});

api.interceptors.request.use((config) => {
    const token = localStorage.getItem('token');
    if (token) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

// FIX FOR BUG 61, 75 & 76: Global response interceptor for 401 and 503
let maintenanceAlertShown = false;

api.interceptors.response.use(
    (response) => {
        // FIX FOR BUG 76: Clear maintenance state on first successful request
        if (maintenanceAlertShown) {
            maintenanceAlertShown = false;
            window.dispatchEvent(new Event('maintenance-recovered'));
        }

        // Automatically keep GET cache fresh after any write mutation
        const method = (response.config?.method || '').toLowerCase();
        if (['post', 'put', 'patch', 'delete'].includes(method)) {
            const url = response.config?.url || '';
            if (url.includes('/trades') || url.includes('/alerts')) {
                invalidateCachePrefix(['/trades', '/dashboard', '/strategies', '/logs']);
            } else if (url.includes('/strategies')) {
                invalidateCachePrefix(['/strategies', '/dashboard', '/logs']);
            } else if (url.includes('/studies')) {
                invalidateCachePrefix(['/studies', '/logs']);
            } else if (url.includes('/instruments')) {
                invalidateCachePrefix(['/instruments', '/logs']);
            } else if (url.includes('/settings')) {
                invalidateCachePrefix(['/settings', '/dashboard']);
            } else if (url.includes('/users')) {
                invalidateCachePrefix(['/users', '/logs']);
            } else if (url.includes('/restore')) {
                clearApiCache();
            }
        }
        return response;
    },
    (error) => {
        if (error.response) {
            // Token expired or invalid (skip for the login endpoint)
            if (error.response.status === 401) {
                const url = error.config.url || '';
                if (!url.includes('/auth/login')) {
                    clearApiCache();
                    localStorage.removeItem('token');
                    window.location.href = '/';
                }
            }
            // System under maintenance
            else if (error.response.status === 503) {
                if (!maintenanceAlertShown) {
                    maintenanceAlertShown = true;
                    window.dispatchEvent(new Event('maintenance-mode'));
                }
            }
        }
        return Promise.reject(error);
    }
);

const inFlightGets = new Map();

export function cachedGet(url, config) {
    // Only deduplicate standard GETs without custom responseType/params
    if (!config && inFlightGets.has(url)) {
        return inFlightGets.get(url);
    }

    const req = api.get(url, config)
    .then((res) => {
        if (!config) setCached(url, res.data);
        return res;
    })
    .finally(() => {
        if (!config) inFlightGets.delete(url);
    });

        if (!config) inFlightGets.set(url, req);
        return req;
}

export { getCached, setCached, clearApiCache };
export default api;
