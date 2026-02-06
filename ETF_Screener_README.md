# ETF Momentum & Flow Screener

## Overview

Desktop Python script that reads a Bloomberg FSRC Excel export and scores every ETF in the universe on a composite of **momentum, institutional flow conviction, risk-adjusted quality, and size**. Optionally pulls live prices and 52-week ranges from Bloomberg via `xbbg` to add breakout proximity signals.

Outputs a ranked Excel file with signal classifications (Strong Buy → Distribution) and theme tags across 2,600+ ETFs.

---

## Requirements

```
pip install pandas openpyxl
pip install xbbg              # optional — for live Bloomberg price pull
```

- **Python 3.10+**
- **Bloomberg Terminal** running (optional — only needed for live price pull via xbbg)

---

## Usage

```bash
# Default: reads from your saved path, pulls Bloomberg prices
python etf_screener_desktop.py

# Custom file
python etf_screener_desktop.py "ETF list BBG.xlsx"

# Offline mode (no Bloomberg connection needed)
python etf_screener_desktop.py --no-bbg

# Both
python etf_screener_desktop.py "my_export.xlsx" --no-bbg
```

Or import directly in a notebook / other script:

```python
from etf_screener_desktop import run_screener
df = run_screener()                          # default path + Bloomberg
df = run_screener("my_file.xlsx", use_bbg=False)  # custom, offline
```

---

## Input: Bloomberg FSRC Export

Export from **FSRC** (Fund Screening) on Bloomberg with these 30 fields:

| # | Field | Purpose |
|---|-------|---------|
| 1 | Name | ETF name |
| 2 | Ticker | Bloomberg ticker (e.g. "EWY US") |
| 3 | Fund Assets (AUM) (M USD) | Size filter + institutional proxy |
| 4 | Expense Ratio | Cost efficiency scoring |
| 5 | YTD Return | Medium-term momentum |
| 6 | 12M Yield | Income component |
| 7 | 30D Avg Volume | Liquidity filter + scoring |
| 8 | YTD Flow | Sustained conviction |
| 9 | 1M Flow | Recent institutional activity |
| 10 | 1 Yr NAV Trk Error | Fund quality filter |
| 11 | Holdings | Fund structure |
| 12 | Cross | Cross-listing flag |
| 13 | Primary | Primary listing flag |
| 14 | Fund Type | ETF vs ETN filter |
| 15 | MTD Return | Short-term momentum |
| 16 | 1W Flow | Most sensitive flow signal |
| 17 | 3M Flow | Medium-term flow trend |
| 18 | Inception Date | Minimum history filter |
| 19–29 | GICS Sector Weights (11 sectors) | Automatic theme classification |
| 30 | 1Y Return | Long-term momentum |
| 31 | 1Y Sharpe Ratio NAV | Risk-adjusted return + implied vol |
| 32 | N.Amer. (geographic weight) | Domestic vs international classification |

### FSRC Filters to Set Before Export

- Fund Type: ETF (not ETN)
- Exchange: United States
- Leveraged Funds: Non-Leveraged
- Share Classes: Primary

---

## What the Script Does

### Step 1: Parse & Clean

- Strips Bloomberg percentage formatting (`+4.92%` → `4.92`)
- Converts all numeric fields from strings
- Drops the median/header rows Bloomberg inserts

### Step 2: Filter Universe

Starting from ~4,300 raw ETFs, applies:

| Filter | Threshold | Rationale |
|--------|-----------|-----------|
| Fund Type | ETF only | Excludes ETNs (credit risk) |
| AUM | ≥ $30M | Kills illiquid micro-funds |
| 30D Avg Volume | ≥ 5,000 shares | Ensures executable |
| Has Returns | YTD + MTD not null | Needs data to score |
| Inception | > 12 months ago | Minimum track record |

Typically reduces to **~2,600 tradeable ETFs**.

### Step 3: Bloomberg Price Pull (Optional)

If `use_bbg=True` and `xbbg` is installed with Bloomberg running:

- Pulls **PX_LAST**, **HIGH_52WEEK**, **LOW_52WEEK** via `blp.bdp()` in batches of 80
- Calculates **% from 52-week high** and **% from 52-week low**
- ETFs within 3% of their 52W high receive a **+5 point breakout bonus** to their composite score

If Bloomberg isn't available, the screener runs identically — you just lose the price columns and breakout bonus.

### Step 4: Derived Metrics

| Metric | Calculation | What It Tells You |
|--------|-------------|-------------------|
| 1M Flow / AUM % | 1M Flow ÷ AUM × 100 | Institutional conviction relative to fund size |
| 1W Flow / AUM % | 1W Flow ÷ AUM × 100 | Most recent positioning signal |
| 3M Flow / AUM % | 3M Flow ÷ AUM × 100 | Sustained flow trend |
| YTD Flow / AUM % | YTD Flow ÷ AUM × 100 | Year-to-date conviction |
| Flow Acceleration | (1W Flow × 4) ÷ 1M Flow | Is weekly pace above monthly pace? >1 = accelerating |
| Implied Volatility | (1Y Return − RFR) ÷ Sharpe | Backs out annualized vol from Sharpe ratio |

### Step 5: Theme Classification

Two-layer classification system:

1. **Name-based rules** (highest priority): Scans ETF name for keywords → assigns specific themes (Uranium, Copper, Korea, Brazil, Defense, Crypto, Semis, etc.)

2. **GICS-based rules** (fallback): If no name match, looks at GICS sector weights. If any single sector > 60%, assigns that sector theme (Technology, Energy, Financials, etc.)

3. **Geographic fallback**: Uses N.Amer. weight — >90% = US Broad, <10% = International, etc.

Produces themes like: `🔋 Uranium/Nuclear`, `🇰🇷 Korea`, `🔧 Copper`, `🛡️ Defense`, `💾 Semis`, `🇧🇷 Brazil`, `🌎 LatAm`, `⛽ Energy`, `🏭 Industrials`, etc.

### Step 6: Composite Scoring (0–100)

Four scoring layers, all percentile-ranked across the universe:

#### Momentum Score (35% weight)

| Sub-factor | Weight | What It Captures |
|------------|--------|------------------|
| MTD Return rank | 15% | Short-term burst / recent breakout |
| YTD Return rank | 35% | Primary trend signal |
| 1Y Return rank | 25% | Long-cycle confirmation |
| Momentum Acceleration rank | 25% | YTD annualized vs 1Y — is it speeding up or fading? |

#### Flow Score (30% weight)

| Sub-factor | Weight | What It Captures |
|------------|--------|------------------|
| 1W Flow / AUM rank | 25% | Most recent institutional signal |
| 1M Flow / AUM rank | 25% | Near-term conviction |
| 3M Flow / AUM rank | 20% | Sustained trend vs one-off rebalance |
| YTD Flow / AUM rank | 15% | Year-long conviction |
| Flow Acceleration rank | 15% | Is the pace increasing? |

#### Quality Score (20% weight)

| Sub-factor | Weight | What It Captures |
|------------|--------|------------------|
| 1Y Sharpe Ratio rank | 35% | Risk-adjusted return |
| Tracking Error rank (inverted) | 20% | Fund execution quality |
| Liquidity rank (log volume) | 25% | Execution cost / slippage |
| Expense Ratio rank (inverted) | 20% | Cost drag |

#### Size Score (15% weight)

| Sub-factor | Weight | What It Captures |
|------------|--------|------------------|
| Log(AUM) rank | 100% | Institutional capacity + stability |

#### Breakout Bonus (if Bloomberg prices available)

- **+5 points** added to composite if price is within 3% of 52-week high

### Step 7: Signal Classification

Each ETF gets one signal label based on these rules, evaluated in order:

| Signal | Criteria | Interpretation |
|--------|----------|----------------|
| 🔥 **STRONG BUY** | Composite > 85, YTD > 10%, 1M Flow/AUM > 0% | Top momentum + active inflows + high quality |
| ✅ **BUY** | Composite > 75, YTD > 5%, 1M Flow/AUM > −1% | Strong setup, flows not fighting you |
| 👀 **MOMENTUM** | Composite > 65, YTD > 5% | Rising price but weaker flow/quality confirmation |
| 💰 **FLOW BREAKOUT** | 1W Flow/AUM > 3%, MTD > 0%, Composite > 55 | Massive sudden inflows, price starting to respond |
| 🔄 **CONTRARIAN** | YTD < 0%, 1M Flow/AUM > 2%, 1W Flow > 0 | Smart money buying while price is down |
| ⚠️ **DISTRIBUTION** | YTD > 15%, 1M Flow/AUM < −2% | Strong performance but institutional money leaving |
| 📐 **HIGH SHARPE** | Sharpe > 1.5, YTD > 3% | Best risk-adjusted returns in the universe |

---

## Output: Excel File

Saved to the same directory as the input file, timestamped:
```
ETF_Screener_20260203_2056.xlsx
```

### Columns

| Column | Description |
|--------|-------------|
| Ticker | Bloomberg ticker (stripped of " US") |
| Name | Full ETF name |
| Signal | Classification label (🔥 STRONG BUY, ✅ BUY, etc.) |
| Price | Live price from Bloomberg (if pulled) |
| Pct_From_High | % distance from 52-week high (if pulled) |
| Pct_From_Low | % distance from 52-week low (if pulled) |
| COMPOSITE | Grand composite score (0–100) |
| MOM_SCORE | Momentum sub-score (0–100) |
| FLOW_SCORE | Flow conviction sub-score (0–100) |
| QUALITY_SCORE | Risk-adjusted quality sub-score (0–100) |
| SIZE_SCORE | Size/institutional sub-score (0–100) |
| MTD | Month-to-date return % |
| YTD | Year-to-date return % |
| Y1_Ret | 1-year return % |
| Sharpe | 1-year Sharpe ratio |
| Implied_Vol | Implied annualized volatility (derived from Sharpe) |
| W1_Flow_Pct | 1-week flow as % of AUM |
| M1_Flow_Pct | 1-month flow as % of AUM |
| M3_Flow_Pct | 3-month flow as % of AUM |
| YTD_Flow_Pct | YTD flow as % of AUM |
| M1_Flow | 1-month flow ($M) |
| W1_Flow | 1-week flow ($M) |
| M3_Flow | 3-month flow ($M) |
| AUM | Fund assets under management ($M) |
| AvgVol | 30-day average volume |
| ER | Expense ratio % |
| Yield | 12-month yield % |
| TrkErr | 1-year NAV tracking error % |
| Theme | Auto-classified theme tag |

Sorted by **COMPOSITE** descending. Strong Buys at the top.

---

## Configuration

All tunable parameters are at the top of the script:

```python
# Filters
MIN_AUM = 30            # $M minimum
MIN_VOLUME = 5000       # Minimum 30D avg volume
MIN_AGE_MONTHS = 12     # Minimum fund age
RFR = 4.5               # Risk-free rate for implied vol

# Composite weights (must sum to 1.0)
W_MOMENTUM = 0.35
W_FLOW = 0.30
W_QUALITY = 0.20
W_SIZE = 0.15

# Signal thresholds
STRONG_BUY_COMPOSITE = 85
STRONG_BUY_YTD = 10
BUY_COMPOSITE = 75
BUY_YTD = 5
MOMENTUM_COMPOSITE = 65
FLOW_BREAKOUT_W1_PCT = 3
```

---

## Workflow

1. Open Bloomberg → FSRC → apply filters → Customize fields → Export to Excel
2. Save as `ETF list BBG.xlsx` in your screener folder
3. Run `python etf_screener_desktop.py`
4. Open the timestamped output Excel
5. Filter the Signal column for 🔥 STRONG BUY and ✅ BUY
6. Cross-reference with your macro view
7. Re-export from FSRC weekly (or daily) and re-run to track signal changes
