from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List

router = APIRouter(prefix="/help", tags=["Help"])

class HelpArticle(BaseModel):
    slug: str
    title: str
    content: str

# Expanded markdown help articles
ARTICLES = {
    "getting-started": {
        "title": "Getting Started",
        "content": "### Welcome to Reaper's Journal\n\nTo start logging trades:\n\n1. **Add Instruments:** Go to **Settings > Instruments** and add the currency pairs you trade. *Note: You must know the TwelveData API symbol (e.g., `USDJPY`).*\n2. **Create a Strategy:** Go to **Strategies** and click `+ New Strategy`. Define your rules and constraints here.\n3. **Log a Trade:** Head to the **Journal** and click `+ New Trade`."
    },
    "strategy-rules": {
        "title": "Strategy Rules & Constraints",
        "content": "### How Rules Work\nRules enforce discipline. When you log a trade, the system generates a checklist based on your strategy's rules.\n\n* **Entry/Exit Rules**: Manual checklist items you must tick off before entering a trade.\n* **Risk Rules**: Automated parameters (like Max Lot Size or Minimum R-Multiple). The system will automatically flag your trade with a warning if you violate these.\n\n*Note: Editing a trade or a strategy rule will automatically re-evaluate all open trades to check for new violations.*"
    },
    "partial-exits": {
        "title": "Scaling Out (Partial Exits)",
        "content": "### Logging Partial Exits\nWhen you scale out of a winning position:\n1. Click on the open trade in your Journal.\n2. Click **Log Exit / Scale Out**.\n3. Enter the exit price and the specific **Size to Close** (e.g., closing 0.5 lots out of a 1.0 lot position).\n\nThe system automatically calculates the realized P&L for that specific chunk, deducts the size from your open position, and updates your weighted R-Multiple. Once the size hits 0, the trade automatically moves to `Closed`."
    },
    "backup-restore": {
        "title": "Data Portability & Backups",
        "content": "### Your Data is Yours\nGo to **Settings > Backup/Export** to download your entire journal as a `.zip` file. This includes all your raw JSON data and your uploaded screenshots.\n\n### Restoring Data\nIf you move to a new server, you can upload this `.zip` file in the **Restore Data** tab. \n\n⚠️ **WARNING:** Restoring a backup completely overwrites your current journal. The system will safely remap your IDs, but you must enter your password to confirm."
    },
    "metrics-edge-profitability": {
        "title": "Metrics: Edge & Profitability",
        "content": """### How to Read Your Edge
Never judge a strategy on Net P&L alone or after 5–10 trades. Aim for at least **30 closed trades** for an initial read and **100+ trades** for statistical confidence.

---

#### 1. Expectancy ($ and R)
- **Formula:** `(Win % × Avg Win) − (Loss % × Avg Loss)`
- **What it means:** How much money (or R-multiples) you expect to make per trade on average over a large sample.
- **Interpretation:** Above `0.0R` is profitable, above `0.2R` is decent, and above `0.5R` is strong.
- **Forex Example:** 40% win rate with Avg Win `+2.5R` and Avg Loss `-1.0R` → `(0.40 × 2.5) − (0.60 × 1.0) = +0.40R`. On $100 risk per trade, every valid setup is worth `+$40` on average.

#### 2. Profit Factor
- **Formula:** `Gross Profit ÷ Gross Loss`
- **Interpretation:** `< 1.0` loses money · `1.0–1.3` thin edge · `1.3–1.5` solid · `1.5–2.0` strong · `> 2.0` excellent.
- **Forex Example:** Gross winners total `$4,500` and gross losers total `$2,500` → Profit Factor = `1.80` (you make $1.80 for every $1.00 lost).

#### 3. Win Rate vs. Payoff Ratio
- **Formulas:** `Win % = Wins ÷ (Wins + Losses)` *(excludes break-evens)* · `Payoff Ratio = Avg Winner ÷ Avg Loser`
- **Interpretation:** Never read Win Rate alone. A 40% win rate with a `2.5` Payoff Ratio easily beats a 70% win rate with a `0.4` Payoff Ratio.

#### 4. Best Trade vs. Worst Trade
- **What it means:** Checks for outlier dependency or risk blowups.
- **Warning Sign:** If removing your single best trade turns Net P&L negative—or your worst loss is more than `1.5×` your planned risk—tighten your stop discipline.

#### 5. Commissions, Swaps & Cost Drag
- **Formula:** `Cost Drag % = (Commissions + Spread + Fees − Net Swaps) ÷ Total Initial Risk Taken`
- **Forex Example:** If you risked `$5,000` across 50 scalps and paid `$650` in commissions + spread, broker friction ate `13%` of your risk budget. High cost drag favors slightly higher timeframes or tighter-spread pairs.

#### 6. Rolling 20-Trade Expectancy & PF
- **What it means:** Moves across your latest 20 closed trades to show whether your edge is strengthening or decaying right now as market regimes shift."""
    },
    "metrics-risk-survival": {
        "title": "Metrics: Risk & Survival",
        "content": """### Protecting Capital First
Profitable edges still fail when risk sizing or streaks overwhelm your account or psychology.

---

#### 1. Max Drawdown ($, % and R)
- **Formula:** Largest peak-to-trough decline in cumulative trading P&L (deposits and withdrawals are excluded so payouts never fake a drawdown).
- **Forex Example:** Equity climbs from `$10,000` to `$12,000`, drops to `$10,800`, then recovers to `$13,000`. Max Drawdown = `-$1,200` (`-10.0%` from the `$12,000` peak).

#### 2. Recovery Factor
- **Formula:** `Total Net Profit ÷ |Max Drawdown|`
- **Interpretation:** `< 1.0` fragile (another worst drawdown wipes out all gains) · `1.0–3.0` healthy · `> 3.0` resilient.
- **Forex Example:** Net Profit `$6,000` with Max Drawdown `$2,000` → Recovery Factor = `3.0` (you earned 3× your worst slump).

#### 3. Sharpe Ratio
- **Formula:** `(Mean Daily Return ÷ Daily Return Std Dev) × √252`
- **Interpretation:** Measures return smoothness per unit of volatility. `< 0` losing · `0–1.0` choppy/unjustified risk · `1.0–2.0` good · `> 2.0` very smooth · `> 3.0` exceptional.

#### 4. Max Deposit Load (%)
- **Formula:** `Peak (Total Used Margin across simultaneous open trades ÷ Account Equity) × 100%`
- **Interpretation:** Shows how close you came to over-leveraging. Keeping it below `10%–15%` is conservative; above `30%–50%` leaves very little margin cushion during volatility spikes.
- **Tip:** Set your exact **Leverage** (e.g. `1:100` or `1:500`) inside **Strategy → Broker Details** for accurate margin math.

#### 5. Consecutive Streaks (Count & Money)
- **What it means:** Tracks both your longest winning/losing trade run and the largest total dollars won or lost during a single uninterrupted streak. Use your max losing streak $ to verify your position sizing stays emotionally comfortable.

#### 6. Daily Loss Limit Adherence & Correlated Exposure
- **Daily Loss Limit Adherence:** Number of trades opened after hitting your strategy's daily loss limit. **Target: 0.**
- **Correlated Exposure:** Flags overlapping open trades sharing a currency (e.g., Long `EUR/USD` + Long `GBP/USD` = double short-USD bet)."""
    },
    "metrics-symbols-time": {
        "title": "Metrics: Symbols, Sessions & Time",
        "content": """### Finding *What* and *When* You Trade Best

---

#### 1. Profit & Pips by Symbol
- **Why track both Money and Pips:** Lot sizes and contract values vary across pairs (`EUR/USD` vs `USD/JPY` vs `XAU/USD`). Pips show raw technical precision; Net $ shows actual account impact. Cut pairs that consistently bleed pips.

#### 2. DST-Aware Forex Sessions
Reaper's Journal automatically detects sessions using live Daylight Saving rules in London, New York, Tokyo, and Sydney:
- **London:** `12:30–21:30 IST` in UK Summer (BST) · `13:30–22:30 IST` in UK Winter (GMT).
- **London / NY Overlap:** `17:30–21:30 IST` (Summer) · `18:30–22:30 IST` (Winter).
- **How to use:** Most traders generate 80% of their profit in 1–2 sessions and give it back during low-liquidity hours. Restrict weak sessions in Strategy Guardrails.

#### 3. Session & IST Time Heatmap
- **What it shows:** A Day-of-Week × Session (or 4-hour IST block) matrix shaded green for strong positive expectancy/win rate and red for leaks.
- **Example:** Discovering that Friday late NY trades are dark red lets you stop trading after 21:00 IST on Fridays immediately.

#### 4. Trades per Week & Average Hold Time
- **Trades per Week:** Rising weekly volume paired with falling expectancy is a classic early sign of overtrading.
- **Hold Time (Winners vs. Losers):** If your average losing trade is held much longer than your average winning trade (e.g., Losers `6h` vs Winners `1.5h`), you are cutting winners early and hoping losers turn around."""
    },
    "metrics-behavior-review": {
        "title": "Metrics: Behavior & Post-Trade Review",
        "content": """### Separating Process Quality from Short-Term Luck

---

#### 1. In-Plan vs. Out-of-Plan
- **What it shows:** Compares Net P&L and Expectancy on trades where you marked **Followed Plan = Yes** vs **No** in Post-Trade Analysis.
- **Why it matters:** Puts an exact dollar price tag on impulse and FOMO trades.

#### 2. Execution Grade (A–F)
- **How to interpret:** `A` and `B` graded trades should show clearly higher expectancy than `C`/`D`/`F`. A losing `A`-grade trade is normal variance; a winning `F`-grade trade is dangerous reinforcement.

#### 3. Trade-Count Decay (Trade #1 vs #2 vs #3+)
- **What it shows:** Performance grouped by whether a trade was your 1st, 2nd, 3rd, or 4th+ trade of the IST day.
- **Actionable Insight:** If Trade #1 and #2 are profitable while Trade #3+ has negative expectancy, set **Max Trades / Day = 2** in Strategy Guardrails.

#### 4. Post-Trade Reasons, Contributing Factors & Violations/Week
- **Reasons & Factors:** Quantifies exact leaks—for instance, seeing `-$1,400` tied to *News / Volatility Spike* or *SL Too Tight* gives you one concrete fix.
- **Violations per Week:** Track weekly rule breaches toward zero before tweaking entry indicators."""
    },
    "metrics-review-cadence": {
        "title": "Metrics: Review Cadence",
        "content": """### Structured Review Routine
Avoid changing rules after 2–3 losses. Use a fixed review rhythm:

- **Daily (5 mins):** Log Post-Trade Analysis (Primary Reason, Grade A–F, Followed Plan, 1 Key Lesson) and tag screenshots (`Analysis`, `Entry`, `SL`, `TP`).
- **Weekly (20 mins):** Check **Rolling 20-Trade Expectancy**, **Trade-Count Decay**, **Violations/Week**, and your best/worst **Symbol & Session**.
- **Monthly (45 mins):** Review **Max Drawdown**, **Recovery Factor**, **Sharpe Ratio**, **Cost Drag %**, and compare individual strategies via the Dashboard dropdown to scale winners and retire weak setups."""
    }
}

@router.get("/", response_model=List[dict])
def list_articles():
    """Returns a lightweight list of available articles for the sidebar."""
    return [{"slug": k, "title": v["title"]} for k, v in ARTICLES.items()]

@router.get("/{slug}", response_model=HelpArticle)
def get_article(slug: str):
    """Fetches the full markdown content of a specific article."""
    if slug not in ARTICLES:
        raise HTTPException(status_code=404, detail="Article not found")
    return {"slug": slug, **ARTICLES[slug]}
