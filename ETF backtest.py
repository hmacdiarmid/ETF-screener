"""
ETF SCREENER BACKTEST — MOMENTUM vs BREAKOUT vs HYBRID
=======================================================
Tests whether your current momentum screener picks actually 
make money forward, and compares against ATPR-style breakout signals.

HOW IT WORKS:
  1. Pulls 2 years of daily OHLCV for your ETF universe
  2. At each weekly rebalance date, generates signals using:
     - Strategy A: Momentum (your current screener logic)
     - Strategy B: Breakout (ATPR-style patterns)
     - Strategy C: Hybrid (both combined)
  3. Measures forward 1W, 2W, 1M, 3M returns for each pick
  4. Compares hit rates, avg returns, Sharpe, and drawdowns

RUN THIS:
  In BQuant:  from etf_backtest import run_backtest; run_backtest()
  Locally:    python etf_backtest.py (requires pdblp or blpapi)

Author: Macro Desk — Haidar Capital
Date: Feb 2026
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy import stats as scipy_stats
import warnings
warnings.filterwarnings('ignore')


# ============================================================
# CONFIG
# ============================================================
REBALANCE_FREQ = 5           # Rebalance every 5 trading days (weekly)
LOOKBACK_MOM = 63            # 3-month momentum lookback
LOOKBACK_FLOW = 21           # 1-month flow proxy (volume trend)
HOLDING_PERIODS = [5, 10, 21, 63]  # Forward return horizons (days)
TOP_N_PICKS = 10             # Top N from each strategy
MIN_HISTORY = 252            # Minimum bars needed

# Pattern detection params (from v2 screener)
ADX_PERIOD = 14
BB_PERIOD = 20
BB_STD = 2.0
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
EMA_SHORT = 10
EMA_LONG = 50
SMA_50 = 50
SMA_200 = 200
VOLUME_MA = 20
MIN_ADX_TREND = 25
WEDGE_MIN_BARS = 60
WEDGE_MIN_TOUCHES = 3
CHANNEL_PERIOD = 20
VOLUME_SPIKE_MULT = 2.0


# ============================================================
# YOUR ETF UNIVERSE (same as screener)
# ============================================================
UNIVERSE = [
    # Top themes from your screener
    'XLE US Equity', 'XLI US Equity', 'AIRR US Equity', 'XLB US Equity',
    'KRE US Equity', 'PICK US Equity', 'OIH US Equity', 'IYM US Equity',
    'ILF US Equity', 'IAUM US Equity', 'IXC US Equity',
    # Metals (the ones you're worried about)
    'GDX US Equity', 'GDXJ US Equity', 'SIL US Equity', 'SILJ US Equity',
    'SLVP US Equity', 'RING US Equity', 'GLD US Equity', 'SLV US Equity',
    'GLDM US Equity', 'GLTR US Equity',
    # Copper/Uranium
    'COPX US Equity', 'ICOP US Equity', 'COPP US Equity',
    'URA US Equity', 'URNM US Equity',
    # LatAm
    'EWZ US Equity', 'EPU US Equity', 'ECH US Equity',
    # Defense/Industrial
    'SHLD US Equity', 'ITA US Equity', 'PPA US Equity', 'PAVE US Equity',
    # Homebuilders
    'XHB US Equity', 'ITB US Equity',
    # Tech/Semis
    'SMH US Equity', 'SOXX US Equity',
    # Energy
    'XOP US Equity', 'VDE US Equity',
    # Broad (benchmarks)
    'SPY US Equity', 'QQQ US Equity', 'IWM US Equity',
    # EM
    'EEM US Equity', 'MCHI US Equity', 'EWY US Equity', 'INDA US Equity',
    # Crypto
    'DAPP US Equity', 'BITQ US Equity',
    # Infrastructure/Utilities
    'XLU US Equity', 'IFRA US Equity',
    # Materials
    'XME US Equity', 'REMX US Equity', 'SETM US Equity', 'LIT US Equity',
]


# ============================================================
# DATA PULL
# ============================================================
def pull_data(tickers, start_date='20240201', end_date='20260205'):
    """
    Pull OHLCV data from Bloomberg.
    Returns dict of {ticker: DataFrame with close, high, low, volume}
    """
    data = {}
    
    try:
        # Try BQuant first
        import bql
        bq = bql.Service()
        
        for t in tickers:
            try:
                req = bql.Request(t, {
                    'close': bq.data.px_last(dates=bq.func.range(start_date[:4]+'-'+start_date[4:6]+'-'+start_date[6:], 
                                                                   end_date[:4]+'-'+end_date[4:6]+'-'+end_date[6:])),
                    'high': bq.data.px_high(dates=bq.func.range(start_date[:4]+'-'+start_date[4:6]+'-'+start_date[6:],
                                                                  end_date[:4]+'-'+end_date[4:6]+'-'+end_date[6:])),
                    'low': bq.data.px_low(dates=bq.func.range(start_date[:4]+'-'+start_date[4:6]+'-'+start_date[6:],
                                                                end_date[:4]+'-'+end_date[4:6]+'-'+end_date[6:])),
                    'volume': bq.data.px_volume(dates=bq.func.range(start_date[:4]+'-'+start_date[4:6]+'-'+start_date[6:],
                                                                      end_date[:4]+'-'+end_date[4:6]+'-'+end_date[6:])),
                })
                resp = bq.execute(req)
                df = resp[0].df()
                df.columns = ['close', 'high', 'low', 'volume']
                data[t] = df.dropna()
            except Exception as e:
                print(f"  Skip {t}: {e}")
        
    except ImportError:
        try:
            # Try pdblp locally
            import pdblp
            con = pdblp.BCon(timeout=5000)
            con.start()
            
            print(f"Pulling {len(tickers)} tickers from Bloomberg...")
            raw = con.bdh(
                tickers,
                ['PX_LAST', 'PX_HIGH', 'PX_LOW', 'PX_VOLUME'],
                start_date, end_date
            )
            
            for t in tickers:
                try:
                    sub = raw[t].dropna()
                    sub.columns = ['close', 'high', 'low', 'volume']
                    if len(sub) >= MIN_HISTORY:
                        data[t] = sub
                except:
                    pass
                    
        except ImportError:
            # Fallback: try blpapi directly
            try:
                import blpapi
                print("Using blpapi directly — implement your own pull here")
                print("Or use the BDH Excel approach:")
                print('  =BDH("XLE US Equity","PX_LAST,PX_HIGH,PX_LOW,PX_VOLUME","20240201","20260205")')
                return {}
            except ImportError:
                print("ERROR: No Bloomberg connection available.")
                print("Install pdblp: pip install pdblp")
                print("Or run in BQuant notebook.")
                return {}
    
    print(f"Loaded {len(data)} tickers with sufficient history")
    return data


# ============================================================
# INDICATOR CALCULATIONS (condensed from v2 screener)
# ============================================================
def calc_indicators(df):
    """Calculate all indicators for a single ticker's DataFrame."""
    close = df['close']
    high = df['high']
    low = df['low']
    volume = df['volume']
    n = len(close)
    
    if n < MIN_HISTORY:
        return None
    
    indicators = {}
    
    # --- Moving Averages ---
    indicators['sma50'] = close.rolling(50).mean()
    indicators['sma200'] = close.rolling(200).mean()
    indicators['ema10'] = close.ewm(span=10, adjust=False).mean()
    indicators['ema50'] = close.ewm(span=50, adjust=False).mean()
    
    # --- ADX ---
    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(ADX_PERIOD).mean()
    
    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    plus_dm[plus_dm < minus_dm] = 0
    minus_dm[minus_dm < plus_dm] = 0
    
    indicators['plus_di'] = 100 * (plus_dm.rolling(ADX_PERIOD).mean() / atr)
    indicators['minus_di'] = 100 * (minus_dm.rolling(ADX_PERIOD).mean() / atr)
    dx = 100 * abs(indicators['plus_di'] - indicators['minus_di']) / (indicators['plus_di'] + indicators['minus_di'])
    indicators['adx'] = dx.rolling(ADX_PERIOD).mean()
    
    # --- Bollinger Bands ---
    bb_sma = close.rolling(BB_PERIOD).mean()
    bb_std = close.rolling(BB_PERIOD).std()
    indicators['bb_upper'] = bb_sma + BB_STD * bb_std
    indicators['bb_lower'] = bb_sma - BB_STD * bb_std
    indicators['bb_bandwidth'] = (indicators['bb_upper'] - indicators['bb_lower']) / bb_sma
    indicators['bb_bw_min_120'] = indicators['bb_bandwidth'].rolling(120).min()
    indicators['bb_squeeze'] = indicators['bb_bandwidth'] <= indicators['bb_bw_min_120'] * 1.05
    
    # --- MACD ---
    ema_fast = close.ewm(span=MACD_FAST, adjust=False).mean()
    ema_slow = close.ewm(span=MACD_SLOW, adjust=False).mean()
    indicators['macd_line'] = ema_fast - ema_slow
    indicators['macd_signal'] = indicators['macd_line'].ewm(span=MACD_SIGNAL, adjust=False).mean()
    indicators['macd_hist'] = indicators['macd_line'] - indicators['macd_signal']
    
    # --- Donchian Channel ---
    indicators['donchian_high'] = high.rolling(CHANNEL_PERIOD).max()
    indicators['donchian_low'] = low.rolling(CHANNEL_PERIOD).min()
    
    # --- Volume ---
    indicators['vol_ma'] = volume.rolling(VOLUME_MA).mean()
    indicators['vol_ratio'] = volume / indicators['vol_ma']
    
    # --- Momentum ---
    for period in [5, 21, 63, 126, 252]:
        indicators[f'mom_{period}d'] = close.pct_change(period) * 100
    
    # --- 52-week high/low ---
    indicators['high_252'] = high.rolling(252).max()
    indicators['low_252'] = low.rolling(252).min()
    indicators['pct_from_high'] = (close - indicators['high_252']) / indicators['high_252'] * 100
    
    return indicators


# ============================================================
# SIGNAL GENERATION AT EACH REBALANCE DATE
# ============================================================
def generate_signals_at_date(all_data, all_indicators, date_idx):
    """
    Generate signals for all tickers at a specific date index.
    Returns dict of {ticker: {strategy: score, signals: [...]}}
    """
    results = {}
    
    for ticker, df in all_data.items():
        ind = all_indicators.get(ticker)
        if ind is None:
            continue
        
        if date_idx >= len(df) or date_idx < MIN_HISTORY:
            continue
        
        i = date_idx  # current bar index
        close = df['close']
        
        try:
            # ========== STRATEGY A: MOMENTUM (your current screener) ==========
            mom_score = 0
            mom_signals = []
            
            # 1. ADX Rising
            adx_val = ind['adx'].iloc[i]
            if not np.isnan(adx_val) and adx_val > MIN_ADX_TREND:
                adx_rising = all(ind['adx'].iloc[i-j] > ind['adx'].iloc[i-j-1] for j in range(3))
                bullish_di = ind['plus_di'].iloc[i] > ind['minus_di'].iloc[i]
                if adx_rising and bullish_di:
                    mom_score += 1
                    mom_signals.append('ADX_Rising')
            
            # 2. BB Squeeze Breakout
            recent_squeeze = ind['bb_squeeze'].iloc[i-6:i].any()
            if recent_squeeze and close.iloc[i] > ind['bb_upper'].iloc[i]:
                mom_score += 1
                mom_signals.append('BB_Squeeze')
            
            # 3. ADX + MACD
            if (not np.isnan(adx_val) and adx_val > MIN_ADX_TREND and
                ind['plus_di'].iloc[i] > ind['minus_di'].iloc[i] and
                ind['macd_hist'].iloc[i] > 0 and
                ind['macd_hist'].iloc[i] > ind['macd_hist'].iloc[i-1]):
                mom_score += 1
                mom_signals.append('ADX_MACD')
            
            # 4. EMA Trend + Volume
            ema_trend = ind['ema10'].iloc[i] > ind['ema50'].iloc[i]
            vol_above = ind['vol_ratio'].iloc[i] > 1.2
            if ema_trend and vol_above:
                mom_score += 1
                mom_signals.append('EMA_Vol')
            
            # 5. MACD + EMA Trend
            macd_bull = ind['macd_line'].iloc[i] > ind['macd_signal'].iloc[i]
            if macd_bull and ema_trend:
                mom_score += 1
                mom_signals.append('MACD_EMA')
            
            # Bonus: momentum rank (63d return)
            mom_63d = ind['mom_63d'].iloc[i] if not np.isnan(ind['mom_63d'].iloc[i]) else 0
            
            
            # ========== STRATEGY B: BREAKOUT (ATPR-style) ==========
            brk_score = 0
            brk_signals = []
            
            # 6. Golden Cross
            sma50_val = ind['sma50'].iloc[i]
            sma200_val = ind['sma200'].iloc[i]
            if not (np.isnan(sma50_val) or np.isnan(sma200_val)):
                golden = sma50_val > sma200_val
                # Recent cross (within 10 bars)
                recent_cross = False
                for j in range(1, min(11, i)):
                    prev50 = ind['sma50'].iloc[i-j]
                    prev200 = ind['sma200'].iloc[i-j]
                    if not (np.isnan(prev50) or np.isnan(prev200)):
                        if prev50 <= prev200 and sma50_val > sma200_val:
                            recent_cross = True
                            break
                
                if golden or recent_cross:
                    brk_score += 1
                    brk_signals.append('Golden_Cross' if recent_cross else 'Bullish_Regime')
            
            # 7. Donchian Channel Breakout (new 20-day high)
            if close.iloc[i] > ind['donchian_high'].iloc[i-1]:
                brk_score += 1
                brk_signals.append('Channel_Breakout')
            
            # 8. 52-week high proximity (within 3%)
            pct_from_high = ind['pct_from_high'].iloc[i]
            if not np.isnan(pct_from_high) and pct_from_high > -3:
                brk_score += 1
                brk_signals.append('Near_52W_High')
            
            # 9. Volume confirmation (2x average with positive price action)
            vol_ratio = ind['vol_ratio'].iloc[i]
            price_up = close.iloc[i] > close.iloc[i-1]
            if not np.isnan(vol_ratio) and vol_ratio >= VOLUME_SPIKE_MULT and price_up:
                brk_score += 1
                brk_signals.append('Volume_Breakout')
            
            # 10. Momentum acceleration (short-term mom > long-term mom, both positive)
            mom_21 = ind['mom_21d'].iloc[i] if not np.isnan(ind['mom_21d'].iloc[i]) else 0
            mom_63 = ind['mom_63d'].iloc[i] if not np.isnan(ind['mom_63d'].iloc[i]) else 0
            if mom_21 > 0 and mom_63 > 0 and mom_21 > mom_63 / 3:
                brk_score += 1
                brk_signals.append('Mom_Accelerating')
            
            
            # ========== STRATEGY C: HYBRID ==========
            hybrid_score = mom_score + brk_score
            
            
            # ========== ANTI-SIGNALS (momentum exhaustion) ==========
            exhaustion_flags = []
            
            # Far from high = potential momentum exhaustion
            if not np.isnan(pct_from_high) and pct_from_high < -15:
                exhaustion_flags.append(f'FAR_FROM_HIGH({pct_from_high:.0f}%)')
            
            # Negative short-term momentum with positive long-term = rolling over
            mom_5 = ind['mom_5d'].iloc[i] if not np.isnan(ind['mom_5d'].iloc[i]) else 0
            if mom_63 > 20 and mom_5 < -3:
                exhaustion_flags.append('SHORT_TERM_REVERSAL')
            
            # Death cross
            if not (np.isnan(sma50_val) or np.isnan(sma200_val)) and sma50_val < sma200_val:
                exhaustion_flags.append('DEATH_CROSS')
            
            
            results[ticker] = {
                'mom_score': mom_score,
                'mom_signals': mom_signals,
                'brk_score': brk_score,
                'brk_signals': brk_signals,
                'hybrid_score': hybrid_score,
                'mom_63d': mom_63d,
                'mom_21d': mom_21,
                'pct_from_high': pct_from_high if not np.isnan(pct_from_high) else -99,
                'exhaustion_flags': exhaustion_flags,
                'price': close.iloc[i],
            }
            
        except Exception as e:
            pass
    
    return results


# ============================================================
# MAIN BACKTEST LOOP
# ============================================================
def run_backtest(tickers=None, start_date='20240201', end_date='20260205'):
    """
    Main backtest function.
    
    At each weekly rebalance:
    1. Generate signals for all tickers
    2. Pick top N by each strategy (Momentum, Breakout, Hybrid)
    3. Measure forward returns at 1W, 2W, 1M, 3M
    4. Aggregate results
    """
    if tickers is None:
        tickers = UNIVERSE
    
    print("="*90)
    print("ETF SCREENER BACKTEST — MOMENTUM vs BREAKOUT vs HYBRID")
    print("="*90)
    print(f"Universe: {len(tickers)} tickers")
    print(f"Period: {start_date} to {end_date}")
    print(f"Rebalance: Every {REBALANCE_FREQ} trading days")
    print(f"Holding periods: {HOLDING_PERIODS} days")
    print(f"Top picks per strategy: {TOP_N_PICKS}")
    print()
    
    # Pull data
    all_data = pull_data(tickers, start_date, end_date)
    if not all_data:
        print("No data loaded. Check Bloomberg connection.")
        return None
    
    # Pre-calculate indicators
    print("Calculating indicators...")
    all_indicators = {}
    for ticker, df in all_data.items():
        ind = calc_indicators(df)
        if ind is not None:
            all_indicators[ticker] = ind
    print(f"Indicators calculated for {len(all_indicators)} tickers")
    
    # Determine rebalance dates
    # Use the longest series to define the timeline
    max_len = max(len(df) for df in all_data.values())
    ref_ticker = [t for t, df in all_data.items() if len(df) == max_len][0]
    ref_dates = all_data[ref_ticker].index
    
    # Start after enough history, end with enough forward room
    start_idx = MIN_HISTORY
    end_idx = max_len - max(HOLDING_PERIODS) - 1
    
    rebalance_indices = list(range(start_idx, end_idx, REBALANCE_FREQ))
    print(f"Rebalance dates: {len(rebalance_indices)} periods")
    print()
    
    # Storage
    all_trades = []
    
    for reb_idx in rebalance_indices:
        # Get the date for this rebalance
        try:
            reb_date = ref_dates[reb_idx]
        except:
            continue
        
        # Generate signals
        signals = generate_signals_at_date(all_data, all_indicators, reb_idx)
        
        if len(signals) < 10:
            continue
        
        # Rank by each strategy
        sig_df = pd.DataFrame([
            {'ticker': t, **s} for t, s in signals.items()
        ])
        
        # Strategy A: Momentum (sort by mom_score, then 63d momentum)
        mom_picks = sig_df.nlargest(TOP_N_PICKS, ['mom_score', 'mom_63d'])['ticker'].tolist()
        
        # Strategy B: Breakout (sort by brk_score, then proximity to high)
        brk_picks = sig_df.nlargest(TOP_N_PICKS, ['brk_score', 'pct_from_high'])['ticker'].tolist()
        
        # Strategy C: Hybrid
        hybrid_picks = sig_df.nlargest(TOP_N_PICKS, ['hybrid_score', 'mom_63d'])['ticker'].tolist()
        
        # Strategy D: Anti-Momentum (exhaustion filter)
        # Take momentum picks but remove those with exhaustion flags
        clean_mom = sig_df[(sig_df['ticker'].isin(mom_picks)) & 
                           (sig_df['exhaustion_flags'].apply(len) == 0)]
        antitrap_picks = clean_mom['ticker'].tolist()
        # Fill remaining slots with next best
        if len(antitrap_picks) < TOP_N_PICKS:
            remaining = sig_df[~sig_df['ticker'].isin(antitrap_picks) & 
                              (sig_df['exhaustion_flags'].apply(len) == 0)]
            antitrap_picks += remaining.nlargest(
                TOP_N_PICKS - len(antitrap_picks), ['mom_score', 'mom_63d']
            )['ticker'].tolist()
        
        # Measure forward returns
        for ticker in set(mom_picks + brk_picks + hybrid_picks + antitrap_picks):
            if ticker not in all_data:
                continue
            
            close = all_data[ticker]['close']
            
            if reb_idx >= len(close):
                continue
            
            entry_price = close.iloc[reb_idx]
            sig = signals.get(ticker, {})
            
            for horizon in HOLDING_PERIODS:
                exit_idx = reb_idx + horizon
                if exit_idx >= len(close):
                    continue
                
                exit_price = close.iloc[exit_idx]
                fwd_ret = (exit_price / entry_price - 1) * 100
                
                trade = {
                    'date': reb_date,
                    'ticker': ticker,
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'horizon': horizon,
                    'fwd_return': fwd_ret,
                    'mom_score': sig.get('mom_score', 0),
                    'brk_score': sig.get('brk_score', 0),
                    'hybrid_score': sig.get('hybrid_score', 0),
                    'mom_63d': sig.get('mom_63d', 0),
                    'pct_from_high': sig.get('pct_from_high', -99),
                    'n_exhaustion_flags': len(sig.get('exhaustion_flags', [])),
                    'in_momentum': ticker in mom_picks,
                    'in_breakout': ticker in brk_picks,
                    'in_hybrid': ticker in hybrid_picks,
                    'in_antitrap': ticker in antitrap_picks,
                }
                all_trades.append(trade)
    
    trades_df = pd.DataFrame(all_trades)
    
    if len(trades_df) == 0:
        print("No trades generated. Check data.")
        return None
    
    # ============================================================
    # RESULTS
    # ============================================================
    print("\n" + "="*90)
    print("BACKTEST RESULTS")
    print("="*90)
    
    for horizon in HOLDING_PERIODS:
        label = {5: '1 Week', 10: '2 Weeks', 21: '1 Month', 63: '3 Months'}[horizon]
        h_df = trades_df[trades_df['horizon'] == horizon]
        
        if len(h_df) == 0:
            continue
        
        print(f"\n{'─'*90}")
        print(f"HOLDING PERIOD: {label} ({horizon} trading days)")
        print(f"{'─'*90}")
        
        strategies = [
            ('A: Momentum', 'in_momentum'),
            ('B: Breakout', 'in_breakout'),
            ('C: Hybrid', 'in_hybrid'),
            ('D: Anti-Trap', 'in_antitrap'),
        ]
        
        for strat_name, col in strategies:
            strat_df = h_df[h_df[col] == True]
            if len(strat_df) == 0:
                continue
            
            avg_ret = strat_df['fwd_return'].mean()
            med_ret = strat_df['fwd_return'].median()
            std_ret = strat_df['fwd_return'].std()
            win_rate = (strat_df['fwd_return'] > 0).mean() * 100
            sharpe = avg_ret / std_ret * np.sqrt(252 / horizon) if std_ret > 0 else 0
            worst = strat_df['fwd_return'].min()
            best = strat_df['fwd_return'].max()
            n_trades = len(strat_df)
            n_periods = strat_df['date'].nunique()
            
            print(f"  {strat_name:20s}  "
                  f"Trades:{n_trades:>5d}  "
                  f"Avg:{avg_ret:+5.1f}%  "
                  f"Med:{med_ret:+5.1f}%  "
                  f"WinRate:{win_rate:4.0f}%  "
                  f"Sharpe:{sharpe:5.2f}  "
                  f"Best:{best:+5.1f}%  "
                  f"Worst:{worst:+5.1f}%")
    
    # ============================================================
    # MOMENTUM TRAP ANALYSIS
    # ============================================================
    print(f"\n{'='*90}")
    print("MOMENTUM TRAP ANALYSIS")
    print("Does being far from the 52-week high predict worse forward returns?")
    print(f"{'='*90}")
    
    for horizon in [21, 63]:
        label = {21: '1 Month', 63: '3 Months'}[horizon]
        h_df = trades_df[(trades_df['horizon'] == horizon) & (trades_df['in_momentum'] == True)]
        
        if len(h_df) < 20:
            continue
        
        print(f"\n  MOMENTUM PICKS — {label} Forward Returns:")
        
        # Bucket by distance from high
        bins = [(-100, -20), (-20, -10), (-10, -5), (-5, 0)]
        for lo, hi in bins:
            bucket = h_df[(h_df['pct_from_high'] >= lo) & (h_df['pct_from_high'] < hi)]
            if len(bucket) > 5:
                avg = bucket['fwd_return'].mean()
                wr = (bucket['fwd_return'] > 0).mean() * 100
                print(f"    {lo:>4d}% to {hi:>3d}% from high:  "
                      f"N={len(bucket):>4d}  Avg Ret:{avg:+5.1f}%  WinRate:{wr:4.0f}%")
    
    # ============================================================
    # OVERLAP ANALYSIS
    # ============================================================
    print(f"\n{'='*90}")
    print("OVERLAP: WHICH STRATEGY PICKS UNIQUE WINNERS?")
    print(f"{'='*90}")
    
    h21 = trades_df[trades_df['horizon'] == 21]
    
    # Winners that only breakout caught (not momentum)
    brk_only_winners = h21[(h21['in_breakout']) & (~h21['in_momentum']) & (h21['fwd_return'] > 5)]
    mom_only_winners = h21[(h21['in_momentum']) & (~h21['in_breakout']) & (h21['fwd_return'] > 5)]
    both_winners = h21[(h21['in_momentum']) & (h21['in_breakout']) & (h21['fwd_return'] > 5)]
    
    print(f"\n  1-Month Forward Returns > 5%:")
    print(f"    Breakout-only winners: {len(brk_only_winners)} trades")
    print(f"    Momentum-only winners: {len(mom_only_winners)} trades")
    print(f"    Both strategies:       {len(both_winners)} trades")
    
    if len(brk_only_winners) > 0:
        print(f"\n    Top Breakout-only winners:")
        top = brk_only_winners.nlargest(10, 'fwd_return')
        for _, r in top.iterrows():
            print(f"      {r['ticker']:>20s}  Ret:{r['fwd_return']:+6.1f}%  "
                  f"Brk:{r['brk_score']}  Mom:{r['mom_score']}  "
                  f"FromHigh:{r['pct_from_high']:+5.1f}%")
    
    # ============================================================
    # TIME SERIES: CUMULATIVE PERFORMANCE
    # ============================================================
    print(f"\n{'='*90}")
    print("CUMULATIVE PERFORMANCE BY STRATEGY (equal-weight, 1-month holding)")
    print(f"{'='*90}")
    
    h21 = trades_df[trades_df['horizon'] == 21].copy()
    
    for strat_name, col in strategies:
        strat_df = h21[h21[col] == True]
        if len(strat_df) == 0:
            continue
        
        # Average return per rebalance period
        period_returns = strat_df.groupby('date')['fwd_return'].mean()
        cumulative = (1 + period_returns / 100).cumprod() - 1
        
        total_ret = cumulative.iloc[-1] * 100 if len(cumulative) > 0 else 0
        n_periods = len(period_returns)
        avg_period = period_returns.mean()
        max_dd = (cumulative - cumulative.cummax()).min() * 100
        
        print(f"  {strat_name:20s}  "
              f"Total:{total_ret:+6.1f}%  "
              f"Periods:{n_periods}  "
              f"Avg/Period:{avg_period:+5.2f}%  "
              f"MaxDD:{max_dd:+5.1f}%")
    
    # ============================================================
    # SAVE RESULTS
    # ============================================================
    save_dir = r'C:\Users\HamishMacDiarmid\Haidar Capital\Public - Documents\Research - Quant\data\ETF screener'
    import os
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, f'backtest_results_{datetime.now().strftime("%Y%m%d_%H%M")}.csv')
    trades_df.to_csv(save_path, index=False)
    print(f"\nDetailed results saved to: {save_path}")
    print(f"Total trades analyzed: {len(trades_df)}")
    
    return trades_df


# ============================================================
# ENTRY POINT
# ============================================================
if __name__ == '__main__':
    results = run_backtest(start_date='20220101', end_date='20260205')
