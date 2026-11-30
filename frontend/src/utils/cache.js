const responseCache = new Map();

export function getCached(key) {
    return responseCache.has(key) ? responseCache.get(key) : null;
}

export function setCached(key, data) {
    responseCache.set(key, data);
}

export function invalidateCachePrefix(prefixes = []) {
    if (!prefixes.length) {
        responseCache.clear();
        return;
    }
    for (const key of responseCache.keys()) {
        if (prefixes.some(p => key.startsWith(p))) {
            responseCache.delete(key);
        }
    }
}

export function clearApiCache() {
    responseCache.clear();
}
