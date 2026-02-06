"""
═══════════════════════════════════════════════════════════════════════════════
    ETF OPTIONS BUYING SCREENER - QUICK REFERENCE CARD
═══════════════════════════════════════════════════════════════════════════════
"""

# =============================================================================
# 🎯 THE GOLDEN RULES
# =============================================================================

"""
1. NEVER buy options when IV rank > 50 (preferably < 30)
2. ALWAYS check bid/ask spread (must be < 10%, ideally < 5%)
3. TARGET delta 0.30-0.45 for directional plays
4. PREFER 60-120 DTE (sweet spot for theta decay)
5. CUT losses at -50%, TAKE profits at 50-100%
"""


# =============================================================================
# 📊 FILTERS HIERARCHY (In Order of Importance)
# =============================================================================

FILTERS = {
    # 1. MARKET REGIME (Most Important)
    'vix': {
        'low': '< 15 → GOOD for buying options',
        'normal': '15-25 → Proceed with caution',
        'high': '> 25 → AVOID buying, options expensive',
    },
    
    # 2. IMPLIED VOLATILITY (Critical for Entry)
    'iv_rank': {
        'ideal': '< 30 → Cheap options, best buys',
        'acceptable': '30-50 → Proceed if other factors strong',
        'avoid': '> 50 → Too expensive, skip',
    },
    
    'iv_vs_hv': {
        'good': '< 1.0 → IV below historical',
        'acceptable': '1.0-1.3 → Fair',
        'avoid': '> 1.3 → Overpriced',
    },
    
    # 3. LIQUIDITY (Can't trade if illiquid)
    'bid_ask_spread': {
        'excellent': '< 5% → Tight market',
        'acceptable': '5-10% → Tradeable',
        'avoid': '> 10% → Too wide, skip',
    },
    
    'volume': {
        'minimum': '>= 100 contracts/day',
        'ideal': '>= 500 contracts/day',
    },
    
    'open_interest': {
        'minimum': '>= 500',
        'ideal': '>= 1000',
    },
    
    # 4. OPTION SELECTION (Greeks)
    'delta': {
        'target': '0.30-0.45',
        'ideal': '0.35',
        'avoid_low': '< 0.20 (lottery ticket)',
        'avoid_high': '> 0.60 (just buy stock)',
    },
    
    'theta': {
        'rule': 'Daily decay should be < 2% of premium',
        'calculation': 'abs(theta) / option_price < 0.02',
    },
    
    'dte': {
        'minimum': '45 days',
        'sweet_spot': '60-120 days',
        'maximum': '180 days',
        'avoid': '< 30 days (theta too fast)',
    },
    
    # 5. MOMENTUM (Underlying)
    'signal': {
        'buy_calls': 'Bullish trend + positive momentum',
        'buy_puts': 'Bearish trend + negative momentum',
        'criteria': 'Price > MA20 > MA50 > MA200 (bullish)',
    },
    
    'momentum_score': {
        'calculation': 'Risk-adjusted returns across 21d, 63d, 126d',
        'boost': '+25% if accelerating, +15% if aligned',
    },
}


# =============================================================================
# 📈 QUALITY SCORE BREAKDOWN (0-100)
# =============================================================================

QUALITY_SCORE = """
Total: 100 points

Components:
  40 pts: Delta near ideal (0.35)
         - Full points if delta = 0.35
         - 0 points if delta off by 0.20+
  
  30 pts: Low IV rank
         - 30 pts if IV rank = 0
         - 0 pts if IV rank = 100
         - Linear scale
  
  15 pts: Tight bid/ask spread
         - 15 pts if spread ≤ 5%
         - 0 pts if spread ≥ 12%
  
  10 pts: High volume
         - 10 pts if volume ≥ 500
         - Scaled down to 0 at volume = 100
  
  -10 pts: Theta decay penalty
         - Based on daily $ decay vs premium
         - Capped at -10 pts

TARGET: Quality score ≥ 60 for good trades
IDEAL: Quality score ≥ 70 for great trades
"""


# =============================================================================
# 💰 POSITION SIZING RULES
# =============================================================================

POSITION_SIZING = """
Per Trade:
  Max risk: 3% of account
  Max contracts: Smaller of:
    - (Account × 0.03) / (Premium × 100)
    - (Account × 0.25) / (|Delta| × Premium × 100)

Portfolio:
  Max total delta exposure: 25% of account
  Max open positions: 5-10
  Max per underlying: 1 position
  Diversification: Mix of calls/puts, different sectors
"""


# =============================================================================
# 🚨 RED FLAGS - AVOID THESE
# =============================================================================

RED_FLAGS = """
❌ IV rank > 70 → Extremely expensive, vol crush likely
❌ Spread > 15% → Cannot exit profitably
❌ Volume < 50 → Illiquid, hard to trade
❌ DTE < 30 → Theta decay too aggressive
❌ Delta < 0.20 → Lottery ticket, very low probability
❌ Quality score < 40 → Poor trade setup
❌ VIX > 30 + buying → Overpaying for premium
❌ Earnings in next 2 weeks → Vol crush risk
❌ OI < 200 → Not enough market depth
"""


# =============================================================================
# 📅 DAILY WORKFLOW
# =============================================================================

WORKFLOW = """
Morning (Pre-Market):
  1. Run screener
  2. Check VIX level
  3. Review top 10 candidates
  4. Note any earnings this week

During Market Hours:
  5. Open Bloomberg OVM
  6. Find closest listed options
  7. Verify:
     - Bid/ask spread < 5%
     - Volume picking up
     - OI confirms
  8. Enter limit orders at/below theoretical
  9. Start with 1-2 contracts (test order)

End of Day:
  10. Review fills
  11. Set alerts for momentum reversal
  12. Update position tracker

Weekly:
  13. Review open positions
  14. Cut any position down >50%
  15. Take profits on >50% winners
  16. Rebalance delta exposure
"""


# =============================================================================
# 🎓 TRADE MANAGEMENT
# =============================================================================

TRADE_MANAGEMENT = """
Entry:
  • Use LIMIT orders only
  • Try to buy at/below theoretical price
  • Split orders if large (better fills)

Stop Loss:
  • Hard stop: -50% of premium paid
  • Momentum reversal: Exit if MA crosses
  • Time stop: Exit if no movement by -30 DTE

Take Profit:
  • First target: +50% (take half off)
  • Second target: +100% (take half of remainder)
  • Trail remainder with 25% stop

Position Monitoring:
  • Daily: Check theta decay vs movement
  • Weekly: Reassess momentum score
  • Red flag: Spread widening (liquidity drying up)

Exit Triggers:
  1. -50% loss
  2. +100% gain (take most off)
  3. Momentum reversal (MA cross)
  4. 30 DTE (theta accelerates)
  5. IV rank > 80 (sell into high vol)
"""


# =============================================================================
# 📊 BLOOMBERG TERMINAL WORKFLOW
# =============================================================================

BLOOMBERG_WORKFLOW = """
After Screener Identifies Trade:

1. OVM <GO>
   - Type underlying ticker (e.g., SPY)
   - Shows full option chain

2. Filter Options:
   - Click "Calls" or "Puts"
   - Set expiration date range
   - Set strike range

3. Sort by Volume
   - Find liquid options near screener strike

4. Check:
   - BID/ASK: Must be tight (<5%)
   - VOL: Today's volume
   - OI: Open interest
   - IV: Implied volatility

5. OMON <GO> (Option Monitor)
   - Track your positions
   - Monitor Greeks in real-time
   - Set alerts

6. OVME <GO> (Option Scenario)
   - Model P&L at different prices
   - Check Greeks evolution
   - Stress test position
"""


# =============================================================================
# 💡 PRO TIPS
# =============================================================================

PRO_TIPS = """
1. TIMING IS EVERYTHING
   • Best buys: IV rank < 20 + strong momentum
   • Monday AM: Often best prices (weekend theta)
   • Avoid: Right before earnings, FOMC

2. LIQUIDITY FIRST
   • Trade SPY/QQQ for tightest spreads
   • Sector ETFs need 2x the spread buffer
   • Check volume AFTER 10:30 AM EST

3. THETA IS YOUR ENEMY
   • Every day costs you money
   • 60-90 DTE is sweet spot
   • Exit before theta acceleration (<30 DTE)

4. VOLATILITY SMILE
   • ATM options: Highest vega
   • OTM options: Lower vega but higher gamma
   • Our target (0.35 delta): Good balance

5. CORRELATION RISK
   • Don't buy all SPY, QQQ, IWM (correlated)
   • Mix sectors: Tech + Energy + Gold
   • Mix directions: Some calls, some puts

6. SEASONAL PATTERNS
   • Low vol: Summer (June-Aug)
   • High vol: Sept-Oct (historical crashes)
   • Year-end: Tax loss selling can create opportunities

7. WHEN TO OVERRIDE SCREENER
   • VIX spike >40: Even "cheap" IV is expensive
   • Flash crash: Spreads blow out, avoid
   • Earnings beat: IV crush, exit quickly
"""


# =============================================================================
# 📖 COMMON MISTAKES TO AVOID
# =============================================================================

MISTAKES = """
1. ❌ Buying high IV rank
   → Wait for IV to drop below 50

2. ❌ Holding through earnings
   → Volatility crush will kill you

3. ❌ Chasing momentum
   → Enter on pullbacks, not breakouts

4. ❌ Ignoring spreads
   → Wide spread = negative expectancy

5. ❌ Overconcentration
   → 10 SPY calls = 1 position, not 10

6. ❌ No stop loss
   → Hope is not a strategy

7. ❌ Buying weeklies
   → Theta decay is brutal <7 DTE

8. ❌ Fighting the trend
   → Don't buy calls in downtrend

9. ❌ Scaling into losers
   → Cut losers, add to winners

10. ❌ Ignoring theta
    → Check daily decay vs movement
"""


# =============================================================================
# 📱 QUICK DECISION TREE
# =============================================================================

DECISION_TREE = """
                    START: Screener finds candidate
                                |
                                v
                        Check VIX level
                        /            \\
                    VIX < 25      VIX > 25
                       |              |
                       v              v
                  Proceed      STOP (too expensive)
                       |
                       v
                Check IV rank
                /            \\
            < 50            > 50
              |                |
              v                v
        Check spread      STOP (too expensive)
         /        \\
      < 10%      > 10%
        |           |
        v           v
    Check volume   STOP (illiquid)
      /       \\
   > 100     < 100
     |          |
     v          v
  Check delta  STOP (low volume)
   /      \\
0.25-0.45  Outside
   |          |
   v          v
TRADE IT   SKIP (bad delta)
"""


# =============================================================================
# 🎯 SUCCESS METRICS
# =============================================================================

SUCCESS_METRICS = """
Track These:
  • Win Rate: 40-50% is good for directional
  • Avg Win: Should be 50-100% of premium
  • Avg Loss: Should be -30% to -50%
  • Expectancy: (Win% × Avg Win) - (Loss% × Avg Loss)
  • Sharpe: Returns / StdDev (>1.0 is good)

Monthly Review:
  • Which setups worked best?
  • Which underlyings were profitable?
  • What was avg hold time?
  • Did you follow rules? (discipline tracker)

Quarterly Goals:
  • Positive expectancy
  • Improving Sharpe ratio
  • Reducing max drawdown
  • Consistency in execution
"""


if __name__ == "__main__":
    print(__doc__)
    print("\n" + "="*70)
    print("QUALITY SCORE BREAKDOWN:")
    print("="*70)
    print(QUALITY_SCORE)
    
    print("\n" + "="*70)
    print("POSITION SIZING:")
    print("="*70)
    print(POSITION_SIZING)
    
    print("\n" + "="*70)
    print("RED FLAGS:")
    print("="*70)
    print(RED_FLAGS)
