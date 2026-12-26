"""Offline Multi-Regime Walk-Forward Benchmark — Anti-Overfitting Harness.

Purpose:
    Prevent single-stock or single-regime curve-fitting (PRINCIPLES §9). Any
    proposed change to Stockiya's gates, ranker, buy-readiness, or exit math
    can be benchmarked offline across multiple market periods, volatility lanes,
    and market-regime states (ON vs OFF) BEFORE shipping.

Strict rules:
    - Zero network calls; reads local CSV (NSE Quote-Equity or standard OHLCV)
      or Yahoo chart JSON files only.
    - Zero lookahead: day D uses strictly df.iloc[:D+1].
    - Always prints an anti-outlier check (excluding the top-1 winner ticker so
      one multibagger never hides weak broad expectancy).
    - Uses Stockiya's exact live pipeline stages, ranker, buy_readiness, and
      position_sizer rules.

Usage:
    python scripts/benchmark_regimes.py
    python scripts/benchmark_regimes.py --data-dir path/to/ohlcv --regime-file path/to/CNX100.json
    python scripts/benchmark_regimes.py --data-dir path/to/ohlcv --save-json report.json
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend import accumulation_watchlist as _wl
from backend.buy_readiness import assess_buy_readiness
from backend.pipeline import (
    COMPOSITE_TAU,
    PipelineContext,
    PipelineResult,
    compute_composite,
    hard_gates_passed,
)
from backend.position_sizer import size_position
from backend.stages import (
    accum_screen,
    accumulation,
    breakout,
    consolidation,
    distribution_veto,
    hard_rejects,
    hypothesis,
    lt_distribution_veto,
    lt_flow,
    rank,
    volume,
)

_NSE_FILENAME_RE = re.compile(r"Quote-Equity-([A-Z0-9&-]+)-EQ-", re.IGNORECASE)


def _symbol_from_path(path: Path) -> str:
    m = _NSE_FILENAME_RE.search(path.name)
    if m:
        sym = m.group(1).upper()
        return sym if sym.endswith(".NS") else f"{sym}.NS"
    stem = path.stem.upper()
    if stem.endswith("-EQ"):
        stem = stem[:-3]
    return stem if stem.endswith(".NS") else f"{stem}.NS"


def _clean_num_series(s: pd.Series) -> pd.Series:
    if s.dtype == object:
        s = s.astype(str).str.replace(",", "", regex=False).str.strip()
    return pd.to_numeric(s, errors="coerce")


def load_ohlcv_file(path: Path) -> Optional[pd.DataFrame]:
    """Load an NSE Quote-Equity CSV, standard OHLCV CSV, or Yahoo chart JSON."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        res = (raw.get("chart") or {}).get("result") or []
        if not res:
            return None
        r0 = res[0]
        ts = r0.get("timestamp") or []
        q = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
        adj = ((r0.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose")
        if not ts or not q.get("close"):
            return None
        rows = []
        for i, t in enumerate(ts):
            c, o, h, l, v = q["close"][i], q["open"][i], q["high"][i], q["low"][i], q["volume"][i]
            if None in (c, o, h, l, v):
                continue
            factor = float(adj[i]) / float(c) if (adj and i < len(adj) and adj[i] is not None and c > 0) else 1.0
            rows.append(
                {
                    "Date": pd.Timestamp(t, unit="s", tz="Asia/Kolkata").normalize().tz_localize(None),
                    "Open": float(o) * factor,
                    "High": float(h) * factor,
                    "Low": float(l) * factor,
                    "Close": float(c) * factor,
                    "Volume": float(v),
                }
            )
        if not rows:
            return None
        return pd.DataFrame(rows).drop_duplicates(subset=["Date"]).set_index("Date").sort_index()

    if suffix == ".csv":
        try:
            df = pd.read_csv(path)
        except Exception:
            return None
        cols = {c.strip().lower(): c for c in df.columns}
        date_col = cols.get("date")
        o_col = cols.get("open")
        h_col = cols.get("high")
        l_col = cols.get("low")
        c_col = cols.get("close")
        v_col = cols.get("volume")
        if not all((date_col, o_col, h_col, l_col, c_col, v_col)):
            return None
        raw_dates = df[date_col].astype(str).str.strip()
        parsed_dates = pd.to_datetime(raw_dates, format="%d-%b-%y", errors="coerce")
        if parsed_dates.isna().all():
            parsed_dates = pd.to_datetime(raw_dates, format="mixed", errors="coerce")
        out = pd.DataFrame(
            {
                "Date": parsed_dates,
                "Open": _clean_num_series(df[o_col]),
                "High": _clean_num_series(df[h_col]),
                "Low": _clean_num_series(df[l_col]),
                "Close": _clean_num_series(df[c_col]),
                "Volume": _clean_num_series(df[v_col]),
            }
        ).dropna()
        if out.empty:
            return None
        return out.drop_duplicates(subset=["Date"]).set_index("Date").sort_index()
    return None


def load_dataset(
    data_dir: Path,
    regime_file: Optional[Path] = None,
    min_bars: int = 240,
) -> tuple[dict[str, pd.DataFrame], Optional[pd.DataFrame]]:
    stocks: dict[str, pd.DataFrame] = {}
    regime_df: Optional[pd.DataFrame] = load_ohlcv_file(regime_file) if regime_file else None
    for p in sorted(data_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".csv", ".json"):
            continue
        if regime_file and p.resolve() == regime_file.resolve():
            continue
        if p.stem.upper() in ("CNX100", "^CNX100", "NIFTY100", "NSEI", "^NSEI"):
            if regime_df is None:
                regime_df = load_ohlcv_file(p)
            continue
        df = load_ohlcv_file(p)
        if df is not None and len(df) >= min_bars:
            stocks[_symbol_from_path(p)] = df
    return stocks, regime_df


def build_regime_map(
    stocks: dict[str, pd.DataFrame],
    regime_df: Optional[pd.DataFrame],
) -> tuple[dict[pd.Timestamp, bool], str]:
    if regime_df is not None and len(regime_df) >= 60:
        c = regime_df["Close"]
        ma50 = c.rolling(50).mean()
        return (
            {dt: bool(c.loc[dt] > ma50.loc[dt]) for dt in c.index if pd.notna(ma50.loc[dt])},
            "index (>50d MA)",
        )
    closes = pd.DataFrame({s: d["Close"] / d["Close"].iloc[0] for s, d in stocks.items()}).ffill()
    eq = closes.mean(axis=1)
    ma50 = eq.rolling(50).mean()
    return (
        {dt: bool(eq.loc[dt] > ma50.loc[dt]) for dt in eq.index if pd.notna(ma50.loc[dt])},
        f"equal-weight {len(stocks)}-stock proxy (>50d MA)",
    )


def simulate_trade(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    entry_idx: int,
    atr_pct: Optional[float],
    risk_pct: float,
    use_runner: bool = True,
) -> dict:
    entry = float(closes[entry_idx])
    atr_frac = (atr_pct / 100.0) if (atr_pct is not None and atr_pct > 0) else None
    plan = size_position(
        account_value=100_000.0,
        entry=entry,
        risk_pct=risk_pct,
        atr_pct=atr_frac,
        runner_fraction=0.25 if use_runner else 0.0,
    )
    stop_dist = entry - plan.stop
    if stop_dist <= 0:
        return {
            "r_mult": 0.0, "acct_pct": 0.0, "exit_reason": "invalid",
            "t1_hit": False, "t2_hit": False,
            "ret_30": None, "ret_60": None, "ret_90": None, "mfe": 0.0, "mae": 0.0,
        }

    w_t1 = 0.50
    w_t2 = 0.25 if use_runner else 0.50
    w_run = 0.25 if use_runner else 0.0
    stop, t1, t2 = plan.stop, plan.t1, plan.t2
    t1_hit = t2_hit = False
    realized_r = 0.0
    rem_w = 1.0
    exit_reason = "open"

    n = len(closes)
    fwd_n = n - 1 - entry_idx
    mfe = mae = 0.0
    ret_30 = float((closes[entry_idx + 30] / entry - 1.0) * 100.0) if fwd_n >= 30 else None
    ret_60 = float((closes[entry_idx + 60] / entry - 1.0) * 100.0) if fwd_n >= 60 else None
    ret_90 = float((closes[entry_idx + 90] / entry - 1.0) * 100.0) if fwd_n >= 90 else None

    for day in range(1, fwd_n + 1):
        idx = entry_idx + day
        hi, lo, cl, op = float(highs[idx]), float(lows[idx]), float(closes[idx]), float(opens[idx])
        mfe = max(mfe, (hi / entry - 1.0) * 100.0)
        mae = min(mae, (lo / entry - 1.0) * 100.0)
        if rem_w <= 1e-9:
            break
        if day == 45 and not t1_hit:
            stop = max(stop, entry - 0.5 * stop_dist)
        if lo <= stop:
            fill = min(op, stop) if op < stop else stop
            realized_r += rem_w * ((fill - entry) / stop_dist)
            rem_w = 0.0
            exit_reason = "runner_stop" if t2_hit else ("breakeven_stop" if t1_hit else "stop_loss")
            break
        if not t1_hit and hi >= t1:
            t1_hit = True
            realized_r += w_t1 * ((t1 - entry) / stop_dist)
            rem_w -= w_t1
            stop = max(stop, entry)
        if t1_hit and not t2_hit and hi >= t2:
            t2_hit = True
            realized_r += w_t2 * ((t2 - entry) / stop_dist)
            rem_w -= w_t2
            if w_run <= 0:
                exit_reason = "t2_hit"
                break
            stop = max(stop, t1)
        if t2_hit and rem_w > 0 and day >= 5:
            stop = max(stop, float(lows[max(0, idx - 20) : idx].min()))
        if day >= 90 and not t1_hit and rem_w > 0:
            realized_r += rem_w * ((cl - entry) / stop_dist)
            rem_w = 0.0
            exit_reason = "day90_time_stop"
            break
        if day >= 180 and rem_w > 0:
            realized_r += rem_w * ((cl - entry) / stop_dist)
            rem_w = 0.0
            exit_reason = "day180_cap"
            break

    if rem_w > 1e-9 and fwd_n > 0:
        realized_r += rem_w * ((float(closes[-1]) - entry) / stop_dist)

    return {
        "r_mult": realized_r,
        "acct_pct": realized_r * risk_pct * 100.0,
        "exit_reason": exit_reason,
        "t1_hit": t1_hit,
        "t2_hit": t2_hit,
        "ret_30": ret_30,
        "ret_60": ret_60,
        "ret_90": ret_90,
        "mfe": mfe,
        "mae": mae,
    }


def _half_year_label(dt: pd.Timestamp) -> str:
    return f"{dt.year}-H{1 if dt.month <= 6 else 2}"


def run_benchmark(
    stocks: dict[str, pd.DataFrame],
    regime_map: dict[pd.Timestamp, bool],
    *,
    cooldown_days: int = 15,
    min_forward_bars: int = 30,
    warmup_bars: int = 210,
) -> list[dict]:
    """Walk-forward the live Stockiya pipeline over all loaded stocks."""
    saved_univ = rank.VOLUME_UNIVERSE_SET
    rank.VOLUME_UNIVERSE_SET = saved_univ | frozenset(stocks.keys())
    events: list[dict] = []
    t0 = time.time()
    try:
        for idx_s, (sym, df) in enumerate(stocks.items(), start=1):
            n = len(df)
            end_idx = n - min_forward_bars - 1
            if end_idx <= warmup_bars:
                continue
            opens = df["Open"].to_numpy(dtype=float)
            highs = df["High"].to_numpy(dtype=float)
            lows = df["Low"].to_numpy(dtype=float)
            closes = df["Close"].to_numpy(dtype=float)
            dates = df.index
            last_idx = -999

            for i in range(warmup_bars, end_idx):
                if i - last_idx < cooldown_days:
                    continue
                sub = df.iloc[: i + 1]
                dt = dates[i]
                today_iso = dt.strftime("%Y-%m-%d")
                ctx = PipelineContext(symbol=sym, trace_id="bench", today_iso=today_iso, ohlcv=sub)

                sr_hr = hard_rejects.run(ctx)
                ctx.stage_results["HR"] = sr_hr
                if not sr_hr.passed:
                    continue
                sr_dv = distribution_veto.run(ctx)
                ctx.stage_results["DV"] = sr_dv
                if not sr_dv.passed:
                    continue
                ctx.stage_results["ACS"] = accum_screen.run(ctx)
                ctx.stage_results["AC"] = accumulation.run(ctx)
                sr_ltv = lt_distribution_veto.run(ctx)
                ctx.stage_results["LTV"] = sr_ltv
                if not sr_ltv.passed:
                    continue

                ctx.stage_results["LT"] = lt_flow.run(ctx)
                ctx.stage_results["CS"] = consolidation.run(ctx)
                ctx.stage_results["VD"] = volume.run(ctx)
                ctx.stage_results["BR"] = breakout.run(ctx)

                if not hard_gates_passed(ctx.stage_results):
                    continue
                comp = compute_composite(ctx.stage_results)
                if comp < COMPOSITE_TAU:
                    continue

                res = PipelineResult(
                    symbol=sym,
                    trace_id="bench",
                    passed_gates=all(sr.passed for sr in ctx.stage_results.values()),
                    composite_score=comp,
                    selected=False,
                    rank=None,
                    stage_results=ctx.stage_results,
                    pick_payload={},
                    snapshot={"current": float(closes[i]), "company": sym},
                    ohlcv=sub,
                )
                selected = rank.rank_survivors([res], top_n=1)
                if not selected:
                    continue

                reg_on = regime_map.get(dt, True)
                pick_res = selected[0]
                payload = hypothesis.build_pick_payload(
                    pick_res,
                    pick_res.snapshot,
                    account_value=100_000.0,
                    today_iso=today_iso,
                    regime_passed=reg_on,
                )
                verdict = assess_buy_readiness(payload) or {}
                cs_f = ctx.stage_results["CS"].features or {}
                lt_f = ctx.stage_results["LT"].features or {}
                atr_pct = cs_f.get("atr_pct")
                vol_lane = payload.get("volatility_lane", "core")
                eff_risk = (0.005 if vol_lane == "high_vol" else 0.01) * (0.5 if not reg_on else 1.0)
                full_risk = 0.005 if vol_lane == "high_vol" else 0.01

                sim_std = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=eff_risk, use_runner=False)
                sim_run = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=eff_risk, use_runner=True)
                sim_full = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=full_risk, use_runner=True)

                events.append(
                    {
                        "symbol": sym,
                        "date": today_iso,
                        "half_year": _half_year_label(dt),
                        "regime_on": reg_on,
                        "composite": round(comp, 4),
                        "confirmation": pick_res.confirmation_score,
                        "verdict": verdict.get("state", "unknown"),
                        "verdict_cat": verdict.get("category"),
                        "vol_lane": vol_lane,
                        "atr_pct": atr_pct,
                        "br_passed": bool(ctx.stage_results["BR"].passed),
                        "lt_passed": bool(ctx.stage_results["LT"].passed),
                        "ma150_slope": lt_f.get("ma150_slope_pct"),
                        "r_std": sim_std["r_mult"],
                        "r_run": sim_run["r_mult"],
                        "acct_eff": sim_run["acct_pct"],
                        "acct_full": sim_full["acct_pct"],
                        "exit_reason": sim_run["exit_reason"],
                        "t1_hit": sim_run["t1_hit"],
                        "t2_hit": sim_run["t2_hit"],
                        "ret_30": sim_run["ret_30"],
                        "ret_60": sim_run["ret_60"],
                        "mfe": sim_run["mfe"],
                        "mae": sim_run["mae"],
                    }
                )
                last_idx = i

            if idx_s % 5 == 0 or idx_s == len(stocks):
                print(f"  [{idx_s:2d}/{len(stocks)}] {time.time() - t0:.1f}s | events={len(events)}", flush=True)
    finally:
        rank.VOLUME_UNIVERSE_SET = saved_univ
    return events


def _fmt_row(label: str, rows: list[dict]) -> str:
    n = len(rows)
    if n == 0:
        return f"  {label:<34s}  n=  0"
    win = sum(1 for x in rows if x["r_run"] > 0) / n * 100
    stop = sum(1 for x in rows if x["exit_reason"] == "stop_loss") / n * 100
    t2 = sum(1 for x in rows if x["t2_hit"]) / n * 100
    r_std = sum(x["r_std"] for x in rows) / n
    r_run = sum(x["r_run"] for x in rows) / n
    r30 = [x["ret_30"] for x in rows if x["ret_30"] is not None]
    r60 = [x["ret_60"] for x in rows if x["ret_60"] is not None]
    m30 = statistics.median(r30) if r30 else float("nan")
    m60 = statistics.median(r60) if r60 else float("nan")
    acct_eff = sum(x["acct_eff"] for x in rows)
    return (
        f"  {label:<34s}  n={n:3d} | Win={win:3.0f}% Stop={stop:3.0f}% T2={t2:3.0f}% | "
        f"E[R] std={r_std:+.2f} run={r_run:+.2f} | Med30={m30:+5.1f}% Med60={m60:+5.1f}% | Acct={acct_eff:+6.1f}%"
    )


def print_report(events: list[dict], n_stocks: int, reg_src: str) -> None:
    print(f"\n================ STOCKIYA MULTI-REGIME BENCHMARK ({n_stocks} stocks, regime={reg_src}) ================")
    print(_fmt_row("ALL surfaced events", events))
    for v in ("buy", "watch", "avoid"):
        print(_fmt_row(f"  verdict == {v.upper()}", [x for x in events if x["verdict"] == v]))

    bw = [x for x in events if x["verdict"] in ("buy", "watch")]
    print("\n--- Volatility Lanes (BUY + WATCH) ---")
    for lane in ("core", "high_vol"):
        print(_fmt_row(f"  {lane}", [x for x in bw if x["vol_lane"] == lane]))

    print("\n--- Market Regime ON vs OFF (BUY + WATCH) ---")
    print(_fmt_row("  Regime ON  (index > 50d MA)", [x for x in bw if x["regime_on"]]))
    print(_fmt_row("  Regime OFF (index <= 50d MA)", [x for x in bw if not x["regime_on"]]))
    acct_full = sum(x["acct_full"] for x in bw)
    acct_eff = sum(x["acct_eff"] for x in bw)
    print(f"  Regime-OFF half-risk impact (BUY+WATCH): full={acct_full:+.2f}% -> half-risk={acct_eff:+.2f}%")

    print("\n--- Per Half-Year Regime Slice (BUY + WATCH vs BUY) ---")
    for hy in sorted(set(x["half_year"] for x in events)):
        print(_fmt_row(f"  {hy} (BUY+WATCH)", [x for x in bw if x["half_year"] == hy]))
        print(_fmt_row(f"  {hy} (BUY only)", [x for x in events if x["verdict"] == "buy" and x["half_year"] == hy]))

    # Anti-outlier check: exclude the single highest-total-R symbol
    if bw:
        by_sym: dict[str, float] = defaultdict(float)
        for x in bw:
            by_sym[x["symbol"]] += x["r_run"]
        top_sym = max(by_sym, key=lambda s: by_sym[s])
        print(f"\n--- Anti-Outlier Check (excluding top-1 winner: {top_sym}) ---")
        print(_fmt_row("  BUY + WATCH (excl top-1)", [x for x in bw if x["symbol"] != top_sym]))
        print(_fmt_row("  BUY only    (excl top-1)", [x for x in events if x["verdict"] == "buy" and x["symbol"] != top_sym]))


def run_watchlist_benchmark(
    stocks: dict[str, pd.DataFrame],
    regime_map: dict[pd.Timestamp, bool],
    *,
    min_forward_bars: int = 30,
    warmup_bars: int = 210,
) -> list[dict]:
    """Walk-forward the exact live Early-Accumulation Watchlist state machine."""
    events: list[dict] = []
    t0 = time.time()
    for idx_s, (sym, df) in enumerate(stocks.items(), start=1):
        n = len(df)
        end_idx = n - min_forward_bars - 1
        if end_idx <= warmup_bars:
            continue
        opens = df["Open"].to_numpy(dtype=float)
        highs = df["High"].to_numpy(dtype=float)
        lows = df["Low"].to_numpy(dtype=float)
        closes = df["Close"].to_numpy(dtype=float)
        dates = df.index
        entry: Optional[dict] = None
        cool_until = -999

        for i in range(warmup_bars, end_idx):
            sub = df.iloc[: i + 1]
            dt = dates[i]
            today_iso = dt.strftime("%Y-%m-%d")
            ctx = PipelineContext(symbol=sym, trace_id="bench", today_iso=today_iso, ohlcv=sub)
            sr_hr = hard_rejects.run(ctx)
            sr_dv = distribution_veto.run(ctx) if sr_hr.passed else None
            sr_ac = accumulation.run(ctx) if (sr_dv and sr_dv.passed) else None
            stages = {"HR": sr_hr}
            if sr_dv is not None:
                stages["DV"] = sr_dv
            if sr_ac is not None:
                stages["AC"] = sr_ac
            snap = _wl.compute_bar_snapshot(sub, stages)
            if snap is None:
                continue

            if entry is not None:
                trig = _wl.check_promotion_trigger(entry, snap)
                if trig is not None:
                    reg_on = regime_map.get(dt, True)
                    atr_pct = snap.get("atr_pct")
                    vol_lane = "high_vol" if (atr_pct or 0.0) > 3.0 else "core"
                    full_risk = 0.005 if vol_lane == "high_vol" else 0.01
                    eff_risk = full_risk * (0.5 if not reg_on else 1.0)
                    sim_std = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=eff_risk, use_runner=False)
                    sim_run = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=eff_risk, use_runner=True)
                    sim_full = simulate_trade(opens, highs, lows, closes, i, atr_pct, risk_pct=full_risk, use_runner=True)
                    events.append({
                        "symbol": sym,
                        "date": today_iso,
                        "half_year": _half_year_label(dt),
                        "regime_on": reg_on,
                        "composite": 0.0,
                        "confirmation": _wl.compute_watch_score(snap, int(entry["days_watched"])),
                        "verdict": "buy",
                        "verdict_cat": trig,
                        "vol_lane": vol_lane,
                        "atr_pct": atr_pct,
                        "br_passed": trig == "breakout",
                        "lt_passed": True,
                        "ma150_slope": snap.get("ma150_slope"),
                        "days_watched": entry["days_watched"],
                        "added_date": entry["added_date"],
                        "r_std": sim_std["r_mult"],
                        "r_run": sim_run["r_mult"],
                        "acct_eff": sim_run["acct_pct"],
                        "acct_full": sim_full["acct_pct"],
                        "exit_reason": sim_run["exit_reason"],
                        "t1_hit": sim_run["t1_hit"],
                        "t2_hit": sim_run["t2_hit"],
                        "ret_30": sim_run["ret_30"],
                        "ret_60": sim_run["ret_60"],
                        "mfe": sim_run["mfe"],
                        "mae": sim_run["mae"],
                    })
                    entry = None
                    cool_until = i + _wl.PROMO_REENTRY_COOLDOWN_DAYS
                    continue

                entry["mf_bad_streak"] = 0 if snap["mf_clean"] else int(entry["mf_bad_streak"]) + 1
                if _wl.check_drop_reason(entry, snap) is not None:
                    entry = None
                    cool_until = i + _wl.DROP_REENTRY_COOLDOWN_DAYS
                    continue
                entry["days_watched"] += 1
                continue

            if i < cool_until:
                continue
            if _wl.qualifies_for_watchlist(snap):
                entry = {
                    "symbol": sym,
                    "added_date": today_iso,
                    "added_price": snap["close"],
                    "support_floor": snap["lo20"] or snap["close"] * 0.92,
                    "days_watched": 1,
                    "mf_bad_streak": 0,
                    "delivery_weak_streak": 0,
                }

        if idx_s % 5 == 0 or idx_s == len(stocks):
            print(f"  [WL {idx_s:2d}/{len(stocks)}] {time.time() - t0:.1f}s | promoted={len(events)}", flush=True)
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="Stockiya offline multi-regime benchmark")
    parser.add_argument(
        "--mode",
        choices=("watchlist", "daily"),
        default="watchlist",
        help="watchlist = stateful Qualify->Track->Drop->Promote (live default); daily = legacy daily scan",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=_ROOT / "test_data" / "18months",
        help="Directory containing NSE CSVs or Yahoo chart JSONs",
    )
    parser.add_argument(
        "--regime-file",
        type=Path,
        default=None,
        help="Optional index OHLCV file (^CNX100) for exact [RG] regime",
    )
    parser.add_argument("--cooldown", type=int, default=15, help="Per-symbol dedup cooldown in trading days (daily mode)")
    parser.add_argument("--min-forward", type=int, default=30, help="Min forward bars required for each entry")
    parser.add_argument("--save-json", type=Path, default=None, help="Optional path to save event-level JSON")
    args = parser.parse_args()

    stocks, reg_df = load_dataset(args.data_dir, args.regime_file)
    if not stocks:
        print(f"No qualifying OHLCV files (>=240 bars) found in {args.data_dir}")
        sys.exit(1)
    regime_map, reg_src = build_regime_map(stocks, reg_df)
    print(f"Loaded {len(stocks)} stock(s) from {args.data_dir} | mode={args.mode} | regime: {reg_src}", flush=True)
    if args.mode == "watchlist":
        events = run_watchlist_benchmark(
            stocks,
            regime_map,
            min_forward_bars=args.min_forward,
        )
    else:
        events = run_benchmark(
            stocks,
            regime_map,
            cooldown_days=args.cooldown,
            min_forward_bars=args.min_forward,
        )
    print_report(events, len(stocks), reg_src)
    if args.save_json:
        args.save_json.write_text(json.dumps(events, indent=2, default=str), encoding="utf-8")
        print(f"\nSaved {len(events)} events -> {args.save_json}")


if __name__ == "__main__":
    main()
