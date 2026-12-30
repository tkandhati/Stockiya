"""Parallel Weekly Self-Normalized Accumulation Engine + Weinstein Stage-4 E3 Exit Monitor.

Design contract (2026-12-21, upgraded 2026-12-25 for 3m-1y positional momentum):
  * Runs IN PARALLEL alongside the live Daily Accumulation Watchlist (does NOT
    replace live BUY rules). Reversible via `STOCKYA_WEEKLY_ENGINE=0`.
  * Completed weeks ONLY: resamples daily OHLCV to Friday-ending weeks (`W-FRI`)
    and drops any in-progress Mon-Thu partial week so partial weekly volume never
    distorts benchmarks or triggers.
  * Strictly self-excluding benchmarks: breakout week `w` is excluded from its
    own 13-week ceiling (`hi13w_prev`), 4-week tightness (`prior_rng4w` & prior
    52w distribution), 10-week median volume (`vol_med10`), 52-week volume
    percentile (`vol_pctile52`), 10-week max red-week volume (Weekly Pocket
    Pivot), and prior 8-week base-floor integrity (`wks_above_ma30_8 >= 6`).
    Zero fixed raw-% breakout cap (no volatility bias).
  * 2-Tier Weinstein Stage-4 Positional Exit Monitor (`evaluate_weekly_exit_alert`,
    toggle `STOCKYA_STAGE4_POSITIONAL_EXIT=1`; `=0` restores legacy E2):
      - `intact`     (green) : weekly trend & institutional volume intact
      - `weakening`  (amber) : hold & review (1st test of 30w MA, weak week(s)
        < 10w MA, 2+ dist weeks in 6w, or close < AVWAP-26w — prevents premature
        shakeout during routine Stage-2 index pullbacks)
      - `exit_alert` (red)   : review for exit next tradable session (confirmed
        Weinstein Stage-4 breakdown: >=2w < 30w MA with flat/falling 30w MA,
        >=3w < 30w MA with negative 20w OBV, >=2w < 0.94*30w MA with negative
        10w CMF, or confirmed Stage-3 distribution >=3 dist weeks in 6w < 10w MA
        with negative CMF-10w AND OBV-20w)
  * Display-only Weekly NSE Delivery % (`sum(deliverable)/sum(traded) * 100`
    from `backend/delivery.py`) and read-only RS-13w/26w + 12w base depth:
    shown in the metrics drawer, NEVER veto a BUY.
"""
from __future__ import annotations

import json
import logging
import math
import os
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .indicators import intraday_buy_vol_share_arrays
from .pipeline import PipelineResult
from .strict_shield import dump_memory_enabled, intraday_guard_enabled
from .universe import (
    CAP_CATEGORIES,
    cap_category,
    cap_sort_key,
    market_cap_rank,
)

log = logging.getLogger("weekly_accumulation")
IST = ZoneInfo("Asia/Kolkata")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
WEEKLY_STATE_PATH = _DATA_DIR / "weekly_accumulation.json"

# --------------------------------------------------------------------------- #
# Frozen tunable constants — all fix points live here
# --------------------------------------------------------------------------- #

# Hygiene (liquid non-circuit-locked NSE stocks)
MIN_WEEKLY_TURNOVER_CR: float = 2.0        # >= Rs 2 Cr median weekly turnover
MIN_WEEKLY_MED_RANGE_PCT: float = 2.5      # rejects 0.4-1.4% circuit-locked penny names

# Stage-2 & non-parabolic bounds (dimensionless / broad guards; no fixed breakout-week % cap)
MAX_VS_MA10_PCT: float = 14.0              # not chasing >14% above 10w MA
MAX_RET_26W_PCT: float = 65.0              # not chasing >65% 6-month vertical run
MAX_RET_4W_PCT: float = 25.0               # not chasing >25% 1-month spike

# Self-normalized base tightness & multi-week institutional accumulation
MAX_RNG4W_PCTILE: float = 50.0             # prior 4w range in tightest 50% of own 52w history
MAX_RNG4W_OVER_WATR: float = 2.3           # OR <= 2.3x own weekly ATR
MIN_WEEKS_ABOVE_MA30_IN_8W: int = 6        # >= 6 of strictly prior 8 weeks >= 30w MA (strong base floor)
MIN_UD_10W: float = 1.15                   # 10w up-week vol / down-week vol >= 1.15
MIN_CMF_10W: float = 0.0                   # non-negative 10w Chaikin money flow

# Breakout week confirmation (self-excluding benchmarks)
MIN_VOL_PCTILE_52W: float = 70.0           # weekly vol >= 70th pctile of strictly prior 52w
MIN_VOL_RATIO_MED10: float = 1.25          # >= 1.25x strictly prior 10w median vol
MAX_VOL_RATIO_MED10: float = 4.50          # anti-climax exhaustion cap
MIN_WEEKLY_CLOSE_LOC: float = 0.60         # closes in upper 40% of weekly range
WATCH_MAX_BELOW_CEIL_PCT: float = -10.0    # weekly watchlist: within 10% below 13w ceiling

# Opt-in Strict Shield Rules 1 & 2 constants (STOCKYA_STRICT_DIST_SHIELD=1;
# default OFF — zero impact on frozen 2026-12-25 baseline).
SHIELD_MIN_WEEKLY_BUY_SHARE_10W: float = 45.0  # Rule 1: 10w Mon->Fri buy volume share > 45%
SHIELD_MAX_ENTRY_DIST_WEEKS_6W: int = 1        # Rule 2: <= 1 heavy red dist week in trailing 6w

# Persistent Weekly Active BUY lifecycle (3-month to 1-year positional horizon)
WEEKLY_SAFE_BAND_PCT: float = 5.0          # <= +5% vs trigger upper bound of safe_entry
WEEKLY_SAFE_LOW_PCT: float = -5.0          # < -5% below trigger downgrades to review
WEEKLY_MAX_HOLD_WEEKS: int = 52            # track intact Stage-2 positional winners up to 1 year (52w)
WEEKLY_REVIEW_25_MULT: float = 1.25        # +25% positional milestone (review, not auto-exit)
WEEKLY_REVIEW_50_MULT: float = 1.50        # +50% multi-bagger milestone (review, not auto-exit)
WEEKLY_COOLDOWN_WEEKS: int = 8             # prevent duplicate re-firing on same base
MAX_WEEKLY_REPLAY_WEEKS: int = 12          # causal replay cap when opened after a gap
MAX_WEEKLY_WATCH_DISPLAY: int = 20
MAX_WEEKLY_RECENT_EXITS: int = 15

# Weinstein Stage-4 E3 & legacy E2 Volume-Weakening Alert constants
DIST_WEEK_MAX_CLOC: float = 0.40           # red week closing in bottom 40% of weekly range
DIST_WEEK_MIN_VOL_RATIO: float = 1.15      # with >= 1.15x prior 10w median volume
DEEP_BELOW_MA30_MULT: float = 0.94         # >= 6% below 30w MA for 2w with negative CMF

_EXIT_REASON_LABELS: dict[str, str] = {
    # Weinstein Stage-4 E3 positional alerts (default 2026-12-25)
    "stage4_30w_rollover": "Stage-4: 2w < 30w MA (MA30 rolling over)",
    "3w_below_30w_obv_neg": "Stage-4: 3w < 30w MA (OBV-20w negative)",
    "2w_deep_below_30w": "Stage-4: 2w deep < 30w MA (-6%, CMF < 0)",
    "stage3_dist_dump": "Stage-3 dist: 3+ red vol wks < 10w MA (CMF & OBV < 0)",
    "1w_test_30wMA": "Testing 30w MA (hold & review)",
    "weak_below_10wMA": "Weak below 10w MA (hold & review)",
    "expired_52w": "Completed 52w (1y) positional window",
    # Legacy E2 alerts (preserved for STOCKYA_STAGE4_POSITIONAL_EXIT=0 & historical logs)
    "2w_vol_weak_below_10wMA": "2w weak volume < 10w MA",
    "lost_30wMA_floor": "Weekly close < 30w MA floor",
    "2w_flow_reversal_avwap": "2w negative CMF+OBV < AVWAP",
    "3_dist_weeks_in_6w": "3+ dist weeks in 6w (< 10w MA)",
    "floor_broken": "Broke 4w base floor",
    "1w_weak_below_10wMA": "1st weak week < 10w MA (review)",
    "dist_buildup_6w": "2+ dist weeks in 6w (review)",
    "below_avwap_26w": "Closed below AVWAP-26w (review)",
    "expired_26w": "Completed 26w tracking window",
}


def enabled() -> bool:
    """Default ON; set STOCKYA_WEEKLY_ENGINE=0 to disable the parallel weekly pilot."""
    return os.environ.get("STOCKYA_WEEKLY_ENGINE", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def pocket_pivot_enabled() -> bool:
    """Default ON; set STOCKYA_WEEKLY_POCKET_PIVOT=0 to test W-A without Weekly PP."""
    return os.environ.get("STOCKYA_WEEKLY_POCKET_PIVOT", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def stage4_exit_enabled() -> bool:
    """Default ON (2026-12-25): Weinstein Stage-4 E3 positional exit monitor
    (demotes 10w MA dips to amber so 3m-1y leaders survive normal index pullbacks).
    Set STOCKYA_STAGE4_POSITIONAL_EXIT=0 to revert to legacy E2 (2w < 10w MA = red).
    """
    return os.environ.get("STOCKYA_STAGE4_POSITIONAL_EXIT", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def base_floor_guard_enabled() -> bool:
    """Default ON (2026-12-25): require >= 6 of strictly prior 8 weeks >= 30w MA
    before qualifying a weekly base/breakout (filters ragged Stage-4 bounces).
    Set STOCKYA_WEEKLY_BASE_FLOOR_GUARD=0 to disable.
    """
    return os.environ.get("STOCKYA_WEEKLY_BASE_FLOOR_GUARD", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def _num(x: Any) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rd(x: Optional[float], digits: int = 2) -> Optional[float]:
    return round(float(x), digits) if x is not None and math.isfinite(x) else None


# --------------------------------------------------------------------------- #
# Completed-week resampling (never uses an in-progress Mon-Thu partial week!)
# --------------------------------------------------------------------------- #

def _week_friday(d: date) -> date:
    """Map any date to its Friday-ending `W-FRI` bucket date."""
    days_to_fri = (4 - d.weekday()) % 7
    return d + timedelta(days=days_to_fri)


def infer_expected_week_calendar(
    results: list,
    as_of_iso: Optional[str] = None,
) -> tuple[dict[date, date], dict[date, int]]:
    """Build the universe's expected trading calendar per `W-FRI` week.

    Returns `(expected_week_end_dates, expected_week_sessions)` keyed by Friday
    week-ending `date`:
      - `expected_week_end_dates[fri]`: latest valid trading session date in
        that week across the universe (e.g. Friday normally; Thursday on a
        Friday NSE holiday).
      - `expected_week_sessions[fri]`: expected number of trading sessions in
        that week (e.g. 5 normally; 4 on a 1-holiday week).

    Using the universe calendar prevents an individual ticker missing Friday's
    bar (or a mid-week session) from being mistaken for a holiday week once
    Monday arrives.
    """
    cutoff = date.fromisoformat(as_of_iso) if as_of_iso else None
    date_counts: dict[date, Counter] = {}
    valid_tickers = 0

    for res in results:
        df = getattr(res, "ohlcv", None)
        if df is None or getattr(df, "empty", True):
            continue
        idx = df.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_localize(None)
        valid_tickers += 1
        seen_in_ticker: set[date] = set()
        # Inspect trailing ~450 sessions (covers >80 weeks)
        for ts in idx[-450:]:
            try:
                d = ts.date()
            except AttributeError:
                continue
            if cutoff is not None and d > cutoff:
                continue
            if d in seen_in_ticker:
                continue
            seen_in_ticker.add(d)
            fri = _week_friday(d)
            c = date_counts.get(fri)
            if c is None:
                c = Counter()
                date_counts[fri] = c
            c[d] += 1

    # In small universes (<=3 tickers, e.g. targeted tests) any observed session
    # counts as an expected market day; in full universes require >=10% quorum
    # so a single noisy/corrupted ticker with a phantom holiday row cannot raise
    # expected sessions for the other 349 stocks.
    min_support = 1 if valid_tickers <= 3 else max(2, int(valid_tickers * 0.10))

    expected_end: dict[date, date] = {}
    expected_sessions: dict[date, int] = {}
    for fri, counts in date_counts.items():
        market_days = sorted(d for d, cnt in counts.items() if cnt >= min_support)
        if market_days:
            expected_end[fri] = market_days[-1]
            expected_sessions[fri] = len(market_days)
    return expected_end, expected_sessions


def to_completed_weeks(
    df: Optional[pd.DataFrame],
    as_of_iso: Optional[str] = None,
    *,
    expected_week_end_dates: Optional[dict[date, date]] = None,
    expected_week_sessions: Optional[dict[date, int]] = None,
) -> tuple[Optional[pd.DataFrame], bool]:
    """Resample daily OHLCV to completed Friday-ending weeks (`W-FRI`).

    Returns `(weekly_df, current_week_in_progress)`.
    Drops any unconfirmed partial current week (Mon-Thu or Friday missing its
    Friday bar) AND, when `expected_week_end_dates` / `expected_week_sessions`
    are supplied, drops any trailing week where this ticker missed expected
    universe trading sessions (e.g. missing Friday's bar even on Monday) and
    marks interior incomplete weeks via `WeekComplete = False`.
    """
    if df is None or df.empty or len(df) < 160:
        return None, False
    try:
        sub = df
        if as_of_iso:
            cutoff_ts = pd.Timestamp(as_of_iso)
            idx = df.index
            if getattr(idx, "tz", None) is not None:
                cutoff_ts = cutoff_ts.tz_localize(idx.tz)
            sub = df.loc[idx <= cutoff_ts]
        if sub.empty or len(sub) < 160:
            return None, False

        # Normalize to tz-naive index for clean W-FRI resampling
        if getattr(sub.index, "tz", None) is not None:
            sub = sub.copy()
            sub.index = sub.index.tz_localize(None)

        raw_dates_s = pd.Series(sub.index, index=sub.index)
        w = pd.DataFrame({
            "Open": sub["Open"].astype(float).resample("W-FRI").first(),
            "High": sub["High"].astype(float).resample("W-FRI").max(),
            "Low": sub["Low"].astype(float).resample("W-FRI").min(),
            "Close": sub["Close"].astype(float).resample("W-FRI").last(),
            "Volume": sub["Volume"].astype(float).resample("W-FRI").sum(),
            "Sessions": sub["Close"].resample("W-FRI").count(),
            "LastBarDate": raw_dates_s.resample("W-FRI").max(),
        }).dropna(subset=["Open", "High", "Low", "Close"])
        w = w[w["Volume"] > 0]
        if w.empty:
            return None, False

        in_progress = False
        ref_date = date.fromisoformat(as_of_iso) if as_of_iso else sub.index[-1].date()
        last_raw_date = sub.index[-1].date()
        last_bucket_fri = w.index[-1].date()
        # Drop any unconfirmed partial current week BEFORE weekly features run:
        #   - Mon-Thu (`ref_date < last_bucket_fri`): week hasn't ended yet.
        #   - Friday (`ref_date == last_bucket_fri`) whose daily OHLCV only reaches
        #     Mon-Thu (`last_raw_date < last_bucket_fri`): Friday EOD bar hasn't
        #     arrived yet — never emit a Friday BUY from Thursday's close!
        if last_raw_date < last_bucket_fri and ref_date <= last_bucket_fri:
            w = w.iloc[:-1]
            in_progress = True

        if w.empty:
            return None, in_progress

        # Validate each bucket against expected universe trading sessions so a
        # ticker missing Friday's bar (or mid-week bars) cannot sneak through on
        # Monday disguised as a holiday week when the rest of the market traded.
        if expected_week_end_dates or expected_week_sessions:
            complete_flags: list[bool] = []
            for wk_ts, row in w.iterrows():
                fri = wk_ts.date()
                ok = True
                lb = row["LastBarDate"]
                lb_d = lb.date() if pd.notna(lb) and hasattr(lb, "date") else None
                sess = int(row["Sessions"]) if pd.notna(row["Sessions"]) else 0
                if expected_week_end_dates and fri in expected_week_end_dates:
                    if lb_d is None or lb_d < expected_week_end_dates[fri]:
                        ok = False
                if expected_week_sessions and fri in expected_week_sessions:
                    if sess < expected_week_sessions[fri]:
                        ok = False
                complete_flags.append(ok)
            w["WeekComplete"] = complete_flags

            # Trim trailing incomplete week(s) BEFORE computing features or advancing state!
            while not w.empty and not bool(w["WeekComplete"].iloc[-1]):
                w = w.iloc[:-1]
        else:
            w["WeekComplete"] = True

        if len(w) < 35:
            return None, in_progress
        return w, in_progress
    except Exception:
        log.exception("to_completed_weeks failed")
        return None, False


# --------------------------------------------------------------------------- #
# Pure self-excluding weekly feature computation (strictly causal)
# --------------------------------------------------------------------------- #

def _prior_pctile(series: pd.Series, window: int = 52, min_periods: int = 20) -> pd.Series:
    """Empirical percentile of `series[i]` against STRICTLY PRIOR `series[i-window : i]`.

    Excludes the evaluated bar `i` from its own reference distribution (zero
    self-inclusion bias).
    """
    vals = series.to_numpy(dtype=float)
    n = len(vals)
    out = np.full(n, np.nan, dtype=float)
    for i in range(min_periods, n):
        x = vals[i]
        if not np.isfinite(x):
            continue
        ref = vals[max(0, i - window) : i]
        ref = ref[np.isfinite(ref)]
        if len(ref) < min_periods:
            continue
        out[i] = float((ref <= x).mean() * 100.0)
    return pd.Series(out, index=series.index)


def _norm_slope_series(series: pd.Series, window: int) -> pd.Series:
    """Zero-crossing-safe linear-regression slope normalized by mean(|y|)."""
    vals = series.to_numpy(dtype=float)
    n = len(vals)
    out = np.full(n, np.nan, dtype=float)
    x = np.arange(window, dtype=float)
    x_mean = float(x.mean())
    x_var = float(((x - x_mean) ** 2).sum())
    for i in range(window - 1, n):
        seg = vals[i - window + 1 : i + 1]
        if not np.all(np.isfinite(seg)):
            continue
        denom = float(np.mean(np.abs(seg)))
        if denom <= 0:
            out[i] = 0.0
            continue
        y_mean = float(seg.mean())
        sl = float(((x - x_mean) * (seg - y_mean)).sum() / x_var)
        out[i] = (sl * window / denom) * 100.0
    return pd.Series(out, index=series.index)


def compute_weekly_features(
    w: pd.DataFrame,
    index_close: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """Compute all strictly causal, self-excluding weekly accumulation & E3/E2 features."""
    h = w["High"].astype(float)
    l = w["Low"].astype(float)
    c = w["Close"].astype(float)
    v = w["Volume"].astype(float)
    prev_c = c.shift(1)

    out = w.copy()
    out["ma10"] = c.rolling(10).mean()
    out["ma30"] = c.rolling(30).mean()
    out["ma10_sl"] = (out["ma10"] / out["ma10"].shift(6) - 1.0) * 100.0
    out["ma30_sl"] = (out["ma30"] / out["ma30"].shift(10) - 1.0) * 100.0

    rng = (h - l).replace(0.0, np.nan)
    out["w_cloc"] = ((c - l) / rng).fillna(0.5)
    out["w_clv"] = (((c - l) - (h - c)) / rng).fillna(0.0)
    out["w_ret"] = (c / prev_c - 1.0) * 100.0

    # Weekly ATR% (8-week true range / close)
    tr = pd.concat([(h - l).abs(), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    out["watr_pct"] = (tr.rolling(8).mean() / c) * 100.0

    # Self-excluding 4-week tightness: prior 4 weeks (excluding current week)
    # compared against STRICTLY PRIOR 52 weeks!
    rng4w_raw = ((h.rolling(4).max() - l.rolling(4).min()) / c) * 100.0
    out["prior_rng4w"] = rng4w_raw.shift(1)
    out["rng4w_pctile"] = _prior_pctile(out["prior_rng4w"], window=52, min_periods=20)
    out["rng4w_over_watr"] = out["prior_rng4w"] / out["watr_pct"].shift(1).replace(0.0, np.nan)

    # Self-excluding multi-month ceilings, base depth & support floors
    out["hi12w_prev"] = h.shift(1).rolling(12).max()
    out["lo12w_prev"] = l.shift(1).rolling(12).min()
    out["base12_depth_pct"] = (
        (out["hi12w_prev"] - out["lo12w_prev"]) / out["hi12w_prev"].replace(0.0, np.nan)
    ) * 100.0
    out["hi13w_prev"] = h.shift(1).rolling(13).max()
    out["hi26w_prev"] = h.shift(1).rolling(26).max()
    out["hi52w_prev"] = h.shift(1).rolling(52, min_periods=26).max()
    out["lo4w_prev"] = l.shift(1).rolling(4).min()
    out["lo52w"] = l.rolling(52, min_periods=26).min()
    out["higher_low_12w"] = out["lo4w_prev"] >= (out["lo12w_prev"] * 0.995)
    out["wks_above_ma30_8"] = (c >= out["ma30"]).astype(float).shift(1).rolling(8).sum()
    out["off_hi13w_pct"] = (c / out["hi13w_prev"].replace(0.0, np.nan) - 1.0) * 100.0
    out["off_hi52w_pct"] = (c / out["hi52w_prev"].replace(0.0, np.nan) - 1.0) * 100.0

    # Optional display-only Relative Strength vs index (13w & 26w excess return %; NEVER vetoes)
    out["rs_13w"] = np.nan
    out["rs_26w"] = np.nan
    if index_close is not None and isinstance(index_close, pd.Series) and len(index_close) >= 70:
        try:
            ic = index_close.astype(float).dropna()
            if getattr(ic.index, "tz", None) is not None:
                ic = ic.copy()
                ic.index = ic.index.tz_localize(None)
            idx_w = ic.resample("W-FRI").last().dropna().reindex(w.index, method="ffill")
            out["rs_13w"] = (
                (c / c.shift(13).replace(0.0, np.nan) - 1.0)
                - (idx_w / idx_w.shift(13).replace(0.0, np.nan) - 1.0)
            ) * 100.0
            out["rs_26w"] = (
                (c / c.shift(26).replace(0.0, np.nan) - 1.0)
                - (idx_w / idx_w.shift(26).replace(0.0, np.nan) - 1.0)
            ) * 100.0
        except Exception:
            pass

    # Self-excluding weekly volume benchmarks
    out["vol_med10"] = v.shift(1).rolling(10).median()
    out["vol_ratio_med10"] = v / out["vol_med10"].replace(0.0, np.nan)
    out["vol_pctile52"] = _prior_pctile(v, window=52, min_periods=20)

    # Weekly Pocket Pivot: current week vol > max RED-week vol in strictly prior 10 weeks
    red_v = pd.Series(np.where(c < prev_c, v, 0.0), index=w.index)
    out["max_red_vol_10w"] = red_v.shift(1).rolling(10).max()
    out["weekly_pp"] = (c > prev_c) & (out["max_red_vol_10w"] > 0) & (v > out["max_red_vol_10w"])

    # Multi-week institutional accumulation asymmetry
    up_v = pd.Series(np.where(c > prev_c, v, 0.0), index=w.index)
    dn_v = pd.Series(np.where(c < prev_c, v, 0.0), index=w.index)
    out["ud_10w"] = up_v.rolling(10).sum() / dn_v.rolling(10).sum().replace(0.0, np.nan)
    out["cmf_10w"] = (out["w_clv"] * v).rolling(10).sum() / v.rolling(10).sum().replace(0.0, np.nan)

    obv_w = (np.sign(c.diff().fillna(0.0)) * v).cumsum()
    out["obv_sl_10w"] = _norm_slope_series(obv_w, 10)
    out["obv_sl_20w"] = _norm_slope_series(obv_w, 20)

    # Base-low Anchored VWAP (anchored at lowest weekly close in trailing 26w)
    av_vals = np.full(len(w), np.nan)
    av_sl = np.full(len(w), np.nan)
    tp = ((h + l + c) / 3.0).to_numpy(dtype=float)
    va = v.to_numpy(dtype=float)
    ca = c.to_numpy(dtype=float)
    for i in range(12, len(w)):
        s0 = max(0, i - 25)
        a = s0 + int(np.argmin(ca[s0 : i + 1]))
        if i - a + 1 < 3:
            continue
        cv = np.cumsum(va[a : i + 1])
        if cv[-1] <= 0:
            continue
        av_arr = np.cumsum(tp[a : i + 1] * va[a : i + 1]) / np.where(cv > 0, cv, np.nan)
        av_vals[i] = av_arr[-1]
        if len(av_arr) >= 5 and np.isfinite(av_arr[-5]) and av_arr[-5] > 0:
            av_sl[i] = (av_arr[-1] / av_arr[-5] - 1.0) * 100.0
    out["avwap_26w"] = av_vals
    out["avwap_26w_sl"] = av_sl

    # Hygiene & extension
    out["med_turn_cr"] = (c * v).rolling(10).median() / 1e7
    out["med_w_rng_pct"] = ((h - l) / c * 100.0).rolling(10).median()
    out["vs_ma10"] = (c / out["ma10"].replace(0.0, np.nan) - 1.0) * 100.0
    out["vs_ma30"] = (c / out["ma30"].replace(0.0, np.nan) - 1.0) * 100.0
    out["ret_26w"] = (c / c.shift(26).replace(0.0, np.nan) - 1.0) * 100.0
    out["ret_4w"] = (c / c.shift(4).replace(0.0, np.nan) - 1.0) * 100.0

    # Weekly distribution week & E2 weakening counters
    out["dist_week"] = (
        (c < prev_c)
        & (out["w_cloc"] <= DIST_WEEK_MAX_CLOC)
        & (out["vol_ratio_med10"] >= DIST_WEEK_MIN_VOL_RATIO)
    )
    out["dist_weeks_6w"] = out["dist_week"].rolling(6).sum()

    # Strictly causal 10-week Mon->Fri (Open->Close) buy volume share (for opt-in Rule 1)
    o_w = w["Open"].to_numpy(dtype=float)
    c_w = c.to_numpy(dtype=float)
    v_w = v.to_numpy(dtype=float)
    w_buy_10 = np.full(len(w), np.nan, dtype=float)
    for i in range(9, len(w)):
        sh = intraday_buy_vol_share_arrays(
            o_w[i - 9 : i + 1], c_w[i - 9 : i + 1], v_w[i - 9 : i + 1], n=10
        )
        if sh is not None:
            w_buy_10[i] = sh
    out["w_buy_share_10w"] = w_buy_10
    return out


# --------------------------------------------------------------------------- #
# Entry qualification (Weekly Watchlist & Weekly BUY) + 2-Tier E2 Alert
# --------------------------------------------------------------------------- #

def _base_preconditions_ok(row: pd.Series) -> bool:
    """Shared pure Stage-2 + self-normalized tight base + multi-week accumulation check."""
    if pd.isna(row.get("med_turn_cr")) or float(row["med_turn_cr"]) < MIN_WEEKLY_TURNOVER_CR:
        return False
    if pd.isna(row.get("med_w_rng_pct")) or float(row["med_w_rng_pct"]) < MIN_WEEKLY_MED_RANGE_PCT:
        return False

    req = (
        "Close", "ma10", "ma30", "ma10_sl", "ma30_sl", "vs_ma10",
        "hi13w_prev", "rng4w_pctile", "ud_10w", "cmf_10w", "obv_sl_10w", "obv_sl_20w",
    )
    if any(pd.isna(row.get(k)) for k in req):
        return False

    c = float(row["Close"])
    ma10 = float(row["ma10"])
    ma30 = float(row["ma30"])
    if not (c > ma10 and ma10 > ma30 and float(row["ma10_sl"]) > 0.0 and float(row["ma30_sl"]) >= 0.0):
        return False
    if float(row["vs_ma10"]) > MAX_VS_MA10_PCT:
        return False
    if pd.notna(row.get("ret_26w")) and float(row["ret_26w"]) > MAX_RET_26W_PCT:
        return False
    if pd.notna(row.get("ret_4w")) and float(row["ret_4w"]) > MAX_RET_4W_PCT:
        return False

    # Self-normalized tightness
    rp = float(row["rng4w_pctile"])
    rw = _num(row.get("rng4w_over_watr"))
    if not (rp <= MAX_RNG4W_PCTILE or (rw is not None and rw <= MAX_RNG4W_OVER_WATR)):
        return False

    # Base-floor integrity: >= 6 of strictly prior 8 weeks holding >= 30w MA
    # (filters ragged Stage-4 bounces; toggle STOCKYA_WEEKLY_BASE_FLOOR_GUARD=0)
    if base_floor_guard_enabled():
        wks_abv30 = _num(row.get("wks_above_ma30_8"))
        if wks_abv30 is not None and wks_abv30 < MIN_WEEKS_ABOVE_MA30_IN_8W:
            return False

    # Multi-week institutional accumulation asymmetry + rising AVWAP-26w
    if (
        float(row["ud_10w"]) < MIN_UD_10W
        or float(row["cmf_10w"]) < MIN_CMF_10W
        or float(row["obv_sl_10w"]) <= 0.0
        or float(row["obv_sl_20w"]) <= 0.0
    ):
        return False
    av = _num(row.get("avwap_26w"))
    avs = _num(row.get("avwap_26w_sl"))
    if av is not None and c < av:
        return False
    if av is not None and avs is not None and avs < 0.0:
        return False
    return True


def check_weekly_buy(row: pd.Series, *, use_pocket_pivot: Optional[bool] = None) -> bool:
    """True when a completed weekly bar fires a W-A (+ optional Weekly PP) BUY."""
    if not _base_preconditions_ok(row):
        return False
    c = float(row["Close"])
    if c <= float(row["hi13w_prev"]):
        return False
    vp = _num(row.get("vol_pctile52"))
    vr = _num(row.get("vol_ratio_med10"))
    cloc = _num(row.get("w_cloc"))
    if vp is None or vr is None or cloc is None:
        return False
    if vp < MIN_VOL_PCTILE_52W or vr < MIN_VOL_RATIO_MED10 or vr > MAX_VOL_RATIO_MED10 or cloc < MIN_WEEKLY_CLOSE_LOC:
        return False
    pp_on = pocket_pivot_enabled() if use_pocket_pivot is None else use_pocket_pivot
    if pp_on and not bool(row.get("weekly_pp")):
        return False

    # Opt-in Strict Shield Rule 1: Friday Close >= Monday Open + 10w Mon->Fri buy share > 45%
    if intraday_guard_enabled():
        op = _num(row.get("Open"))
        if op is not None and c < op:
            return False
        w_buy = _num(row.get("w_buy_share_10w"))
        if w_buy is not None and w_buy <= SHIELD_MIN_WEEKLY_BUY_SHARE_10W:
            return False

    # Opt-in Strict Shield Rule 2: block breakouts with >= 2 heavy red dist weeks in prior 6w
    if dump_memory_enabled():
        d6 = _num(row.get("dist_weeks_6w"))
        if d6 is not None and d6 > SHIELD_MAX_ENTRY_DIST_WEEKS_6W:
            return False

    return True


def check_weekly_watch(row: pd.Series) -> bool:
    """True when a completed week is coiled in Stage-2 approaching its 13w ceiling."""
    if not _base_preconditions_ok(row):
        return False
    off_ceil = _num(row.get("off_hi13w_pct"))
    if off_ceil is None:
        return False
    return WATCH_MAX_BELOW_CEIL_PCT <= off_ceil <= 0.0


def evaluate_weekly_exit_alert(
    wf: pd.DataFrame,
    *,
    floor_px: Optional[float] = None,
) -> dict:
    """2-Tier Weekly Exit Alert on completed weekly features.

    Default (`STOCKYA_STAGE4_POSITIONAL_EXIT=1`): Weinstein Stage-4 E3 positional
    exit monitor — demotes 10w MA pullbacks to amber so 3m-1y momentum leaders
    survive normal index dips, firing RED only on structural Stage-4 rollover or
    confirmed Stage-3 distribution.
    Legacy (`STOCKYA_STAGE4_POSITIONAL_EXIT=0`): E2 monitor (2w < 10w MA = RED).

    Returns `{tier: 'intact'|'weakening'|'exit_alert', reason, reason_label,
    week_ending, weak_below_10w_streak, below_30w_streak, dist_weeks_6w}`.
    """
    if wf is None or wf.empty:
        return {
            "tier": "intact",
            "reason": None,
            "reason_label": "Intact",
            "week_ending": None,
            "weak_below_10w_streak": 0,
            "below_30w_streak": 0,
            "dist_weeks_6w": 0,
        }

    tail = wf.iloc[-6:] if len(wf) >= 6 else wf
    # Count trailing consecutive weak weeks < 10w MA, closes < 30w MA, deep < 30w MA,
    # and negative-flow weeks < AVWAP
    below10_streak = 0
    below30_streak = 0
    below30_deep_streak = 0
    neg_flow_avwap_streak = 0

    for idx in range(len(tail) - 1, -1, -1):
        r = tail.iloc[idx]
        c = float(r["Close"])
        ma10 = _num(r.get("ma10")) or 0.0
        cmf = _num(r.get("cmf_10w")) or 0.0
        obv10 = _num(r.get("obv_sl_10w")) or 0.0
        dist_wk = bool(r.get("dist_week"))
        if ma10 > 0 and c < ma10 and (cmf < 0.0 or obv10 < 0.0 or dist_wk):
            below10_streak += 1
        else:
            break

    for idx in range(len(tail) - 1, -1, -1):
        r = tail.iloc[idx]
        c = float(r["Close"])
        ma30 = _num(r.get("ma30")) or 0.0
        if ma30 > 0 and c < ma30:
            below30_streak += 1
        else:
            break

    for idx in range(len(tail) - 1, -1, -1):
        r = tail.iloc[idx]
        c = float(r["Close"])
        ma30 = _num(r.get("ma30")) or 0.0
        if ma30 > 0 and c < ma30 * DEEP_BELOW_MA30_MULT:
            below30_deep_streak += 1
        else:
            break

    for idx in range(len(tail) - 1, -1, -1):
        r = tail.iloc[idx]
        c = float(r["Close"])
        av = _num(r.get("avwap_26w")) or 0.0
        cmf = _num(r.get("cmf_10w")) or 0.0
        obv10 = _num(r.get("obv_sl_10w")) or 0.0
        if cmf < -0.05 and obv10 < 0.0 and av > 0 and c < av:
            neg_flow_avwap_streak += 1
        else:
            break

    last = wf.iloc[-1]
    wk_iso = wf.index[-1].strftime("%Y-%m-%d")
    c = float(last["Close"])
    ma10 = _num(last.get("ma10")) or 0.0
    ma30 = _num(last.get("ma30")) or 0.0
    ma30_sl = _num(last.get("ma30_sl"))
    cmf10 = _num(last.get("cmf_10w"))
    obv20 = _num(last.get("obv_sl_20w"))
    av = _num(last.get("avwap_26w")) or 0.0
    dist6 = int(last["dist_weeks_6w"]) if pd.notna(last.get("dist_weeks_6w")) else 0

    if stage4_exit_enabled():
        # Tier 2 — RED: Confirmed Weinstein Stage-4 or Stage-3 Distribution
        red_reason: Optional[str] = None
        if below30_streak >= 2 and ma30_sl is not None and ma30_sl <= 0.0:
            red_reason = "stage4_30w_rollover"
        elif below30_streak >= 3 and obv20 is not None and obv20 < 0.0:
            red_reason = "3w_below_30w_obv_neg"
        elif below30_deep_streak >= 2 and cmf10 is not None and cmf10 < 0.0:
            red_reason = "2w_deep_below_30w"
        elif (
            dist6 >= 3
            and ma10 > 0
            and c < ma10
            and cmf10 is not None
            and cmf10 < 0.0
            and obv20 is not None
            and obv20 < 0.0
        ):
            red_reason = "stage3_dist_dump"

        if red_reason is not None:
            return {
                "tier": "exit_alert",
                "reason": red_reason,
                "reason_label": _EXIT_REASON_LABELS.get(red_reason, red_reason),
                "week_ending": wk_iso,
                "weak_below_10w_streak": below10_streak,
                "below_30w_streak": below30_streak,
                "dist_weeks_6w": dist6,
            }

        # Tier 1 — AMBER: Early weakening ("Hold & review — do NOT panic-sell leaders")
        amber_reason: Optional[str] = None
        if below30_streak >= 1:
            amber_reason = "1w_test_30wMA"
        elif below10_streak >= 1:
            amber_reason = "weak_below_10wMA"
        elif dist6 >= 2:
            amber_reason = "dist_buildup_6w"
        elif av > 0 and c < av:
            amber_reason = "below_avwap_26w"

        if amber_reason is not None:
            return {
                "tier": "weakening",
                "reason": amber_reason,
                "reason_label": _EXIT_REASON_LABELS.get(amber_reason, amber_reason),
                "week_ending": wk_iso,
                "weak_below_10w_streak": below10_streak,
                "below_30w_streak": below30_streak,
                "dist_weeks_6w": dist6,
            }

        return {
            "tier": "intact",
            "reason": None,
            "reason_label": "Intact",
            "week_ending": wk_iso,
            "weak_below_10w_streak": 0,
            "below_30w_streak": 0,
            "dist_weeks_6w": dist6,
        }

    # Legacy E2 mode (`STOCKYA_STAGE4_POSITIONAL_EXIT=0`)
    red_reason = None
    if below10_streak >= 2:
        red_reason = "2w_vol_weak_below_10wMA"
    elif ma30 > 0 and c < ma30:
        red_reason = "lost_30wMA_floor"
    elif neg_flow_avwap_streak >= 2:
        red_reason = "2w_flow_reversal_avwap"
    elif dist6 >= 3 and ma10 > 0 and c < ma10:
        red_reason = "3_dist_weeks_in_6w"
    elif floor_px is not None and floor_px > 0 and c < floor_px * 0.98:
        red_reason = "floor_broken"

    if red_reason is not None:
        return {
            "tier": "exit_alert",
            "reason": red_reason,
            "reason_label": _EXIT_REASON_LABELS.get(red_reason, red_reason),
            "week_ending": wk_iso,
            "weak_below_10w_streak": below10_streak,
            "below_30w_streak": below30_streak,
            "dist_weeks_6w": dist6,
        }

    amber_reason = None
    if below10_streak == 1:
        amber_reason = "1w_weak_below_10wMA"
    elif dist6 >= 2:
        amber_reason = "dist_buildup_6w"
    elif av > 0 and c < av:
        amber_reason = "below_avwap_26w"

    if amber_reason is not None:
        return {
            "tier": "weakening",
            "reason": amber_reason,
            "reason_label": _EXIT_REASON_LABELS.get(amber_reason, amber_reason),
            "week_ending": wk_iso,
            "weak_below_10w_streak": below10_streak,
            "below_30w_streak": below30_streak,
            "dist_weeks_6w": dist6,
        }

    return {
        "tier": "intact",
        "reason": None,
        "reason_label": "Intact",
        "week_ending": wk_iso,
        "weak_below_10w_streak": 0,
        "below_30w_streak": 0,
        "dist_weeks_6w": dist6,
    }


def evaluate_e2_for_ohlcv(
    df: Optional[pd.DataFrame],
    as_of_iso: str,
    floor_px: Optional[float] = None,
) -> Optional[dict]:
    """Convenience helper: attach pilot E2 weekly alert onto an existing Daily Active BUY."""
    w, _ = to_completed_weeks(df, as_of_iso)
    if w is None or len(w) < 35:
        return None
    wf = compute_weekly_features(w)
    return evaluate_weekly_exit_alert(wf, floor_px=floor_px)


def build_weekly_metrics(
    row: pd.Series,
    delivery_weekly: Optional[dict] = None,
) -> dict:
    """Compact deterministic numeric weekly metrics for click-to-inspect UI drawer."""
    dw = delivery_weekly or {}
    return {
        "close": _rd(_num(row.get("Close")), 2),
        "ma10": _rd(_num(row.get("ma10")), 2),
        "ma30": _rd(_num(row.get("ma30")), 2),
        "vs_ma10_pct": _rd(_num(row.get("vs_ma10")), 1),
        "vs_ma30_pct": _rd(_num(row.get("vs_ma30")), 1),
        "ma10_slope_pct": _rd(_num(row.get("ma10_sl")), 2),
        "ma30_slope_pct": _rd(_num(row.get("ma30_sl")), 2),
        "hi13w_prev": _rd(_num(row.get("hi13w_prev")), 2),
        "off_hi13w_pct": _rd(_num(row.get("off_hi13w_pct")), 1),
        "off_hi52w_pct": _rd(_num(row.get("off_hi52w_pct")), 1),
        "base12_depth_pct": _rd(_num(row.get("base12_depth_pct")), 1),
        "higher_low_12w": (
            bool(row.get("higher_low_12w"))
            if pd.notna(row.get("higher_low_12w"))
            else None
        ),
        "wks_above_ma30_8": (
            int(row["wks_above_ma30_8"])
            if pd.notna(row.get("wks_above_ma30_8"))
            else None
        ),
        "rs_13w": _rd(_num(row.get("rs_13w")), 1),
        "rs_26w": _rd(_num(row.get("rs_26w")), 1),
        "prior_rng4w_pct": _rd(_num(row.get("prior_rng4w")), 1),
        "rng4w_pctile": _rd(_num(row.get("rng4w_pctile")), 0),
        "rng4w_over_watr": _rd(_num(row.get("rng4w_over_watr")), 2),
        "watr_pct": _rd(_num(row.get("watr_pct")), 2),
        "vol_ratio_med10": _rd(_num(row.get("vol_ratio_med10")), 2),
        "vol_pctile52": _rd(_num(row.get("vol_pctile52")), 0),
        "w_cloc": _rd(_num(row.get("w_cloc")), 2),
        "weekly_pp": bool(row.get("weekly_pp")),
        "ud_10w": _rd(_num(row.get("ud_10w")), 2),
        "cmf_10w": _rd(_num(row.get("cmf_10w")), 3),
        "obv_10w": _rd(_num(row.get("obv_sl_10w")), 1),
        "obv_20w": _rd(_num(row.get("obv_sl_20w")), 1),
        "avwap_26w": _rd(_num(row.get("avwap_26w")), 2),
        "avwap_26w_sl": _rd(_num(row.get("avwap_26w_sl")), 2),
        "dist_weeks_6w": int(row["dist_weeks_6w"]) if pd.notna(row.get("dist_weeks_6w")) else 0,
        "med_turn_cr": _rd(_num(row.get("med_turn_cr")), 1),
        # Display-only true volume-weighted weekly NSE Delivery % (NO veto)
        "weekly_delivery_pct": _rd(_num(dw.get("weekly_delivery_pct")), 1),
        "weekly_delivery_prior_med": _rd(_num(dw.get("prior_median_pct")), 1),
        "weekly_delivery_sessions": dw.get("sessions"),
    }


def classify_weekly_entry_status(
    pct: float,
    alert_tier: Optional[str],
    *,
    is_stale: bool = False,
) -> str:
    """Actionable entry badge for a Persistent Weekly Active BUY.

      - 'stale'              : missing completed bar for latest_completed_week
      - 'review'             : weakening/exit_alert active OR deep pullback (< -5%)
      - 'missed_early_entry' : > +5% above trigger (extended — don't chase)
      - 'safe_entry'         : within [-5%, +5%] of trigger AND Stage-4 intact
    """
    if is_stale:
        return "stale"
    if alert_tier in ("weakening", "exit_alert"):
        return "review"
    if pct > WEEKLY_SAFE_BAND_PCT:
        return "missed_early_entry"
    if pct < WEEKLY_SAFE_LOW_PCT:
        return "review"
    return "safe_entry"


def _compute_weekly_score(row: pd.Series) -> float:
    """0-100 deterministic quality sort score for Weekly Watchlist & BUYs."""
    score = 0.0
    rp = _num(row.get("rng4w_pctile"))
    if rp is not None:
        score += max(0.0, min(25.0, (60.0 - rp) * 0.5))
    vp = _num(row.get("vol_pctile52"))
    if vp is not None:
        score += max(0.0, min(25.0, (vp - 40.0) * 0.42))
    ud = _num(row.get("ud_10w")) or 1.0
    score += max(0.0, min(20.0, (ud - 1.0) * 20.0))
    cmf = _num(row.get("cmf_10w")) or 0.0
    score += max(0.0, min(15.0, cmf * 75.0))
    if bool(row.get("weekly_pp")):
        score += 10.0
    off_c = _num(row.get("off_hi13w_pct"))
    if off_c is not None and off_c >= -3.0:
        score += 5.0
    return round(max(0.0, min(100.0, score)), 1)


# --------------------------------------------------------------------------- #
# Persistent JSON store (`data/weekly_accumulation.json`, atomic & idempotent)
# --------------------------------------------------------------------------- #

def _empty_state() -> dict:
    return {
        "schema_version": 1,
        "last_completed_week": None,
        "active_buys": {},       # symbol -> weekly active BUY dict
        "cooldowns": {},         # symbol -> {"remaining_weeks": int, "date": str}
        "recent_exits": [],      # newest first
    }


def load_weekly_state(path: Optional[Path] = None) -> dict:
    p = path or WEEKLY_STATE_PATH
    if not p.exists():
        return _empty_state()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _empty_state()
        base = _empty_state()
        base.update(raw)
        if not isinstance(base.get("active_buys"), dict):
            base["active_buys"] = {}
        if not isinstance(base.get("cooldowns"), dict):
            base["cooldowns"] = {}
        if not isinstance(base.get("recent_exits"), list):
            base["recent_exits"] = []
        return base
    except Exception:
        log.exception("failed to read %s; starting fresh", p)
        return _empty_state()


def save_weekly_state(state: dict, path: Optional[Path] = None) -> Path:
    p = path or WEEKLY_STATE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return p


# --------------------------------------------------------------------------- #
# Main parallel update (strictly completed weeks + causal multi-week replay)
# --------------------------------------------------------------------------- #

def update_weekly_from_run(
    *,
    today_iso: str,
    results: list[PipelineResult],
    index_close: Optional[pd.Series] = None,
    weekly_delivery_lookup: Optional[dict[str, dict]] = None,
    state_path: Optional[Path] = None,
    persist: bool = True,
) -> dict:
    """Update parallel Weekly Self-Normalized Engine + Weinstein Stage-4 E3 Monitor.

    Returns the UI-facing `weekly_accumulation` snapshot dict attached to
    `picks_<date>.json`. Never modifies live daily picks or selection.
    """
    state = load_weekly_state(state_path)
    last_wk = state.get("last_completed_week")
    active_buys: dict[str, dict] = dict(state.get("active_buys") or {})
    cooldowns: dict[str, dict] = dict(state.get("cooldowns") or {})
    recent_exits: list[dict] = list(state.get("recent_exits") or [])

    # Build expected universe session calendar per week BEFORE resampling any
    # ticker so an incomplete 4-day bar (missing Friday when the market traded
    # Friday) is rejected on Monday too, not mistaken for a holiday week.
    expected_wk_end, expected_wk_sessions = infer_expected_week_calendar(results, today_iso)

    # Precompute completed weekly feature frames per symbol once
    wf_by_sym: dict[str, tuple[PipelineResult, pd.DataFrame]] = {}
    any_in_progress = False
    latest_completed_wk: Optional[str] = None
    all_weeks_set: set[str] = set()

    for res in results:
        df = getattr(res, "ohlcv", None)
        w, in_prog = to_completed_weeks(
            df,
            today_iso,
            expected_week_end_dates=expected_wk_end,
            expected_week_sessions=expected_wk_sessions,
        )
        if in_prog:
            any_in_progress = True
        if w is None or len(w) < 35:
            continue
        wf = compute_weekly_features(w, index_close=index_close)
        wf_by_sym[res.symbol] = (res, wf)
        w_iso = wf.index[-1].strftime("%Y-%m-%d")
        if latest_completed_wk is None or w_iso > latest_completed_wk:
            latest_completed_wk = w_iso
        for ts in wf.index[-16:]:
            all_weeks_set.add(ts.strftime("%Y-%m-%d"))

    if latest_completed_wk is None:
        return {
            "completed_week_ending": None,
            "current_week_in_progress": any_in_progress,
            "active_buys": [],
            "watch": [],
            "recent_exits": recent_exits[:10],
            "replayed_weeks": [],
            "stats": {
                "active_buys_total": 0,
                "intact_count": 0,
                "weakening_count": 0,
                "exit_alert_count": 0,
                "watch_total": 0,
                "new_buys_this_week": 0,
            },
        }

    # Resolve display-only volume-weighted weekly NSE Delivery % (one batch parse)
    if weekly_delivery_lookup is None:
        try:
            from .delivery import all_weekly_delivery_ratios
            weekly_delivery_lookup = all_weekly_delivery_ratios(as_of_week_ending=latest_completed_wk)
        except Exception:
            weekly_delivery_lookup = {}

    # Determine which completed weeks to step (strictly causal replay on multi-week gaps)
    if last_wk is None:
        # Cold start: replay last 8 completed weeks causally so existing active weekly BUYs are populated!
        weeks_to_step = sorted(all_weeks_set)[-8:]
    elif last_wk < latest_completed_wk:
        weeks_to_step = [w for w in sorted(all_weeks_set) if last_wk < w <= latest_completed_wk][-MAX_WEEKLY_REPLAY_WEEKS:]
    else:
        # Same completed week refresh (e.g. Mon-Thu mid-week refresh): idempotent refresh of latest week
        weeks_to_step = [latest_completed_wk]

    same_week_rerun = (last_wk == latest_completed_wk)
    replayed_weeks = weeks_to_step[:-1] if len(weeks_to_step) > 1 else []
    new_buys_this_week = 0

    for step_idx, wk_iso in enumerate(weeks_to_step):
        is_final_wk = (step_idx == len(weeks_to_step) - 1)
        wk_ts = pd.Timestamp(wk_iso)
        if not (same_week_rerun and is_final_wk):
            for sym in list(cooldowns.keys()):
                rem = int(cooldowns[sym].get("remaining_weeks") or 0) - 1
                if rem <= 0:
                    cooldowns.pop(sym, None)
                else:
                    cooldowns[sym] = {**cooldowns[sym], "remaining_weeks": rem}

        for sym, (res, wf_full) in wf_by_sym.items():
            wf = wf_full.loc[wf_full.index <= wk_ts]
            if len(wf) < 35 or wf.index[-1].strftime("%Y-%m-%d") != wk_iso:
                continue
            row = wf.iloc[-1]
            # Never promote or advance state from an interior incomplete week
            if "WeekComplete" in row.index and not bool(row["WeekComplete"]):
                continue
            c = float(row["Close"])
            company = (res.snapshot or {}).get("company") or sym
            sector = (res.snapshot or {}).get("sector") or ""
            dw = weekly_delivery_lookup.get(sym) if is_final_wk else None

            # Branch A: Already a persistent Weekly Active BUY -> refresh & evaluate 2-Tier E2 Alert
            b_entry = active_buys.get(sym)
            if b_entry is not None:
                already_seen = b_entry.get("last_week_ending") == wk_iso
                if not already_seen:
                    b_entry["weeks_active"] = int(b_entry.get("weeks_active") or 0) + 1
                floor_px = _num(b_entry.get("support_floor"))
                alert = evaluate_weekly_exit_alert(wf, floor_px=floor_px)
                trig_px = float(b_entry.get("trigger_price") or c)
                pct = ((c / trig_px - 1.0) * 100.0) if trig_px > 0 else 0.0
                prev_pk = _num(b_entry.get("peak_pct"))
                b_entry["current_price"] = round(c, 2)
                b_entry["pct_from_trigger"] = round(pct, 1)
                b_entry["peak_pct"] = round(max(prev_pk if prev_pk is not None else pct, pct), 1)
                if b_entry.get("review_zone_25") is None and trig_px > 0:
                    b_entry["review_zone_25"] = round(trig_px * WEEKLY_REVIEW_25_MULT, 2)
                if b_entry.get("review_zone_50") is None and trig_px > 0:
                    b_entry["review_zone_50"] = round(trig_px * WEEKLY_REVIEW_50_MULT, 2)
                b_entry["stale"] = False
                b_entry["entry_status"] = classify_weekly_entry_status(
                    pct, alert.get("tier"), is_stale=False,
                )
                b_entry["alert"] = alert
                b_entry["last_week_ending"] = wk_iso
                b_entry["company"] = company
                b_entry["sector"] = sector
                b_entry["metrics"] = build_weekly_metrics(row, dw)

                # Keep RED `exit_alert` visible for 1 full week so the user sees it
                # on their review and can exit next session; archive on the following
                # week using the FIRST alert week's consistent date + price + return
                # (never pairing Week N's date with Week N+1's close price!).
                if alert["tier"] == "exit_alert":
                    if not b_entry.get("exit_alert_week"):
                        b_entry["exit_alert_week"] = wk_iso
                        b_entry["exit_alert_price"] = round(c, 2)
                        b_entry["exit_alert_return_pct"] = round(pct, 1)
                        b_entry["exit_alert_weeks_held"] = int(b_entry.get("weeks_active") or 1)
                        b_entry["exit_alert_reason"] = alert.get("reason")
                        b_entry["exit_alert_reason_label"] = alert.get("reason_label")
                    elif b_entry["exit_alert_week"] < wk_iso:
                        exit_px = _num(b_entry.get("exit_alert_price"))
                        if exit_px is None:
                            exit_px = round(c, 2)
                        exit_ret = _num(b_entry.get("exit_alert_return_pct"))
                        if exit_ret is None:
                            exit_ret = round(((exit_px / trig_px - 1.0) * 100.0) if trig_px > 0 else 0.0, 1)
                        recent_exits.insert(0, {
                            "symbol": sym,
                            "company": company,
                            "sector": sector,
                            "promoted_week": b_entry.get("promoted_week"),
                            "exit_week": b_entry["exit_alert_week"],
                            "archived_week": wk_iso,
                            "weeks_held": int(
                                b_entry.get("exit_alert_weeks_held")
                                or b_entry.get("weeks_active")
                                or 1
                            ),
                            "trigger_price": round(trig_px, 2),
                            "exit_price": round(exit_px, 2),
                            "return_pct": round(exit_ret, 1),
                            "reason": b_entry.get("exit_alert_reason") or alert.get("reason"),
                            "reason_label": b_entry.get("exit_alert_reason_label") or alert.get("reason_label"),
                        })
                        active_buys.pop(sym, None)
                        cooldowns[sym] = {"remaining_weeks": 4, "date": wk_iso}
                        continue
                else:
                    b_entry["exit_alert_week"] = None
                    b_entry.pop("exit_alert_price", None)
                    b_entry.pop("exit_alert_return_pct", None)
                    b_entry.pop("exit_alert_weeks_held", None)
                    b_entry.pop("exit_alert_reason", None)
                    b_entry.pop("exit_alert_reason_label", None)

                if int(b_entry.get("weeks_active") or 0) >= WEEKLY_MAX_HOLD_WEEKS:
                    recent_exits.insert(0, {
                        "symbol": sym,
                        "company": company,
                        "sector": sector,
                        "promoted_week": b_entry.get("promoted_week"),
                        "exit_week": wk_iso,
                        "weeks_held": int(b_entry.get("weeks_active") or WEEKLY_MAX_HOLD_WEEKS),
                        "trigger_price": round(trig_px, 2),
                        "exit_price": round(c, 2),
                        "return_pct": round(pct, 1),
                        "reason": "expired_52w",
                        "reason_label": _EXIT_REASON_LABELS["expired_52w"],
                    })
                    active_buys.pop(sym, None)
                    continue

                active_buys[sym] = b_entry
                continue

            # Branch B: Not yet an Active Weekly BUY -> check W-A + Weekly PP trigger
            if sym in cooldowns:
                continue
            if check_weekly_buy(row):
                floor_px = _num(row.get("lo4w_prev")) or (c * 0.90)
                init_alert = evaluate_weekly_exit_alert(wf, floor_px=floor_px)
                new_b = {
                    "symbol": sym,
                    "company": company,
                    "sector": sector,
                    "promoted_week": wk_iso,
                    "trigger_price": round(c, 2),
                    "current_price": round(c, 2),
                    "pct_from_trigger": 0.0,
                    "peak_pct": 0.0,
                    "weeks_active": 0,
                    "support_floor": round(floor_px, 2),
                    "ceiling_13w": _rd(_num(row.get("hi13w_prev")), 2),
                    "review_zone_20": round(c * 1.20, 2),
                    "review_zone_25": round(c * WEEKLY_REVIEW_25_MULT, 2),
                    "review_zone_30": round(c * 1.30, 2),
                    "review_zone_50": round(c * WEEKLY_REVIEW_50_MULT, 2),
                    "stale": False,
                    "entry_status": classify_weekly_entry_status(0.0, init_alert.get("tier"), is_stale=False),
                    "alert": init_alert,
                    "exit_alert_week": None,
                    "score": _compute_weekly_score(row),
                    "last_week_ending": wk_iso,
                    "metrics": build_weekly_metrics(row, dw),
                }
                active_buys[sym] = new_b
                cooldowns[sym] = {"remaining_weeks": WEEKLY_COOLDOWN_WEEKS, "date": wk_iso}
                if is_final_wk:
                    new_buys_this_week += 1

    # Build current Weekly Coiling Watchlist (on latest completed week only)
    watch_rows: list[dict] = []
    for sym, (res, wf) in wf_by_sym.items():
        if sym in active_buys or sym in cooldowns:
            continue
        if wf.index[-1].strftime("%Y-%m-%d") != latest_completed_wk:
            continue
        row = wf.iloc[-1]
        if check_weekly_watch(row):
            c = float(row["Close"])
            dw = weekly_delivery_lookup.get(sym)
            watch_rows.append({
                "symbol": sym,
                "cap_category": cap_category(sym),
                "mcap_rank": market_cap_rank(sym),
                "company": (res.snapshot or {}).get("company") or sym,
                "sector": (res.snapshot or {}).get("sector") or "",
                "week_ending": latest_completed_wk,
                "current_price": round(c, 2),
                "ceiling_13w": _rd(_num(row.get("hi13w_prev")), 2),
                "off_ceiling_pct": _rd(_num(row.get("off_hi13w_pct")), 1),
                "support_floor": _rd(_num(row.get("lo4w_prev")), 2),
                "rng4w_pctile": _rd(_num(row.get("rng4w_pctile")), 0),
                "ud_10w": _rd(_num(row.get("ud_10w")), 2),
                "score": _compute_weekly_score(row),
                "metrics": build_weekly_metrics(row, dw),
            })

    watch_rows.sort(key=lambda r: (float(r.get("score") or 0.0), float(r.get("off_ceiling_pct") or -99.0)), reverse=True)
    watch_display = sorted(
        watch_rows[:MAX_WEEKLY_WATCH_DISPLAY],
        key=lambda r: cap_sort_key(str(r.get("symbol") or "")),
    )

    # Mark any Weekly Active BUY whose data went stale (missing completed bar
    # for `latest_completed_wk` due to fetch failure, suspension, or delisting)
    # so it NEVER retains an unconfirmed green SAFE_ENTRY badge.
    for sym, b_entry in active_buys.items():
        b_entry["cap_category"] = cap_category(sym)
        b_entry["mcap_rank"] = market_cap_rank(sym)
        is_stale = b_entry.get("last_week_ending") != latest_completed_wk
        b_entry["stale"] = is_stale
        if is_stale:
            b_entry["entry_status"] = "stale"
        else:
            b_entry["entry_status"] = classify_weekly_entry_status(
                float(b_entry.get("pct_from_trigger") or 0.0),
                (b_entry.get("alert") or {}).get("tier"),
                is_stale=False,
            )

    # Order Weekly Active BUYs by Category (LARGE -> MID -> SMALL), then Market-Cap Rank / Stock
    active_buys_sorted = sorted(
        active_buys.values(),
        key=lambda b: cap_sort_key(str(b.get("symbol") or "")),
    )

    # Deduplicate recent exits and stamp cap metadata
    seen_ex: set[tuple] = set()
    dedup_exits: list[dict] = []
    for ex in recent_exits:
        k = (ex.get("symbol"), ex.get("exit_week"))
        if k not in seen_ex:
            seen_ex.add(k)
            ex_copy = dict(ex)
            ex_sym = str(ex_copy.get("symbol") or "")
            ex_copy["cap_category"] = cap_category(ex_sym)
            ex_copy["mcap_rank"] = market_cap_rank(ex_sym)
            dedup_exits.append(ex_copy)
    dedup_exits = dedup_exits[:MAX_WEEKLY_RECENT_EXITS]

    new_state = {
        "schema_version": 1,
        "last_completed_week": latest_completed_wk,
        "updated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "active_buys": active_buys,
        "cooldowns": cooldowns,
        "recent_exits": dedup_exits,
    }
    if persist:
        save_weekly_state(new_state, state_path)

    intact_c = sum(1 for b in active_buys_sorted if not b.get("stale") and (b.get("alert") or {}).get("tier") == "intact")
    weak_c = sum(1 for b in active_buys_sorted if not b.get("stale") and (b.get("alert") or {}).get("tier") == "weakening")
    exit_c = sum(1 for b in active_buys_sorted if not b.get("stale") and (b.get("alert") or {}).get("tier") == "exit_alert")
    safe_c = sum(1 for b in active_buys_sorted if b.get("entry_status") == "safe_entry")
    review_c = sum(1 for b in active_buys_sorted if b.get("entry_status") == "review")
    stale_c = sum(1 for b in active_buys_sorted if b.get("entry_status") == "stale")
    by_category = {}
    for cat in (*CAP_CATEGORIES, "OTHER"):
        c_buys = [b for b in active_buys_sorted if b.get("cap_category") == cat]
        c_watch = [w for w in watch_rows if w.get("cap_category") == cat]
        if cat != "OTHER" or c_buys or c_watch:
            by_category[cat] = {
                "active_buys": len(c_buys),
                "safe_entry": sum(1 for b in c_buys if b.get("entry_status") == "safe_entry"),
                "exit_alert": sum(
                    1 for b in c_buys if not b.get("stale") and (b.get("alert") or {}).get("tier") == "exit_alert"
                ),
                "watch": len(c_watch),
            }

    return {
        "completed_week_ending": latest_completed_wk,
        "current_week_in_progress": any_in_progress,
        "pocket_pivot_enabled": pocket_pivot_enabled(),
        "base_floor_guard_enabled": base_floor_guard_enabled(),
        "exit_model": "stage4_e3" if stage4_exit_enabled() else "legacy_e2",
        "max_hold_weeks": WEEKLY_MAX_HOLD_WEEKS,
        "safe_entry_band_pct": WEEKLY_SAFE_BAND_PCT,
        "active_buys": active_buys_sorted,
        "watch": watch_display,
        "recent_exits": dedup_exits[:10],
        "replayed_weeks": replayed_weeks,
        "stats": {
            "active_buys_total": len(active_buys_sorted),
            "safe_entry_count": safe_c,
            "review_count": review_c,
            "stale_count": stale_c,
            "intact_count": intact_c,
            "weakening_count": weak_c,
            "exit_alert_count": exit_c,
            "watch_total": len(watch_rows),
            "new_buys_this_week": new_buys_this_week,
            "by_category": by_category,
        },
    }
