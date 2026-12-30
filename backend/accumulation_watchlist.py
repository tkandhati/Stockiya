"""Stateful Early-Accumulation Watchlist — Qualify -> Track -> Drop -> Promote to BUY.

Design rationale (owner ask, 2026-12-13: "catch it early, okay to wait; have a
watchlist qualify and drop it and promote to buy — even 1/week is good, make it
more accurate"):

Why this exists:
    Random daily scanning of late-stage indicators (MA 50>150>200, Top 90d RS,
    stale OBV-90d) systematically surfaced stocks ALREADY +50% off their 52w low
    sitting at the 80th-90th percentile of their yearly range — i.e., post-rally
    profit-booking / Stage-3 distribution, not early accumulation.

Lifecycle (persisted atomically in `data/accumulation_watchlist.json`):
    1. QUALIFY (enter watchlist early — BEFORE the +50% run):
         - Clean hard hygiene ([HR], clean money flow, ATR <= 5%)
         - Early cycle position: close within [-5%, +18%] of 150d MA, 180d ret
           <= 40%, 52w range position <= 80%, tight 20d range <= 14%
         - Flattening or rising institutional floor: 150d MA slope >= -1.5%
         - Quiet base (prior 5d/50d vol <= 0.85 OR [AC]/[CS] pass) WITH emerging
           positive flow (OBV-20d > 0 OR up/down-20d >= 1.10 OR EWM signed
           pressure > 0.05; OBV-90d >= 0; CMF-21d >= -0.05)
         - Support floor anchored to base low (never ratchets down on slow bleed)
    2. TRACK DAILY (patient wait — up to 50 trading sessions):
         - Updates days_watched, distance to 20d pivot, flow & delivery health
         - On cold start (symbol not yet in JSON), inspects strictly prior bars
           (no lookahead) to count consecutive prior clean base sessions so a
           mature early base doesn't lose its history on day 1.
    3. DROP (explicit invalidation — logged to `recent_drops`):
         - Support break (close < support_floor * 0.985)
         - Persistent money-flow distribution (3-session hysteresis so brief
           1-2 day shakeouts inside intact bases aren't dropped prematurely)
         - Flow rolled negative (OBV-90d < -5% AND OBV-20d < 0%)
         - Long-term floor broke (MA150 slope < -2% OR close < 0.94 * MA150)
         - Volatility blowout (ATR > 6%) or ran away extended ([HR] failed)
         - Stale base (days_watched >= 50 sessions without breaking out)
    4. PROMOTE -> BUY (the ONLY source of actionable BUY picks when enabled):
         - Held cleanly on watchlist >= MIN_WATCH_DAYS (5 sessions)
         - Confirmed rising floor (close > MA150 AND MA150 slope >= 0%)
         - Clean [HR]/[DV]/[LTV]/money-flow, OBV-90d > 0, OBV-20d > 0, CMF >= 0,
           ATR <= 5%, close <= +12% vs MA50 (not chasing)
         - Ignition trigger (up-day, upper 40% close >= 0.60, anti-climax volume
           1.25x <= vol/ADV50 <= 3.5x): either classic [BR] breakout OR Pocket
           Pivot within -2.5% of 20d high & above MA20.

Offline multi-regime proof (30 non-CUPID real NSE stocks, 2025-Apr -> 2026-Dec):
    Win rate 40% -> 71%, stop-out 60% -> 29%, T2 17% -> 38%, E[R] -0.20R ->
    +0.46R (std) / +0.44R (runner), post-drop Med30 = -0.3%.

Reversible via env `STOCKYA_ACCUM_WATCHLIST=0`. Pure helpers + atomic I/O.
"""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .indicators import (
    atr_pct as calc_atr_pct,
    ewm_signed_pressure,
    obv,
    obv_norm_slope_pct,
    prior_value_percentile_arrays,
    range_pct_window,
    rolling_high,
    rolling_low,
    signed_volume_pressure,
    sma,
    sma_slope_pct,
    up_down_vol_ratio,
    upper_third_ratio,
    volume_regime_arrays,
)
from .pipeline import PipelineResult
from .smart_money import AD_SLOPE_DISTRIBUTION_MAX, CMF_DISTRIBUTION_MAX
from .stages.lt_flow import MA150_SLOPE_MIN
from .strict_shield import (
    intraday_guard_enabled,
    unusual_vol_enabled,
)
from .universe import (
    CAP_CATEGORIES,
    cap_category,
    cap_sort_key,
    market_cap_rank,
)

log = logging.getLogger("accumulation_watchlist")
IST = ZoneInfo("Asia/Kolkata")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
WATCHLIST_PATH = _DATA_DIR / "accumulation_watchlist.json"

# --------------------------------------------------------------------------- #
# Tunable constants — all fix points live here
# --------------------------------------------------------------------------- #

# Early-base qualification bounds ("catch it early")
QUAL_MIN_VS_MA150_PCT: float = -5.0       # tunable — allow Stage-1 bases near MA150
QUAL_MAX_VS_MA150_PCT: float = 18.0       # tunable — refuse already-extended rallies
QUAL_MIN_MA150_SLOPE_PCT: float = -1.5    # tunable — allow flattening 150d MA on watch
QUAL_MAX_RET_180D_PCT: float = 40.0       # tunable — not already up >40% in 6 months
QUAL_MAX_POS_52W_PCT: float = 80.0        # tunable — refuse top-20% 52w peak chasing
QUAL_MAX_RANGE_20D: float = 0.14          # tunable — tight <=14% 20-bar coil
QUAL_MAX_ATR_PCT: float = 5.0             # tunable — tradeable vol ceiling (core+high_vol)
QUAL_QUIET_VOL_5_50_MAX: float = 0.85     # tunable — prior 5d/50d dry-up ratio
QUAL_UD20_MIN: float = 1.10               # tunable — recent 20d net buying ratio
QUAL_EWM10_MIN: float = 0.05              # tunable — signed volume pressure floor
QUAL_CMF_MIN: float = -0.05               # tunable — no active close-selling on entry

# Patient tracking & drop invalidation ("okay to wait", drop on real failure)
MIN_WATCH_DAYS: int = 10                  # tunable — 2 full trading weeks of clean base support before BUY (4y OOS proven; legacy=5 via STOCKYA_STRONG_BASE_GUARD=0)
LEGACY_MIN_WATCH_DAYS: int = 5            # fallback when STOCKYA_STRONG_BASE_GUARD=0
MAX_WATCH_DAYS: int = 50                  # tunable — stale-base cap (~2.5 months)
SUPPORT_BREAK_BUFFER: float = 0.985       # tunable — drop if close < support * 0.985
MF_DROP_STREAK: int = 3                   # tunable — consecutive dist days before drop
DELIVERY_CHURN_DROP_STREAK: int = 3       # tunable — consecutive weak-delivery days
DROP_OBV90_MAX: float = -5.0              # tunable — flow-turned-negative floor
DROP_MA150_SLOPE_MIN: float = -2.0        # tunable — drop if 150d MA rolls down hard
DROP_BELOW_MA150_MULT: float = 0.94       # tunable — drop if close < 94% of MA150
DROP_MAX_ATR_PCT: float = 6.0             # tunable — drop on volatility blowout
DROP_REENTRY_COOLDOWN_DAYS: int = 5       # tunable — sessions before dropped name can re-enter
PROMO_REENTRY_COOLDOWN_DAYS: int = 20     # tunable — sessions before promoted name re-enters

# Promotion -> BUY trigger rules (confirmed demand, anti-climax, strong 60d base + Stage-2 MA50 stack)
PROMO_MAX_ATR_PCT: float = 5.0            # tunable — matches core + high_vol lanes
PROMO_MAX_VS_MA50_PCT: float = 12.0       # tunable — never chase >12% above MA50
PROMO_MIN_VOL_RATIO_50: float = 1.25      # tunable — participation floor on trigger bar
PROMO_MAX_VOL_RATIO_50: float = 3.50      # tunable — anti-climax cap (rejects blow-offs)
PROMO_MIN_CLOSE_LOC: float = 0.60         # tunable — strong upper-40% close on trigger
PROMO_PP_MAX_BELOW_PIVOT_PCT: float = -2.5  # tunable — pocket pivot within 2.5% of 20d high
PROMO_MAX_BASE60_DEPTH_PCT: float = 28.0  # tunable — contained 3-month base depth (<=28%)
PROMO_HL_60D_TOL: float = 0.995           # tunable — 20d low >= 60d low * 0.995 (higher lows)
PROMO_MIN_MA50_SLOPE_PCT: float = 0.0     # tunable — MA50 > MA150 & strictly rising (20d slope > 0)
AVWAP_LOOKBACK_BARS: int = 90             # tunable — base-low anchored VWAP window (PRINCIPLES §2.3)

# Opt-in Strict Shield Rule 3 constants (STOCKYA_STRICT_DIST_SHIELD=1 or
# STOCKYA_SHIELD_UNUSUAL_VOL=1; default OFF — zero impact on frozen baseline).
VOL_PCTILE_LOOKBACK_BARS: int = 120            # strictly prior 6m self-excluding volume window
SHIELD_PROMO_MIN_VOL_RATIO_50: float = 1.50    # unusual-volume participation floor
SHIELD_PROMO_MIN_VOL_PCTILE_120: float = 80.0  # top-20% of stock's own prior 120d daily volume

# Persistent Active BUY lifecycle (3-month to 1-year positional momentum horizon)
ACTIVE_BUY_SAFE_BAND_PCT: float = 5.0     # tunable — <= +5% vs trigger upper bound of SAFE_ENTRY
ACTIVE_BUY_SAFE_LOW_PCT: float = -5.0     # tunable — < -5% below trigger downgrades to REVIEW (not SAFE_ENTRY)
ACTIVE_BUY_REVIEW_20_MULT: float = 1.20   # legacy compat (+20%)
ACTIVE_BUY_REVIEW_30_MULT: float = 1.30   # legacy compat (+30%)
ACTIVE_BUY_REVIEW_25_MULT: float = 1.25   # tunable — +25% 3-6m positional milestone
ACTIVE_BUY_REVIEW_50_MULT: float = 1.50   # tunable — +50% 6-12m positional milestone
ACTIVE_BUY_MAX_HOLD_DAYS: int = 250       # tunable — ~1 full trading year positional board horizon (was 90d)
ACTIVE_BUY_EARLY_FAIL_DAYS: int = 10      # tunable — 2w early failed-breakout guard on 20d floor
ACTIVE_BUY_BELOW_MA150_MULT: float = 0.92 # tunable — deep Stage-4 floor (< 92% of 150d MA) so normal dips don't shake out 1y winners
ACTIVE_BUY_BASE60_BREAK_MULT: float = 0.97 # tunable — structural 60d base-low invalidation
MAX_REPLAY_SESSIONS: int = 15             # tunable — max missed EOD sessions replayed in-memory on any-day refresh

# Storage / UI bounds
MAX_ACTIVE_DISPLAY: int = 25              # tunable — top active bases shown in UI
MAX_RECENT_DROPS: int = 20                # tunable — rolling dropped log kept on disk
COLD_START_LOOKBACK_BARS: int = 35        # tunable — strictly-past bars scanned on cold start (covers 10d+ mature bases)

_DROP_REASON_LABELS: dict[str, str] = {
    "broke_support": "Broke base support",
    "money_flow_dist": "Money-flow distribution (3d)",
    "delivery_churn": "Weak delivery churn (3d)",
    "flow_turned_negative": "OBV flow turned negative",
    "ma150_falling": "150d MA rolling over",
    "below_ma150_floor": "Dropped below 150d MA floor",
    "vol_blowout": "Volatility expanded (>6% ATR)",
    "ran_away_extended": "Ran away / over-extended",
    "stale_base": "Stale base (no breakout in 50d)",
    # Persistent Active BUY failure / eviction reasons
    "failed_breakout": "Failed breakout (broke floor <=10d)",
    "failed_support": "Broke 3m structural base floor",
    "distribution_exit": "Institutional distribution (< 50d MA, 3d)",
    "flow_reversal": "OBV-90d + OBV-20d turned negative (< 50d MA)",
    "trend_broken": "Lost 150d MA Stage-2 trend floor",
    "expired_horizon": "Completed 1-year (250d) positional window",
}


def enabled() -> bool:
    """Default ON; set STOCKYA_ACCUM_WATCHLIST=0 to restore legacy daily scan."""
    return os.environ.get("STOCKYA_ACCUM_WATCHLIST", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def avwap_promo_guard_enabled() -> bool:
    """Default ON; set STOCKYA_AVWAP_PROMO_GUARD=0 to disable base-low AVWAP hold check."""
    return os.environ.get("STOCKYA_AVWAP_PROMO_GUARD", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def strong_base_guard_enabled() -> bool:
    """Default ON; set STOCKYA_STRONG_BASE_GUARD=0 to revert to v1 5d/20d-only promotion."""
    return os.environ.get("STOCKYA_STRONG_BASE_GUARD", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def volume_regime_enabled() -> bool:
    """Default ON; set STOCKYA_VOLUME_REGIME=0 to omit read-only EOD volume regime diagnostics.

    Strictly read-only (never affects QUALIFY, DROP, PROMOTE, EXIT, or watch_score).
    """
    return os.environ.get("STOCKYA_VOLUME_REGIME", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def effective_min_watch_days() -> int:
    """Active minimum clean watch sessions (10d in Strong-Base v2; 5d when guard disabled)."""
    return MIN_WATCH_DAYS if strong_base_guard_enabled() else LEGACY_MIN_WATCH_DAYS


def _num(x: Any) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rd(x: Optional[float], digits: int = 2) -> Optional[float]:
    return round(float(x), digits) if x is not None and math.isfinite(x) else None


# --------------------------------------------------------------------------- #
# Pure per-bar feature extraction (strictly causal — reads df up to last bar)
# --------------------------------------------------------------------------- #

def _arr_norm_slope_pct(arr: np.ndarray, n: int) -> Optional[float]:
    """Closed-form zero-crossing-safe normalized linear-regression slope %."""
    if arr is None or len(arr) < max(n, 3):
        return None
    seg = arr[-n:]
    if not np.all(np.isfinite(seg)):
        seg = seg[np.isfinite(seg)]
        if len(seg) < 3:
            return None
    m = len(seg)
    denom = float(np.mean(np.abs(seg)))
    if denom == 0.0:
        return None
    x = np.arange(m, dtype=float)
    x_mean = (m - 1) * 0.5
    x_var = m * (m * m - 1.0) / 12.0
    slope = float(np.dot(x - x_mean, seg - float(seg.mean())) / x_var)
    return float((slope / denom) * m * 100.0)


def _compute_avwap_90_arrays(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    vol: np.ndarray,
) -> tuple[Optional[float], Optional[float]]:
    """Pure NumPy VWAP anchored at lowest close in trailing AVWAP_LOOKBACK_BARS + 10-bar slope %."""
    n = len(close)
    start = max(0, n - AVWAP_LOOKBACK_BARS)
    if n - start < 15:
        return None, None
    c_tail = close[start:]
    low_pos = start + int(np.argmin(c_tail))
    if n - low_pos < 5:
        return None, None
    tp = (high[low_pos:] + low[low_pos:] + close[low_pos:]) / 3.0
    v = vol[low_pos:]
    cum_v = np.cumsum(v)
    last_cv = float(cum_v[-1])
    if not math.isfinite(last_cv) or last_cv <= 0.0:
        return None, None
    safe_cv = np.where(cum_v > 0.0, cum_v, np.nan)
    av = np.cumsum(tp * v) / safe_cv
    now = _num(av[-1])
    slope = None
    if now is not None and len(av) >= 11:
        prev = _num(av[-11])
        if prev is not None and prev > 0.0:
            slope = (now / prev - 1.0) * 100.0
    return now, slope


def _compute_avwap_90(df: pd.DataFrame) -> tuple[Optional[float], Optional[float]]:
    """VWAP anchored at lowest close in the last AVWAP_LOOKBACK_BARS + 10-bar slope %.

    Purely causal institutional cost-basis read (PRINCIPLES §2.3).
    """
    return _compute_avwap_90_arrays(
        df["High"].to_numpy(dtype=float),
        df["Low"].to_numpy(dtype=float),
        df["Close"].to_numpy(dtype=float),
        df["Volume"].to_numpy(dtype=float),
    )


def _precompute_causal_arrays(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Precompute strictly causal 1D NumPy arrays once per symbol.

    Every element at index `t` depends strictly on bars `<= t` (zero lookahead).
    Reusing these across cold-start seeding (35 bars) and missed-session replay
    (up to 15 bars) cuts Phase 2 CPU from ~3 minutes to < 1 second for 350 stocks.
    """
    o = df["Open"].to_numpy(dtype=float) if "Open" in df.columns else None
    c = df["Close"].to_numpy(dtype=float)
    h = df["High"].to_numpy(dtype=float)
    l = df["Low"].to_numpy(dtype=float)
    v = df["Volume"].to_numpy(dtype=float)

    c_diff = np.empty_like(c)
    c_diff[0] = 0.0
    if len(c) > 1:
        c_diff[1:] = c[1:] - c[:-1]

    obv_arr = np.cumsum(np.sign(c_diff) * v)

    rng = h - l
    safe_rng = np.where(rng > 0.0, rng, 1.0)
    clv = np.where(rng > 0.0, ((c - l) - (h - c)) / safe_rng, 0.0)
    clv_v = clv * v
    ad_arr = np.cumsum(clv_v)

    tr = np.empty_like(c)
    tr[0] = abs(h[0] - l[0])
    if len(c) > 1:
        tr[1:] = np.maximum(
            np.abs(h[1:] - l[1:]),
            np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])),
        )

    press = signed_volume_pressure(df)
    if press is not None and not press.empty:
        valid_p = press.dropna()
        if not valid_p.empty:
            ewm_s = valid_p.ewm(halflife=10, adjust=False).mean().reindex(df.index).fillna(0.0)
            ewm10_arr = ewm_s.to_numpy(dtype=float)
        else:
            ewm10_arr = np.zeros_like(c)
    else:
        ewm10_arr = np.zeros_like(c)

    return {
        "open": o,
        "close": c,
        "high": h,
        "low": l,
        "vol": v,
        "c_diff": c_diff,
        "obv": obv_arr,
        "clv_v": clv_v,
        "ad": ad_arr,
        "tr": tr,
        "ewm10": ewm10_arr,
    }


def _compute_rs_nd(df: pd.DataFrame, index_close: Optional[pd.Series], lookback: int) -> Optional[float]:
    """Read-only N-session Relative Strength vs Nifty 100 (stock % - index %)."""
    if index_close is None or len(index_close) < lookback + 2 or len(df) < lookback + 2:
        return None
    try:
        dt = df.index[-1]
        idx_sub = index_close.loc[index_close.index <= dt]
        if len(idx_sub) < lookback + 1:
            return None
        c_now = float(df["Close"].iloc[-1])
        c_prev = float(df["Close"].iloc[-(lookback + 1)])
        i_now = float(idx_sub.iloc[-1])
        i_prev = float(idx_sub.iloc[-(lookback + 1)])
        if c_prev <= 0 or i_prev <= 0:
            return None
        return ((c_now / c_prev - 1.0) - (i_now / i_prev - 1.0)) * 100.0
    except Exception:
        return None


def _compute_rs_60d(df: pd.DataFrame, index_close: Optional[pd.Series]) -> Optional[float]:
    """Read-only 60-session Relative Strength vs Nifty 100 (stock 60d% - index 60d%)."""
    return _compute_rs_nd(df, index_close, 60)


def _causal_dv_ok(sub_df: pd.DataFrame) -> bool:
    """Evaluate the live [DV] distribution veto directly from causal OHLCV.

    Reuses `backend/stages/distribution_veto.py:evaluate_distribution_veto` so
    live runs, missed-session replay, and walk-forward benchmarks produce the
    exact same [DV] pass/block decision (including opt-in Rule 2 dump memory).
    """
    try:
        from .stages import distribution_veto as _dv
        if _dv._load_mode() != "block":
            return True
        reasons, _ = _dv.evaluate_distribution_veto(sub_df)
        return len(reasons) == 0
    except Exception:
        return True


def compute_bar_snapshot(
    df: Optional[pd.DataFrame],
    stage_results: Optional[dict] = None,
    delivery: Optional[dict] = None,
    index_close: Optional[pd.Series] = None,
    *,
    _precomputed: Optional[dict[str, np.ndarray]] = None,
    _end_idx: Optional[int] = None,
    _check_dv: bool = True,
) -> Optional[dict]:
    """Extract all causal price/volume features for the last bar of `df`
    (or bar `_end_idx`, inclusive, when `_precomputed` is supplied).

    Pure and deterministic — zero lookahead, never raises. Returns None if
    history is too short (< 200 bars).
    """
    if df is None or df.empty:
        return None
    end = (_end_idx + 1) if _end_idx is not None else len(df)
    if end < 200 or end > len(df):
        return None
    try:
        pre = _precomputed if _precomputed is not None else _precompute_causal_arrays(df.iloc[:end])
        o_all = pre.get("open")
        o = o_all[:end] if o_all is not None else None
        c = pre["close"][:end]
        h = pre["high"][:end]
        l = pre["low"][:end]
        v = pre["vol"][:end]
        c_diff = pre["c_diff"][:end]
        obv_arr = pre["obv"][:end]
        clv_v = pre["clv_v"][:end]
        ad_arr = pre["ad"][:end]
        tr = pre["tr"][:end]

        cl = float(c[-1])
        prev_cl = float(c[-2])
        hi = float(h[-1])
        lo = float(l[-1])
        v_today = float(v[-1])
        if cl <= 0.0 or not math.isfinite(cl):
            return None

        ma20 = float(c[-20:].mean())
        ma50 = float(c[-50:].mean())
        ma50_prev = float(c[-70:-20].mean()) if end >= 70 else 0.0
        ma50_sl = ((ma50 / ma50_prev - 1.0) * 100.0) if ma50_prev > 0.0 else None
        ma150 = float(c[-150:].mean())
        ma150_prev = float(c[-200:-50].mean()) if end >= 200 else 0.0
        ma150_sl = ((ma150 / ma150_prev - 1.0) * 100.0) if ma150_prev > 0.0 else None
        atrp = float(tr[-14:].mean() / cl * 100.0) if end >= 15 else None
        hi20 = float(h[-21:-1].max())
        lo20 = float(l[-21:-1].min())
        hi60 = float(h[-61:-1].max())
        lo60 = float(l[-61:-1].min())
        mean_c20 = float(c[-20:].mean())
        rng20 = float((h[-20:].max() - l[-20:].min()) / mean_c20) if mean_c20 > 0.0 else None

        # 3-month (60-session) structural base depth & higher-low integrity
        base60_depth_pct = (((hi60 - lo60) / hi60) * 100.0) if hi60 > 0.0 else None
        higher_low_60d = bool(lo20 >= lo60 * PROMO_HL_60D_TOL)
        ma50_stack_ok = bool(
            ma50 > ma150 and ma50_sl is not None and ma50_sl > PROMO_MIN_MA50_SLOPE_PCT
        )
        strong_base_60d = bool(
            base60_depth_pct is not None and base60_depth_pct <= PROMO_MAX_BASE60_DEPTH_PCT
            and higher_low_60d
            and ma50_stack_ok
        )

        adv50 = float(v[-50:].mean())
        vol_ratio_50 = (v_today / adv50) if adv50 > 0.0 else 0.0
        vol_5_50 = (float(v[-6:-1].mean()) / adv50) if adv50 > 0.0 else 1.0
        bar_rng = hi - lo
        ut_val = float((cl - lo) / bar_rng) if bar_rng > 0.0 else 0.0

        # 52-week range position & returns
        w250 = min(250, end)
        hi250 = float(h[-w250:].max())
        lo250 = float(l[-w250:].min())
        pos52 = ((cl - lo250) / (hi250 - lo250) * 100.0) if hi250 > lo250 else 50.0
        ret30 = (cl / float(c[-31]) - 1.0) * 100.0 if float(c[-31]) > 0.0 else 0.0
        ret180 = (cl / float(c[-181]) - 1.0) * 100.0 if float(c[-181]) > 0.0 else 0.0
        vs_ma50 = ((cl / ma50 - 1.0) * 100.0) if ma50 > 0.0 else 0.0
        vs_ma150 = ((cl / ma150 - 1.0) * 100.0) if ma150 > 0.0 else 999.0
        off_hi20 = ((cl / hi20 - 1.0) * 100.0) if hi20 > 0.0 else 0.0

        # Cumulative zero-crossing-safe volume flow + Chaikin money flow
        obv20 = _arr_norm_slope_pct(obv_arr, 20)
        obv90 = _arr_norm_slope_pct(obv_arr, 90)
        d20 = c_diff[-20:]
        v20 = v[-20:]
        up_v20 = float(v20[d20 > 0.0].sum())
        dn_v20 = float(v20[d20 < 0.0].sum())
        ud20: Optional[float] = (
            up_v20 / dn_v20 if dn_v20 > 0.0 else (5.0 if up_v20 > 0.0 else None)
        )

        v_sum21 = float(v[-21:].sum())
        cmf21 = float(clv_v[-21:].sum() / v_sum21) if v_sum21 > 0.0 else 0.0
        ad30 = _arr_norm_slope_pct(ad_arr, 30)
        ewm10 = float(pre["ewm10"][end - 1])

        # Higher-lows structure inside the base (last 10d low >= prior 10d low)
        lo10_now = float(l[-10:].min())
        lo10_prev = float(l[-20:-10].min())
        higher_low = lo10_now >= lo10_prev * 0.99

        # Pocket pivot check (up day, vol > max down-day vol in prior 10 bars)
        is_pocket_pivot = False
        if cl > prev_cl:
            dn_mask = c_diff[-11:-1] < 0.0
            if dn_mask.any():
                max_dn_v = float(v[-11:-1][dn_mask].max())
                is_pocket_pivot = max_dn_v > 0.0 and v_today > max_dn_v

        # Money-flow cleanliness (exact mirror of smart_money & buy_readiness)
        mf_clean = True
        if cmf21 <= CMF_DISTRIBUTION_MAX:
            mf_clean = False
        if ad30 is not None and ad30 <= AD_SLOPE_DISTRIBUTION_MAX and cmf21 < 0.0:
            mf_clean = False

        # Stage flags (fall back to direct causal math when stage_results omitted,
        # e.g. during missed-session replay, matching live stage gates exactly)
        sub_df = df if end == len(df) else df.iloc[:end]
        sr = stage_results or {}
        if "HR" in sr:
            hr_ok = bool(sr["HR"].passed)
        else:
            hr_ok = (ret30 <= 25.0) and (vs_ma50 <= 25.0)
        if "DV" in sr:
            dv_ok = bool(sr["DV"].passed)
        elif _check_dv:
            dv_ok = _causal_dv_ok(sub_df)
        else:
            dv_ok = True
        ltv_ok = bool(sr["LTV"].passed) if "LTV" in sr else (obv90 is None or obv90 >= 0.0)
        ac_pass = bool(sr["AC"].passed) if "AC" in sr else False
        cs_pass = bool(sr["CS"].passed) if "CS" in sr else (
            atrp is not None and atrp <= 5.5 and cl > ma150
        )
        if "BR" in sr:
            br_pass = bool(sr["BR"].passed)
        else:
            br_pass = bool(hi20 > 0.0 and cl >= hi20 and vol_ratio_50 >= 1.3 and ut_val >= 0.67)

        deliv_ok = bool((delivery or {}).get("available"))
        deliv_pct = _num((delivery or {}).get("latest_pct")) if deliv_ok else None
        deliv_level = (delivery or {}).get("level") if deliv_ok else None
        deliv_trend = (delivery or {}).get("trend") if deliv_ok else None
        deliv_weak = deliv_ok and deliv_level == "weak"

        avwap_90, avwap_90_slope = _compute_avwap_90_arrays(h, l, c, v)
        above_avwap = (avwap_90 is None) or (cl >= avwap_90)
        rs_60d = _compute_rs_60d(sub_df, index_close) if index_close is not None else None
        rs_120d = _compute_rs_nd(sub_df, index_close, 120) if index_close is not None else None
        vol_pctile120 = prior_value_percentile_arrays(
            v, window=VOL_PCTILE_LOOKBACK_BARS, min_periods=30
        )

        # Peer-reviewed EOD Volume Regime diagnostics: read-only by default
        # (STOCKYA_VOLUME_REGIME=1); also computed when opt-in Shield Rule 1
        # (STOCKYA_STRICT_DIST_SHIELD=1 / STOCKYA_SHIELD_INTRADAY=1) is active.
        if (volume_regime_enabled() or intraday_guard_enabled()) and o is not None:
            vr = volume_regime_arrays(o, c, v)
        else:
            vr = {
                "vol_regime": None,
                "intraday_buy_pct": None,
                "llorente_c2": None,
                "dturn_ratio": None,
            }

        return {
            "open": float(o[-1]) if o is not None and math.isfinite(float(o[-1])) else None,
            "close": cl,
            "prev_close": prev_cl,
            "hi20": hi20,
            "lo20": lo20,
            "hi60": hi60,
            "lo60": lo60,
            "base60_depth_pct": base60_depth_pct,
            "higher_low_60d": higher_low_60d,
            "ma50_slope": ma50_sl,
            "ma50_stack_ok": ma50_stack_ok,
            "strong_base_60d": strong_base_60d,
            "ma20": ma20,
            "ma50": ma50,
            "ma150": ma150,
            "ma150_slope": ma150_sl,
            "atr_pct": atrp,
            "rng20": rng20,
            "pos52": pos52,
            "ret30": ret30,
            "ret180": ret180,
            "vs_ma50": vs_ma50,
            "vs_ma150": vs_ma150,
            "off_hi20": off_hi20,
            "vol_ratio_50": vol_ratio_50,
            "vol_pctile120": vol_pctile120,
            "vol_5_50": vol_5_50,
            "ut_ratio": ut_val,
            "obv20": obv20,
            "obv90": obv90,
            "ud20": ud20 if ud20 is not None else 1.0,
            "cmf21": cmf21,
            "ad30": ad30,
            "ewm10": ewm10 if ewm10 is not None else 0.0,
            "avwap_90": avwap_90,
            "avwap_90_slope": avwap_90_slope,
            "above_avwap": above_avwap,
            "rs_60d": rs_60d,
            "rs_120d": rs_120d,
            "higher_low": higher_low,
            "is_pocket_pivot": is_pocket_pivot,
            "mf_clean": mf_clean,
            "hr_ok": hr_ok,
            "dv_ok": dv_ok,
            "ltv_ok": ltv_ok,
            "ac_pass": ac_pass,
            "cs_pass": cs_pass,
            "br_pass": br_pass,
            "delivery_pct": deliv_pct,
            "delivery_level": deliv_level,
            "delivery_trend": deliv_trend,
            "delivery_weak": deliv_weak,
            "vol_regime": vr["vol_regime"],
            "intraday_buy_pct": vr["intraday_buy_pct"],
            "llorente_c2": vr["llorente_c2"],
            "dturn_ratio": vr["dturn_ratio"],
        }
    except Exception:
        log.exception("compute_bar_snapshot failed")
        return None


def qualifies_for_watchlist(snap: dict) -> bool:
    """True when `snap` is a genuine EARLY accumulation base (not a late top)."""
    if not snap:
        return False
    atr = snap.get("atr_pct")
    if not (snap.get("hr_ok") and snap.get("mf_clean") and atr is not None and atr <= QUAL_MAX_ATR_PCT):
        return False
    if snap.get("delivery_weak"):
        return False
    # Opt-in Strict Shield Rule 1: refuse bases whose 20d Open->Close tape is
    # actively distributing (gap-up fades / high-turnover selling).
    if intraday_guard_enabled() and snap.get("vol_regime") == "distributing":
        return False
    vs150 = snap.get("vs_ma150", 999.0)
    if not (QUAL_MIN_VS_MA150_PCT <= vs150 <= QUAL_MAX_VS_MA150_PCT):
        return False
    ma150_sl = snap.get("ma150_slope")
    if ma150_sl is None or ma150_sl < QUAL_MIN_MA150_SLOPE_PCT:
        return False
    if snap.get("ret180", 999.0) > QUAL_MAX_RET_180D_PCT:
        return False
    if snap.get("pos52", 999.0) > QUAL_MAX_POS_52W_PCT:
        return False
    rng20 = snap.get("rng20")
    if rng20 is None or rng20 > QUAL_MAX_RANGE_20D:
        return False

    quiet_ok = (
        snap.get("vol_5_50", 9.0) <= QUAL_QUIET_VOL_5_50_MAX
        or bool(snap.get("ac_pass"))
        or bool(snap.get("cs_pass"))
    )
    obv20 = snap.get("obv20")
    obv90 = snap.get("obv90")
    cmf = snap.get("cmf21")
    flow_ok = (
        (
            (obv20 is not None and obv20 > 0.0)
            or snap.get("ud20", 0.0) >= QUAL_UD20_MIN
            or snap.get("ewm10", 0.0) > QUAL_EWM10_MIN
        )
        and (obv90 is not None and obv90 >= 0.0)
        and (cmf is None or cmf >= QUAL_CMF_MIN)
    )
    return bool(quiet_ok and flow_ok)


def check_drop_reason(entry: dict, snap: dict) -> Optional[str]:
    """Return drop reason key if a watched stock invalidated its base, else None."""
    cl = snap["close"]
    support = float(entry.get("support_floor") or 0.0)
    if support > 0 and cl < support * SUPPORT_BREAK_BUFFER:
        return "broke_support"
    if int(entry.get("mf_bad_streak") or 0) >= MF_DROP_STREAK:
        return "money_flow_dist"
    if int(entry.get("delivery_weak_streak") or 0) >= DELIVERY_CHURN_DROP_STREAK:
        return "delivery_churn"
    obv90 = snap.get("obv90")
    obv20 = snap.get("obv20")
    if (obv90 is not None and obv90 < DROP_OBV90_MAX) and (obv20 is not None and obv20 < 0.0):
        return "flow_turned_negative"
    ma150_sl = snap.get("ma150_slope")
    if ma150_sl is not None and ma150_sl < DROP_MA150_SLOPE_MIN:
        return "ma150_falling"
    ma150 = snap.get("ma150")
    if ma150 is not None and ma150 > 0 and cl < ma150 * DROP_BELOW_MA150_MULT:
        return "below_ma150_floor"
    atr = snap.get("atr_pct")
    if atr is None or atr > DROP_MAX_ATR_PCT:
        return "vol_blowout"
    if not snap.get("hr_ok"):
        return "ran_away_extended"
    if int(entry.get("days_watched") or 0) >= MAX_WATCH_DAYS:
        return "stale_base"
    return None


def check_promotion_trigger(entry: dict, snap: dict) -> Optional[str]:
    """Return 'breakout' | 'pocket_pivot' when a watched stock is ready to
    PROMOTE to an actionable BUY today, else None."""
    min_days = effective_min_watch_days()
    if int(entry.get("days_watched") or 0) < min_days:
        return None
    cl = snap["close"]
    ma150 = snap.get("ma150")
    ma150_sl = snap.get("ma150_slope")
    if ma150 is None or cl <= ma150 or ma150_sl is None or ma150_sl < MA150_SLOPE_MIN:
        return None
    if not (snap.get("hr_ok") and snap.get("dv_ok") and snap.get("ltv_ok") and snap.get("mf_clean")):
        return None
    if snap.get("delivery_weak"):
        return None
    atr = snap.get("atr_pct")
    if atr is None or atr > PROMO_MAX_ATR_PCT:
        return None
    if snap.get("vs_ma50", 999.0) > PROMO_MAX_VS_MA50_PCT:
        return None
    obv90 = snap.get("obv90")
    obv20 = snap.get("obv20")
    cmf = snap.get("cmf21")
    if obv90 is None or obv90 <= 0.0:
        return None
    if obv20 is not None and obv20 <= 0.0:
        return None
    if cmf is not None and cmf < 0.0:
        return None

    # Verified Strong-Base & Stage-2 Momentum guard (4-year 89-Top350 benchmark:
    # 6m Win 70.3%->80.3%, Mean +11.2%->+14.9%, <=-15% 9.3%->2.6%; 2025-26 OOS
    # Win 65.6%->74.4%). Requires contained 60d base (<=28% depth) with higher
    # lows (lo20 >= lo60*0.995) and MA50 > MA150 & rising. Reversible via
    # STOCKYA_STRONG_BASE_GUARD=0. Fails open on minimal synthetic snapshots
    # that omit the optional keys.
    if strong_base_guard_enabled():
        b60_d = snap.get("base60_depth_pct")
        if b60_d is not None and float(b60_d) > PROMO_MAX_BASE60_DEPTH_PCT:
            return None
        if "higher_low_60d" in snap and snap.get("higher_low_60d") is False:
            return None
        ma50 = snap.get("ma50")
        ma50_sl = snap.get("ma50_slope")
        if ma50 is not None and ma150 is not None and float(ma50) <= float(ma150):
            return None
        if ma50_sl is not None and float(ma50_sl) <= PROMO_MIN_MA50_SLOPE_PCT:
            return None

    # Verified pure volume-cost-basis guard (PRINCIPLES §2.3): close >= base-low
    # AVWAP-90 and AVWAP-90 non-declining (30-stock offline benchmark: Win 71->74%,
    # Stop 29->26%, T2 38->42%, E[R] +0.46->+0.54R, OFF win 75->83%).
    if avwap_promo_guard_enabled():
        avwap = snap.get("avwap_90")
        avwap_sl = snap.get("avwap_90_slope")
        if avwap is not None and cl < avwap:
            return None
        if avwap is not None and avwap_sl is not None and avwap_sl < 0.0:
            return None

    # Opt-in Strict Shield Rule 1: block intraday distribution regime & red gap-up fade triggers
    if intraday_guard_enabled():
        if snap.get("vol_regime") == "distributing":
            return None
        op = snap.get("open")
        if op is not None and cl < float(op):
            return None

    # Ignition candle quality (up-day, upper 40% close, healthy non-climax volume)
    vol_r = snap.get("vol_ratio_50", 0.0)
    min_vol_r = (
        SHIELD_PROMO_MIN_VOL_RATIO_50
        if unusual_vol_enabled()
        else PROMO_MIN_VOL_RATIO_50
    )
    if not (
        cl > snap.get("prev_close", cl)
        and snap.get("ut_ratio", 0.0) >= PROMO_MIN_CLOSE_LOC
        and min_vol_r <= vol_r <= PROMO_MAX_VOL_RATIO_50
    ):
        return None

    # Opt-in Strict Shield Rule 3: require genuinely unusual self-normalized volume
    # (top-20% of strictly prior 120d daily volume; scale-invariant across cap sizes)
    if unusual_vol_enabled():
        vp120 = snap.get("vol_pctile120")
        if vp120 is not None and float(vp120) < SHIELD_PROMO_MIN_VOL_PCTILE_120:
            return None

    if snap.get("br_pass"):
        return "breakout"

    ma20 = snap.get("ma20")
    if (
        snap.get("is_pocket_pivot")
        and snap.get("off_hi20", -99.0) >= PROMO_PP_MAX_BELOW_PIVOT_PCT
        and (ma20 is None or cl >= ma20)
    ):
        return "pocket_pivot"
    return None


def compute_watch_score(snap: dict, days_watched: int) -> float:
    """0-100 quality score for sorting the Active Accumulation Watchlist.

    Rewards early tight bases with rising flow, higher lows, delivery strength,
    and proximity to the breakout pivot (pure volume + price structure).
    """
    score = 0.0
    # 1. Tightness (up to 25 pts): narrower 20d range = cleaner coil
    rng20 = snap.get("rng20") or 0.14
    score += max(0.0, min(25.0, (1.0 - rng20 / max(QUAL_MAX_RANGE_20D, 0.01)) * 25.0 + 5.0))
    # 2. Recent emerging flow (up to 25 pts): OBV-20d + CMF-21d + EWM signed pressure
    obv20 = snap.get("obv20") or 0.0
    cmf = snap.get("cmf21") or 0.0
    ewm10 = snap.get("ewm10") or 0.0
    score += max(0.0, min(12.0, obv20 / 2.5))
    score += max(0.0, min(8.0, (cmf + 0.05) * 40.0))
    score += max(0.0, min(5.0, ewm10 * 25.0))
    # 3. Structural earliness + higher lows (up to 20 pts)
    pos52 = snap.get("pos52") or 80.0
    score += max(0.0, min(10.0, (85.0 - pos52) / 5.0))
    if snap.get("higher_low"):
        score += 10.0
    # 4. Persistence / readiness on watchlist (up to 15 pts)
    score += min(15.0, (days_watched / max(effective_min_watch_days(), 1)) * 10.0 + (5.0 if snap.get("off_hi20", -10.0) >= -4.0 else 0.0))
    # 5. NSE delivery confirmation when present (up to 15 pts)
    dp = snap.get("delivery_pct")
    if dp is not None:
        if dp >= 60.0:
            score += 12.0
        elif dp >= 50.0:
            score += 8.0
        elif dp >= 40.0:
            score += 4.0
        if snap.get("delivery_trend") == "rising":
            score += 3.0
    elif snap.get("ac_pass"):
        score += 8.0
    return round(max(0.0, min(100.0, score)), 1)


def _seed_prior_watch_entry(
    symbol: str,
    df: pd.DataFrame,
    today_iso: str,
    *,
    _precomputed: Optional[dict[str, np.ndarray]] = None,
) -> Optional[dict]:
    """Cold-start helper (strictly causal — reads ONLY bars strictly before today).

    When the persistent watchlist JSON is brand new (or missing `symbol` on
    first launch), walks backwards up to COLD_START_LOOKBACK_BARS prior sessions
    to find whether `symbol` ALREADY established a clean early-accumulation base
    holding support over the last N sessions. Returns a pre-seeded entry dict
    ending at yesterday's bar (ready for today's transition check), or None.
    """
    if df is None or len(df) < 205:
        return None
    n = len(df)
    pre = _precomputed if _precomputed is not None else _precompute_causal_arrays(df)
    start_idx = max(200, n - 1 - COLD_START_LOOKBACK_BARS)
    seeded: Optional[dict] = None
    idx_vals = df.index
    for idx in range(start_idx, n - 1):  # strictly prior bars (never today!)
        snap = compute_bar_snapshot(df, _precomputed=pre, _end_idx=idx, _check_dv=False)
        if snap is None:
            seeded = None
            continue
        ts = idx_vals[idx]
        dt_iso = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else today_iso
        if seeded is None:
            if qualifies_for_watchlist(snap):
                seeded = {
                    "symbol": symbol,
                    "added_date": dt_iso,
                    "added_price": round(snap["close"], 2),
                    "added_pos52": round(snap["pos52"], 1),
                    "added_vs_ma150": round(snap["vs_ma150"], 1),
                    "support_floor": round(snap["lo20"] or snap["close"] * 0.92, 2),
                    "days_watched": 1,
                    "mf_bad_streak": 0,
                    "delivery_weak_streak": 0,
                    "last_seen_date": dt_iso,
                }
        else:
            seeded["mf_bad_streak"] = 0 if snap["mf_clean"] else seeded["mf_bad_streak"] + 1
            if check_drop_reason(seeded, snap) is not None:
                seeded = None
            else:
                seeded["days_watched"] += 1
                seeded["last_seen_date"] = dt_iso
    return seeded


# --------------------------------------------------------------------------- #
# Persistent JSON store (atomic write, idempotent on same-day refresh)
# --------------------------------------------------------------------------- #

def _empty_state() -> dict:
    return {
        "schema_version": 2,
        "last_updated_date": None,
        "active": {},             # symbol -> watchlist entry dict
        "active_buys": {},        # symbol -> persistent active BUY dict
        "cooldowns": {},          # symbol -> {"remaining_sessions": int, "reason": str, "date": str}
        "recent_drops": [],       # newest first, capped at MAX_RECENT_DROPS
        "recent_promotions": [],  # newest first, capped at MAX_RECENT_DROPS
        "recent_failed_buys": [], # newest first, capped at MAX_RECENT_DROPS
    }


def load_state(path: Optional[Path] = None) -> dict:
    p = path or WATCHLIST_PATH
    if not p.exists():
        return _empty_state()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _empty_state()
        base = _empty_state()
        base.update(raw)
        for k in ("active", "active_buys", "cooldowns"):
            if not isinstance(base.get(k), dict):
                base[k] = {}
        for k in ("recent_drops", "recent_promotions", "recent_failed_buys"):
            if not isinstance(base.get(k), list):
                base[k] = []
        base["schema_version"] = 2
        return base
    except Exception:
        log.exception("failed to read %s; starting fresh", p)
        return _empty_state()


def save_state(state: dict, path: Optional[Path] = None) -> Path:
    p = path or WATCHLIST_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return p


# --------------------------------------------------------------------------- #
# Structured numeric technical readout + Persistent Active BUY evaluation
# --------------------------------------------------------------------------- #

def build_technical_metrics(snap: dict) -> dict:
    """Compact deterministic numeric metrics for click-to-inspect UI drawer."""
    return {
        "close": _rd(snap.get("close"), 2),
        "ma20": _rd(snap.get("ma20"), 2),
        "ma50": _rd(snap.get("ma50"), 2),
        "ma50_slope_pct": _rd(snap.get("ma50_slope"), 2),
        "ma150": _rd(snap.get("ma150"), 2),
        "vs_ma50_pct": _rd(snap.get("vs_ma50"), 1),
        "vs_ma150_pct": _rd(snap.get("vs_ma150"), 1),
        "ma150_slope_pct": _rd(snap.get("ma150_slope"), 2),
        "pos_52w_pct": _rd(snap.get("pos52"), 1),
        "ret_30d_pct": _rd(snap.get("ret30"), 1),
        "ret_180d_pct": _rd(snap.get("ret180"), 1),
        "range_20d_pct": _rd((snap.get("rng20") or 0.0) * 100.0, 1),
        "base60_depth_pct": _rd(snap.get("base60_depth_pct"), 1),
        "lo60": _rd(snap.get("lo60"), 2),
        "higher_low_60d": bool(snap.get("higher_low_60d")) if "higher_low_60d" in snap else None,
        "atr_pct": _rd(snap.get("atr_pct"), 2),
        "hi20": _rd(snap.get("hi20"), 2),
        "lo20": _rd(snap.get("lo20"), 2),
        "off_hi20_pct": _rd(snap.get("off_hi20"), 1),
        "vol_ratio_50": _rd(snap.get("vol_ratio_50"), 2),
        "vol_pctile_120": _rd(snap.get("vol_pctile120"), 0),
        "vol_5_50": _rd(snap.get("vol_5_50"), 2),
        "ut_ratio": _rd(snap.get("ut_ratio"), 2),
        "obv_20d": _rd(snap.get("obv20"), 1),
        "obv_90d": _rd(snap.get("obv90"), 1),
        "ud_20d": _rd(snap.get("ud20"), 2),
        "cmf_21d": _rd(snap.get("cmf21"), 3),
        "ad_30d": _rd(snap.get("ad30"), 1),
        "ewm_10": _rd(snap.get("ewm10"), 3),
        "avwap_90": _rd(snap.get("avwap_90"), 2),
        "avwap_90_slope": _rd(snap.get("avwap_90_slope"), 2),
        "rs_60d": _rd(snap.get("rs_60d"), 1),
        "rs_120d": _rd(snap.get("rs_120d"), 1),
        "delivery_pct": _rd(snap.get("delivery_pct"), 1),
        "delivery_trend": snap.get("delivery_trend"),
        "vol_regime": snap.get("vol_regime") if volume_regime_enabled() else None,
        "intraday_buy_pct": _rd(snap.get("intraday_buy_pct"), 1) if volume_regime_enabled() else None,
        "llorente_c2": _rd(snap.get("llorente_c2"), 3) if volume_regime_enabled() else None,
        "dturn_ratio": _rd(snap.get("dturn_ratio"), 2) if volume_regime_enabled() else None,
        "flags": {
            "hr": bool(snap.get("hr_ok")),
            "dv": bool(snap.get("dv_ok")),
            "ltv": bool(snap.get("ltv_ok")),
            "mf": bool(snap.get("mf_clean")),
            "ac": bool(snap.get("ac_pass")),
            "cs": bool(snap.get("cs_pass")),
            "br": bool(snap.get("br_pass")),
            "pp": bool(snap.get("is_pocket_pivot")),
            "sb": bool(snap.get("strong_base_60d")),
        },
    }


def assess_active_buy_flow(snap: dict) -> str:
    """Return 'selling_warning' when institutional distribution appears, else 'intact'."""
    if snap.get("dv_ok") is False:
        return "selling_warning"
    if not snap.get("mf_clean"):
        return "selling_warning"
    if snap.get("delivery_weak"):
        return "selling_warning"
    obv20 = snap.get("obv20")
    cmf = snap.get("cmf21")
    if obv20 is not None and obv20 < 0.0 and cmf is not None and cmf < -0.05:
        return "selling_warning"
    avwap = snap.get("avwap_90")
    if avwap is not None and snap["close"] < avwap:
        return "selling_warning"
    return "intact"


def check_active_buy_exit(buy_entry: dict, snap: dict) -> Optional[str]:
    """Return failure/eviction reason key for a Persistent Active BUY, else None.

    Positional 3m-1y lifecycle:
      - First 10 sessions (`ACTIVE_BUY_EARLY_FAIL_DAYS`): break of 20d base
        `support_floor * 0.985` evicts immediately as `failed_breakout`.
      - After day 10: do NOT shake out multi-month leaders on shallow 20d dips
        above the 50d/150d trend; evict only on genuine structural breakdown
        (3m base floor broken, 3d distribution below 50d MA, OBV flow reversal
        below 50d MA, deep 150d MA loss < 92% or MA150 rolling over < -2%, or
        1-year 250d completion).
    """
    cl = snap["close"]
    days = int(buy_entry.get("days_since_promotion") or 0)
    support = float(buy_entry.get("support_floor") or 0.0)
    base60_floor = float(buy_entry.get("base60_floor") or 0.0)
    ma50 = snap.get("ma50")
    below_ma50 = (ma50 is None) or (cl < float(ma50))

    if days <= ACTIVE_BUY_EARLY_FAIL_DAYS:
        if support > 0 and cl < support * SUPPORT_BREAK_BUFFER:
            return "failed_breakout"
    else:
        # Structural 3-month base floor (fallback to 20d support if legacy row has no base60_floor)
        if base60_floor > 0:
            if cl < base60_floor * ACTIVE_BUY_BASE60_BREAK_MULT:
                return "failed_support"
        elif support > 0 and cl < support * SUPPORT_BREAK_BUFFER:
            return "failed_support"

    if int(buy_entry.get("mf_bad_streak") or 0) >= MF_DROP_STREAK and below_ma50:
        return "distribution_exit"
    obv90 = snap.get("obv90")
    obv20 = snap.get("obv20")
    if (obv90 is not None and obv90 < DROP_OBV90_MAX) and (obv20 is not None and obv20 < 0.0) and below_ma50:
        return "flow_reversal"
    ma150 = snap.get("ma150")
    ma150_sl = snap.get("ma150_slope")
    if (ma150 is not None and ma150 > 0 and cl < ma150 * ACTIVE_BUY_BELOW_MA150_MULT) or (
        ma150_sl is not None and ma150_sl < DROP_MA150_SLOPE_MIN
    ):
        return "trend_broken"
    if days >= ACTIVE_BUY_MAX_HOLD_DAYS:
        return "expired_horizon"
    return None


def classify_daily_entry_status(
    pct: float,
    flow_status: str,
    weekly_alert_tier: Optional[str] = None,
    *,
    is_stale: bool = False,
) -> str:
    """Actionable entry badge for a Persistent Daily Active BUY.

      - 'stale'              : missing fresh EOD bar on latest run
      - 'review'             : selling warning, weakening/exit alert, or deep
                               pullback (< -5% below trigger) — wait for fresh
                               confirmation rather than treating as SAFE ENTRY
      - 'missed_early_entry' : > +5% above trigger (extended — don't chase)
      - 'safe_entry'         : within [-5%, +5%] of trigger AND flow intact
    """
    if is_stale:
        return "stale"
    if weekly_alert_tier in ("weakening", "exit_alert") or flow_status == "selling_warning":
        return "review"
    if pct > ACTIVE_BUY_SAFE_BAND_PCT:
        return "missed_early_entry"
    if pct < ACTIVE_BUY_SAFE_LOW_PCT:
        return "review"
    return "safe_entry"


def _attach_cap_meta(row: dict) -> dict:
    """Stamp canonical SEBI market-cap category & rank onto an analysis row."""
    sym = str(row.get("symbol") or "")
    row["cap_category"] = cap_category(sym)
    row["mcap_rank"] = market_cap_rank(sym)
    return row


def _active_buy_sort_key(b: dict) -> tuple:
    """Order every Active BUY analysis by Category (LARGE -> MID -> SMALL),
    then market-cap rank ascending, then symbol."""
    return cap_sort_key(str(b.get("symbol") or ""))


def refresh_daily_active_buys_summary(watchlist_snapshot: dict) -> None:
    """Re-classify Daily Active BUY entry_status & stats after attaching
    advisory Weekly Stage-4 alerts (e.g. in orchestrator Phase 2)."""
    buys = watchlist_snapshot.get("active_buys")
    if not isinstance(buys, list):
        return
    for b in buys:
        _attach_cap_meta(b)
        is_stale = bool(b.get("stale"))
        pct = float(b.get("pct_from_trigger") or 0.0)
        flow_st = str(b.get("flow_status") or "intact")
        wk_tier = (b.get("weekly_exit_alert") or {}).get("tier")
        b["entry_status"] = classify_daily_entry_status(
            pct, flow_st, wk_tier, is_stale=is_stale,
        )
    buys.sort(key=_active_buy_sort_key)
    stats = watchlist_snapshot.get("stats")
    if isinstance(stats, dict):
        stats["safe_entry_count"] = sum(1 for b in buys if b.get("entry_status") == "safe_entry")
        stats["missed_entry_count"] = sum(1 for b in buys if b.get("entry_status") == "missed_early_entry")
        stats["review_count"] = sum(1 for b in buys if b.get("entry_status") == "review")
        stats["stale_count"] = sum(1 for b in buys if b.get("entry_status") == "stale")
        if isinstance(stats.get("by_category"), dict):
            for cat in (*CAP_CATEGORIES, "OTHER"):
                if cat in stats["by_category"]:
                    cat_buys = [b for b in buys if b.get("cap_category") == cat]
                    stats["by_category"][cat]["active_buys"] = len(cat_buys)
                    stats["by_category"][cat]["safe_entry"] = sum(
                        1 for b in cat_buys if b.get("entry_status") == "safe_entry"
                    )


def _refresh_active_buy_fields(buy_entry: dict, snap: dict) -> None:
    """Update live positional status & numeric technical metrics on an Active BUY."""
    trig_px = float(buy_entry.get("trigger_price") or snap["close"])
    cl = float(snap["close"])
    pct = ((cl / trig_px - 1.0) * 100.0) if trig_px > 0 else 0.0
    prev_peak = _num(buy_entry.get("peak_pct_since_trigger"))
    peak = max(prev_peak if prev_peak is not None else pct, pct)

    flow_status = assess_active_buy_flow(snap)
    wk_tier = (buy_entry.get("weekly_exit_alert") or {}).get("tier")

    buy_entry["current_price"] = round(cl, 2)
    buy_entry["pct_from_trigger"] = round(pct, 1)
    buy_entry["peak_pct_since_trigger"] = round(peak, 1)
    buy_entry["stale"] = False
    buy_entry["flow_status"] = flow_status
    buy_entry["entry_status"] = classify_daily_entry_status(
        pct, flow_status, wk_tier, is_stale=False,
    )
    buy_entry["safe_entry_max"] = round(trig_px * (1.0 + ACTIVE_BUY_SAFE_BAND_PCT / 100.0), 2)
    buy_entry["review_zone_20"] = round(trig_px * ACTIVE_BUY_REVIEW_20_MULT, 2)
    buy_entry["review_zone_30"] = round(trig_px * ACTIVE_BUY_REVIEW_30_MULT, 2)
    buy_entry["review_zone_25"] = round(trig_px * ACTIVE_BUY_REVIEW_25_MULT, 2)
    buy_entry["review_zone_50"] = round(trig_px * ACTIVE_BUY_REVIEW_50_MULT, 2)
    support = float(buy_entry.get("support_floor") or trig_px * 0.92)
    base60_floor = _num(buy_entry.get("base60_floor"))
    days = int(buy_entry.get("days_since_promotion") or 0)
    if days > ACTIVE_BUY_EARLY_FAIL_DAYS and base60_floor is not None and base60_floor > 0:
        buy_entry["invalidation_floor"] = round(base60_floor * ACTIVE_BUY_BASE60_BREAK_MULT, 2)
    else:
        buy_entry["invalidation_floor"] = round(support * SUPPORT_BREAK_BUFFER, 2)
    buy_entry["avwap_90"] = _rd(snap.get("avwap_90"), 2)
    buy_entry["rs_60d"] = _rd(snap.get("rs_60d"), 1)
    buy_entry["rs_120d"] = _rd(snap.get("rs_120d"), 1)
    buy_entry["base60_depth_pct"] = _rd(snap.get("base60_depth_pct"), 1)
    buy_entry["obv_20d"] = _rd(snap.get("obv20"), 1)
    buy_entry["obv_90d"] = _rd(snap.get("obv90"), 1)
    buy_entry["cmf_21d"] = _rd(snap.get("cmf21"), 3)
    buy_entry["delivery_pct"] = _rd(snap.get("delivery_pct"), 1)
    buy_entry["delivery_trend"] = snap.get("delivery_trend")
    buy_entry["metrics"] = build_technical_metrics(snap)


def _discover_missed_eod_dates(
    results: list[PipelineResult],
    last_updated_date: Optional[str],
    today_iso: str,
) -> list[str]:
    """Return sorted completed EOD dates strictly between (last_updated_date, today_iso).

    Enables zero-extra-network causal replay when the user opens Stockiya on any
    day of the week (weekday or weekend) after missing 1..15 sessions.
    """
    if not last_updated_date or last_updated_date >= today_iso:
        return []
    dates: set[str] = set()
    for res in results:
        df = getattr(res, "ohlcv", None)
        if df is None or df.empty or len(df) < 200:
            continue
        try:
            tail = df.index[-40:]
            for ts in tail:
                if hasattr(ts, "strftime"):
                    iso = ts.strftime("%Y-%m-%d")
                    if last_updated_date < iso < today_iso:
                        dates.add(iso)
        except Exception:
            continue
    ordered = sorted(dates)
    if len(ordered) > MAX_REPLAY_SESSIONS:
        ordered = ordered[-MAX_REPLAY_SESSIONS:]
    return ordered


def _step_single_day(
    *,
    day_iso: str,
    by_sym: dict[str, PipelineResult],
    active: dict[str, dict],
    active_buys: dict[str, dict],
    cooldowns: dict[str, dict],
    is_cold_start: bool,
    same_day_rerun: bool,
    use_live_stages: bool,
    delivery_lookup: dict[str, Optional[dict]],
    index_close: Optional[pd.Series],
    precomputed_by_sym: Optional[dict[str, dict[str, np.ndarray]]] = None,
    latest_universe_bar: Optional[str] = None,
    latest_bar_by_sym: Optional[dict[str, str]] = None,
    prior_updated_date: Optional[str] = None,
) -> tuple[list[tuple[PipelineResult, dict]], list[dict], list[dict], list[dict], list[str]]:
    """Execute one strictly causal trading-day transition across all symbols."""
    # Decrement cooldowns once per new trading day
    if not same_day_rerun:
        for sym in list(cooldowns.keys()):
            rem = int(cooldowns[sym].get("remaining_sessions") or 0) - 1
            if rem <= 0:
                cooldowns.pop(sym, None)
            else:
                cooldowns[sym] = {**cooldowns[sym], "remaining_sessions": rem}

    promoted_pairs: list[tuple[PipelineResult, dict]] = []
    promoted_today: list[dict] = []
    dropped_today: list[dict] = []
    failed_buys_today: list[dict] = []
    added_today: list[str] = []

    cutoff_ts = None
    if not use_live_stages:
        try:
            cutoff_ts = pd.Timestamp(day_iso)
        except Exception:
            cutoff_ts = None

    for sym, res in by_sym.items():
        df_full = getattr(res, "ohlcv", None)
        if df_full is None or df_full.empty or len(df_full) < 200:
            continue

        pre = precomputed_by_sym.get(sym) if precomputed_by_sym is not None else None
        end_idx: Optional[int] = None
        if use_live_stages:
            sym_bar = (
                latest_bar_by_sym.get(sym)
                if latest_bar_by_sym is not None
                else (
                    df_full.index[-1].strftime("%Y-%m-%d")
                    if hasattr(df_full.index[-1], "strftime")
                    else None
                )
            )
            # Gate stale/lagging bars BEFORE advancing state so yesterday's bar
            # can NEVER increment watch days or promote a BUY on `day_iso`.
            if latest_universe_bar is not None and sym_bar is not None and sym_bar < latest_universe_bar:
                continue
            if (
                not same_day_rerun
                and prior_updated_date is not None
                and sym_bar is not None
                and sym_bar == prior_updated_date
                and sym_bar < day_iso
            ):
                continue
            _prior_rec = active_buys.get(sym) or active.get(sym)
            if (
                _prior_rec is not None
                and sym_bar is not None
                and sym_bar < day_iso
                and _prior_rec.get("last_seen_date") == sym_bar
            ):
                continue
            df = df_full
            end_idx = len(df_full) - 1
            stage_res = getattr(res, "stage_results", None)
            deliv = delivery_lookup.get(sym)
        else:
            if cutoff_ts is None:
                continue
            try:
                idx = df_full.index
                if getattr(idx, "tz", None) is not None:
                    cmp_ts = cutoff_ts.tz_localize(idx.tz)
                else:
                    cmp_ts = cutoff_ts
                pos = int(idx.searchsorted(cmp_ts, side="right")) - 1
            except Exception:
                continue
            if pos < 199:
                continue
            last_ts = df_full.index[pos]
            last_dt = last_ts.strftime("%Y-%m-%d") if hasattr(last_ts, "strftime") else None
            if last_dt != day_iso:
                continue
            df = df_full
            end_idx = pos
            stage_res = None
            deliv = delivery_lookup.get(sym)

        snap = compute_bar_snapshot(
            df, stage_res, deliv, index_close=index_close,
            _precomputed=pre, _end_idx=end_idx,
        )
        if snap is None:
            continue

        company = (res.snapshot or {}).get("company") or sym
        sector = (res.snapshot or {}).get("sector") or ""

        # ---- Branch 0: Persistent Active BUY tracking ----
        buy_entry = active_buys.get(sym)
        if buy_entry is not None:
            already_counted = buy_entry.get("last_seen_date") == day_iso
            if not already_counted:
                buy_entry["days_since_promotion"] = int(buy_entry.get("days_since_promotion") or 0) + 1
                buy_entry["mf_bad_streak"] = (
                    0 if snap["mf_clean"] else int(buy_entry.get("mf_bad_streak") or 0) + 1
                )
            exit_reason = check_active_buy_exit(buy_entry, snap)
            if exit_reason is not None:
                trig_px = float(buy_entry.get("trigger_price") or snap["close"])
                chg_pct = ((snap["close"] / trig_px - 1.0) * 100.0) if trig_px > 0 else 0.0
                fail_rec = {
                    "symbol": sym,
                    "company": company,
                    "sector": sector,
                    "source": "active_buy",
                    "added_date": buy_entry.get("promoted_date"),
                    "promoted_date": buy_entry.get("promoted_date"),
                    "dropped_date": day_iso,
                    "days_watched": int(buy_entry.get("days_since_promotion") or 1),
                    "added_price": round(trig_px, 2),
                    "drop_price": round(snap["close"], 2),
                    "change_pct": round(chg_pct, 1),
                    "reason": exit_reason,
                    "reason_label": _DROP_REASON_LABELS.get(exit_reason, exit_reason),
                }
                failed_buys_today.append(fail_rec)
                if exit_reason != "expired_horizon":
                    dropped_today.append(fail_rec)
                active_buys.pop(sym, None)
                cooldowns[sym] = {
                    "remaining_sessions": DROP_REENTRY_COOLDOWN_DAYS,
                    "reason": exit_reason,
                    "date": day_iso,
                }
                continue

            buy_entry["last_seen_date"] = day_iso
            buy_entry["company"] = company
            buy_entry["sector"] = sector
            _refresh_active_buy_fields(buy_entry, snap)
            active_buys[sym] = buy_entry
            continue

        entry = active.get(sym)
        # On cold start, seed prior clean base days strictly from prior bars
        if entry is None and is_cold_start and sym not in cooldowns:
            entry = _seed_prior_watch_entry(sym, df, day_iso, _precomputed=pre)
            if entry is not None:
                entry["company"] = company
                entry["sector"] = sector

        # ---- Branch A: Already actively watched ----
        if entry is not None:
            already_counted_today = entry.get("last_seen_date") == day_iso

            # 1. Check PROMOTE -> BUY
            trig = check_promotion_trigger(entry, snap)
            if trig is not None:
                w_score = compute_watch_score(snap, int(entry["days_watched"]))
                origin = {
                    "added_date": entry["added_date"],
                    "added_price": entry["added_price"],
                    "days_watched": int(entry["days_watched"]),
                    "trigger_kind": trig,
                    "support_floor": entry["support_floor"],
                    "pivot_high": _rd(snap.get("hi20"), 2),
                    "added_pos52": entry.get("added_pos52"),
                    "added_vs_ma150": entry.get("added_vs_ma150"),
                    "vol_ratio_50": _rd(snap.get("vol_ratio_50"), 2),
                    "watch_score": w_score,
                }
                promoted_pairs.append((res, origin))
                promoted_today.append({
                    "symbol": sym,
                    "company": company,
                    "sector": sector,
                    "promoted_date": day_iso,
                    "entry_price": round(snap["close"], 2),
                    **origin,
                })
                # Promote into Persistent Active BUY Board (stays live up to 1 year!)
                new_buy = {
                    "symbol": sym,
                    "company": company,
                    "sector": sector,
                    "promoted_date": day_iso,
                    "trigger_price": round(snap["close"], 2),
                    "trigger_kind": trig,
                    "added_date": entry["added_date"],
                    "added_price": entry["added_price"],
                    "days_watched": int(entry["days_watched"]),
                    "support_floor": entry["support_floor"],
                    "base60_floor": _rd(snap.get("lo60"), 2) or entry["support_floor"],
                    "pivot_high": _rd(snap.get("hi20"), 2),
                    "watch_score": w_score,
                    "days_since_promotion": 0,
                    "peak_pct_since_trigger": 0.0,
                    "mf_bad_streak": 0,
                    "last_seen_date": day_iso,
                }
                _refresh_active_buy_fields(new_buy, snap)
                active_buys[sym] = new_buy

                active.pop(sym, None)
                cooldowns[sym] = {
                    "remaining_sessions": PROMO_REENTRY_COOLDOWN_DAYS,
                    "reason": "promoted",
                    "date": day_iso,
                }
                continue

            # 2. Update hysteresis streaks & check DROP invalidations
            if not already_counted_today:
                entry["mf_bad_streak"] = 0 if snap["mf_clean"] else int(entry.get("mf_bad_streak") or 0) + 1
                entry["delivery_weak_streak"] = (
                    int(entry.get("delivery_weak_streak") or 0) + 1
                    if snap.get("delivery_weak")
                    else 0
                )

            drop_key = check_drop_reason(entry, snap)
            if drop_key is not None:
                added_px = float(entry.get("added_price") or snap["close"])
                chg_pct = ((snap["close"] / added_px - 1.0) * 100.0) if added_px > 0 else 0.0
                drop_rec = {
                    "symbol": sym,
                    "company": company,
                    "sector": sector,
                    "source": "watchlist",
                    "added_date": entry.get("added_date"),
                    "dropped_date": day_iso,
                    "days_watched": int(entry.get("days_watched") or 1),
                    "added_price": round(added_px, 2),
                    "drop_price": round(snap["close"], 2),
                    "change_pct": round(chg_pct, 1),
                    "reason": drop_key,
                    "reason_label": _DROP_REASON_LABELS.get(drop_key, drop_key),
                }
                dropped_today.append(drop_rec)
                active.pop(sym, None)
                cooldowns[sym] = {
                    "remaining_sessions": DROP_REENTRY_COOLDOWN_DAYS,
                    "reason": drop_key,
                    "date": day_iso,
                }
                continue

            # 3. Still healthy -> keep watching
            if not already_counted_today:
                entry["days_watched"] = int(entry.get("days_watched") or 0) + 1
            entry["last_seen_date"] = day_iso
            entry["company"] = company
            entry["sector"] = sector
            _refresh_display_fields(entry, snap)
            active[sym] = entry
            continue

        # ---- Branch B: Not yet watched -> check QUALIFY ----
        if sym in cooldowns:
            continue
        if qualifies_for_watchlist(snap):
            new_entry = {
                "symbol": sym,
                "company": company,
                "sector": sector,
                "added_date": day_iso,
                "added_price": round(snap["close"], 2),
                "added_pos52": round(snap["pos52"], 1),
                "added_vs_ma150": round(snap["vs_ma150"], 1),
                "support_floor": round(snap["lo20"] or snap["close"] * 0.92, 2),
                "days_watched": 1,
                "mf_bad_streak": 0,
                "delivery_weak_streak": 0,
                "last_seen_date": day_iso,
            }
            _refresh_display_fields(new_entry, snap)
            active[sym] = new_entry
            added_today.append(sym)

    return promoted_pairs, promoted_today, dropped_today, failed_buys_today, added_today


# --------------------------------------------------------------------------- #
# Main daily transition — called once per orchestrator run (with any-day replay)
# --------------------------------------------------------------------------- #

def update_watchlist_from_run(
    *,
    today_iso: str,
    results: list[PipelineResult],
    delivery_lookup: Optional[dict[str, dict]] = None,
    index_close: Optional[pd.Series] = None,
    state_path: Optional[Path] = None,
    persist: bool = True,
) -> tuple[list[tuple[PipelineResult, dict]], dict]:
    """Run causal EOD transitions over all scanned PipelineResults.

    Automatically replays any missed completed EOD trading days strictly between
    `state["last_updated_date"]` and `today_iso` in chronological order using the
    already-fetched OHLCV frames (zero extra network calls), so opening Stockiya
    on any weekday or weekend never misses mid-week Watchlist or BUY transitions.
    """
    state = load_state(state_path)
    last_updated = state.get("last_updated_date")
    is_cold_start = last_updated is None
    same_day_rerun = last_updated == today_iso

    active: dict[str, dict] = dict(state.get("active") or {})
    active_buys: dict[str, dict] = dict(state.get("active_buys") or {})
    cooldowns: dict[str, dict] = dict(state.get("cooldowns") or {})
    by_sym: dict[str, PipelineResult] = {r.symbol: r for r in results}

    # Any-day multi-session causal replay for missed trading days
    replayed_dates = _discover_missed_eod_dates(results, last_updated, today_iso)

    def _map_delivery_batch(batch: dict[str, dict]) -> dict[str, Optional[dict]]:
        mapped: dict[str, Optional[dict]] = {}
        for sym in by_sym:
            adv = batch.get(sym)
            if adv is None and not sym.upper().endswith(".NS"):
                adv = batch.get(f"{sym.upper()}.NS")
            mapped[sym] = adv
        return mapped

    # Resolve delivery advisories ONCE (point-in-time per replayed date when
    # replaying missed sessions, so live and catch-up replay see identical data).
    delivery_corpus = None
    if delivery_lookup is None:
        delivery_lookup = {}
        try:
            from . import delivery as _deliv_mod
            if replayed_dates:
                delivery_corpus = _deliv_mod.load_delivery_corpus()
                delivery_lookup = _map_delivery_batch(
                    _deliv_mod.advisories_from_corpus(delivery_corpus, as_of_iso=today_iso)
                )
            else:
                delivery_lookup = _map_delivery_batch(
                    _deliv_mod.all_advisories(as_of_iso=today_iso)
                )
        except Exception:
            delivery_lookup = {}

    # Precompute strictly causal arrays once per symbol (reused by replay & cold-start)
    precomputed_by_sym: dict[str, dict[str, np.ndarray]] = {}
    latest_bar_by_sym: dict[str, str] = {}
    latest_universe_bar: Optional[str] = None
    for sym, res in by_sym.items():
        df_full = getattr(res, "ohlcv", None)
        if df_full is not None and not df_full.empty and len(df_full) >= 200:
            try:
                precomputed_by_sym[sym] = _precompute_causal_arrays(df_full)
                last_ts = df_full.index[-1]
                if hasattr(last_ts, "strftime"):
                    b_iso = last_ts.strftime("%Y-%m-%d")
                    latest_bar_by_sym[sym] = b_iso
                    if latest_universe_bar is None or b_iso > latest_universe_bar:
                        latest_universe_bar = b_iso
            except Exception:
                pass

    replayed_drops: list[dict] = []
    replayed_promos: list[dict] = []
    replayed_failed_buys: list[dict] = []

    for r_iso in replayed_dates:
        if delivery_corpus is not None:
            from .delivery import advisories_from_corpus
            replay_deliv_lookup = _map_delivery_batch(
                advisories_from_corpus(delivery_corpus, as_of_iso=r_iso)
            )
        else:
            replay_deliv_lookup = delivery_lookup
        _, r_promos, r_drops, r_fails, _ = _step_single_day(
            day_iso=r_iso,
            by_sym=by_sym,
            active=active,
            active_buys=active_buys,
            cooldowns=cooldowns,
            is_cold_start=False,
            same_day_rerun=False,
            use_live_stages=False,
            delivery_lookup=replay_deliv_lookup,
            index_close=index_close,
            precomputed_by_sym=precomputed_by_sym,
        )
        replayed_drops = r_drops + replayed_drops
        replayed_promos = r_promos + replayed_promos
        replayed_failed_buys = r_fails + replayed_failed_buys

    if replayed_dates:
        log.info(
            "  Accumulation Watchlist replayed %d missed session(s) (%s..%s): "
            "+%d promo, %d drop, %d failed buy",
            len(replayed_dates),
            replayed_dates[0],
            replayed_dates[-1],
            len(replayed_promos),
            len(replayed_drops),
            len(replayed_failed_buys),
        )

    # Final live EOD step for `today_iso`
    promoted_pairs, promoted_today, dropped_today, failed_buys_today, added_today = _step_single_day(
        day_iso=today_iso,
        by_sym=by_sym,
        active=active,
        active_buys=active_buys,
        cooldowns=cooldowns,
        is_cold_start=is_cold_start and not replayed_dates,
        same_day_rerun=same_day_rerun and not replayed_dates,
        use_live_stages=True,
        delivery_lookup=delivery_lookup,
        index_close=index_close,
        precomputed_by_sym=precomputed_by_sym,
        latest_universe_bar=latest_universe_bar,
        latest_bar_by_sym=latest_bar_by_sym,
        prior_updated_date=last_updated,
    )

    # Sort promoted candidates strongest-first (breakout > pocket_pivot, then watch_score + composite)
    promoted_pairs.sort(
        key=lambda pair: (
            1 if pair[1].get("trigger_kind") == "breakout" else 0,
            float(pair[1].get("watch_score") or 0.0),
            float(getattr(pair[0], "composite_score", 0.0) or 0.0),
        ),
        reverse=True,
    )

    # Mark any Persistent Active BUY whose data went stale (missing from this
    # run, lagging behind the universe's latest EOD bar, or unchanged from the
    # prior session) as `stale` so it never retains a stale green SAFE_ENTRY badge.
    for sym, b in active_buys.items():
        sym_bar = latest_bar_by_sym.get(sym)
        unchanged_prior_bar = (
            not same_day_rerun
            and last_updated is not None
            and sym_bar is not None
            and sym_bar == last_updated
            and sym_bar < today_iso
        )
        is_stale = (
            b.get("last_seen_date") != today_iso
            or unchanged_prior_bar
            or (latest_universe_bar is not None and sym_bar is not None and sym_bar < latest_universe_bar)
        )
        b["stale"] = is_stale
        if is_stale:
            b["entry_status"] = "stale"
        else:
            b["entry_status"] = classify_daily_entry_status(
                float(b.get("pct_from_trigger") or 0.0),
                str(b.get("flow_status") or "intact"),
                (b.get("weekly_exit_alert") or {}).get("tier"),
                is_stale=False,
            )

    # Stamp canonical market-cap category & rank onto every active BUY and watchlist row
    for b in active_buys.values():
        _attach_cap_meta(b)
    for e in active.values():
        _attach_cap_meta(e)

    # Order Persistent Active BUYs by Category (LARGE -> MID -> SMALL), then Market-Cap Rank / Stock
    active_buys_sorted = sorted(
        active_buys.values(),
        key=_active_buy_sort_key,
    )

    min_days = effective_min_watch_days()
    # Select top watch display candidates by quality, then order cleanly by Category & Stock
    active_by_quality = sorted(
        active.values(),
        key=lambda e: (
            1 if int(e.get("days_watched") or 0) >= min_days else 0,
            float(e.get("watch_score") or 0.0),
            -(abs(float(e.get("distance_to_pivot_pct") or 99.0))),
        ),
        reverse=True,
    )
    active_sorted = sorted(
        active_by_quality[:MAX_ACTIVE_DISPLAY],
        key=lambda e: cap_sort_key(str(e.get("symbol") or "")),
    )

    # Update rolling history logs (deduplicated by symbol+date on same-day refresh)
    new_drops_all = dropped_today + replayed_drops
    new_drop_keys = {(d.get("dropped_date"), d.get("symbol")) for d in new_drops_all}
    prior_drops = [
        d for d in (state.get("recent_drops") or [])
        if (d.get("dropped_date"), d.get("symbol")) not in new_drop_keys
    ]
    recent_drops = [_attach_cap_meta(dict(d)) for d in (new_drops_all + prior_drops)[:MAX_RECENT_DROPS]]

    new_promos_all = promoted_today + replayed_promos
    new_promo_keys = {(p.get("promoted_date"), p.get("symbol")) for p in new_promos_all}
    prior_promos = [
        p for p in (state.get("recent_promotions") or [])
        if (p.get("promoted_date"), p.get("symbol")) not in new_promo_keys
    ]
    recent_promotions = [_attach_cap_meta(dict(p)) for p in (new_promos_all + prior_promos)[:MAX_RECENT_DROPS]]

    new_fails_all = failed_buys_today + replayed_failed_buys
    new_fail_keys = {(f.get("dropped_date"), f.get("symbol")) for f in new_fails_all}
    prior_fails = [
        f for f in (state.get("recent_failed_buys") or [])
        if (f.get("dropped_date"), f.get("symbol")) not in new_fail_keys
    ]
    recent_failed_buys = [_attach_cap_meta(dict(f)) for f in (new_fails_all + prior_fails)[:MAX_RECENT_DROPS]]
    promoted_today = [_attach_cap_meta(dict(p)) for p in promoted_today]
    dropped_today = [_attach_cap_meta(dict(d)) for d in dropped_today]
    failed_buys_today = [_attach_cap_meta(dict(f)) for f in failed_buys_today]

    # If ZERO symbols had a fresh bar beyond `last_updated`, keep `last_updated`
    # untouched so when fresh EOD data arrives tomorrow, the missed date still replays.
    all_bars_stale = (
        not same_day_rerun
        and last_updated is not None
        and latest_universe_bar is not None
        and latest_universe_bar == last_updated
        and latest_universe_bar < today_iso
    )
    persisted_updated_date = last_updated if all_bars_stale else today_iso

    new_state = {
        "schema_version": 2,
        "last_updated_date": persisted_updated_date,
        "updated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "active": active,
        "active_buys": active_buys,
        "cooldowns": cooldowns,
        "recent_drops": recent_drops,
        "recent_promotions": recent_promotions,
        "recent_failed_buys": recent_failed_buys,
    }
    if persist:
        save_state(new_state, state_path)

    armed_count = sum(1 for e in active_by_quality if int(e.get("days_watched") or 0) >= min_days)
    safe_entry_cnt = sum(1 for b in active_buys_sorted if b.get("entry_status") == "safe_entry")
    missed_entry_cnt = sum(1 for b in active_buys_sorted if b.get("entry_status") == "missed_early_entry")
    review_cnt = sum(1 for b in active_buys_sorted if b.get("entry_status") == "review")
    stale_cnt = sum(1 for b in active_buys_sorted if b.get("entry_status") == "stale")
    by_category = {}
    for cat in (*CAP_CATEGORIES, "OTHER"):
        c_buys = [b for b in active_buys_sorted if b.get("cap_category") == cat]
        c_watch = [e for e in active_by_quality if e.get("cap_category") == cat]
        if cat != "OTHER" or c_buys or c_watch:
            by_category[cat] = {
                "active_buys": len(c_buys),
                "safe_entry": sum(1 for b in c_buys if b.get("entry_status") == "safe_entry"),
                "watch": len(c_watch),
                "armed": sum(1 for e in c_watch if int(e.get("days_watched") or 0) >= min_days),
            }
    closest = None
    armed_list = [e for e in active_by_quality if int(e.get("days_watched") or 0) >= min_days]
    if armed_list:
        closest_entry = max(armed_list, key=lambda e: float(e.get("distance_to_pivot_pct") or -99.0))
        closest = {
            "symbol": closest_entry["symbol"],
            "cap_category": closest_entry.get("cap_category"),
            "mcap_rank": closest_entry.get("mcap_rank"),
            "distance_to_pivot_pct": closest_entry.get("distance_to_pivot_pct"),
            "pivot_high": closest_entry.get("pivot_high"),
        }

    snapshot = {
        "date": today_iso,
        "min_watch_days": min_days,
        "max_watch_days": MAX_WATCH_DAYS,
        "max_hold_days": ACTIVE_BUY_MAX_HOLD_DAYS,
        "safe_entry_band_pct": ACTIVE_BUY_SAFE_BAND_PCT,
        "active_buys": active_buys_sorted,
        "active": active_sorted,
        "promoted_today": promoted_today,
        "dropped_today": dropped_today,
        "failed_buys_today": failed_buys_today,
        "recent_drops": recent_drops[:12],
        "recent_promotions": recent_promotions[:12],
        "recent_failed_buys": recent_failed_buys[:10],
        "replayed_dates": replayed_dates,
        "stats": {
            "active_buys_total": len(active_buys_sorted),
            "safe_entry_count": safe_entry_cnt,
            "missed_entry_count": missed_entry_cnt,
            "review_count": review_cnt,
            "stale_count": stale_cnt,
            "failed_buys_today": len(failed_buys_today),
            "replayed_sessions": len(replayed_dates),
            "active_total": len(active_by_quality),
            "armed_for_breakout": armed_count,
            "building_base": len(active_by_quality) - armed_count,
            "added_today": len(added_today),
            "dropped_today": len(dropped_today),
            "promoted_today": len(promoted_today),
            "closest_to_pivot": closest,
            "by_category": by_category,
        },
    }
    return promoted_pairs, snapshot


def _refresh_display_fields(entry: dict, snap: dict) -> None:
    """Attach live display metrics onto a watchlist entry (mutates in place)."""
    days = int(entry.get("days_watched") or 1)
    entry["current_price"] = round(snap["close"], 2)
    entry["pivot_high"] = _rd(snap.get("hi20"), 2)
    entry["distance_to_pivot_pct"] = _rd(snap.get("off_hi20"), 2)
    entry["pos_52w_pct"] = _rd(snap.get("pos52"), 1)
    entry["vs_ma150_pct"] = _rd(snap.get("vs_ma150"), 1)
    entry["atr_pct"] = _rd(snap.get("atr_pct"), 2)
    entry["range_20d_pct"] = _rd((snap.get("rng20") or 0.0) * 100.0, 1)
    entry["obv_20d"] = _rd(snap.get("obv20"), 1)
    entry["obv_90d"] = _rd(snap.get("obv90"), 1)
    entry["cmf_21d"] = _rd(snap.get("cmf21"), 3)
    entry["avwap_90"] = _rd(snap.get("avwap_90"), 2)
    entry["rs_60d"] = _rd(snap.get("rs_60d"), 1)
    entry["higher_low"] = bool(snap.get("higher_low"))
    entry["base60_depth_pct"] = _rd(snap.get("base60_depth_pct"), 1)
    entry["higher_low_60d"] = bool(snap.get("higher_low_60d"))
    entry["strong_base_60d"] = bool(snap.get("strong_base_60d"))
    entry["rs_120d"] = _rd(snap.get("rs_120d"), 1)
    entry["delivery_pct"] = _rd(snap.get("delivery_pct"), 1)
    entry["delivery_trend"] = snap.get("delivery_trend")
    entry["armed"] = days >= effective_min_watch_days()
    entry["watch_score"] = compute_watch_score(snap, days)
    added_px = float(entry.get("added_price") or snap["close"])
    entry["since_added_pct"] = round((snap["close"] / added_px - 1.0) * 100.0, 1) if added_px > 0 else 0.0
    entry["metrics"] = build_technical_metrics(snap)
