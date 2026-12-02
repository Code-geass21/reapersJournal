import React, { Suspense, lazy } from 'react';
import { Routes, Route } from 'react-router-dom';
import { useAuth } from './hooks/useAuth';

// Eagerly loaded shell & auth
import Login from './pages/Login';
import Layout from './components/Layout';

// Auto-recovers once if a Portainer redeploy replaces a hashed JS chunk while a tab is open
const lazyWithRetry = (importer) =>
lazy(() =>
importer().catch((err) => {
    const key = 'rj_chunk_reloaded';
if (!sessionStorage.getItem(key)) {
    sessionStorage.setItem(key, '1');
    window.location.reload();
    return new Promise(() => {});
}
sessionStorage.removeItem(key);
throw err;
})
);

// Route-split pages
const Dashboard        = lazyWithRetry(() => import('./pages/Dashboard'));
const Journal          = lazyWithRetry(() => import('./pages/Journal'));
const TradeForm        = lazyWithRetry(() => import('./pages/TradeForm'));
const TradeDetail      = lazyWithRetry(() => import('./pages/TradeDetail'));
const Strategies       = lazyWithRetry(() => import('./pages/Strategies'));
const StrategyDetail   = lazyWithRetry(() => import('./pages/StrategyDetail'));
const BehaviourStudies = lazyWithRetry(() => import('./pages/BehaviourStudies'));
const StudyDetail      = lazyWithRetry(() => import('./pages/StudyDetail'));
const Logs             = lazyWithRetry(() => import('./pages/Logs'));
const Settings         = lazyWithRetry(() => import('./pages/Settings'));
const Help             = lazyWithRetry(() => import('./pages/Help'));

function App() {
    const { token } = useAuth();

    if (!token) {
        return <Login />;
    }

    return (
        <Suspense fallback={<div style={{ padding: '2rem', color: 'var(--text-muted)' }}>Loading...</div>}>
        <Routes>
        {/* Wrap all authenticated pages within the Layout */}
        <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/journal" element={<Journal />} />
        <Route path="/journal/new" element={<TradeForm />} />
        <Route path="/journal/:id" element={<TradeDetail />} />
        <Route path="/journal/:id/edit" element={<TradeForm />} />
        <Route path="/strategies" element={<Strategies />} />
        <Route path="/strategies/:id" element={<StrategyDetail />} />
        <Route path="/studies" element={<BehaviourStudies />} />
        <Route path="/studies/:id" element={<StudyDetail />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/logs" element={<Logs />} />
        <Route path="/help" element={<Help />} />
        </Route>
        </Routes>
        </Suspense>
    );
}

export default App;
