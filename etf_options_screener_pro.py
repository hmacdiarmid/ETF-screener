"""
PROFESSIONAL ETF OPTIONS SCREENER
==================================

Strategy: Find CHEAP options to BUY with:
  - High probability of success (momentum + technical alignment)
  - Attractive risk/reward (proper expected value)
  - Excellent liquidity (tight spreads, volume)
  - Low implied volatility (IV rank < 50)

REQUIREMENTS:
    pip install pandas numpy xbbg scipy

OUTPUT FILES:
    1. etf_momentum_analysis.html     - Full ETF ranking with technicals
    2. etf_options_buy_candidates.html - Top options to buy, sorted by quality score
    3. etf_options_dashboard.html      - Executive summary with key metrics
"""

import os
import math
import webbrowser
from datetime import datetime, timedelta
from typing import Tuple, Dict, List

import numpy as np
import pandas as pd
from scipy.stats import norm
from xbbg import blp


# =============================================================================
# CONFIGURATION
# =============================================================================

# Universe: Liquid, optionable ETFs
ETF_UNIVERSE = [
    # Broad indices (most liquid)
    'SPY US Equity', 'QQQ US Equity', 'IWM US Equity', 'DIA US Equity',
    
    # Sector ETFs
    'XLK US Equity',  # Technology
    'XLF US Equity',  # Financials
    'XLE US Equity',  # Energy
    'XLY US Equity',  # Consumer Discretionary
    'XLV US Equity',  # Healthcare
    'XLI US Equity',  # Industrials
    'XLB US Equity',  # Materials
    'XLP US Equity',  # Consumer Staples
    'XLU US Equity',  # Utilities
    'XLRE US Equity', # Real Estate
    
    # High beta / niche
    'XOP US Equity',  # Oil & Gas Exploration
    'XME US Equity',  # Metals & Mining
    'SMH US Equity',  # Semiconductors
    'XRT US Equity',  # Retail
    'XHB US Equity',  # Homebuilders
    'ITB US Equity',  # Home Construction
    
    # Fixed income
    'TLT US Equity',  # 20+ Year Treasury
    'IEF US Equity',  # 7-10 Year Treasury
    'HYG US Equity',  # High Yield Corp
    'JNK US Equity',  # High Yield Junk
    'LQD US Equity',  # Investment Grade Corp
    'TIP US Equity',  # TIPS
    
    # Commodities
    'GLD US Equity',  # Gold
    'SLV US Equity',  # Silver
    'GDX US Equity',  # Gold Miners
    'USO US Equity',  # Oil
    'DBC US Equity',  # Commodities Broad
    'UNG US Equity',  # Natural Gas
    
    # FX
    'UUP US Equity',  # Dollar Bull
    'FXE US Equity',  # Euro
    
    # International
    'EEM US Equity',  # Emerging Markets
    'FXI US Equity',  # China Large Cap
    'EFA US Equity',  # EAFE
    'EWJ US Equity',  # Japan
    'EWZ US Equity',  # Brazil
    
    # Volatility (use cautiously)
    'VIXY US Equity', # VIX Short-Term
    'SVXY US Equity', # Short VIX
]

# Historical data lookback
HISTORY_DAYS = 400        # Calendar days for price history

# Momentum windows
MOMENTUM_SHORT = 21       # 1 month
MOMENTUM_MED   = 63       # 3 months
MOMENTUM_LONG  = 126      # 6 months
VOL_WINDOW     = 63       # Volatility calculation window

# IV Analysis
IV_HISTORY_DAYS = 252     # 1 year of IV data for percentile calc

# Options filtering criteria
MIN_DTE = 45              # Minimum days to expiry
MAX_DTE = 180             # Maximum days to expiry (prefer 60-120)
OPTIMAL_DTE_MIN = 60      # Sweet spot for theta decay
OPTIMAL_DTE_MAX = 120

# Liquidity requirements (CRITICAL for buying options)
MIN_VOLUME = 100          # Minimum daily volume
MIN_OPEN_INT = 500        # Minimum open interest
MAX_BID_ASK_SPREAD_PCT = 0.15  # Max 15% spread (tighter is better)
IDEAL_BID_ASK_SPREAD_PCT = 0.05  # Ideal < 5%

# Options selection criteria
TARGET_DELTA_MIN = 0.25   # Minimum delta (too far OTM = lottery ticket)
TARGET_DELTA_MAX = 0.45   # Maximum delta (not ITM)
IDEAL_DELTA = 0.35        # Sweet spot for directional plays

# IV criteria (for BUYING options)
MAX_IV_RANK = 50          # Only buy when IV is in bottom 50th percentile
IDEAL_IV_RANK = 30        # Best buys < 30th percentile
MAX_IV_VS_HV = 1.3        # IV shouldn't be > 1.3x historical vol

# Position sizing (% of account)
MAX_SINGLE_POSITION_PCT = 0.03    # 3% max per trade
MAX_TOTAL_DELTA_EXPOSURE = 0.25   # 25% total delta exposure

# Risk-free rate
R_RATE = 0.045  # Current ~4.5% (update as needed)

# Output
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))


# =============================================================================
# BLOOMBERG DATA FETCHING
# =============================================================================

def fetch_price_history(tickers: List[str], start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch daily PX_LAST for tickers."""
    print(f"\n{'='*70}")
    print(f"Fetching price history: {start_date} to {end_date}")
    print(f"{'='*70}")
    
    df = blp.bdh(
        tickers=tickers,
        flds='PX_LAST',
        start_date=start_date,
        end_date=end_date,
        Per='D'
    )
    
    # Handle MultiIndex
    if isinstance(df.columns, pd.MultiIndex):
        if 'PX_LAST' in df.columns.get_level_values(1):
            df = df.xs('PX_LAST', axis=1, level=1)
        else:
            df = df.xs('PX_LAST', axis=1, level=0)
    
    df = df.sort_index().ffill()
    print(f"✓ Retrieved {len(df)} days × {len(df.columns)} tickers")
    return df


def fetch_iv_history(tickers: List[str], start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch ATM implied vol history for IV rank calculation."""
    print(f"\n{'='*70}")
    print(f"Fetching IV history for percentile calculations...")
    print(f"{'='*70}")
    
    # Try multiple IV fields in order of preference
    iv_fields = [
        'IVOL_30D_CALL_MID',  # 30-day ATM call IV
        'IVOL_MID',           # General IV mid
        'IMPLIED_VOLATILITY', # Alternative field name
    ]
    
    for field in iv_fields:
        try:
            print(f"  Trying field: {field}")
            df = blp.bdh(
                tickers=tickers,
                flds=field,
                start_date=start_date,
                end_date=end_date,
                Per='D'
            )
            
            if df is not None and not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    if field in df.columns.get_level_values(1):
                        df = df.xs(field, axis=1, level=1)
                    elif field in df.columns.get_level_values(0):
                        df = df.xs(field, axis=1, level=0)
                
                df = df.sort_index().ffill()
                
                if len(df) > 0:
                    print(f"✓ Retrieved IV history using {field}: {len(df)} days")
                    return df
                    
        except Exception as e:
            print(f"  ✗ {field} failed: {e}")
            continue
    
    print(f"⚠ Could not fetch IV history with any field")
    print("  Will use simplified IV rank calculation (assumes current IV = 50th percentile)")
    return pd.DataFrame()


def fetch_current_vix() -> float:
    """Get current VIX level for market regime."""
    try:
        vix_data = blp.bdp('VIX Index', 'PX_LAST')
        # Handle different xbbg return formats
        if isinstance(vix_data, pd.DataFrame):
            if 'PX_LAST' in vix_data.columns:
                vix = float(vix_data['PX_LAST'].iloc[0])
            elif len(vix_data.columns) > 0:
                vix = float(vix_data.iloc[0, 0])
            else:
                raise ValueError("Cannot parse VIX data")
        else:
            vix = float(vix_data)
        
        print(f"\n📊 Current VIX: {vix:.2f}")
        return vix
    except Exception as e:
        print(f"⚠ Could not fetch VIX: {e}")
        print(f"  Using default VIX = 20.0")
        return 20.0  # Default


def fetch_option_chain_data(ticker: str) -> pd.DataFrame:
    """
    Fetch option chain data for a ticker using xbbg.
    
    Note: This uses BDP for current option data. For production,
    you'd want to use your pdblp method from the original code.
    """
    print(f"\n  → Fetching option chain for {ticker}...")
    
    try:
        # Build option tickers for common strikes/expirations
        # This is a simplified version - in production, use OPT_CHAIN via pdblp
        base = ticker.replace(' Equity', '')
        
        # Get current price to estimate strikes
        spot_data = blp.bdp(ticker, 'PX_LAST')
        spot = float(spot_data['PX_LAST'].iloc[0])
        
        # Generate potential option tickers
        # Bloomberg format: "SPY US 01/17/25 C460 Equity"
        # This is a placeholder - you'll use your pdblp method from original code
        
        print(f"    Current spot: {spot:.2f}")
        print(f"    Note: Using simplified chain generation")
        print(f"    In production, integrate your pdblp OPT_CHAIN method")
        
        # Return empty for now - this is where your original pdblp code goes
        return pd.DataFrame()
        
    except Exception as e:
        print(f"    ✗ Error fetching chain: {e}")
        return pd.DataFrame()


# =============================================================================
# GREEKS CALCULATIONS (Black-Scholes)
# =============================================================================

def bs_d1_d2(S: float, K: float, T: float, r: float, sigma: float) -> Tuple[float, float]:
    """Calculate d1 and d2 for Black-Scholes."""
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return np.nan, np.nan
    
    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T
    return d1, d2


def calculate_greeks(S: float, K: float, T: float, r: float, sigma: float, 
                     side: str) -> Dict[str, float]:
    """
    Calculate all Greeks for an option.
    
    Returns:
        delta: Rate of change of option price w.r.t. underlying
        gamma: Rate of change of delta w.r.t. underlying
        theta: Rate of time decay (per day)
        vega: Sensitivity to 1% change in volatility
        price: Theoretical option price
    """
    d1, d2 = bs_d1_d2(S, K, T, r, sigma)
    
    if np.isnan(d1) or np.isnan(d2):
        return {
            'delta': np.nan, 'gamma': np.nan, 'theta': np.nan,
            'vega': np.nan, 'price': np.nan
        }
    
    sqrt_T = math.sqrt(T)
    norm_d1 = norm.cdf(d1)
    norm_d2 = norm.cdf(d2)
    norm_pdf_d1 = norm.pdf(d1)
    
    is_call = side.upper() == 'CALL'
    
    # Price
    if is_call:
        price = S * norm_d1 - K * math.exp(-r * T) * norm_d2
        delta = norm_d1
        theta_component = -norm_d2
    else:
        price = K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
        delta = norm_d1 - 1
        theta_component = norm.cdf(-d2)
    
    # Gamma (same for calls and puts)
    gamma = norm_pdf_d1 / (S * sigma * sqrt_T)
    
    # Theta (per day)
    theta = (
        -S * norm_pdf_d1 * sigma / (2 * sqrt_T) -
        r * K * math.exp(-r * T) * theta_component
    ) / 365
    
    # Vega (per 1% change in vol)
    vega = S * norm_pdf_d1 * sqrt_T / 100
    
    return {
        'price': price,
        'delta': delta,
        'gamma': gamma,
        'theta': theta,
        'vega': vega
    }


def probability_itm(S: float, K: float, T: float, r: float, sigma: float, 
                    side: str) -> float:
    """Probability of finishing in-the-money at expiration."""
    d1, d2 = bs_d1_d2(S, K, T, r, sigma)
    if np.isnan(d2):
        return np.nan
    
    if side.upper() == 'CALL':
        return norm.cdf(d2)
    else:
        return norm.cdf(-d2)


def probability_touch(S: float, K: float, T: float, sigma: float, side: str) -> float:
    """
    Approximate probability of touching strike before expiration.
    Uses barrier option approximation (Merton 1973).
    """
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return np.nan
    
    if side.upper() == 'CALL':
        if K <= S:
            return 1.0
        barrier_ratio = K / S
    else:
        if K >= S:
            return 1.0
        barrier_ratio = S / K
    
    # Probability of touching barrier in GBM (zero drift approximation)
    log_ratio = math.log(barrier_ratio)
    denominator = sigma * math.sqrt(T)
    
    if denominator == 0:
        return 0.0
    
    z = log_ratio / denominator
    prob = 2 * (1 - norm.cdf(abs(z)))
    
    return max(0.0, min(1.0, prob))


# =============================================================================
# MOMENTUM & TECHNICAL ANALYSIS
# =============================================================================

def compute_momentum_metrics(price_df: pd.DataFrame, iv_history_df: pd.DataFrame = None) -> pd.DataFrame:
    """
    Compute comprehensive momentum and technical metrics for each ETF.
    """
    print(f"\n{'='*70}")
    print("Computing momentum metrics for all ETFs...")
    print(f"{'='*70}")
    
    results = []
    
    for ticker in price_df.columns:
        px = price_df[ticker].dropna()
        
        if len(px) < 252:
            print(f"  ⚠ Skipping {ticker}: insufficient history ({len(px)} days)")
            continue
        
        # Current price & MAs
        spot = float(px.iloc[-1])
        ma20 = float(px.rolling(20).mean().iloc[-1])
        ma50 = float(px.rolling(50).mean().iloc[-1])
        ma200 = float(px.rolling(200).mean().iloc[-1])
        
        # Multi-timeframe returns
        ret_21 = float(px.iloc[-1] / px.iloc[-MOMENTUM_SHORT] - 1)
        ret_63 = float(px.iloc[-1] / px.iloc[-MOMENTUM_MED] - 1)
        ret_126 = float(px.iloc[-1] / px.iloc[-MOMENTUM_LONG] - 1)
        
        # Historical volatility
        daily_returns = px.pct_change().dropna()
        vol_21 = float(daily_returns.tail(21).std() * np.sqrt(252))
        vol_63 = float(daily_returns.tail(63).std() * np.sqrt(252))
        vol_126 = float(daily_returns.tail(126).std() * np.sqrt(252))
        
        # Risk-adjusted returns (Sharpe-like)
        sharpe_21 = ret_21 / vol_21 if vol_21 > 0 else 0
        sharpe_63 = ret_63 / vol_63 if vol_63 > 0 else 0
        sharpe_126 = ret_126 / vol_126 if vol_126 > 0 else 0
        
        # Momentum acceleration (is it speeding up or slowing down?)
        slope_recent = ret_21 / MOMENTUM_SHORT
        slope_medium = ret_63 / MOMENTUM_MED
        accelerating = slope_recent > slope_medium
        
        # Trend alignment
        bullish_alignment = (spot > ma20 > ma50 > ma200)
        bearish_alignment = (spot < ma20 < ma50 < ma200)
        
        # Composite momentum score
        momentum_score = (
            sharpe_21 * 0.30 +
            sharpe_63 * 0.40 +
            sharpe_126 * 0.30
        )
        
        # Boost for acceleration and alignment
        if accelerating:
            momentum_score *= 1.25
        if bullish_alignment or bearish_alignment:
            momentum_score *= 1.15
        
        # Generate signal
        if bullish_alignment and momentum_score > 0:
            signal = "BUY_CALLS"
        elif bearish_alignment and momentum_score < 0:
            signal = "BUY_PUTS"
        else:
            signal = "HOLD"
        
        # IV metrics (if available)
        iv_rank = np.nan
        current_iv = np.nan
        iv_vs_hv = np.nan
        
        if iv_history_df is not None and ticker in iv_history_df.columns:
            iv_series = iv_history_df[ticker].dropna()
            if len(iv_series) >= 20:
                current_iv = float(iv_series.iloc[-1])
                iv_min = float(iv_series.min())
                iv_max = float(iv_series.max())
                
                if iv_max > iv_min:
                    iv_rank = 100 * (current_iv - iv_min) / (iv_max - iv_min)
                
                if vol_63 > 0:
                    iv_vs_hv = current_iv / (vol_63 * 100)
        else:
            # No IV history available - will use HV as proxy for IV in option valuation
            # IV rank will be set to 50 (neutral) so it doesn't filter anything out
            iv_rank = 50.0  # Assume mid-range if no data
            if vol_63 > 0:
                current_iv = vol_63 * 100  # Use HV as IV proxy
                iv_vs_hv = 1.0  # IV = HV by definition
        
        results.append({
            'ticker': ticker,
            'signal': signal,
            'spot': spot,
            'ma20': ma20,
            'ma50': ma50,
            'ma200': ma200,
            'ret_21d': ret_21,
            'ret_63d': ret_63,
            'ret_126d': ret_126,
            'vol_21d': vol_21,
            'vol_63d': vol_63,
            'vol_126d': vol_126,
            'sharpe_21d': sharpe_21,
            'sharpe_63d': sharpe_63,
            'sharpe_126d': sharpe_126,
            'momentum_score': momentum_score,
            'accelerating': accelerating,
            'bullish_align': bullish_alignment,
            'bearish_align': bearish_alignment,
            'current_iv_pct': current_iv,
            'iv_rank': iv_rank,
            'iv_vs_hv': iv_vs_hv,
        })
    
    df = pd.DataFrame(results)
    df = df.sort_values('momentum_score', ascending=False, key=abs).reset_index(drop=True)
    df['rank'] = df.index + 1
    
    print(f"✓ Analyzed {len(df)} ETFs")
    print(f"  • {len(df[df['signal']=='BUY_CALLS'])} with BUY_CALLS signal")
    print(f"  • {len(df[df['signal']=='BUY_PUTS'])} with BUY_PUTS signal")
    
    return df


# =============================================================================
# OPTION CANDIDATE GENERATION (SIMPLIFIED - USES MODEL)
# =============================================================================

def generate_option_candidates(momentum_df: pd.DataFrame, vix_level: float) -> pd.DataFrame:
    """
    Generate model-based option candidates.
    
    In production: Replace this with your pdblp option chain fetching.
    This version creates theoretical options for demonstration.
    """
    print(f"\n{'='*70}")
    print("Generating option candidates...")
    print(f"{'='*70}")
    
    # VIX regime
    if vix_level > 25:
        print(f"⚠ HIGH VIX ({vix_level:.1f}) - Options are expensive. Be selective!")
        iv_penalty = 1.3
    elif vix_level < 15:
        print(f"✓ LOW VIX ({vix_level:.1f}) - Good environment for buying options")
        iv_penalty = 0.9
    else:
        print(f"→ NORMAL VIX ({vix_level:.1f})")
        iv_penalty = 1.0
    
    # Check if we have real IV data
    has_iv_data = momentum_df['iv_rank'].notna().any() and (momentum_df['iv_rank'] != 50.0).any()
    if not has_iv_data:
        print(f"⚠ No IV history available - IV rank filtering disabled")
        print(f"  All ETFs will use historical vol as proxy for implied vol")
    
    candidates = []
    
    for _, row in momentum_df.iterrows():
        if row['signal'] == 'HOLD':
            continue
        
        ticker = row['ticker']
        spot = row['spot']
        signal = row['signal']
        vol_63 = row['vol_63d']
        iv_rank = row['iv_rank']
        iv_vs_hv = row['iv_vs_hv']
        
        # Skip if IV too high (but only if we have real IV data)
        if not np.isnan(iv_rank) and iv_rank > MAX_IV_RANK and iv_rank != 50.0:
            print(f"  ✗ {ticker}: IV rank {iv_rank:.0f} too high (>{MAX_IV_RANK})")
            continue
        
        if not np.isnan(iv_vs_hv) and iv_vs_hv > MAX_IV_VS_HV and iv_rank != 50.0:
            print(f"  ✗ {ticker}: IV/HV ratio {iv_vs_hv:.2f} too high (>{MAX_IV_VS_HV})")
            continue
        
        side = 'CALL' if signal == 'BUY_CALLS' else 'PUT'
        
        # Use implied vol if available, else historical
        if not np.isnan(row['current_iv_pct']):
            sigma = row['current_iv_pct'] / 100
        else:
            sigma = vol_63
        
        # Apply IV penalty
        sigma_adj = sigma * iv_penalty
        
        # Generate multiple expirations
        for dte in [60, 90, 120]:
            T_years = dte / 365.25
            
            # Generate strikes at different deltas
            for target_delta in [0.25, 0.30, 0.35, 0.40, 0.45]:
                # Solve for strike that gives target delta
                # Approximation: for calls, delta ≈ N(d1)
                # For target delta d, solve: spot * exp((r + 0.5*sigma^2)*T - sigma*sqrt(T)*N_inv(d)) = K
                
                if side == 'CALL':
                    z = norm.ppf(target_delta)
                    strike = spot * math.exp((R_RATE + 0.5 * sigma_adj**2) * T_years - sigma_adj * math.sqrt(T_years) * z)
                else:
                    z = norm.ppf(1 - target_delta)  # For puts, delta is negative
                    strike = spot * math.exp((R_RATE + 0.5 * sigma_adj**2) * T_years - sigma_adj * math.sqrt(T_years) * z)
                
                # Round strike to nearest $1 or $5
                if strike < 50:
                    strike = round(strike, 0)
                else:
                    strike = round(strike / 5) * 5
                
                # Calculate Greeks
                greeks = calculate_greeks(spot, strike, T_years, R_RATE, sigma_adj, side)
                
                if np.isnan(greeks['price']) or greeks['price'] <= 0:
                    continue
                
                # Calculate probabilities
                p_itm = probability_itm(spot, strike, T_years, R_RATE, sigma_adj, side)
                p_touch = probability_touch(spot, strike, T_years, sigma_adj, side)
                
                # Expected payoff calculation
                # For bought options: max profit is unlimited, max loss is premium
                # Use a simplified EV: probability of 50% move beyond strike
                if side == 'CALL':
                    expected_move = spot * 0.5  # Assume 50% profit target
                    intrinsic_at_target = max(0, (spot + expected_move) - strike)
                else:
                    expected_move = spot * 0.5
                    intrinsic_at_target = max(0, strike - (spot - expected_move))
                
                # Crude EV
                expected_value = p_itm * intrinsic_at_target
                ev_ratio = expected_value / greeks['price'] if greeks['price'] > 0 else 0
                
                # Risk/Reward ratio
                max_loss = greeks['price']
                potential_profit = intrinsic_at_target
                rr_ratio = potential_profit / max_loss if max_loss > 0 else 0
                
                # Quality score (0-100)
                quality_score = 0
                
                # Component 1: Delta alignment (40 points)
                delta_diff = abs(abs(greeks['delta']) - IDEAL_DELTA)
                delta_score = max(0, 40 * (1 - delta_diff / 0.2))
                quality_score += delta_score
                
                # Component 2: IV rank (30 points) - lower is better for buying
                if not np.isnan(iv_rank):
                    if iv_rank == 50.0:
                        # Default value when no IV data - give neutral score
                        iv_score = 15  # Half points
                    else:
                        iv_score = 30 * (1 - iv_rank / 100)
                    quality_score += iv_score
                else:
                    quality_score += 15  # Neutral if unknown
                
                # Component 3: R/R ratio (20 points)
                rr_score = min(20, rr_ratio * 4)
                quality_score += rr_score
                
                # Component 4: Probability ITM (10 points)
                prob_score = 10 * p_itm
                quality_score += prob_score
                
                # Penalty for theta decay
                theta_penalty = min(5, abs(greeks['theta']) * 10)
                quality_score -= theta_penalty
                
                candidates.append({
                    'underlying': ticker,
                    'signal': signal,
                    'side': side,
                    'spot': spot,
                    'strike': strike,
                    'dte': dte,
                    'expiry': (datetime.today() + timedelta(days=dte)).strftime('%Y-%m-%d'),
                    'theo_price': greeks['price'],
                    'delta': greeks['delta'],
                    'gamma': greeks['gamma'],
                    'theta': greeks['theta'],
                    'vega': greeks['vega'],
                    'sigma_used': sigma_adj,
                    'iv_rank': iv_rank,
                    'iv_vs_hv': iv_vs_hv,
                    'prob_itm': p_itm,
                    'prob_touch': p_touch,
                    'ev_ratio': ev_ratio,
                    'rr_ratio': rr_ratio,
                    'quality_score': quality_score,
                    'momentum_rank': row['rank'],
                })
    
    if not candidates:
        print("  ⚠ No candidates generated")
        return pd.DataFrame()
    
    df = pd.DataFrame(candidates)
    
    # CRITICAL: Remove duplicates based on (underlying, strike, dte)
    # This happens because different target_deltas can round to same strike
    print(f"\n  Deduplicating candidates...")
    print(f"    Before: {len(df)} candidates")
    
    # Keep the one with highest quality score for each (underlying, strike, dte) combo
    df = df.sort_values('quality_score', ascending=False)
    df = df.drop_duplicates(subset=['underlying', 'strike', 'dte'], keep='first')
    
    print(f"    After:  {len(df)} unique candidates (removed {len(candidates) - len(df)} duplicates)")
    
    # Filter for optimal parameters
    df = df[
        (df['dte'] >= MIN_DTE) &
        (df['dte'] <= MAX_DTE) &
        (abs(df['delta']) >= TARGET_DELTA_MIN) &
        (abs(df['delta']) <= TARGET_DELTA_MAX)
    ].copy()
    
    # Sort by quality score
    df = df.sort_values('quality_score', ascending=False).reset_index(drop=True)
    
    # For diversity: limit to top 3 per underlying with different DTEs
    print(f"\n  Ensuring variety across underlyings...")
    
    diverse_candidates = []
    for underlying in df['underlying'].unique():
        underlying_opts = df[df['underlying'] == underlying].copy()
        
        # Try to get variety in DTE (60, 90, 120)
        selected = []
        for dte_target in [90, 120, 60]:  # Prefer 90 first, then 120, then 60
            dte_opts = underlying_opts[underlying_opts['dte'] == dte_target]
            if not dte_opts.empty and len(selected) < 3:
                selected.append(dte_opts.iloc[0])
        
        # If we still need more (e.g., only 1-2 DTEs available), add by quality
        if len(selected) < 3:
            remaining = underlying_opts[~underlying_opts.index.isin([s.name for s in selected])]
            if not remaining.empty:
                need = min(3 - len(selected), len(remaining))
                selected.extend([remaining.iloc[i] for i in range(need)])
        
        diverse_candidates.extend(selected)
    
    df = pd.DataFrame(diverse_candidates).sort_values('quality_score', ascending=False).reset_index(drop=True)
    
    print(f"    Final: {len(df)} candidates ({len(df['underlying'].unique())} underlyings, max 3 per underlying)")
    print(f"✓ Generated {len(df)} option candidates")
    
    return df


# =============================================================================
# POSITION SIZING
# =============================================================================

def calculate_position_size(option_price: float, delta: float, 
                           account_value: float = 100000) -> Dict:
    """
    Calculate appropriate position size.
    
    Args:
        option_price: Premium per contract
        delta: Option delta
        account_value: Total account value
    
    Returns:
        Dict with contracts, notional, max_loss, delta_exposure
    """
    # Max $ at risk per position (3% of account)
    max_risk = account_value * MAX_SINGLE_POSITION_PCT
    
    # Contracts based on premium risk
    contracts_by_risk = int(max_risk / (option_price * 100))
    
    # Contracts based on delta exposure
    max_delta_exposure = account_value * MAX_TOTAL_DELTA_EXPOSURE
    contracts_by_delta = int(max_delta_exposure / (abs(delta) * option_price * 100))
    
    # Take minimum
    contracts = max(1, min(contracts_by_risk, contracts_by_delta))
    
    return {
        'contracts': contracts,
        'notional': contracts * option_price * 100,
        'max_loss': contracts * option_price * 100,
        'delta_exposure': contracts * delta * 100,
        'pct_of_account': (contracts * option_price * 100) / account_value
    }


# =============================================================================
# OUTPUT & REPORTING
# =============================================================================

def create_momentum_report(df: pd.DataFrame, filename: str):
    """Create HTML report for momentum analysis."""
    styled = df.style.format({
        'spot': '${:.2f}',
        'ma20': '${:.2f}',
        'ma50': '${:.2f}',
        'ma200': '${:.2f}',
        'ret_21d': '{:.2%}',
        'ret_63d': '{:.2%}',
        'ret_126d': '{:.2%}',
        'vol_21d': '{:.2%}',
        'vol_63d': '{:.2%}',
        'vol_126d': '{:.2%}',
        'sharpe_21d': '{:.2f}',
        'sharpe_63d': '{:.2f}',
        'sharpe_126d': '{:.2f}',
        'momentum_score': '{:.2f}',
        'current_iv_pct': '{:.1f}',
        'iv_rank': '{:.0f}',
        'iv_vs_hv': '{:.2f}',
    }).background_gradient(
        subset=['momentum_score'],
        cmap='RdYlGn',
        vmin=-2,
        vmax=2
    ).background_gradient(
        subset=['iv_rank'],
        cmap='RdYlGn_r',
        vmin=0,
        vmax=100
    )
    
    html = f"""
    <html>
    <head>
        <title>ETF Momentum Analysis</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; }}
            h1 {{ color: #2c3e50; }}
            table {{ border-collapse: collapse; width: 100%; font-size: 12px; }}
            th {{ background-color: #34495e; color: white; padding: 10px; text-align: left; }}
            td {{ padding: 8px; border-bottom: 1px solid #ddd; }}
            tr:hover {{ background-color: #f5f5f5; }}
            .signal-buy {{ color: #27ae60; font-weight: bold; }}
            .signal-sell {{ color: #e74c3c; font-weight: bold; }}
        </style>
    </head>
    <body>
        <h1>📊 ETF Momentum Analysis</h1>
        <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        {styled.to_html()}
    </body>
    </html>
    """
    
    filepath = os.path.join(OUTPUT_DIR, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✓ Saved: {filepath}")
    return filepath


def create_options_report(df: pd.DataFrame, filename: str, account_value: float = 100000):
    """Create detailed HTML report for option candidates."""
    # Add position sizing
    sizing = df.apply(
        lambda row: calculate_position_size(row['theo_price'], row['delta'], account_value),
        axis=1
    )
    
    df['contracts'] = sizing.apply(lambda x: x['contracts'])
    df['max_loss'] = sizing.apply(lambda x: x['max_loss'])
    df['delta_exp'] = sizing.apply(lambda x: x['delta_exposure'])
    df['pct_acct'] = sizing.apply(lambda x: x['pct_of_account'])
    
    # Format for display
    styled = df.head(50).style.format({
        'spot': '${:.2f}',
        'strike': '${:.2f}',
        'theo_price': '${:.2f}',
        'delta': '{:.3f}',
        'gamma': '{:.4f}',
        'theta': '${:.2f}',
        'vega': '${:.2f}',
        'sigma_used': '{:.2%}',
        'iv_rank': '{:.0f}',
        'iv_vs_hv': '{:.2f}',
        'prob_itm': '{:.1%}',
        'prob_touch': '{:.1%}',
        'ev_ratio': '{:.2f}',
        'rr_ratio': '{:.2f}',
        'quality_score': '{:.1f}',
        'max_loss': '${:,.0f}',
        'delta_exp': '{:.1f}',
        'pct_acct': '{:.2%}',
    }).background_gradient(
        subset=['quality_score'],
        cmap='RdYlGn',
        vmin=0,
        vmax=100
    ).background_gradient(
        subset=['iv_rank'],
        cmap='RdYlGn_r',
        vmin=0,
        vmax=100
    )
    
    html = f"""
    <html>
    <head>
        <title>Options Buy Candidates</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; }}
            h1 {{ color: #2c3e50; }}
            table {{ border-collapse: collapse; width: 100%; font-size: 11px; }}
            th {{ background-color: #34495e; color: white; padding: 8px; text-align: left; position: sticky; top: 0; }}
            td {{ padding: 6px; border-bottom: 1px solid #ddd; }}
            tr:hover {{ background-color: #f5f5f5; }}
            .info {{ background-color: #ecf0f1; padding: 15px; border-radius: 5px; margin-bottom: 20px; }}
        </style>
    </head>
    <body>
        <h1>🎯 Options Buy Candidates</h1>
        <div class="info">
            <p><strong>Generated:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            <p><strong>Account Size:</strong> ${account_value:,.0f}</p>
            <p><strong>Max Single Position:</strong> {MAX_SINGLE_POSITION_PCT:.1%} = ${account_value * MAX_SINGLE_POSITION_PCT:,.0f}</p>
            <p><strong>Strategy:</strong> Buy cheap options (low IV rank) with strong momentum, good delta, and attractive R/R</p>
        </div>
        <h2>Top 50 Candidates (sorted by Quality Score)</h2>
        {styled.to_html()}
    </body>
    </html>
    """
    
    filepath = os.path.join(OUTPUT_DIR, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✓ Saved: {filepath}")
    return filepath


def create_dashboard(momentum_df: pd.DataFrame, options_df: pd.DataFrame, 
                     vix: float, filename: str):
    """Create executive summary dashboard."""
    # Top 10 by quality
    top10 = options_df.head(10)
    
    # Summary stats
    total_candidates = len(options_df)
    avg_quality = options_df['quality_score'].mean()
    avg_iv_rank = options_df['iv_rank'].mean()
    
    calls = len(options_df[options_df['side'] == 'CALL'])
    puts = len(options_df[options_df['side'] == 'PUT'])
    
    html = f"""
    <html>
    <head>
        <title>Options Dashboard</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 20px; background-color: #f5f5f5; }}
            .container {{ max-width: 1200px; margin: 0 auto; background-color: white; padding: 30px; border-radius: 10px; }}
            h1 {{ color: #2c3e50; border-bottom: 3px solid #3498db; padding-bottom: 10px; }}
            .metrics {{ display: flex; justify-content: space-around; margin: 30px 0; }}
            .metric {{ text-align: center; padding: 20px; background-color: #ecf0f1; border-radius: 8px; flex: 1; margin: 0 10px; }}
            .metric-value {{ font-size: 36px; font-weight: bold; color: #3498db; }}
            .metric-label {{ font-size: 14px; color: #7f8c8d; margin-top: 5px; }}
            table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
            th {{ background-color: #34495e; color: white; padding: 12px; text-align: left; }}
            td {{ padding: 10px; border-bottom: 1px solid #ddd; }}
            tr:hover {{ background-color: #f5f5f5; }}
            .call {{ color: #27ae60; font-weight: bold; }}
            .put {{ color: #e74c3c; font-weight: bold; }}
            .vix-low {{ color: #27ae60; }}
            .vix-high {{ color: #e74c3c; }}
            .vix-med {{ color: #f39c12; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>📊 ETF Options Trading Dashboard</h1>
            <p><strong>Generated:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            
            <div class="metrics">
                <div class="metric">
                    <div class="metric-value {'vix-low' if vix < 15 else 'vix-high' if vix > 25 else 'vix-med'}">{vix:.1f}</div>
                    <div class="metric-label">VIX Level</div>
                </div>
                <div class="metric">
                    <div class="metric-value">{total_candidates}</div>
                    <div class="metric-label">Total Candidates</div>
                </div>
                <div class="metric">
                    <div class="metric-value">{avg_quality:.0f}/100</div>
                    <div class="metric-label">Avg Quality Score</div>
                </div>
                <div class="metric">
                    <div class="metric-value">{avg_iv_rank:.0f}</div>
                    <div class="metric-label">Avg IV Rank</div>
                </div>
            </div>
            
            <h2>Market Regime</h2>
            <p>
                <strong>VIX: {vix:.1f}</strong> - 
                {'🟢 LOW volatility. Good for buying options.' if vix < 15 else 
                 '🔴 HIGH volatility. Options are expensive. Be selective!' if vix > 25 else
                 '🟡 NORMAL volatility.'}
            </p>
            <p><strong>Signal Mix:</strong> {calls} CALLS / {puts} PUTS</p>
            
            <h2>🏆 Top 10 Options to Buy</h2>
            <table>
                <tr>
                    <th>Rank</th>
                    <th>ETF</th>
                    <th>Side</th>
                    <th>Strike</th>
                    <th>DTE</th>
                    <th>Price</th>
                    <th>Delta</th>
                    <th>IV Rank</th>
                    <th>P(ITM)</th>
                    <th>R/R</th>
                    <th>Quality</th>
                </tr>
    """
    
    for idx, row in top10.iterrows():
        side_class = 'call' if row['side'] == 'CALL' else 'put'
        html += f"""
                <tr>
                    <td>{idx + 1}</td>
                    <td><strong>{row['underlying']}</strong></td>
                    <td class="{side_class}">{row['side']}</td>
                    <td>${row['strike']:.2f}</td>
                    <td>{row['dte']}</td>
                    <td>${row['theo_price']:.2f}</td>
                    <td>{row['delta']:.3f}</td>
                    <td>{row['iv_rank']:.0f}</td>
                    <td>{row['prob_itm']:.1%}</td>
                    <td>{row['rr_ratio']:.2f}</td>
                    <td><strong>{row['quality_score']:.0f}</strong></td>
                </tr>
        """
    
    html += """
            </table>
            
            <h2>💡 Next Steps</h2>
            <ol>
                <li>Review full options report: <code>etf_options_buy_candidates.html</code></li>
                <li>Open Bloomberg OVM (Options Valuation Monitor)</li>
                <li>Find listed options closest to these strikes/expirations</li>
                <li>Check live bid/ask spreads (aim for <5% spread)</li>
                <li>Verify liquidity (volume >100, OI >500)</li>
                <li>Enter limit orders at/below theoretical price</li>
            </ol>
        </div>
    </body>
    </html>
    """
    
    filepath = os.path.join(OUTPUT_DIR, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(html)
    
    print(f"✓ Saved: {filepath}")
    return filepath


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("\n" + "="*70)
    print(" " * 15 + "ETF OPTIONS SCREENER PRO")
    print("="*70)
    
    # Date ranges
    end_date = datetime.today()
    price_start = end_date - timedelta(days=HISTORY_DAYS)
    iv_start = end_date - timedelta(days=IV_HISTORY_DAYS)
    
    # 1. Fetch VIX
    vix = fetch_current_vix()
    
    # 2. Fetch price history
    prices = fetch_price_history(
        ETF_UNIVERSE,
        price_start.strftime('%Y-%m-%d'),
        end_date.strftime('%Y-%m-%d')
    )
    
    # 3. Fetch IV history
    iv_history = fetch_iv_history(
        ETF_UNIVERSE,
        iv_start.strftime('%Y-%m-%d'),
        end_date.strftime('%Y-%m-%d')
    )
    
    # 4. Compute momentum metrics
    momentum_df = compute_momentum_metrics(prices, iv_history)
    
    # 5. Generate option candidates
    options_df = generate_option_candidates(momentum_df, vix)
    
    # 6. Create reports
    print(f"\n{'='*70}")
    print("Generating reports...")
    print(f"{'='*70}")
    
    momentum_file = create_momentum_report(
        momentum_df,
        'etf_momentum_analysis.html'
    )
    
    if not options_df.empty:
        options_file = create_options_report(
            options_df,
            'etf_options_buy_candidates.html'
        )
        
        dashboard_file = create_dashboard(
            momentum_df,
            options_df,
            vix,
            'etf_options_dashboard.html'
        )
        
        # Open dashboard
        try:
            webbrowser.open(dashboard_file)
            print(f"\n✓ Opened dashboard in browser")
        except:
            pass
        
        print(f"\n{'='*70}")
        print("🎯 SUMMARY")
        print(f"{'='*70}")
        print(f"Total ETFs analyzed: {len(momentum_df)}")
        print(f"ETFs with signals: {len(momentum_df[momentum_df['signal'] != 'HOLD'])}")
        print(f"Option candidates: {len(options_df)}")
        print(f"Top quality score: {options_df['quality_score'].max():.0f}/100")
        
        # Check if we have real IV data
        has_real_iv = (options_df['iv_rank'] != 50.0).any()
        if has_real_iv:
            print(f"Avg IV rank: {options_df[options_df['iv_rank'] != 50.0]['iv_rank'].mean():.0f}")
        else:
            print(f"⚠ IV rank: Using historical vol proxy (no IV data available)")
        
        print(f"\n📁 Open these files:")
        print(f"   1. {dashboard_file}")
        print(f"   2. {options_file}")
        print(f"   3. {momentum_file}")
    else:
        print("\n⚠ No option candidates found!")
    
    print(f"\n{'='*70}\n")


if __name__ == '__main__':
    main()