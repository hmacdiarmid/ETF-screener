"""
INTEGRATED VERSION - Real Bloomberg Options Data
================================================

This combines:
1. Enhanced momentum/IV analysis from the PRO version
2. Real option chain fetching from your original pdblp code

Copy the functions below into your main script.
"""

import pandas as pd
import numpy as np
from pdblp import BCon
from datetime import datetime


# =============================================================================
# CONFIGURATION (Updated with better filters)
# =============================================================================

# Liquidity filters for REAL options
MIN_VOLUME = 100              # Daily volume
MIN_OPEN_INT = 500            # Open interest
MAX_BID_ASK_SPREAD_PCT = 0.12 # 12% max spread
IDEAL_BID_ASK_SPREAD_PCT = 0.05  # 5% ideal

# Options selection
TARGET_DELTA_MIN = 0.25
TARGET_DELTA_MAX = 0.45
MIN_DTE = 45
MAX_DTE = 180

# IV filters (CRITICAL for buying)
MAX_IV_RANK = 50              # Only buy bottom 50th percentile
MAX_IV_VS_HV = 1.3            # IV shouldn't be >1.3x HV


# =============================================================================
# PDBLP CONNECTION (From your original code)
# =============================================================================

_PD_CON = None

def get_pdblp_connection():
    """Create (or reuse) a pdblp Bloomberg connection."""
    global _PD_CON
    try:
        if _PD_CON is not None:
            return _PD_CON
    except NameError:
        pass

    con = BCon(debug=False, port=8194, timeout=5000)
    con.start()
    _PD_CON = con
    return _PD_CON


# =============================================================================
# REAL OPTION CHAIN FETCHING (From your original code)
# =============================================================================

def get_option_chain_for_underlying(con, undl_ticker: str) -> pd.DataFrame:
    """
    Get full equity options chain using OPT_CHAIN bulk field.
    Returns DataFrame with market data for all options.
    """
    print(f"\n  → Fetching option chain for {undl_ticker}...")
    
    try:
        # 1) Get chain tickers
        chain_df = con.bulkref(undl_ticker, "OPT_CHAIN")
        
        if chain_df.empty or "value" not in chain_df.columns:
            print(f"    ✗ No options found")
            return pd.DataFrame()
        
        opt_tickers = (
            chain_df["value"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )
        
        # Cap to avoid huge requests
        MAX_CHAIN_SIZE = 2000
        if len(opt_tickers) > MAX_CHAIN_SIZE:
            opt_tickers = opt_tickers[:MAX_CHAIN_SIZE]
        
        print(f"    Found {len(opt_tickers)} options")
        
        # 2) Pull reference data
        fields = [
            "PX_LAST",
            "BID",              # ← CRITICAL: Need bid/ask
            "ASK",              # ← for spread calculation
            "OPT_STRIKE_PX",
            "OPT_EXPIRE_DT",
            "OPT_PUT_CALL",
            "OPT_CONT_SIZE",
            "OPEN_INT",
            "VOLUME",
            "IVOL_MID",         # Implied vol
            "OPT_UNDL_PX",
        ]
        
        ref_df = con.ref(opt_tickers, fields)
        
        if ref_df.empty:
            return pd.DataFrame()
        
        ref_df = ref_df.reset_index().rename(columns={"index": "option_ticker"})
        
        # 3) Clean up data
        if "OPT_EXPIRE_DT" in ref_df.columns:
            ref_df["OPT_EXPIRE_DT"] = pd.to_datetime(ref_df["OPT_EXPIRE_DT"], errors="coerce")
        
        # Parse side
        if "OPT_PUT_CALL" in ref_df.columns:
            side_raw = ref_df["OPT_PUT_CALL"].astype(str).str.upper()
            ref_df["Side"] = np.where(
                side_raw.str.contains("C"), "CALL",
                np.where(side_raw.str.contains("P"), "PUT", "")
            )
        else:
            ref_df["Side"] = ""
        
        # Convert to numeric
        numeric_cols = [
            "PX_LAST", "BID", "ASK", "OPT_STRIKE_PX", 
            "OPT_CONT_SIZE", "OPEN_INT", "VOLUME", 
            "IVOL_MID", "OPT_UNDL_PX"
        ]
        for col in numeric_cols:
            if col in ref_df.columns:
                ref_df[col] = pd.to_numeric(ref_df[col], errors="coerce")
        
        # 4) Calculate DTE
        today = datetime.today().date()
        ref_df["DTE"] = (ref_df["OPT_EXPIRE_DT"].dt.date - today).dt.days
        
        # 5) Calculate bid/ask spread (CRITICAL FILTER)
        if "BID" in ref_df.columns and "ASK" in ref_df.columns:
            ref_df["bid_ask_spread_pct"] = (
                (ref_df["ASK"] - ref_df["BID"]) / ref_df["PX_LAST"]
            )
        
        # 6) Drop bad rows
        needed_cols = ["PX_LAST", "OPT_STRIKE_PX", "OPT_EXPIRE_DT", "Side"]
        mask = ref_df[needed_cols].notna().all(axis=1)
        ref_df = ref_df[mask].copy()
        
        print(f"    ✓ Returned {len(ref_df)} usable options")
        
        return ref_df
        
    except Exception as e:
        print(f"    ✗ Error: {e}")
        return pd.DataFrame()


# =============================================================================
# ENHANCED FILTERING WITH REAL DATA
# =============================================================================

def filter_option_chain_for_trade(
    chain_df: pd.DataFrame,
    side: str,
    spot: float,
    hist_vol: float,
    iv_rank: float = None,
) -> pd.DataFrame:
    """
    Apply professional filters to option chain.
    Returns only tradeable options that pass all criteria.
    """
    df = chain_df.copy()
    
    print(f"\n    Filtering {len(df)} options...")
    print(f"    Side: {side}, Spot: ${spot:.2f}")
    
    # 1) Filter by side
    df = df[df["Side"] == side].copy()
    print(f"      → {len(df)} {side}s")
    
    # 2) DTE window
    df = df[(df["DTE"] >= MIN_DTE) & (df["DTE"] <= MAX_DTE)].copy()
    print(f"      → {len(df)} in DTE range [{MIN_DTE}, {MAX_DTE}]")
    
    # 3) LIQUIDITY FILTERS (CRITICAL)
    
    # Volume
    if "VOLUME" in df.columns:
        df = df[df["VOLUME"] >= MIN_VOLUME].copy()
        print(f"      → {len(df)} with volume ≥{MIN_VOLUME}")
    
    # Open Interest
    if "OPEN_INT" in df.columns:
        df = df[df["OPEN_INT"] >= MIN_OPEN_INT].copy()
        print(f"      → {len(df)} with OI ≥{MIN_OPEN_INT}")
    
    # Bid/Ask Spread (MOST IMPORTANT FOR BUYING)
    if "bid_ask_spread_pct" in df.columns:
        df = df[df["bid_ask_spread_pct"] <= MAX_BID_ASK_SPREAD_PCT].copy()
        print(f"      → {len(df)} with spread ≤{MAX_BID_ASK_SPREAD_PCT:.1%}")
    
    # 4) IV FILTER (Critical for buying cheap options)
    if iv_rank is not None and not np.isnan(iv_rank):
        if iv_rank > MAX_IV_RANK:
            print(f"      ✗ Skipping: IV rank {iv_rank:.0f} > {MAX_IV_RANK}")
            return pd.DataFrame()
    
    # IV vs HV ratio
    if "IVOL_MID" in df.columns and hist_vol > 0:
        df["iv_vs_hv"] = (df["IVOL_MID"] / 100) / hist_vol
        df = df[df["iv_vs_hv"] <= MAX_IV_VS_HV].copy()
        print(f"      → {len(df)} with IV/HV ≤{MAX_IV_VS_HV}")
    
    if df.empty:
        print(f"      ✗ No options pass filters")
        return df
    
    print(f"      ✓ Final candidates: {len(df)}")
    return df


# =============================================================================
# CALCULATE GREEKS FOR REAL OPTIONS
# =============================================================================

def add_greeks_to_options(
    options_df: pd.DataFrame,
    spot: float,
    hist_vol: float,
    r_rate: float = 0.045
) -> pd.DataFrame:
    """
    Add Greeks to option chain DataFrame.
    Uses market IV if available, else hist vol.
    """
    from scipy.stats import norm
    import math
    
    df = options_df.copy()
    
    greeks_list = []
    
    for idx, row in df.iterrows():
        K = row["OPT_STRIKE_PX"]
        T = row["DTE"] / 365.25
        side = row["Side"]
        
        # Use IVOL_MID if available, else hist vol
        if "IVOL_MID" in row and pd.notna(row["IVOL_MID"]) and row["IVOL_MID"] > 0:
            sigma = row["IVOL_MID"] / 100
        else:
            sigma = hist_vol
        
        if T <= 0 or sigma <= 0:
            greeks_list.append({
                'delta': np.nan,
                'gamma': np.nan,
                'theta': np.nan,
                'vega': np.nan,
            })
            continue
        
        # Black-Scholes
        sqrt_T = math.sqrt(T)
        d1 = (math.log(spot / K) + (r_rate + 0.5 * sigma**2) * T) / (sigma * sqrt_T)
        d2 = d1 - sigma * sqrt_T
        
        is_call = (side == "CALL")
        
        if is_call:
            delta = norm.cdf(d1)
        else:
            delta = norm.cdf(d1) - 1
        
        gamma = norm.pdf(d1) / (spot * sigma * sqrt_T)
        
        theta = (
            -spot * norm.pdf(d1) * sigma / (2 * sqrt_T) -
            r_rate * K * math.exp(-r_rate * T) * 
            (norm.cdf(d2) if is_call else norm.cdf(-d2))
        ) / 365
        
        vega = spot * norm.pdf(d1) * sqrt_T / 100
        
        greeks_list.append({
            'delta': delta,
            'gamma': gamma,
            'theta': theta,
            'vega': vega,
        })
    
    greeks_df = pd.DataFrame(greeks_list, index=df.index)
    result = pd.concat([df, greeks_df], axis=1)
    
    return result


# =============================================================================
# QUALITY SCORING FOR REAL OPTIONS
# =============================================================================

def calculate_quality_score(row: pd.Series) -> float:
    """
    Calculate quality score (0-100) for an option.
    Higher = better trade.
    """
    score = 0
    
    # 1) Delta alignment (40 pts)
    IDEAL_DELTA = 0.35
    delta_diff = abs(abs(row['delta']) - IDEAL_DELTA)
    delta_score = max(0, 40 * (1 - delta_diff / 0.2))
    score += delta_score
    
    # 2) IV rank (30 pts) - lower is better for buying
    if 'iv_rank' in row and pd.notna(row['iv_rank']):
        iv_score = 30 * (1 - row['iv_rank'] / 100)
        score += iv_score
    else:
        score += 15  # Neutral
    
    # 3) Liquidity - Bid/Ask spread (15 pts)
    if 'bid_ask_spread_pct' in row and pd.notna(row['bid_ask_spread_pct']):
        spread = row['bid_ask_spread_pct']
        if spread <= IDEAL_BID_ASK_SPREAD_PCT:
            spread_score = 15
        elif spread <= MAX_BID_ASK_SPREAD_PCT:
            spread_score = 15 * (1 - (spread - IDEAL_BID_ASK_SPREAD_PCT) / 
                                (MAX_BID_ASK_SPREAD_PCT - IDEAL_BID_ASK_SPREAD_PCT))
        else:
            spread_score = 0
        score += spread_score
    
    # 4) Volume (10 pts)
    if 'VOLUME' in row and pd.notna(row['VOLUME']):
        vol = row['VOLUME']
        if vol >= 500:
            vol_score = 10
        elif vol >= MIN_VOLUME:
            vol_score = 10 * ((vol - MIN_VOLUME) / (500 - MIN_VOLUME))
        else:
            vol_score = 0
        score += vol_score
    
    # 5) Theta penalty (up to -10 pts)
    if 'theta' in row and pd.notna(row['theta']):
        theta_penalty = min(10, abs(row['theta']) / row['PX_LAST'] * 100)
        score -= theta_penalty
    
    return max(0, min(100, score))


# =============================================================================
# MAIN INTEGRATION FUNCTION
# =============================================================================

def build_etf_option_candidates_REAL(momentum_table: pd.DataFrame) -> pd.DataFrame:
    """
    Build option candidates using REAL Bloomberg data.
    
    This is the integrated version that combines:
    - Your original pdblp option chain fetching
    - Enhanced filtering and Greeks from PRO version
    - Quality scoring
    """
    con = get_pdblp_connection()
    all_candidates = []
    
    print(f"\n{'='*70}")
    print("Building option candidates with REAL Bloomberg data...")
    print(f"{'='*70}")
    
    for _, row in momentum_table.iterrows():
        signal = row["signal"]
        
        if signal not in ("BUY_CALLS", "BUY_PUTS"):
            continue
        
        ticker = row["ticker"]
        spot = row["spot"]
        hist_vol = row["vol_63d"]
        iv_rank = row.get("iv_rank", np.nan)
        
        # Skip if IV too high
        if not np.isnan(iv_rank) and iv_rank > MAX_IV_RANK:
            print(f"\n  ✗ {ticker}: IV rank {iv_rank:.0f} too high")
            continue
        
        side = "CALL" if signal == "BUY_CALLS" else "PUT"
        
        print(f"\n  {'='*60}")
        print(f"  {ticker}: {signal} (IV rank: {iv_rank:.0f})")
        print(f"  {'='*60}")
        
        # 1) Get option chain from Bloomberg
        chain = get_option_chain_for_underlying(con, ticker)
        
        if chain.empty:
            continue
        
        # 2) Filter chain
        filtered = filter_option_chain_for_trade(
            chain,
            side=side,
            spot=spot,
            hist_vol=hist_vol,
            iv_rank=iv_rank
        )
        
        if filtered.empty:
            continue
        
        # 3) Add Greeks
        with_greeks = add_greeks_to_options(filtered, spot, hist_vol)
        
        # 4) Filter by delta
        with_greeks = with_greeks[
            (abs(with_greeks['delta']) >= TARGET_DELTA_MIN) &
            (abs(with_greeks['delta']) <= TARGET_DELTA_MAX)
        ].copy()
        
        if with_greeks.empty:
            print(f"      ✗ No options in delta range")
            continue
        
        # 5) Add quality score
        with_greeks['quality_score'] = with_greeks.apply(calculate_quality_score, axis=1)
        
        # 6) Add metadata
        with_greeks.insert(0, "underlying", ticker)
        with_greeks.insert(1, "signal", signal)
        with_greeks.insert(2, "underlying_spot", spot)
        with_greeks.insert(3, "iv_rank", iv_rank)
        
        # 7) Sort by quality and take top 5 per underlying
        with_greeks = with_greeks.sort_values('quality_score', ascending=False).head(5)
        
        all_candidates.append(with_greeks)
        
        print(f"      ✓ Added {len(with_greeks)} candidates")
    
    if not all_candidates:
        print("\n  ⚠ No candidates found")
        return pd.DataFrame()
    
    result = pd.concat(all_candidates, ignore_index=True)
    result = result.sort_values('quality_score', ascending=False).reset_index(drop=True)
    
    print(f"\n{'='*70}")
    print(f"✓ Total candidates: {len(result)}")
    print(f"  Top quality score: {result['quality_score'].max():.0f}/100")
    print(f"  Avg spread: {result['bid_ask_spread_pct'].mean():.2%}")
    print(f"{'='*70}\n")
    
    return result


# =============================================================================
# USAGE EXAMPLE
# =============================================================================

if __name__ == "__main__":
    """
    Example workflow:
    1. Run momentum analysis (from PRO version)
    2. Build option candidates with REAL Bloomberg data
    3. Output top trades
    """
    
    # Assuming you have momentum_df from your momentum analysis
    # momentum_df = compute_momentum_metrics(prices, iv_history)
    
    # Get REAL option candidates
    # options_df = build_etf_option_candidates_REAL(momentum_df)
    
    # Display top 10
    # print("\nTOP 10 TRADES:")
    # print(options_df.head(10)[[
    #     'underlying', 'option_ticker', 'side', 'strike', 'DTE',
    #     'PX_LAST', 'BID', 'ASK', 'bid_ask_spread_pct',
    #     'delta', 'theta', 'quality_score'
    # ]].to_string())
    
    pass
