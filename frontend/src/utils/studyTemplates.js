export const TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1'];

export const MARKET_REGIMES = ['Trending', 'Sideways', 'Volatile', 'Breakout', 'Reversal'];

export const STUDY_CATEGORIES = [
    'Pullback & Fib',
'Liquidity & Sweeps',
'Stop Hunt & Volatility',
'Breakout & Structure',
'Session Behaviour',
'Range & Exhaustion',
'Custom',
];

export const METRIC_DATA_TYPES = [
    { id: 'percent', label: 'Percent (%)' },
    { id: 'number',  label: 'Number (pips, ATR, bars, sweeps...)' },
    { id: 'choice',  label: 'Choice (Dropdown / Category Pills)' },
    { id: 'boolean', label: 'Yes / No (Boolean)' },
    { id: 'text',    label: 'Custom Text / Note' },
];

export const STUDY_TEMPLATES = [
    {
        id: 'fib_pullback',
        name: 'Trend Pullback / Fib Retracement Depth',
        category: 'Pullback & Fib',
        description: 'Measures how deeply price retraces into a trending impulse leg so you can pick the optimal Fib entry zone.',
        timeframes: ['M15', 'H1', 'H4', 'D1'],
        primary_metric: {
            label: 'Retracement Depth',
            data_type: 'percent',
            unit: '%',
            options: [],
            bucket_size: 10,
        },
        extra_fields: [
            { key: 'direction', label: 'Trend Direction', data_type: 'choice', options: ['Bullish', 'Bearish'] },
            { key: 'outcome', label: 'After Pullback', data_type: 'choice', options: ['Trend Continued', 'Full Reversal', 'Range / Chop'] },
            { key: 'pullback_bars', label: 'Pullback Duration', data_type: 'number', unit: 'bars', options: [] },
        ],
    },
{
    id: 'liquidity_hunt',
    name: 'Liquidity Hunts Before True Breakout',
    category: 'Liquidity & Sweeps',
    description: 'Counts how many false breaks or liquidity sweeps occur inside a range before the real directional expansion.',
    timeframes: ['M5', 'M15', 'H1'],
    primary_metric: {
        label: 'Hunts Before Break',
        data_type: 'number',
        unit: 'sweeps',
        options: [],
        bucket_size: 1,
    },
    extra_fields: [
        { key: 'range_duration', label: 'Sideways Duration', data_type: 'number', unit: 'hours', options: [] },
        { key: 'break_dir', label: 'True Break Side', data_type: 'choice', options: ['Upside', 'Downside'] },
        { key: 'retest_given', label: 'Clean Retest Given?', data_type: 'boolean', options: [] },
    ],
},
{
    id: 'sl_hunt_atr',
    name: 'SL Hunt Overshoot (ATR Stop Buffer)',
    category: 'Stop Hunt & Volatility',
    description: 'Measures how far wicks overshoot past obvious swing highs/lows in ATR multiples before reversing, to set safe SL buffers.',
    timeframes: ['M15', 'H1', 'H4'],
    primary_metric: {
        label: 'Overshoot Beyond Swing',
        data_type: 'number',
        unit: 'ATR',
        options: [],
        bucket_size: 0.25,
    },
    extra_fields: [
        { key: 'overshoot_pips', label: 'Overshoot Distance', data_type: 'number', unit: 'pips', options: [] },
        { key: 'level_type', label: 'Liquidity Level', data_type: 'choice', options: ['Swing High/Low', 'Prev Day H/L', 'Session H/L', 'Equal H/L'] },
    ],
},
{
    id: 'breakout_followthrough',
    name: 'Structure Break Follow-Through Move',
    category: 'Breakout & Structure',
    description: 'Tracks the expansion percentage after a clean Market Structure Break (BOS / CHoCH) to validate minimum target expectations.',
    timeframes: ['M15', 'H1', 'H4'],
    primary_metric: {
        label: 'Post-Break Expansion',
        data_type: 'percent',
        unit: '%',
        options: [],
        bucket_size: 10,
    },
    extra_fields: [
        { key: 'structure_type', label: 'Structure Event', data_type: 'choice', options: ['BOS', 'CHoCH', 'Range Break'] },
        { key: 'move_pips', label: 'Move Distance', data_type: 'number', unit: 'pips', options: [] },
    ],
},
{
    id: 'session_sweep',
    name: 'Session High/Low Sweep Character',
    category: 'Session Behaviour',
    description: 'Tracks whether London or NY sweeps the prior session high/low and reverses or trends straight through.',
    timeframes: ['M15', 'H1'],
    primary_metric: {
        label: 'Sweep Outcome',
        data_type: 'choice',
        unit: '',
        options: ['High Swept & Reversed', 'Low Swept & Reversed', 'Both Swept', 'Trend Continuation', 'Inside Range'],
        bucket_size: null,
    },
    extra_fields: [
        { key: 'prior_session', label: 'Swept Session', data_type: 'choice', options: ['Asian / Tokyo', 'London', 'Previous Day'] },
        { key: 'reversal_r', label: 'Reversal Potential', data_type: 'number', unit: 'R', options: [] },
    ],
},
{
    id: 'session_range',
    name: 'Daily / Session Pip Range Exhaustion',
    category: 'Range & Exhaustion',
    description: 'Logs total session or daily pip ranges to identify when a pair is already exhausted and breakouts should be skipped.',
    timeframes: ['H1', 'D1'],
    primary_metric: {
        label: 'Range Size',
        data_type: 'number',
        unit: 'pips',
        options: [],
        bucket_size: 15,
    },
    extra_fields: [
        { key: 'high_impact_news', label: 'Red-Folder News Day?', data_type: 'boolean', options: [] },
        { key: 'day_type', label: 'Day Character', data_type: 'choice', options: ['Trend Day', 'Reversal Day', 'Chop / Inside Day'] },
    ],
},
];
