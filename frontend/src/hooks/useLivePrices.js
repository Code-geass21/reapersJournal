import { useState, useEffect, useCallback } from 'react';
import api, { cachedGet, getCached } from '../utils/api';

const resolveRefreshSecs = (overrideSecs) => {
    if (typeof overrideSecs === 'number' && overrideSecs >= 5) return overrideSecs;
    const cached = getCached('/settings/preferences');
    const saved = Number(cached?.refresh_secs);
    return Number.isFinite(saved) && saved >= 10 ? saved : 30;
};

export function useLivePrices(overrideIntervalSecs = null) {
    const [liveData, setLiveData] = useState({});
    const [error, setError] = useState(null);
    const [isMaintenance, setIsMaintenance] = useState(false);
    const [intervalSecs, setIntervalSecs] = useState(() => resolveRefreshSecs(overrideIntervalSecs));

    useEffect(() => {
        if (typeof overrideIntervalSecs === 'number' && overrideIntervalSecs >= 5) {
            setIntervalSecs(overrideIntervalSecs);
            return;
        }
        let mounted = true;
        const syncPref = () => {
            if (!localStorage.getItem('token')) return;
            cachedGet('/settings/preferences')
            .then(res => {
                const saved = Number(res.data?.refresh_secs);
                if (mounted && Number.isFinite(saved) && saved >= 10) {
                    setIntervalSecs(saved);
                }
            })
            .catch(() => {});
        };
        syncPref();
        window.addEventListener('preferences-updated', syncPref);
        return () => {
            mounted = false;
            window.removeEventListener('preferences-updated', syncPref);
        };
    }, [overrideIntervalSecs]);

    useEffect(() => {
        const handleMaintenance = () => setIsMaintenance(true);
        const handleRecovered = () => setIsMaintenance(false);
        window.addEventListener('maintenance-mode', handleMaintenance);
        window.addEventListener('maintenance-recovered', handleRecovered);
        return () => {
            window.removeEventListener('maintenance-mode', handleMaintenance);
            window.removeEventListener('maintenance-recovered', handleRecovered);
        };
    }, []);

    const fetchPrices = useCallback(async () => {
        try {
            if (!localStorage.getItem('token')) return;
            const res = await api.get('/prices/open');
            const dataDict = {};
            res.data.forEach(item => {
                dataDict[item.trade_id] = item;
            });
            setLiveData(dataDict);
            setError(null);
        } catch (err) {
            console.error('Failed to fetch live prices', err);
            setError(err);
            if (err.response && err.response.status === 503) {
                setIsMaintenance(true);
            }
        }
    }, []);

    useEffect(() => {
        let isMounted = true;
        fetchPrices();
        const currentInterval = isMaintenance ? 30000 : intervalSecs * 1000;
        const intervalId = setInterval(() => {
            if (isMounted) fetchPrices();
        }, currentInterval);
            return () => {
                isMounted = false;
                clearInterval(intervalId);
            };
    }, [fetchPrices, intervalSecs, isMaintenance]);

    return { liveData, error, forceRefresh: fetchPrices };
}
