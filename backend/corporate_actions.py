"""Exchange-authoritative stock-split & bonus adjustment for NSE Bhavcopy + saved state.

Why this exists
---------------
NSE's daily `sec_bhavdata_full_<ddmmyyyy>.csv` publishes raw unadjusted prices
and share counts. On a 2-for-1 split or 1:1 bonus ex-date:
  - Raw `CLOSE_PRICE` drops -50% overnight and `TTL_TRD_QNTY` doubles, breaking
    trailing MAs, OBV, AVWAP, and base-depth math in `data/ohlcv/<SYM>.csv`.
  - Saved pre-split levels (`trigger_price`, `support_floor`, `base60_floor`,
    `added_price`) in `data/accumulation_watchlist.json` and
    `data/weekly_accumulation.json` stay on the pre-split basis, causing false
    `failed_breakout` / `broke_support` / Stage-4 exits!

Zero-guess detection (exchange-authoritative)
---------------------------------------------
On an NSE ex-split / ex-bonus / consolidation date `t`, NSE itself adjusts the
file's `PREV_CLOSE[t]` to the exchange-adjusted reference price (e.g. `500.0`
instead of yesterday's raw `CLOSE_PRICE[t-1] = 1000.0`), whereas on a genuine
market crash or earnings plunge NSE leaves `PREV_CLOSE[t] == CLOSE_PRICE[t-1]`.

Therefore:
    price_factor = PREV_CLOSE[t] / CLOSE_PRICE[t-1]

  - Genuine -50% crash: `1000 / 1000 = 1.000` -> NEVER treated as a split.
  - 2-for-1 split or 1:1 bonus: `500 / 1000 = 0.500` -> exact `price_factor=0.5`.
  - 1:5 split: `200 / 1000 = 0.200` -> exact `price_factor=0.2`.
  - Reverse split / 10:1 consolidation: `100 / 10 = 10.0` -> exact `price_factor=10.0`.
  - Trivial cash dividend (<= 15%): `0.85 < ratio < 1.15` -> ignored.

Idempotency
-----------
Applied actions are persisted atomically in `data/applied_corporate_actions.json`
keyed by `SYMBOL|YYYY-MM-DD`, so neither OHLCV rows nor saved Daily/Weekly JSON
floors can ever be double-scaled across repeated runs.

Reversible via env `STOCKYA_SPLIT_ADJUST=0` (default ON = `1`).
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
from datetime import date as _date, datetime, timedelta as _td
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pandas as pd

log = logging.getLogger("corporate_actions")
IST = ZoneInfo("Asia/Kolkata")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
APPLIED_ACTIONS_PATH = _DATA_DIR / "applied_corporate_actions.json"

# Significant capital-action bounds (ignores trivial <15% cash dividends while
# catching all standard splits, bonuses, demergers, and reverse consolidations).
SPLIT_FACTOR_MAX_DOWN: float = 0.85
SPLIT_FACTOR_MIN_DOWN: float = 0.02
SPLIT_FACTOR_MIN_UP: float = 1.15
SPLIT_FACTOR_MAX_UP: float = 50.0

_DAILY_PRICE_FIELDS: tuple[str, ...] = (
    "added_price",
    "support_floor",
    "base60_floor",
    "trigger_price",
    "current_price",
    "pivot_high",
    "invalidation_floor",
    "safe_entry_max",
    "review_zone_20",
    "review_zone_25",
    "review_zone_30",
    "review_zone_50",
    "avwap_90",
)

_WEEKLY_PRICE_FIELDS: tuple[str, ...] = (
    "trigger_price",
    "current_price",
    "support_floor",
    "ceiling_13w",
    "review_zone_20",
    "review_zone_25",
    "review_zone_30",
    "review_zone_50",
    "exit_alert_price",
)


def enabled() -> bool:
    """Default ON; set STOCKYA_SPLIT_ADJUST=0 to disable split/bonus adjustment."""
    return os.environ.get("STOCKYA_SPLIT_ADJUST", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def _norm_sym(symbol: str) -> str:
    s = symbol.strip().upper()
    return s if s.endswith(".NS") else f"{s}.NS"


def _action_key(symbol: str, ex_date: str) -> str:
    return f"{_norm_sym(symbol)}|{ex_date}"


def is_split_ratio(ratio: Optional[float]) -> bool:
    """True when `prev_close_today / close_yesterday` indicates an NSE-adjusted
    capital action (split / bonus / consolidation) rather than normal trading."""
    if ratio is None or not math.isfinite(ratio) or ratio <= 0.0:
        return False
    return (
        SPLIT_FACTOR_MIN_DOWN <= ratio <= SPLIT_FACTOR_MAX_DOWN
        or SPLIT_FACTOR_MIN_UP <= ratio <= SPLIT_FACTOR_MAX_UP
    )


def parse_split_bonus_subject(subject: str) -> Optional[float]:
    """Parse an NSE Corporate Actions subject string into a `price_factor`.

    Examples:
      - 'Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share' -> 0.5
      - 'Bonus 1:1' -> 0.5
      - 'Bonus 2:1' -> 0.333333...
    Returns None if not a recognized split/bonus.
    """
    if not subject:
        return None
    txt = str(subject)
    m_split = re.search(
        r"from\s+rs\.?\s*([0-9]+(?:\.[0-9]+)?)\s*/?-?.*?to\s+rs\.?\s*([0-9]+(?:\.[0-9]+)?)",
        txt,
        flags=re.IGNORECASE,
    )
    if m_split:
        old_fv = float(m_split.group(1))
        new_fv = float(m_split.group(2))
        if old_fv > 0 and new_fv > 0 and old_fv != new_fv:
            return new_fv / old_fv

    m_bonus = re.search(r"bonus\s+([0-9]+)\s*:\s*([0-9]+)", txt, flags=re.IGNORECASE)
    if m_bonus:
        new_sh = float(m_bonus.group(1))
        held_sh = float(m_bonus.group(2))
        if new_sh > 0 and held_sh > 0:
            return held_sh / (held_sh + new_sh)
    return None


# --------------------------------------------------------------------------- #
# Persistent applied-actions ledger (atomic JSON, strictly idempotent)
# --------------------------------------------------------------------------- #

def load_applied_actions(path: Optional[Path] = None) -> dict[str, dict]:
    p = path or APPLIED_ACTIONS_PATH
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        actions = raw.get("actions") if isinstance(raw, dict) else None
        return dict(actions) if isinstance(actions, dict) else {}
    except Exception:
        log.debug("corporate_actions: failed reading %s", p, exc_info=True)
        return {}


def save_applied_actions(actions: dict[str, dict], path: Optional[Path] = None) -> Path:
    p = path or APPLIED_ACTIONS_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "updated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "actions": actions,
    }
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    return p


def symbol_applied_actions(
    symbol: str,
    applied: dict[str, dict],
) -> list[dict]:
    """Return sorted list of applied actions for `symbol` ascending by `ex_date`."""
    target = _norm_sym(symbol)
    rows = [
        rec for rec in applied.values()
        if isinstance(rec, dict) and _norm_sym(str(rec.get("symbol") or "")) == target
    ]
    rows.sort(key=lambda r: str(r.get("ex_date") or ""))
    return rows


def cumulative_price_factor(
    symbol: str,
    after_date_iso: str,
    through_date_iso: Optional[str] = None,
    *,
    applied: Optional[dict[str, dict]] = None,
    actions_path: Optional[Path] = None,
) -> float:
    """Product of `price_factor` for all applied splits/bonuses of `symbol`
    whose `ex_date` falls in `(after_date_iso, through_date_iso]` (or
    `> after_date_iso` when `through_date_iso` is None). Returns 1.0 if none.

    Used by `board_journal.py` to put pre-split recorded entry fills onto the
    same post-split basis as later exits.
    """
    if not after_date_iso:
        return 1.0
    acts = applied if applied is not None else load_applied_actions(actions_path)
    factor = 1.0
    for rec in symbol_applied_actions(symbol, acts):
        ex_d = str(rec.get("ex_date") or "")
        if not ex_d or ex_d <= after_date_iso:
            continue
        if through_date_iso and ex_d > through_date_iso:
            continue
        f = rec.get("price_factor")
        try:
            fv = float(f)
        except (TypeError, ValueError):
            continue
        if is_split_ratio(fv):
            factor *= fv
    return factor


def _is_consecutive_session_pair(
    prev_d: _date,
    curr_d: _date,
    *,
    verified_sessions: Optional[set[str]] = None,
    verified_holidays: Optional[set[str]] = None,
) -> bool:
    """Return True ONLY when `prev_d` and `curr_d` are verified consecutive NSE
    trading sessions (so `PREV_CLOSE[curr_d]` legitimately refers to `CLOSE[prev_d]`).

    Guards against false split adjustments caused by missing data sessions:
      1. If `verified_sessions` contains ANY market session strictly between
         `prev_d` and `curr_d`, `prev_d` is NOT the prior session -> False.
      2. If zero weekdays (Mon-Fri) lie strictly between `prev_d` and `curr_d`
         (e.g. Mon->Tue or Fri->Mon), they are strictly adjacent -> True.
      3. If >= 1 weekday lies strictly between them, return True ONLY when EVERY
         intervening weekday is explicitly in `verified_holidays` (confirmed NSE
         404 holiday, never a missing/failed download or 2-day data gap).
    """
    if curr_d <= prev_d:
        return False
    prev_iso = prev_d.isoformat()
    curr_iso = curr_d.isoformat()
    if verified_sessions:
        for s_iso in verified_sessions:
            if prev_iso < s_iso < curr_iso:
                return False

    intervening_weekdays = [
        (prev_d + _td(days=k)).isoformat()
        for k in range(1, (curr_d - prev_d).days)
        if (prev_d + _td(days=k)).weekday() < 5
    ]
    if not intervening_weekdays:
        return True
    if verified_holidays and all(wd in verified_holidays for wd in intervening_weekdays):
        return True
    return False


# --------------------------------------------------------------------------- #
# OHLCV DataFrame adjustment (pure + in-place safe)
# --------------------------------------------------------------------------- #

def adjust_ohlcv_df(
    df: pd.DataFrame,
    ex_date: str,
    price_factor: float,
    *,
    scale_prev_close: bool = True,
) -> pd.DataFrame:
    """Scale all OHLCV rows strictly BEFORE `ex_date` onto the post-split basis.

    Multiplies Open/High/Low/Close (and optional PrevClose) by `price_factor`
    and divides Volume (and optional DeliveryQty) by `price_factor` so rupee
    turnover and delivery % remain invariant.
    """
    if df is None or df.empty or not is_split_ratio(price_factor):
        return df
    out = df.copy()
    if "Date" in out.columns:
        dates = pd.to_datetime(out["Date"], errors="coerce")
        mask = dates < pd.Timestamp(ex_date)
    else:
        idx = pd.to_datetime(out.index, errors="coerce")
        mask = idx < pd.Timestamp(ex_date)

    if not bool(mask.any()):
        return out

    price_cols = ["Open", "High", "Low", "Close"]
    if scale_prev_close and "PrevClose" in out.columns:
        price_cols.append("PrevClose")
    for col in price_cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype(float)
            out.loc[mask, col] = out.loc[mask, col] * price_factor

    for vcol in ("Volume", "DeliveryQty"):
        if vcol in out.columns:
            out[vcol] = pd.to_numeric(out[vcol], errors="coerce").astype(float)
            out.loc[mask, vcol] = out.loc[mask, vcol] / price_factor
    return out


def detect_and_adjust_merged_df(
    symbol: str,
    existing_df: pd.DataFrame,
    fresh_df: pd.DataFrame,
    applied: dict[str, dict],
    *,
    verified_sessions: Optional[set[str]] = None,
    verified_holidays: Optional[set[str]] = None,
) -> tuple[pd.DataFrame, list[dict]]:
    """Merge already-adjusted `existing_df` with raw `fresh_df`, detecting and
    adjusting any NSE `PREV_CLOSE`-confirmed splits or bonuses.

    Requires verified consecutive trading sessions before rewriting history so
    missing-session data gaps (e.g. a 2-day download drop during a sharp move)
    can NEVER trigger a false split adjustment.

    Returns `(adjusted_combined_df, newly_detected_actions)`.
    """
    norm_sym = _norm_sym(symbol)

    # 1. Scale any freshly downloaded historical rows strictly before already-applied
    #    ex-dates so cold/partial re-downloads stay on the same post-split basis.
    adj_fresh = fresh_df.copy() if fresh_df is not None and not fresh_df.empty else pd.DataFrame()
    if not adj_fresh.empty and "Date" in adj_fresh.columns:
        adj_fresh["_is_fresh"] = True
        for act in symbol_applied_actions(norm_sym, applied):
            ex_d = str(act.get("ex_date") or "")
            fac = float(act.get("price_factor") or 1.0)
            if ex_d and is_split_ratio(fac):
                adj_fresh = adjust_ohlcv_df(adj_fresh, ex_d, fac, scale_prev_close=True)

    adj_existing = existing_df.copy() if existing_df is not None and not existing_df.empty else pd.DataFrame()
    if not adj_existing.empty:
        adj_existing["_is_fresh"] = False

    combined = pd.concat([adj_existing, adj_fresh], ignore_index=True, sort=False)
    if combined.empty or "Date" not in combined.columns:
        return combined, []

    combined["Date"] = pd.to_datetime(combined["Date"], errors="coerce")
    combined = combined.dropna(subset=["Date", "Open", "High", "Low", "Close", "Volume"])
    combined = combined.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)
    if len(combined) < 2 or "PrevClose" not in combined.columns:
        return combined.drop(columns=["_is_fresh"], errors="ignore"), []

    newly_detected: list[dict] = []
    # 2. Walk consecutive sessions; when a fresh bar's NSE PrevClose diverges from
    #    prior session's Close by a split/bonus factor, rescale all prior rows!
    for i in range(1, len(combined)):
        if not bool(combined.at[i, "_is_fresh"]):
            continue
        prev_cl_ref = combined.at[i, "PrevClose"]
        prior_bar_cl = combined.at[i - 1, "Close"]
        try:
            pc_ref = float(prev_cl_ref)
            pb_cl = float(prior_bar_cl)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(pc_ref) and math.isfinite(pb_cl) and pc_ref > 0.0 and pb_cl > 0.0):
            continue
        ratio = pc_ref / pb_cl
        if not is_split_ratio(ratio):
            continue
        prev_dt = combined.at[i - 1, "Date"].date()
        curr_dt = combined.at[i, "Date"].date()
        ex_iso = curr_dt.isoformat()
        if not _is_consecutive_session_pair(
            prev_dt,
            curr_dt,
            verified_sessions=verified_sessions,
            verified_holidays=verified_holidays,
        ):
            log.warning(
                "corporate_actions: skipping unverified gap for %s (%s -> %s, "
                "ratio=%.4f) — missing session(s) could explain PrevClose diff; "
                "use confirmed corporate action to adjust.",
                norm_sym, prev_dt.isoformat(), ex_iso, ratio,
            )
            continue
        key = _action_key(norm_sym, ex_iso)
        if key in applied:
            continue

        combined = adjust_ohlcv_df(combined, ex_iso, ratio, scale_prev_close=False)
        action = {
            "symbol": norm_sym,
            "ex_date": ex_iso,
            "price_factor": round(ratio, 6),
            "source": "nse_bhavcopy_prev_close",
            "prior_close": round(pb_cl, 4),
            "nse_prev_close": round(pc_ref, 4),
            "detected_at": datetime.now(IST).isoformat(timespec="seconds"),
        }
        applied[key] = action
        newly_detected.append(action)
        log.info(
            "corporate_actions: detected %s ex_date=%s factor=%.4f (prior_close=%.2f -> nse_prev_close=%.2f)",
            norm_sym, ex_iso, ratio, pb_cl, pc_ref,
        )

    return combined.drop(columns=["_is_fresh"], errors="ignore"), newly_detected


# --------------------------------------------------------------------------- #
# Rescale saved Daily & Weekly state levels onto the same post-split basis
# --------------------------------------------------------------------------- #

def _scale_price_fields(entry: dict, fields: tuple[str, ...], factor: float) -> bool:
    changed = False
    for k in fields:
        v = entry.get(k)
        if isinstance(v, (int, float)) and math.isfinite(v) and v > 0:
            entry[k] = round(float(v) * factor, 2)
            changed = True
    return changed


def rescale_persisted_states(
    actions: list[dict],
    *,
    daily_state_path: Optional[Path] = None,
    weekly_state_path: Optional[Path] = None,
) -> dict[str, int]:
    """Rescale pre-split trigger/support/floor levels in Daily & Weekly JSON state.

    Only entries whose `added_date` / `promoted_date` / `promoted_week` is
    strictly BEFORE `ex_date` are rescaled, and each entry tracks an
    `applied_split_keys` list so rescaling is strictly idempotent.
    """
    if not actions:
        return {"daily_scaled": 0, "weekly_scaled": 0}

    from . import accumulation_watchlist as _wl
    from . import weekly_accumulation as _wk

    d_path = daily_state_path or _wl.WATCHLIST_PATH
    w_path = weekly_state_path or _wk.WEEKLY_STATE_PATH

    daily_scaled = 0
    weekly_scaled = 0

    # ---- Daily Watchlist & Active BUYs ----
    if d_path.exists():
        d_state = _wl.load_state(d_path)
        d_dirty = False
        for act in actions:
            sym = _norm_sym(str(act.get("symbol") or ""))
            ex_date = str(act.get("ex_date") or "")
            factor = float(act.get("price_factor") or 1.0)
            akey = _action_key(sym, ex_date)
            if not ex_date or not is_split_ratio(factor):
                continue

            for bucket_name, date_key in (("active", "added_date"), ("active_buys", "promoted_date")):
                bucket = d_state.get(bucket_name) or {}
                for k_sym in (sym, sym[:-3] if sym.endswith(".NS") else sym):
                    entry = bucket.get(k_sym)
                    if not isinstance(entry, dict):
                        continue
                    applied_keys = list(entry.get("applied_split_keys") or [])
                    if akey in applied_keys:
                        continue
                    anchor_date = str(entry.get(date_key) or entry.get("added_date") or "")
                    if anchor_date and anchor_date < ex_date:
                        if _scale_price_fields(entry, _DAILY_PRICE_FIELDS, factor):
                            applied_keys.append(akey)
                            entry["applied_split_keys"] = applied_keys
                            daily_scaled += 1
                            d_dirty = True
        if d_dirty:
            _wl.save_state(d_state, d_path)
            log.info("corporate_actions: rescaled %d Daily watchlist/BUY entry(ies)", daily_scaled)

    # ---- Weekly Active BUYs ----
    if w_path.exists():
        w_state = _wk.load_weekly_state(w_path)
        w_dirty = False
        for act in actions:
            sym = _norm_sym(str(act.get("symbol") or ""))
            ex_date = str(act.get("ex_date") or "")
            factor = float(act.get("price_factor") or 1.0)
            akey = _action_key(sym, ex_date)
            if not ex_date or not is_split_ratio(factor):
                continue

            bucket = w_state.get("active_buys") or {}
            for k_sym in (sym, sym[:-3] if sym.endswith(".NS") else sym):
                entry = bucket.get(k_sym)
                if not isinstance(entry, dict):
                    continue
                applied_keys = list(entry.get("applied_split_keys") or [])
                if akey in applied_keys:
                    continue
                anchor_week = str(entry.get("promoted_week") or "")
                if anchor_week and anchor_week < ex_date:
                    if _scale_price_fields(entry, _WEEKLY_PRICE_FIELDS, factor):
                        applied_keys.append(akey)
                        entry["applied_split_keys"] = applied_keys
                        weekly_scaled += 1
                        w_dirty = True
        if w_dirty:
            _wk.save_weekly_state(w_state, w_path)
            log.info("corporate_actions: rescaled %d Weekly active BUY entry(ies)", weekly_scaled)

    return {"daily_scaled": daily_scaled, "weekly_scaled": weekly_scaled}


def apply_corporate_action(
    symbol: str,
    ex_date: str,
    price_factor: float,
    *,
    ohlcv_root: Optional[Path] = None,
    daily_state_path: Optional[Path] = None,
    weekly_state_path: Optional[Path] = None,
    actions_path: Optional[Path] = None,
    source: str = "manual",
) -> dict:
    """Apply a verified split/bonus action atomically to OHLCV CSV + Daily/Weekly state."""
    if not is_split_ratio(price_factor):
        return {"applied": False, "reason": "factor_out_of_range"}
    norm_sym = _norm_sym(symbol)
    akey = _action_key(norm_sym, ex_date)
    applied = load_applied_actions(actions_path)
    if akey in applied:
        return {"applied": False, "reason": "already_applied"}

    ohlcv_updated = False
    root = ohlcv_root or (_DATA_DIR / "ohlcv")
    for cand in (root / f"{norm_sym}.csv", root / f"{norm_sym[:-3]}.csv"):
        if cand.exists():
            df = pd.read_csv(cand)
            adj = adjust_ohlcv_df(df, ex_date, price_factor, scale_prev_close=False)
            if "Volume" in adj.columns:
                adj["Volume"] = pd.to_numeric(adj["Volume"], errors="coerce").round().astype("int64")
            adj.to_csv(cand, index=False)
            ohlcv_updated = True
            break

    action = {
        "symbol": norm_sym,
        "ex_date": ex_date,
        "price_factor": round(price_factor, 6),
        "source": source,
        "detected_at": datetime.now(IST).isoformat(timespec="seconds"),
    }
    state_counts = rescale_persisted_states(
        [action],
        daily_state_path=daily_state_path,
        weekly_state_path=weekly_state_path,
    )
    applied[akey] = action
    save_applied_actions(applied, actions_path)
    return {"applied": True, "ohlcv_updated": ohlcv_updated, **state_counts}
