const getLocalHour = (date, timeZone) => {
    const h = parseInt(
        new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', hour12: false }).format(date),
                       10
    );
    return h === 24 ? 0 : h;
};

const isDSTActive = (date, timeZone) => {
    const tzName = new Intl.DateTimeFormat('en-GB', { timeZone, timeZoneName: 'short' })
    .formatToParts(date)
    .find(p => p.type === 'timeZoneName')?.value || '';
    return /BST|EDT|AEDT|DST/i.test(tzName);
};

export function detectForexSessionFromIST(istDateTimeLocal) {
    if (!istDateTimeLocal) return null;
    const dt = new Date(`${istDateTimeLocal}:00+05:30`);
    if (Number.isNaN(dt.getTime())) return null;

    const lonH = getLocalHour(dt, 'Europe/London');
    const nyH = getLocalHour(dt, 'America/New_York');
    const tokH = getLocalHour(dt, 'Asia/Tokyo');
    const sydH = getLocalHour(dt, 'Australia/Sydney');

    const londonOpen = lonH >= 8 && lonH < 17;
    const nyOpen = nyH >= 8 && nyH < 17;
    const tokyoOpen = tokH >= 9 && tokH < 18;
    const sydneyOpen = sydH >= 8 && sydH < 17;

    let session = 'Sydney';
    if (londonOpen && nyOpen) session = 'London_NY_Overlap';
    else if (londonOpen) session = 'London';
    else if (nyOpen) session = 'New_York';
    else if (tokyoOpen) session = 'Tokyo';
    else if (sydneyOpen) session = 'Sydney';

    const ukDst = isDSTActive(dt, 'Europe/London');
    const usDst = isDSTActive(dt, 'America/New_York');

    return {
        session,
        label: session.replace(/_/g, ' '),
        ukDst,
        usDst,
    };
}

export const SESSION_COLORS = {
    London_NY_Overlap: { bg: 'rgba(234, 179, 8, 0.16)',  text: '#facc15' },
    London:            { bg: 'rgba(34, 211, 238, 0.15)', text: '#22d3ee' },
    New_York:          { bg: 'rgba(168, 85, 247, 0.16)', text: '#c084fc' },
    Tokyo:             { bg: 'rgba(236, 72, 153, 0.16)', text: '#f472b6' },
    Sydney:            { bg: 'rgba(59, 130, 246, 0.16)', text: '#60a5fa' },
};
