"""
ETF MOMENTUM, FLOW & BREAKOUT SCREENER v2 — Desktop Version
==============================================================
Combines your original momentum/flow scoring with ATPR-style
breakout pattern recognition.

SCORING LAYERS:
  - Momentum (35%)  — MTD, YTD, 1Y returns + acceleration
  - Flow (25%)      — W1/M1/M3/YTD flows + acceleration
  - Breakout (20%)  — Golden cross, channel breakout, 52W high, volume, trend
  - Quality (10%)   — Sharpe, tracking error, liquidity, cost
  - Size (10%)      — AUM

NEW SIGNALS:
  🔥 STRONG BUY       — high composite + strong YTD + positive flows
  ✅ BUY               — good composite + positive YTD + neutral flows
  🚀 BREAKOUT          — ATPR breakout confirmed (pattern + volume + trend)
  📊 PATTERN SETUP     — ATPR pattern forming, not yet confirmed
  👀 MOMENTUM          — momentum strong, no breakout pattern
  💰 FLOW BREAKOUT     — sudden flow surge
  🔄 CONTRARIAN        — negative YTD but flows turning positive
  ⚠️ DISTRIBUTION      — strong YTD but flows leaving (momentum trap warning)
  📐 HIGH SHARPE       — quality/risk-adjusted standout
  ⛔ EXHAUSTION        — was momentum pick but showing reversal signs

Usage:
    python etf_screener_desktop.py                          # Uses default path
    python etf_screener_desktop.py my_export.xlsx           # Custom file
    python etf_screener_desktop.py my_export.xlsx --no-bbg  # Skip Bloomberg pull

Requirements:
    pip install pandas openpyxl numpy
    pip install xbbg          (optional — for live price + OHLCV pull)
"""

import pandas as pd
import numpy as np
import sys
import os
from datetime import datetime, timedelta

# ============================================================
# CONFIG
# ============================================================
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ETF list BBG.xlsx")
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
SAVE_DIR = r'C:\Users\HamishMacDiarmid\Haidar Capital\Public - Documents\Research - Quant\data\ETF screener'

MIN_AUM = 30
MIN_VOLUME = 5000
MIN_AGE_MONTHS = 12
RFR = 4.5

# Score weights (now includes breakout)
W_MOMENTUM = 0.35
W_FLOW = 0.25
W_BREAKOUT = 0.20
W_QUALITY = 0.10
W_SIZE = 0.10

# Signal thresholds
STRONG_BUY_COMPOSITE = 83
STRONG_BUY_YTD = 10
BUY_COMPOSITE = 73
BUY_YTD = 5
MOMENTUM_COMPOSITE = 65
FLOW_BREAKOUT_W1_PCT = 3

# ATPR Breakout config
OHLCV_LOOKBACK_DAYS = 504   # 2 years for pattern detection
SMA_50 = 50
SMA_200 = 200
CHANNEL_PERIOD = 20
VOLUME_MA = 20
VOLUME_SPIKE_MULT = 1.5
ADX_PERIOD = 14
MIN_ADX_TREND = 25


# ============================================================
# BLOOMBERG PRICE PULL (snapshot — same as before)
# ============================================================
def pull_bbg_prices(tickers_bbg, batch_size=80):
    try:
        from xbbg import blp
    except ImportError:
        print("  xbbg not installed — pip install xbbg")
        return None

    print(f"  Pulling snapshot prices for {len(tickers_bbg)} tickers...")
    results = []

    for i in range(0, len(tickers_bbg), batch_size):
        batch = tickers_bbg[i:i + batch_size]
        try:
            ref = blp.bdp(batch, ['PX_LAST', 'HIGH_52WEEK', 'LOW_52WEEK'])
            if ref is not None and len(ref) > 0:
                for ticker in ref.index:
                    row = ref.loc[ticker]
                    px = row.get('px_last', row.get('PX_LAST', np.nan))
                    hi = row.get('high_52week', row.get('HIGH_52WEEK', np.nan))
                    lo = row.get('low_52week', row.get('LOW_52WEEK', np.nan))
                    pct_hi = ((px / hi) - 1) * 100 if pd.notna(px) and pd.notna(hi) and hi > 0 else np.nan
                    pct_lo = ((px / lo) - 1) * 100 if pd.notna(px) and pd.notna(lo) and lo > 0 else np.nan
                    results.append({
                        'Ticker': ticker.replace(' Equity', '').strip(),
                        'Price': px, 'High_52W': hi, 'Low_52W': lo,
                        'Pct_From_High': round(pct_hi, 1) if pd.notna(pct_hi) else np.nan,
                        'Pct_From_Low': round(pct_lo, 1) if pd.notna(pct_lo) else np.nan,
                    })
            pct = min(100, (i + batch_size) / len(tickers_bbg) * 100)
            print(f"    {pct:.0f}% ({len(results)} loaded)")
        except Exception as e:
            print(f"    Error batch {i // batch_size}: {e}")

    if results:
        out = pd.DataFrame(results)
        near_high = (out['Pct_From_High'] > -5).sum()
        print(f"  Loaded {len(out)} prices. {near_high} within 5% of 52W high.")
        return out
    return None


# ============================================================
# NEW: BLOOMBERG OHLCV PULL (for breakout signals)
# ============================================================
OHLCV_TOP_N = 250  # Only pull OHLCV for top N candidates after Phase 1 scoring

def pull_bbg_ohlcv(tickers_bbg, lookback_days=OHLCV_LOOKBACK_DAYS, batch_size=20):
    """
    Pull daily OHLCV history for ATPR breakout signal generation.
    Returns dict of {ticker_clean: DataFrame with close, high, low, volume}
    """
    try:
        from xbbg import blp
    except ImportError:
        print("  ⚠ xbbg not installed — skipping OHLCV pull (breakout signals disabled)")
        print("    Install with: pip install xbbg")
        return None

    end_date = datetime.now()
    start_date = end_date - timedelta(days=lookback_days)

    print(f"  Pulling OHLCV history ({lookback_days}d) for {len(tickers_bbg)} tickers...")
    print(f"    Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    print(f"    Batch size: {batch_size}")
    data = {}
    errors = 0

    for i in range(0, len(tickers_bbg), batch_size):
        batch = tickers_bbg[i:i + batch_size]
        try:
            raw = blp.bdh(
                batch,
                ['PX_LAST', 'PX_HIGH', 'PX_LOW', 'PX_VOLUME'],
                start_date.strftime('%Y-%m-%d'),
                end_date.strftime('%Y-%m-%d')
            )

            if raw is None or len(raw) == 0:
                errors += 1
                continue

            # xbbg.bdh returns MultiIndex columns: (ticker, field)
            is_multi = isinstance(raw.columns, pd.MultiIndex)

            for t in batch:
                try:
                    # Extract this ticker's data
                    if is_multi:
                        if t not in raw.columns.get_level_values(0):
                            continue
                        sub = raw[t].copy()
                    else:
                        # Single ticker case
                        sub = raw.copy()

                    sub = sub.dropna(how='all')
                    if len(sub) < 200:
                        continue

                    # Normalize column names — handle all xbbg variants
                    # xbbg may return: PX_LAST, px_last, last_price, Last_Price, etc.
                    new_cols = {}
                    for c in sub.columns:
                        cl = str(c).lower().strip()
                        if cl in ('px_last', 'last_price', 'close', 'last'):
                            new_cols[c] = 'close'
                        elif cl in ('px_high', 'high'):
                            new_cols[c] = 'high'
                        elif cl in ('px_low', 'low'):
                            new_cols[c] = 'low'
                        elif cl in ('px_volume', 'volume', 'vol'):
                            new_cols[c] = 'volume'

                    sub = sub.rename(columns=new_cols)

                    needed = ['close', 'high', 'low', 'volume']
                    if not all(c in sub.columns for c in needed):
                        continue

                    sub = sub[needed].dropna()
                    if len(sub) < 200:
                        continue

                    # Clean ticker name for merge
                    ticker_clean = t.replace(' Equity', '').replace(' US', '').strip()
                    # Also keep the " US" version for merge flexibility
                    ticker_with_us = t.replace(' Equity', '').strip()

                    data[ticker_clean] = sub
                    # Store under both keys so merge works regardless of format
                    if ticker_with_us != ticker_clean:
                        data[ticker_with_us] = sub

                except Exception as e:
                    pass

            pct = min(100, (i + batch_size) / len(tickers_bbg) * 100)
            loaded = len([k for k in data.keys() if ' US' not in k])  # unique count
            print(f"    {pct:3.0f}% — {loaded} tickers loaded", end='\r')

        except Exception as e:
            errors += 1
            if errors <= 3:
                print(f"    ⚠ Batch {i//batch_size} error: {str(e)[:80]}")
            elif errors == 4:
                print(f"    ⚠ Suppressing further error messages...")

    # Deduplicate (we stored under both key formats)
    unique_data = {}
    seen = set()
    for k, v in data.items():
        base = k.replace(' US', '').strip()
        if base not in seen:
            unique_data[base] = v
            seen.add(base)

    print(f"\n  OHLCV loaded for {len(unique_data)} tickers ({errors} batch errors)")
    return unique_data if unique_data else None


# ============================================================
# ATPR BREAKOUT SIGNAL GENERATION
# ============================================================
def generate_breakout_signals(ohlcv_df):
    """
    Generate ATPR-style breakout signals for a single ticker.
    Returns dict of signal values and metadata.
    """
    close = ohlcv_df['close']
    high = ohlcv_df['high']
    low = ohlcv_df['low']
    volume = ohlcv_df['volume']
    n = len(close)

    if n < 200:
        return None

    signals = {}

    # --- 1. Golden Cross / Death Cross ---
    sma50 = close.rolling(SMA_50).mean()
    sma200 = close.rolling(SMA_200).mean()

    sma50_now = sma50.iloc[-1]
    sma200_now = sma200.iloc[-1]

    if not (np.isnan(sma50_now) or np.isnan(sma200_now)):
        signals['golden_cross'] = bool(sma50_now > sma200_now)
        signals['ma_spread_pct'] = round((sma50_now - sma200_now) / sma200_now * 100, 2)

        # Recent crossover (within 10 bars)
        recent_golden = False
        recent_death = False
        for j in range(1, min(11, n)):
            p50 = sma50.iloc[-j-1]
            p200 = sma200.iloc[-j-1]
            if not (np.isnan(p50) or np.isnan(p200)):
                if p50 <= p200 and sma50_now > sma200_now:
                    recent_golden = True
                    break
                elif p50 >= p200 and sma50_now < sma200_now:
                    recent_death = True
                    break
        signals['recent_golden_cross'] = recent_golden
        signals['recent_death_cross'] = recent_death
    else:
        signals['golden_cross'] = False
        signals['ma_spread_pct'] = 0
        signals['recent_golden_cross'] = False
        signals['recent_death_cross'] = False

    # --- 2. Donchian Channel Breakout (close-on-close) ---
    donchian_high = close.rolling(CHANNEL_PERIOD).max()
    current_price = close.iloc[-1]
    prev_donchian = donchian_high.iloc[-2]

    signals['channel_breakout'] = bool(current_price > prev_donchian)

    # 52W high proximity
    high_252 = high.iloc[-252:].max() if n >= 252 else high.max()
    signals['pct_from_52w_high'] = round((current_price - high_252) / high_252 * 100, 2)
    signals['near_52w_high'] = bool(signals['pct_from_52w_high'] > -3)
    signals['new_52w_high'] = bool(current_price >= high_252 * 0.995)

    # --- 3. Volume Confirmation ---
    vol_ma = volume.rolling(VOLUME_MA).mean()
    vol_ratio = volume.iloc[-1] / vol_ma.iloc[-1] if vol_ma.iloc[-1] > 0 else 0
    price_up = close.iloc[-1] > close.iloc[-2]

    # 5-day average volume vs 20d avg (more stable than single-day spike)
    vol_5d = volume.iloc[-5:].mean()
    vol_ratio_5d = vol_5d / vol_ma.iloc[-6] if vol_ma.iloc[-6] > 0 else 0

    signals['volume_spike'] = bool(vol_ratio >= VOLUME_SPIKE_MULT)
    signals['vol_elevated'] = bool(vol_ratio_5d >= 1.2)  # 5d avg is 20%+ above normal
    signals['bullish_volume'] = bool(
        (vol_ratio >= VOLUME_SPIKE_MULT and price_up) or
        (vol_ratio_5d >= 1.3 and price_up)  # sustained elevated volume counts too
    )
    signals['vol_ratio'] = round(vol_ratio, 2)

    # 5-day volume trend
    recent_vol = volume.iloc[-5:].mean()
    prior_vol = volume.iloc[-25:-5].mean()
    signals['vol_accel_pct'] = round((recent_vol / prior_vol - 1) * 100, 1) if prior_vol > 0 else 0

    # --- 4. ADX Trend Strength ---
    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(ADX_PERIOD).mean()

    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    plus_dm[plus_dm < minus_dm] = 0
    minus_dm[minus_dm < plus_dm] = 0

    plus_di = 100 * (plus_dm.rolling(ADX_PERIOD).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(ADX_PERIOD).mean() / atr)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(ADX_PERIOD).mean()

    adx_val = adx.iloc[-1]
    signals['adx'] = round(adx_val, 1) if not np.isnan(adx_val) else 0
    signals['strong_trend'] = bool(not np.isnan(adx_val) and adx_val > MIN_ADX_TREND)
    signals['bullish_di'] = bool(plus_di.iloc[-1] > minus_di.iloc[-1])

    # ADX rising
    adx_rising = True
    for j in range(3):
        if np.isnan(adx.iloc[-1-j]) or np.isnan(adx.iloc[-2-j]):
            adx_rising = False
            break
        if adx.iloc[-1-j] <= adx.iloc[-2-j]:
            adx_rising = False
            break
    signals['adx_rising'] = adx_rising

    # --- 5. EMA Trend ---
    ema10 = close.ewm(span=10, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    signals['ema_trend_up'] = bool(ema10.iloc[-1] > ema50.iloc[-1])

    # --- 6. Momentum Acceleration ---
    mom_5d = (close.iloc[-1] / close.iloc[-6] - 1) * 100 if n > 6 else 0
    mom_21d = (close.iloc[-1] / close.iloc[-22] - 1) * 100 if n > 22 else 0
    mom_63d = (close.iloc[-1] / close.iloc[-64] - 1) * 100 if n > 64 else 0

    signals['mom_5d'] = round(mom_5d, 2)
    signals['mom_21d'] = round(mom_21d, 2)
    signals['mom_63d'] = round(mom_63d, 2)
    signals['mom_accelerating'] = bool(mom_21d > 0 and mom_63d > 0 and mom_21d > mom_63d / 3)

    # --- 7. Exhaustion Detection ---
    signals['exhaustion_far_from_high'] = bool(signals['pct_from_52w_high'] < -15)
    signals['exhaustion_short_reversal'] = bool(mom_63d > 20 and mom_5d < -3)
    signals['exhaustion_death_cross'] = signals['recent_death_cross']
    signals['n_exhaustion_flags'] = sum([
        signals['exhaustion_far_from_high'],
        signals['exhaustion_short_reversal'],
        signals['exhaustion_death_cross'],
    ])

    # --- COMPOSITE BREAKOUT SCORE (0-5) ---
    brk_score = sum([
        signals['golden_cross'],
        signals['channel_breakout'] or signals['near_52w_high'],
        signals['bullish_volume'],
        signals['strong_trend'] and signals['bullish_di'],
        signals['ema_trend_up'] and signals['mom_accelerating'],
    ])
    signals['brk_score'] = brk_score

    # --- BREAKOUT CLASSIFICATION ---
    if brk_score >= 4 and signals['volume_spike']:
        signals['brk_signal'] = 'CONFIRMED_BREAKOUT'
    elif brk_score >= 3:
        signals['brk_signal'] = 'STRONG_SETUP'
    elif brk_score >= 2:
        signals['brk_signal'] = 'SETUP'
    elif signals['golden_cross'] or signals['channel_breakout']:
        signals['brk_signal'] = 'EARLY'
    else:
        signals['brk_signal'] = ''

    return signals


# ============================================================
# PARSING HELPERS
# ============================================================
def parse_pct(val):
    if pd.isna(val): return np.nan
    s = str(val).replace('%', '').replace('+', '').replace(',', '').strip()
    try: return float(s)
    except: return np.nan

def parse_num(val):
    if pd.isna(val): return np.nan
    s = str(val).replace(',', '').strip()
    try: return float(s)
    except: return np.nan


# ============================================================
# THEME CLASSIFIER
# ============================================================
def classify_theme(row, gics_cols):
    name = str(row['Name']).upper()
    na = row.get('NAmer', np.nan)
    rules = [
        (['URANIUM', 'NUCLEAR'], '🔋 Uranium/Nuclear'),
        (['SILVER MINER', 'SILVER AND METAL'], '🥈 Silver Miners'),
        (['GOLD MINER', 'GOLD AND', 'PRECIOUS'], '🥇 Gold Miners'),
        (['COPPER'], '🔧 Copper'),
        (['DEFENSE', 'DEFENCE', 'AEROSPACE'], '🛡️ Defense'),
        (['KOREA', 'SOUTH KOREA'], '🇰🇷 Korea'),
        (['BRAZIL'], '🇧🇷 Brazil'),
        (['CHILE', 'PERU'], '🌎 Andean'),
        (['LATIN'], '🌎 LatAm'),
        (['LITHIUM', 'BATTERY', 'CRITICAL MATERIAL'], '⚡ Lithium/Battery'),
        (['ROBOT', 'HUMANOID'], '🤖 Robotics'),
        (['BITCOIN', 'CRYPTO', 'BLOCKCHAIN', 'DIGITAL ASSET'], '₿ Crypto'),
        (['CYBER'], '🔒 Cybersecurity'),
        (['SEMICON', 'CHIP'], '💾 Semis'),
        (['BIOTECH', 'GENOMIC'], '🧬 Biotech'),
        (['SOLAR', 'WIND', 'CLEAN ENERGY'], '🌱 Clean Energy'),
        (['INDIA'], '🇮🇳 India'),
        (['CHINA', 'HONG KONG'], '🇨🇳 China'),
        (['JAPAN'], '🇯🇵 Japan'),
        (['EUROPE', 'EURO STOXX'], '🇪🇺 Europe'),
        (['PIPELINE', 'MLP'], '🛢️ Pipelines/MLP'),
        (['EMERG', 'DEVELOPING'], '🌍 EM Broad'),
        (['HOMEBUILDER', 'HOME BUILD'], '🏠 Homebuilders'),
    ]
    for keywords, theme in rules:
        if any(k in name for k in keywords):
            return theme
    gics = {}
    for g in gics_cols:
        v = row.get(g, np.nan)
        if pd.notna(v) and v > 0:
            gics[g.replace('GICS ', '')] = v
    if gics:
        top = max(gics, key=gics.get)
        if gics[top] > 60:
            m = {'Tech': '💻 Technology', 'Fin': '🏦 Financials',
                 'Health Care': '🏥 Healthcare', 'Energy': '⛽ Energy',
                 'Ind': '🏭 Industrials', 'Materials': '🪨 Materials',
                 'Cons Disc': '🛍️ Consumer Disc', 'Cons Staples': '🛒 Consumer Staples',
                 'Utils': '⚡ Utilities', 'Comm': '📡 Communications',
                 'Real Estate': '🏠 Real Estate'}
            return m.get(top, f'📊 {top}')
    if pd.notna(na):
        if na > 90: return '🇺🇸 US Broad'
        elif na > 60: return '🌐 Global'
        elif na < 10: return '🌍 International'
        elif na < 30: return '🌍 EM/International'
    return '📊 Other'


# ============================================================
# MAIN SCREENER
# ============================================================
def run_screener(filepath=None, use_bbg=True, output_path=None):
    if filepath is None:
        filepath = DEFAULT_PATH

    print(f"{'='*100}")
    print(f"ETF MOMENTUM, FLOW & BREAKOUT SCREENER v2")
    print(f"{'='*100}")
    print(f"Loading: {filepath}")

    df = pd.read_excel(filepath, engine='openpyxl')
    df = df[df['Ticker'].notna() & (df['Name'] != 'Median')].copy().reset_index(drop=True)
    print(f"  Raw: {len(df)} ETFs")

    # Parse
    pct_cols = ['Expense Ratio', 'YTD Return', '12M Yield', '1 Yr NAV Trk Error',
                'MTD Return', '1Y Return', 'N.Amer.',
                'GICS Cons Disc', 'GICS Cons Staples', 'GICS Energy', 'GICS Fin',
                'GICS Health Care', 'GICS Ind', 'GICS Tech', 'GICS Materials',
                'GICS Comm', 'GICS Utils', 'GICS Real Estate']
    for c in pct_cols:
        if c in df.columns: df[c] = df[c].apply(parse_pct)
    for c in ['Fund Assets (AUM) (M USD)', '30D Avg Volume', 'Holdings']:
        if c in df.columns: df[c] = df[c].apply(parse_num)
    if '1Y Sharpe Ratio NAV' in df.columns:
        df['1Y Sharpe Ratio NAV'] = df['1Y Sharpe Ratio NAV'].apply(parse_num)

    df.rename(columns={
        'Fund Assets (AUM) (M USD)': 'AUM', '30D Avg Volume': 'AvgVol',
        'Expense Ratio': 'ER', 'YTD Return': 'YTD', '12M Yield': 'Yield',
        'YTD Flow': 'YTD_Flow', '1M Flow': 'M1_Flow', '1W Flow': 'W1_Flow',
        '3M Flow': 'M3_Flow', '1 Yr NAV Trk Error': 'TrkErr', 'MTD Return': 'MTD',
        '1Y Return': 'Y1_Ret', '1Y Sharpe Ratio NAV': 'Sharpe', 'N.Amer.': 'NAmer',
        'Inception Date': 'Inception',
    }, inplace=True)

    # Filter
    if 'Fund Type' in df.columns: df = df[df['Fund Type'] == 'ETF']
    df = df[df['AUM'] >= MIN_AUM]
    df = df[df['AvgVol'] >= MIN_VOLUME]
    df = df[df['YTD'].notna() & df['MTD'].notna()]
    if 'Inception' in df.columns:
        df['Inception_dt'] = pd.to_datetime(df['Inception'], format='%m/%d/%y', errors='coerce')
        cutoff = pd.Timestamp.now() - pd.DateOffset(months=MIN_AGE_MONTHS)
        df = df[(df['Inception_dt'].isna()) | (df['Inception_dt'] < cutoff)]
    print(f"  Filtered: {len(df)} tradeable ETFs")

    # ============================================================
    # BLOOMBERG PULLS
    # ============================================================
    tickers_bbg = [t.strip() + ' Equity' if 'Equity' not in str(t) else t
                   for t in df['Ticker'].tolist()]

    # 1. Snapshot prices (fast — same as before)
    if use_bbg:
        bbg_prices = pull_bbg_prices(tickers_bbg)
        if bbg_prices is not None:
            df['_mk'] = df['Ticker'].str.strip()
            bbg_prices['_mk'] = bbg_prices['Ticker'].str.strip()
            df = df.merge(bbg_prices[['_mk', 'Price', 'High_52W', 'Low_52W',
                                      'Pct_From_High', 'Pct_From_Low']],
                          on='_mk', how='left')
            df.drop(columns=['_mk'], inplace=True)
            print(f"  Merged prices: {df['Price'].notna().sum()} ETFs")

    # ============================================================
    # PHASE 1: MOMENTUM + FLOW SCORING (fast, no OHLCV needed)
    # ============================================================
    print(f"\n  Phase 1: Momentum + Flow scoring...")

    # Derived metrics
    df['M1_Flow_Pct'] = (df['M1_Flow'] / df['AUM']) * 100
    df['W1_Flow_Pct'] = (df['W1_Flow'] / df['AUM']) * 100
    df['M3_Flow_Pct'] = (df['M3_Flow'] / df['AUM']) * 100
    df['YTD_Flow_Pct'] = (df['YTD_Flow'] / df['AUM']) * 100
    df['Flow_Accel'] = np.where(df['M1_Flow'].abs() > 0.1,
                                (df['W1_Flow'] * 4) / df['M1_Flow'], np.nan)
    df['Implied_Vol'] = np.where(
        (df['Sharpe'].notna()) & (df['Sharpe'].abs() > 0.05),
        (df['Y1_Ret'] - RFR) / df['Sharpe'], np.nan)
    df['Implied_Vol'] = pd.to_numeric(df['Implied_Vol'], errors='coerce').clip(1, 150)

    # Momentum Score
    df['mom_mtd_r'] = df['MTD'].rank(pct=True) * 100
    df['mom_ytd_r'] = df['YTD'].rank(pct=True) * 100
    df['mom_1y_r'] = df['Y1_Ret'].rank(pct=True) * 100
    mf = max(1, datetime.now().month + (datetime.now().day / 30))
    df['ytd_ann'] = df['YTD'] * (12 / mf)
    df['mom_accel_r'] = (df['ytd_ann'] - df['Y1_Ret']).rank(pct=True) * 100
    df['MOM_SCORE'] = (df['mom_mtd_r'] * 0.15 + df['mom_ytd_r'] * 0.35 +
                       df['mom_1y_r'] * 0.25 + df['mom_accel_r'] * 0.25)

    # Flow Score
    df['flow_w1_r'] = df['W1_Flow_Pct'].rank(pct=True) * 100
    df['flow_m1_r'] = df['M1_Flow_Pct'].rank(pct=True) * 100
    df['flow_m3_r'] = df['M3_Flow_Pct'].rank(pct=True) * 100
    df['flow_ytd_r'] = df['YTD_Flow_Pct'].rank(pct=True) * 100
    df['flow_accel_r'] = df['Flow_Accel'].rank(pct=True) * 100
    df['FLOW_SCORE'] = (df['flow_w1_r'] * 0.25 + df['flow_m1_r'] * 0.25 +
                        df['flow_m3_r'] * 0.20 + df['flow_ytd_r'] * 0.15 +
                        df['flow_accel_r'].fillna(50) * 0.15)

    # Quality Score
    df['sharpe_r'] = df['Sharpe'].rank(pct=True) * 100
    df['trkerr_r'] = (1 - df['TrkErr'].rank(pct=True)) * 100
    df['cost_r'] = (1 - df['ER'].rank(pct=True)) * 100
    df['liq_r'] = np.log10(df['AvgVol'].clip(lower=1)).rank(pct=True) * 100
    df['QUALITY_SCORE'] = (df['sharpe_r'].fillna(50) * 0.35 + df['trkerr_r'].fillna(50) * 0.20 +
                           df['liq_r'] * 0.25 + df['cost_r'].fillna(50) * 0.20)

    # Size Score
    df['SIZE_SCORE'] = np.log10(df['AUM'].clip(lower=1)).rank(pct=True) * 100

    # Phase 1 composite (without breakout — used to select OHLCV candidates)
    df['PHASE1_SCORE'] = (df['MOM_SCORE'] * 0.40 + df['FLOW_SCORE'] * 0.30 +
                          df['QUALITY_SCORE'] * 0.15 + df['SIZE_SCORE'] * 0.15)

    # Select candidates for OHLCV pull: top by composite + top by short-term momentum
    # This catches early breakouts that haven't built enough trailing return for high MOM_SCORE
    top_composite = set(df.nlargest(OHLCV_TOP_N, 'PHASE1_SCORE')['Ticker'].tolist())
    top_mtd = set(df.nlargest(50, 'MTD')['Ticker'].tolist())  # hot recent movers
    top_pct_from_high = set(df.nlargest(50, 'Pct_From_High')['Ticker'].tolist()) if 'Pct_From_High' in df.columns else set()
    phase1_top = list(top_composite | top_mtd | top_pct_from_high)
    print(f"  Phase 1 complete. {len(phase1_top)} candidates for OHLCV ({OHLCV_TOP_N} composite + "
          f"{len(top_mtd)} MTD momentum + {len(top_pct_from_high)} near-high).")

    # ============================================================
    # PHASE 2: OHLCV PULL (only for top candidates)
    # ============================================================
    ohlcv_data = None
    if use_bbg:
        ohlcv_tickers = [t.strip() + ' Equity' if 'Equity' not in str(t) else t
                         for t in phase1_top]
        print(f"\n  Phase 2: Pulling OHLCV for top {len(ohlcv_tickers)} candidates...")
        ohlcv_data = pull_bbg_ohlcv(ohlcv_tickers)

    # ============================================================
    # PHASE 3: GENERATE BREAKOUT SIGNALS
    # ============================================================
    breakout_results = {}
    if ohlcv_data:
        print(f"\n  Phase 3: Generating ATPR breakout signals...")
        for ticker_clean, ohlcv_df in ohlcv_data.items():
            try:
                sigs = generate_breakout_signals(ohlcv_df)
                if sigs:
                    breakout_results[ticker_clean] = sigs
            except Exception as e:
                pass
        print(f"  Breakout signals generated for {len(breakout_results)} tickers")
    else:
        print(f"\n  ⚠ No OHLCV data — breakout signals will be empty.")
        print(f"    Make sure Bloomberg Terminal is running and xbbg is installed.")

    # Merge breakout signals into main df
    if breakout_results:
        brk_rows = []
        for ticker, sigs in breakout_results.items():
            brk_rows.append({
                '_mk': ticker,
                'BRK_Score': sigs['brk_score'],
                'BRK_Signal': sigs['brk_signal'],
                'Golden_Cross': sigs['golden_cross'],
                'Channel_Break': sigs['channel_breakout'],
                'Near_52W_High': sigs['near_52w_high'],
                'Vol_Spike': sigs['bullish_volume'],
                'Strong_Trend': sigs['strong_trend'] and sigs['bullish_di'],
                'EMA_Trend': sigs['ema_trend_up'],
                'ADX': sigs['adx'],
                'ADX_Rising': sigs['adx_rising'],
                'Vol_Ratio': sigs['vol_ratio'],
                'MA_Spread': sigs['ma_spread_pct'],
                'Mom_5d': sigs['mom_5d'],
                'Mom_21d': sigs['mom_21d'],
                'Mom_63d': sigs['mom_63d'],
                'N_Exhaustion': sigs['n_exhaustion_flags'],
                'Exhaustion_FarHigh': sigs['exhaustion_far_from_high'],
                'Exhaustion_Reversal': sigs['exhaustion_short_reversal'],
            })

        brk_df = pd.DataFrame(brk_rows)

        # Flexible merge: try both "TICKER" and "TICKER US" formats
        df['_mk'] = df['Ticker'].str.replace(' US', '', regex=False).str.strip()
        brk_df['_mk'] = brk_df['_mk'].str.replace(' US', '', regex=False).str.strip()
        df = df.merge(brk_df, on='_mk', how='left')
        df.drop(columns=['_mk'], inplace=True)

        n_matched = df['BRK_Score'].notna().sum()
        print(f"  Merged breakout signals: {n_matched} ETFs matched")

        if n_matched == 0:
            print(f"  ⚠ MERGE FAILED — ticker format mismatch!")
            print(f"    Screener tickers sample: {df['Ticker'].head(3).tolist()}")
            print(f"    Breakout tickers sample: {list(breakout_results.keys())[:3]}")

        # Fill NaN for ETFs without OHLCV data
        for c in ['BRK_Score', 'N_Exhaustion']:
            if c in df.columns:
                df[c] = df[c].fillna(0)
        if 'BRK_Signal' in df.columns:
            df['BRK_Signal'] = df['BRK_Signal'].fillna('')
        for c in ['Golden_Cross', 'Channel_Break', 'Near_52W_High', 'Vol_Spike',
                   'Strong_Trend', 'EMA_Trend', 'ADX_Rising',
                   'Exhaustion_FarHigh', 'Exhaustion_Reversal']:
            if c in df.columns:
                df[c] = df[c].fillna(False)
    else:
        # No OHLCV data — set defaults
        df['BRK_Score'] = 0
        df['BRK_Signal'] = ''
        df['N_Exhaustion'] = 0
        for c in ['Golden_Cross', 'Channel_Break', 'Near_52W_High', 'Vol_Spike',
                   'Strong_Trend', 'EMA_Trend', 'ADX_Rising',
                   'Exhaustion_FarHigh', 'Exhaustion_Reversal']:
            df[c] = False

    # ============================================================
    # FINAL COMPOSITE SCORING (with breakout layer)
    # ============================================================

    # Theme classification
    gics = [c for c in df.columns if c.startswith('GICS')]
    df['Theme'] = df.apply(lambda r: classify_theme(r, gics), axis=1)

    # Breakout Score (rank-normalized)
    df['BRK_SCORE'] = df['BRK_Score'].rank(pct=True) * 100

    # COMPOSITE (now includes breakout weight)
    df['COMPOSITE'] = (df['MOM_SCORE'] * W_MOMENTUM +
                       df['FLOW_SCORE'] * W_FLOW +
                       df['BRK_SCORE'] * W_BREAKOUT +
                       df['QUALITY_SCORE'] * W_QUALITY +
                       df['SIZE_SCORE'] * W_SIZE)

    # Exhaustion penalty: reduce composite for flagged ETFs
    df['COMPOSITE'] = np.where(
        df['N_Exhaustion'] >= 2,
        df['COMPOSITE'] * 0.90,  # 10% penalty for 2+ exhaustion flags
        np.where(df['N_Exhaustion'] == 1,
                 df['COMPOSITE'] * 0.95,  # 5% penalty for 1 flag
                 df['COMPOSITE']))

    # ============================================================
    # SIGNAL CLASSIFICATION (upgraded with breakout + exhaustion)
    # ============================================================
    def classify(r):
        c = r['COMPOSITE']
        ytd = r['YTD']
        mtd = r['MTD']
        m1f = r['M1_Flow_Pct']
        w1f = r['W1_Flow_Pct']
        sh = r.get('Sharpe', np.nan)
        brk = r.get('BRK_Signal', '')
        brk_s = r.get('BRK_Score', 0)
        n_ex = r.get('N_Exhaustion', 0)

        # Exhaustion override — flag momentum traps
        if n_ex >= 2 and ytd > 15 and m1f > 0:
            return '⛔ EXHAUSTION'

        # ATPR Breakout signals
        if brk == 'CONFIRMED_BREAKOUT' and c > 60:
            return '🚀 BREAKOUT'
        if brk in ['STRONG_SETUP', 'SETUP'] and c > 55:
            return '📊 PATTERN SETUP'

        # Original signals (adjusted thresholds)
        if c > STRONG_BUY_COMPOSITE and ytd > STRONG_BUY_YTD and m1f > 0:
            return '🔥 STRONG BUY'
        if c > BUY_COMPOSITE and ytd > BUY_YTD and m1f > -1:
            return '✅ BUY'
        if c > MOMENTUM_COMPOSITE and ytd > 5:
            return '👀 MOMENTUM'
        if w1f > FLOW_BREAKOUT_W1_PCT and mtd > 0 and c > 55:
            return '💰 FLOW BREAKOUT'
        if ytd < 0 and m1f > 2 and w1f > 0:
            return '🔄 CONTRARIAN'
        if ytd > 15 and m1f < -2:
            return '⚠️ DISTRIBUTION'
        if pd.notna(sh) and sh > 1.5 and ytd > 3:
            return '📐 HIGH SHARPE'
        return ''

    df['Signal'] = df.apply(classify, axis=1)

    # ============================================================
    # PRINT RESULTS
    # ============================================================
    print(f"\n{'='*120}")
    print(f"RESULTS — {len(df)} ETFs")
    print(f"{'='*120}")
    has_px = 'Price' in df.columns and df['Price'].notna().any()
    has_brk = 'BRK_Score' in df.columns

    for sig in ['🔥 STRONG BUY', '🚀 BREAKOUT', '✅ BUY', '📊 PATTERN SETUP',
                '💰 FLOW BREAKOUT', '👀 MOMENTUM',
                '🔄 CONTRARIAN', '⛔ EXHAUSTION', '⚠️ DISTRIBUTION', '📐 HIGH SHARPE']:
        sub = df[df['Signal'] == sig].sort_values('COMPOSITE', ascending=False)
        if len(sub) == 0: continue
        print(f"\n{sig} ({len(sub)})")
        print("-" * 120)
        for _, r in sub.head(20 if sig in ['🔥 STRONG BUY', '✅ BUY', '🚀 BREAKOUT'] else 12).iterrows():
            t = str(r['Ticker']).replace(' US', '')
            px = f"  ${r['Price']:.2f}" if has_px and pd.notna(r.get('Price')) else ""
            hi = f"  {r['Pct_From_High']:+.1f}%frHi" if has_px and pd.notna(r.get('Pct_From_High')) else ""
            brk = f"  Brk:{int(r['BRK_Score'])}" if has_brk else ""
            gc = " GC✓" if r.get('Golden_Cross', False) else ""
            ch = " Ch✓" if r.get('Channel_Break', False) else ""
            vs = " Vol✓" if r.get('Vol_Spike', False) else ""
            ex = f"  ⛔x{int(r['N_Exhaustion'])}" if r.get('N_Exhaustion', 0) > 0 else ""

            print(f"  {t:>10s}  C:{r['COMPOSITE']:5.1f}  "
                  f"MTD:{r['MTD']:+5.1f}%  YTD:{r['YTD']:+6.1f}%  1Y:{r['Y1_Ret']:+6.1f}%  "
                  f"W1F:{r['W1_Flow_Pct']:+5.1f}%  M1F:{r['M1_Flow_Pct']:+5.1f}%  "
                  f"Sh:{r['Sharpe']:+5.2f}{brk}{gc}{ch}{vs}{px}{hi}{ex}  {r['Theme'][:22]}")

    print(f"\n{'='*120}")
    print("SIGNAL SUMMARY:")
    for sig, cnt in df['Signal'].value_counts().items():
        if sig: print(f"  {sig}: {cnt}")

    # Breakout stats
    if has_brk:
        n_gc = df['Golden_Cross'].sum()
        n_ch = df['Channel_Break'].sum()
        n_vs = df['Vol_Spike'].sum()
        n_ex = (df['N_Exhaustion'] >= 2).sum()
        print(f"\nATRP BREAKOUT STATS:")
        print(f"  Golden Cross active: {n_gc}")
        print(f"  Channel breakout (new 20d high): {n_ch}")
        print(f"  Volume spike (>{VOLUME_SPIKE_MULT}x avg): {n_vs}")
        print(f"  Exhaustion flagged (2+ flags): {n_ex}")

    # ============================================================
    # SAVE
    # ============================================================
    ts = datetime.now().strftime('%Y%m%d_%H%M')

    # Core output columns
    out_cols = ['Ticker', 'Name', 'Signal']
    if 'Price' in df.columns:
        out_cols += ['Price', 'Pct_From_High', 'Pct_From_Low']
    out_cols += ['COMPOSITE', 'MOM_SCORE', 'FLOW_SCORE', 'BRK_SCORE',
                 'QUALITY_SCORE', 'SIZE_SCORE']
    # Breakout detail columns
    if has_brk:
        out_cols += ['BRK_Score', 'BRK_Signal', 'Golden_Cross', 'Channel_Break',
                     'Near_52W_High', 'Vol_Spike', 'Strong_Trend', 'EMA_Trend',
                     'ADX', 'ADX_Rising', 'Vol_Ratio', 'MA_Spread',
                     'N_Exhaustion', 'Exhaustion_FarHigh', 'Exhaustion_Reversal']
    out_cols += ['MTD', 'YTD', 'Y1_Ret', 'Sharpe', 'Implied_Vol',
                 'W1_Flow_Pct', 'M1_Flow_Pct', 'M3_Flow_Pct', 'YTD_Flow_Pct',
                 'M1_Flow', 'W1_Flow', 'M3_Flow',
                 'AUM', 'AvgVol', 'ER', 'Yield', 'TrkErr', 'Theme']

    out = df[[c for c in out_cols if c in df.columns]].sort_values('COMPOSITE', ascending=False)

    # Save to both locations
    save_paths = []

    # Primary: your ETF screener folder
    os.makedirs(SAVE_DIR, exist_ok=True)
    primary_path = os.path.join(SAVE_DIR, f'ETF_Screener_{ts}.xlsx')
    save_paths.append(primary_path)

    # Secondary: same dir as input (fallback)
    if output_path:
        save_paths.append(output_path)
    else:
        save_paths.append(os.path.join(OUTPUT_DIR, f'ETF_Screener_{ts}.xlsx'))

    for sp in save_paths:
        try:
            out.to_excel(sp, index=False, sheet_name='Screener')
            print(f"\n✅ Saved: {sp}")
        except Exception as e:
            print(f"\n❌ Failed to save to {sp}: {e}")

    return df


# ============================================================
# ENTRY POINT
# ============================================================
if __name__ == '__main__':
    fp = None
    bbg = True
    for arg in sys.argv[1:]:
        if arg == '--no-bbg': bbg = False
        elif not arg.startswith('-'): fp = arg
    run_screener(filepath=fp, use_bbg=bbg)