import api from './api';

const csvEscape = (val) => {
    if (val === null || val === undefined) return '';
    const str = String(val);
    return /[",\n\r]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
};

export const exportTradesToCSV = async (strategyId = null) => {
    try {
        const url = strategyId ? `/trades/?strategy_id=${strategyId}` : '/trades/';
        const [tradesRes, instRes] = await Promise.all([
            api.get(url),
                                                       api.get('/instruments/?include_inactive=true')
        ]);
        const trades = tradesRes.data;
        const instruments = instRes.data;

        if (!trades || trades.length === 0) {
            alert('No trades to export.');
            return;
        }

        const headers = [
            'ID', 'Status', 'Pair', 'Direction', 'Entry Price', 'Exit Price',
            'Size', 'Realized P&L', 'R-Multiple', 'Session', 'Emotion', 'Tags', 'Opened At (UTC)'
        ];

        const rows = trades.map(t => {
            const inst = instruments.find(i => i.id === t.instrument_id);
            return [
                t.id,
                t.status,
                inst ? inst.symbol : t.instrument_id,
                t.direction,
                t.entry_price,
                t.exit_price !== null && t.exit_price !== undefined ? t.exit_price : '',
                t.size,
                t.pnl_realized !== null && t.pnl_realized !== undefined ? t.pnl_realized : '',
                t.r_multiple !== null && t.r_multiple !== undefined ? t.r_multiple : '',
                t.forex_session || '',
                t.emotion || '',
                t.tags ? t.tags.join(';') : '',
                                new Date(t.opened_at).toISOString()
            ].map(csvEscape);
        });

        const csvContent = [headers.join(','), ...rows.map(r => r.join(','))].join('\n');
        const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
        const link = document.createElement('a');
        const urlObj = URL.createObjectURL(blob);
        link.setAttribute('href', urlObj);
        link.setAttribute('download', `journal_export_${new Date().getTime()}.csv`);
        link.style.visibility = 'hidden';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(urlObj);
    } catch (err) {
        console.error('Export failed', err);
        alert('Failed to export data.');
    }
};

export const exportTradesToPDF = async (strategyId = null) => {
    try {
        const [{ default: jsPDF }, , tradesRes, instRes] = await Promise.all([
            import('jspdf'),
                                                                             import('jspdf-autotable'),
                                                                             api.get(strategyId ? `/trades/?strategy_id=${strategyId}` : '/trades/'),
                                                                             api.get('/instruments/?include_inactive=true'),
        ]);

        const trades = tradesRes.data;
        const instruments = instRes.data;

        if (!trades || trades.length === 0) {
            alert('No trades to export.');
            return;
        }

        const doc = new jsPDF('landscape');
        doc.text("Reaper's Journal - Trade Export", 14, 15);

        const tableColumn = ['ID', 'Status', 'Pair', 'Dir', 'Entry', 'Exit', 'P&L', 'R-Mult', 'Emotion', 'Date'];
        const tableRows = trades.map(t => {
            const inst = instruments.find(i => i.id === t.instrument_id);
            const symbol = inst ? inst.symbol : t.instrument_id;
            return [
                t.id,
                t.status,
                symbol,
                t.direction,
                t.entry_price,
                t.exit_price !== null && t.exit_price !== undefined ? t.exit_price : '—',
                t.pnl_realized !== null && t.pnl_realized !== undefined ? `$${t.pnl_realized}` : '—',
                t.r_multiple !== null && t.r_multiple !== undefined ? t.r_multiple : '—',
                t.emotion || '—',
                new Date(t.opened_at).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })
            ];
        });

        doc.autoTable({
            head: [tableColumn],
            body: tableRows,
            startY: 20,
            theme: 'grid',
            styles: { fontSize: 8 },
            headStyles: { fillColor: [34, 211, 238] }
        });

        doc.save(`journal_export_${new Date().getTime()}.pdf`);
    } catch (err) {
        console.error('PDF Export failed', err);
        alert('Failed to export PDF.');
    }
};


export const downloadAnalyticsBundle = async ({ strategyId = '', startDate = '', endDate = '' } = {}) => {
    const params = {};
    if (strategyId) params.strategy_id = strategyId;
    if (startDate) params.start_date = startDate;
    if (endDate) params.end_date = endDate;

    const response = await api.get('/export/analytics', {
        params,
        responseType: 'blob'
    });

    let filename = 'reapers_analytics_bundle.zip';
    const disposition = response.headers['content-disposition'];
    if (disposition) {
        const match = disposition.match(/filename="?([^"]+)"?/i);
        if (match && match[1]) filename = match[1];
    }

    const blobUrl = window.URL.createObjectURL(new Blob([response.data], { type: 'application/zip' }));
    const link = document.createElement('a');
    link.href = blobUrl;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(blobUrl);
};
