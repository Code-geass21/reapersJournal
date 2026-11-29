const PREFIX = 'rj_cache:';
const responseCache = new Map();

export function getCached(key) {
    if (responseCache.has(key)) return responseCache.get(key);
    try {
        const raw = sessionStorage.getItem(PREFIX + key);
        if (raw !== null) {
            const parsed = JSON.parse(raw);
            responseCache.set(key, parsed);
            return parsed;
        }
    } catch { /* ignore storage errors */ }
    return null;
}

export function setCached(key, data) {
    responseCache.set(key, data);
    try {
        sessionStorage.setItem(PREFIX + key, JSON.stringify(data));
    } catch { /* ignore quota errors */ }
}

export function invalidateCachePrefix(prefixes = []) {
    if (!prefixes.length) {
        clearApiCache();
        return;
    }
    for (const key of responseCache.keys()) {
        if (prefixes.some(p => key.startsWith(p))) responseCache.delete(key);
    }
    try {
        for (let i = sessionStorage.length - 1; i >= 0; i--) {
            const k = sessionStorage.key(i);
            if (k && k.startsWith(PREFIX)) {
                const rawKey = k.slice(PREFIX.length);
                if (prefixes.some(p => rawKey.startsWith(p))) sessionStorage.removeItem(k);
            }
        }
    } catch { /* ignore */ }
}

export function clearApiCache() {
    responseCache.clear();
    try {
        for (let i = sessionStorage.length - 1; i >= 0; i--) {
            const k = sessionStorage.key(i);
            if (k && k.startsWith(PREFIX)) sessionStorage.removeItem(k);
        }
    } catch { /* ignore */ }
}
