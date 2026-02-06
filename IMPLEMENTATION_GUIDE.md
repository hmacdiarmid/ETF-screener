# ETF Options Screener Pro - Implementation Guide

## 🚀 What Changed (The Critical Improvements)

### 1. **IV Analysis** (MOST IMPORTANT)
**Problem:** You were blind to whether options were cheap or expensive.

**Solution:**
```python
# Now calculates:
- IV Rank: Where is current IV vs 1-year range? (0-100)
- IV vs HV: Is implied vol > historical vol?
- Filters: Only buy when IV rank < 50 (bottom half)
```

**Why it matters:** Buying 95th percentile IV = guaranteed loss from vol crush.

---

### 2. **The Greeks**
**Problem:** No visibility into risk, time decay, or exposure.

**Solution:**
```python
calculate_greeks() returns:
- Delta: Directional exposure (target: 0.30-0.45)
- Gamma: How fast delta changes
- Theta: Daily time decay ($X/day you're losing)
- Vega: Risk to vol changes
```

**Why it matters:** 
- Delta tells you actual directional exposure
- Theta shows your bleed rate (critical for bought options)
- Vega shows vol crash risk

---

### 3. **Enhanced Momentum Scoring**
**Problem:** Single momentum metric was too simplistic.

**Solution:**
```python
- Multi-timeframe: 21d, 63d, 126d returns
- Risk-adjusted: Sharpe ratios, not raw returns
- Acceleration: Is momentum speeding up?
- Trend alignment: Price vs MAs
- Composite score with boosts for acceleration
```

**Why it matters:** Catches trends early, filters false signals.

---

### 4. **Quality Score (0-100)**
**Problem:** No unified way to rank options.

**Solution:**
```python
quality_score = 
    40 pts: Delta near ideal (0.35)
    30 pts: Low IV rank (<30 = max points)
    20 pts: High R/R ratio
    10 pts: Probability ITM
    -5 pts: Theta decay penalty
```

**Why it matters:** Single number to rank all candidates.

---

### 5. **VIX Regime Filter**
**Problem:** Market regime matters for options.

**Solution:**
```python
if VIX > 25: "Options expensive - be selective"
if VIX < 15: "Low vol - good for buying"
```

**Why it matters:** Don't buy options in high-vol environments unless you have edge.

---

### 6. **Position Sizing**
**Problem:** No guidance on how much to trade.

**Solution:**
```python
- Max 3% of account per position
- Max 25% total delta exposure
- Calculates: contracts, max loss, delta exposure
```

**Why it matters:** Prevents blowing up account on one bad trade.

---

## 📊 Understanding the Output

### Dashboard (`etf_options_dashboard.html`)
Quick executive view:
- VIX regime
- Top 10 trades
- Summary statistics

### Full Report (`etf_options_buy_candidates.html`)
Detailed table with:
- **Quality Score:** Higher = better (aim for >60)
- **IV Rank:** Lower = better (aim for <30)
- **Delta:** Target 0.30-0.45 for directional
- **Theta:** Your daily bleed (minimize this)
- **Prob ITM:** Probability of profit
- **R/R Ratio:** Risk/reward
- **Contracts:** How many to buy
- **Max Loss:** Your risk per trade

---

## 🔧 Integration with Your Existing pdblp Code

The current version uses **model-based options** (theoretical). To get **REAL market data**, integrate your existing `pdblp` code:

### Step 1: Replace `generate_option_candidates()` function

Find this section in the new code (around line 550):

```python
def generate_option_candidates(momentum_df: pd.DataFrame, vix_level: float) -> pd.DataFrame:
    """
    Generate model-based option candidates.
    
    In production: Replace this with your pdblp option chain fetching.
    """
```

### Step 2: Use your existing `get_option_chain_for_underlying()` function

Copy this function from your **FIRST script**:

```python
def get_option_chain_for_underlying(con, undl_ticker: str) -> pd.DataFrame:
    """
    Get full equity options chain for an underlying using OPT_CHAIN and then pull
    reference data for those option tickers via pdblp.BCon.ref.
    """
    # ... your existing code ...
```

### Step 3: Integrate real option data

Replace the model-based generation with:

```python
def generate_option_candidates(momentum_df: pd.DataFrame, vix_level: float) -> pd.DataFrame:
    """Generate option candidates using REAL Bloomberg data."""
    
    from pdblp import BCon
    con = BCon(debug=False, port=8194, timeout=5000)
    con.start()
    
    candidates = []
    
    for _, row in momentum_df.iterrows():
        if row['signal'] == 'HOLD':
            continue
            
        ticker = row['ticker']
        spot = row['spot']
        signal = row['signal']
        
        # Skip if IV too high
        if not np.isnan(row['iv_rank']) and row['iv_rank'] > MAX_IV_RANK:
            continue
            
        # GET REAL OPTION CHAIN
        opt_chain = get_option_chain_for_underlying(con, ticker)
        
        if opt_chain.empty:
            continue
            
        side = 'CALL' if signal == 'BUY_CALLS' else 'PUT'
        
        # Filter chain
        df = opt_chain[opt_chain['Side'] == side].copy()
        df = df[(df['DTE'] >= MIN_DTE) & (df['DTE'] <= MAX_DTE)].copy()
        
        # Add liquidity filters (CRITICAL)
        if 'BID' in df.columns and 'ASK' in df.columns:
            df['spread_pct'] = (df['ASK'] - df['BID']) / df['PX_LAST']
            df = df[df['spread_pct'] <= MAX_BID_ASK_SPREAD_PCT].copy()
        
        if 'VOLUME' in df.columns:
            df = df[df['VOLUME'] >= MIN_VOLUME].copy()
            
        if 'OPEN_INT' in df.columns:
            df = df[df['OPEN_INT'] >= MIN_OPEN_INT].copy()
        
        # Calculate Greeks for each option
        T_years = df['DTE'] / 365.25
        sigma = row['vol_63d']  # Use HV or IV if available
        
        for idx, opt in df.iterrows():
            K = opt['OPT_STRIKE_PX']
            T = opt['DTE'] / 365.25
            price = opt['PX_LAST']
            
            # Get Greeks
            greeks = calculate_greeks(spot, K, T, R_RATE, sigma, side)
            
            # Filter by delta
            if abs(greeks['delta']) < TARGET_DELTA_MIN or abs(greeks['delta']) > TARGET_DELTA_MAX:
                continue
                
            # Calculate quality score (same logic as before)
            quality_score = calculate_quality_score(greeks, row, price)
            
            candidates.append({
                'underlying': ticker,
                'option_ticker': opt['option_ticker'],  # Real BBG ticker
                'side': side,
                'strike': K,
                'expiry': opt['OPT_EXPIRE_DT'],
                'dte': opt['DTE'],
                'market_price': price,  # Real market price
                'bid': opt.get('BID', np.nan),
                'ask': opt.get('ASK', np.nan),
                'spread_pct': opt.get('spread_pct', np.nan),
                'volume': opt.get('VOLUME', 0),
                'open_int': opt.get('OPEN_INT', 0),
                'delta': greeks['delta'],
                'gamma': greeks['gamma'],
                'theta': greeks['theta'],
                'vega': greeks['vega'],
                'quality_score': quality_score,
                # ... other fields ...
            })
    
    return pd.DataFrame(candidates)
```

---

## 🎯 Key Filters to Apply (When Using Real Data)

### Must-Have Filters:
```python
# 1. Bid/Ask Spread
df['spread_pct'] = (df['ASK'] - df['BID']) / df['PX_LAST']
df = df[df['spread_pct'] < 0.15]  # Max 15%

# 2. Volume
df = df[df['VOLUME'] > 100]  # Minimum daily volume

# 3. Open Interest
df = df[df['OPEN_INT'] > 500]  # Minimum OI

# 4. IV Rank
df = df[df['iv_rank'] < 50]  # Bottom 50th percentile

# 5. Delta Range
df = df[(abs(df['delta']) >= 0.25) & (abs(df['delta']) <= 0.45)]
```

---

## 💡 How to Use This Screener

### Daily Workflow:

1. **Run the screener:**
   ```bash
   python etf_options_screener_pro.py
   ```

2. **Review dashboard** (opens automatically)
   - Check VIX regime
   - Review top 10 candidates

3. **Open full report** (`etf_options_buy_candidates.html`)
   - Sort by Quality Score
   - Filter for your preferred:
     - DTE range (60-120 ideal)
     - Delta (0.35 is sweet spot)
     - IV Rank (<30 best)

4. **Go to Bloomberg OVM:**
   - Look up the ETF
   - Find options closest to screener suggestions
   - Verify:
     - Bid/ask spread <5% (tighter = better)
     - Volume >100 contracts
     - OI >500

5. **Entry strategy:**
   - Use limit orders
   - Try to buy at/below theoretical price
   - Start with 1-2 contracts to test

6. **Position management:**
   - Set stop loss at -50% of premium
   - Take profits at 50-100% gain
   - Exit if momentum reverses (MA cross)

---

## ⚠️ What to Avoid

### Red Flags:
- ❌ IV Rank >70 (too expensive)
- ❌ Bid/ask spread >10% (illiquid)
- ❌ Volume <50 contracts (can't exit)
- ❌ DTE <30 days (theta decay too fast)
- ❌ Delta <0.20 (lottery ticket)
- ❌ Delta >0.60 (might as well buy stock)
- ❌ Quality Score <40 (not worth it)

### Market Conditions to Avoid:
- VIX >30: Options very expensive
- Major earnings this week: Vol crush risk
- Right before Fed announcement: Uncertainty premium

---

## 📈 Expected Performance

### Realistic Expectations:
- **Win Rate:** 40-50% (directional options are hard)
- **Avg Win:** 50-100% (on premium paid)
- **Avg Loss:** -30% to -50% (cut losses)
- **Overall:** Positive if you let winners run, cut losers

### Keys to Success:
1. **ONLY buy when IV rank <50** (preferably <30)
2. **Take profits at 50-100%** (don't get greedy)
3. **Cut losses at -50%** (time decay accelerates)
4. **Position size properly** (max 3% per trade)
5. **Diversify** (5-10 positions, not all same direction)

---

## 🔍 Debugging Tips

### If screener finds nothing:
1. Check VIX - if >30, criteria are strict
2. Lower MAX_IV_RANK to 60
3. Widen delta range to 0.20-0.50
4. Check if Bloomberg connection working

### If options look wrong:
1. Verify vol_63d calculation
2. Check R_RATE (should match risk-free rate)
3. Ensure IV data pulling correctly

### If spreads too wide:
1. Stick to most liquid ETFs (SPY, QQQ, IWM)
2. Avoid far-dated options (>120 DTE)
3. Avoid deep OTM strikes

---

## 🎓 Next Steps

### Beginner:
1. Run screener daily
2. Paper trade top 3 for a month
3. Review what worked/didn't

### Intermediate:
1. Integrate real option data via pdblp
2. Add earnings calendar filter
3. Track historical IV rank patterns

### Advanced:
1. Add portfolio-level Greek aggregation
2. Implement Kelly criterion position sizing
3. Add machine learning for signal generation
4. Build volatility surface analysis

---

## 📞 Support Notes

This screener gives you a **massive edge** over random option buying by:
- Only buying cheap options (low IV)
- Targeting high-probability setups (momentum + technicals)
- Proper position sizing (no blow-ups)
- Real risk metrics (Greeks)

But remember: **Options are risky**. Even with a perfect screener:
- Most trades will expire worthless
- Winners need to be big to offset losers
- Discipline is more important than the screener

**Start small, track everything, learn from losses.**

Good luck! 🚀
