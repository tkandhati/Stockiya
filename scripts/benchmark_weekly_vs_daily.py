"""Apples-to-Apples Walk-Forward Benchmark: Daily Watchlist v1 vs Parallel Weekly Engine & E2 Exits.

Implements institutional backtesting controls:
  1. Frozen thresholds imported directly from `backend.accumulation_watchlist` and
     `backend.weekly_accumulation` (zero curve-fitting inside this script).
  2. Strict causality & point-in-time eligibility (no future bars, completed weeks
     only, self-excluding weekly benchmarks).
  3. Next-session OPEN fills for BOTH entries and exits (EOD signal on day/week `t`
     fills at `Open[t_next]`), deducting realistic NSE delivery round-trip trading
     costs (`--cost-bps 30` default: 20 bps STT + ~10 bps charges & slippage).
  4. Clean attribution separating Entry Quality from Exit Quality:
       * Table 1 (Entry comparison, identical Fixed 18w ~4m Hold exit):
           - Daily Watchlist v1 (current live engine)
           - Weekly W-A (no Pocket Pivot)
           - Weekly W-A + Weekly Pocket Pivot
       * Table 2 (Exit comparison, identical entries):
           - Fixed 18w (~4m) Hold
           - 4m Target + E2 Early Exit (exit on first RED E2 alert OR at 18w)
           - E2 Trailing Exit (hold until RED E2 alert, max 26w)
  5. Reports trade counts (`n`), Win%, Median%, Mean%, >=+20%, <=-15%, Avg Hold,
     Worst Trade%, Median Intra-Trade MaxDD%, and 10-slot Daily-Marked Portfolio
     MaxDD%, split across Full Period, 2025 vs 2026 out-of-time, and data buckets.

Usage:
    python scripts/benchmark_weekly_vs_daily.py
    python scripts/benchmark_weekly_vs_daily.py --data-dirs dir1 dir2 --cost-bps 30
    python scripts/benchmark_weekly_vs_daily.py --data-dirs dir1 dir2 --top350-only
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import statistics as st
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend import accumulation_watchlist as WL
from backend import weekly_accumulation as WA
from backend.universe import (
    CAP_CATEGORIES,
    cap_category,
    cap_sort_key,
    market_cap_rank,
)
from scripts.benchmark_regimes import _symbol_from_path, load_ohlcv_file


@dataclass
class Trade:
    symbol: str
    bucket: str
    engine: str
    exit_mode: str
    signal_date: str
    entry_date: str
    exit_signal_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    gross_ret_pct: float
    net_ret_pct: float
    hold_weeks: float
    intra_max_dd_pct: float
    exit_reason: str
    matured_18w: bool
    cap_category: str = "OTHER"
    mcap_rank: Optional[int] = None


def _bucket_label(dir_path: Path) -> str:
    name = dir_path.name.lower()
    if "loser" in name:
        return "LOSER40"
    if name in ("test40", "winners", "winner40"):
        return "WINNER40"
    if "live_postcheck" in name or "balanced" in name:
        return "BALANCED30"
    return dir_path.name.upper()


def _load_top_n_set(n: int = 400) -> set[str]:
    p = _ROOT / "config" / "universe_custom.txt"
    if not p.exists():
        return set()
    syms: list[str] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip()
        if not s:
            continue
        syms.append(s if s.endswith(".NS") else f"{s}.NS")
    return set(syms[:n])


def load_multi_dirs(
    data_dirs: list[Path],
    end_iso: str,
    *,
    top350_only: bool = False,
    top_n_only: int = 0,
) -> dict[str, tuple[pd.DataFrame, str]]:
    """Load deduplicated OHLCV frames across one or more local directories."""
    eff_top_n = top_n_only if top_n_only > 0 else (350 if top350_only else 0)
    top_set = _load_top_n_set(eff_top_n) if eff_top_n > 0 else set()
    stocks: dict[str, tuple[pd.DataFrame, str]] = {}

    def _add(sym: str, df: Optional[pd.DataFrame], bucket: str) -> None:
        if df is None or df.empty:
            return
        if eff_top_n > 0 and sym not in top_set:
            return
        df = df.loc[df.index <= end_iso].copy()
        if getattr(df.index, "tz", None) is not None:
            df.index = df.index.tz_localize(None)
        if len(df) < 200:
            return
        if sym in stocks:
            old_df, old_b = stocks[sym]
            best_df = df if len(df) >= len(old_df) else old_df
            best_b = bucket if bucket in ("WINNER40", "LOSER40") else old_b
            stocks[sym] = (best_df, best_b)
        else:
            stocks[sym] = (df, bucket)

    for d in data_dirs:
        if not d.exists():
            print(f"[warn] directory not found: {d}", file=sys.stderr)
            continue
        bucket = _bucket_label(d)
        manifest = d / "manifest.json"
        if manifest.exists():
            try:
                items = json.loads(manifest.read_text(encoding="utf-8-sig"))
                for it in items:
                    if it.get("fetched") and it.get("file"):
                        sym = str(it["symbol"])
                        if not sym.endswith(".NS"):
                            sym = f"{sym}.NS"
                        _add(sym, load_ohlcv_file(d / it["file"]), bucket)
                continue
            except Exception:
                pass
        for p in sorted(d.iterdir()):
            if p.suffix.lower() not in (".csv", ".json"):
                continue
            if p.name.lower() == "manifest.json" or "cnx100" in p.name.lower() or "nifty" in p.name.lower():
                continue
            sym = _symbol_from_path(p)
            _add(sym, load_ohlcv_file(p), bucket)

    return stocks


# --------------------------------------------------------------------------- #
# Causal Signal Generators (using exact frozen production functions)
# --------------------------------------------------------------------------- #

def generate_daily_signals(
    df: pd.DataFrame,
    start_iso: str,
    end_iso: str,
) -> list[dict]:
    """Replay exact Daily Watchlist v1 lifecycle on `df` -> promoted BUY signals."""
    n = len(df)
    if n < 205:
        return []

    # Cheap vectorized pre-filter ONLY for non-watched days (strictly looser than
    # WL.qualifies_for_watchlist bounds so we skip impossible bars with 0 divergence)
    c = df["Close"].astype(float)
    h = df["High"].astype(float)
    l = df["Low"].astype(float)
    ma150 = c.rolling(150).mean()
    ma150_sl = (ma150 / ma150.shift(50) - 1.0) * 100.0
    vs150 = (c / ma150.replace(0.0, np.nan) - 1.0) * 100.0
    ret180 = (c / c.shift(180).replace(0.0, np.nan) - 1.0) * 100.0
    rng20 = (h.rolling(20).max() - l.rolling(20).min()) / c.rolling(20).mean().replace(0.0, np.nan)

    loose_qual = (
        (vs150 >= WL.QUAL_MIN_VS_MA150_PCT - 0.5)
        & (vs150 <= WL.QUAL_MAX_VS_MA150_PCT + 0.5)
        & (ma150_sl >= WL.QUAL_MIN_MA150_SLOPE_PCT - 0.5)
        & (ret180 <= WL.QUAL_MAX_RET_180D_PCT + 1.0)
        & (rng20 <= WL.QUAL_MAX_RANGE_20D + 0.01)
    ).fillna(False).to_numpy()

    dates = df.index
    pre = WL._precompute_causal_arrays(df)
    signals: list[dict] = []
    watched: Optional[dict] = None
    cooldown = 0

    for i in range(200, n):
        iso = dates[i].strftime("%Y-%m-%d")
        if iso > end_iso:
            break
        if cooldown > 0:
            cooldown -= 1

        if watched is None and not loose_qual[i]:
            continue

        snap = WL.compute_bar_snapshot(df, _precomputed=pre, _end_idx=i)
        if snap is None:
            continue

        if watched is not None:
            watched["days_watched"] += 1
            watched["mf_bad_streak"] = 0 if snap["mf_clean"] else (watched["mf_bad_streak"] + 1)
            watched["delivery_weak_streak"] = 0
            reason = WL.check_drop_reason(watched, snap)
            if reason is not None:
                watched = None
                cooldown = WL.DROP_REENTRY_COOLDOWN_DAYS
                continue
            trig = WL.check_promotion_trigger(watched, snap)
            if trig is not None:
                if iso >= start_iso:
                    signals.append({
                        "signal_idx": i,
                        "signal_date": iso,
                        "support_floor": watched["support_floor"],
                    })
                watched = None
                cooldown = WL.PROMO_REENTRY_COOLDOWN_DAYS
                continue
        else:
            if cooldown > 0:
                continue
            if WL.qualifies_for_watchlist(snap):
                lo20 = snap.get("lo20") or (snap["close"] * 0.92)
                watched = {
                    "days_watched": 1,
                    "support_floor": float(lo20),
                    "mf_bad_streak": 0,
                    "delivery_weak_streak": 0,
                }
    return signals


def generate_weekly_signals(
    df: pd.DataFrame,
    start_iso: str,
    end_iso: str,
    *,
    use_pocket_pivot: bool,
) -> tuple[Optional[pd.DataFrame], list[dict]]:
    """Replay exact Weekly W-A (+ optional Weekly PP) engine -> completed-week BUY signals."""
    w, _ = WA.to_completed_weeks(df, end_iso)
    if w is None or len(w) < 35:
        return None, []
    wf = WA.compute_weekly_features(w)

    # Map each completed W-FRI bucket to the actual last daily bar index inside that week
    # so next-session Open fill uses the EXACT next daily trading session (handles Friday holidays!)
    daily_idx = df.index
    signals: list[dict] = []
    cooldown_w = 0

    for wi in range(34, len(wf)):
        wk_ts = wf.index[wi]
        wk_iso = wk_ts.strftime("%Y-%m-%d")
        if wk_iso > end_iso:
            break
        if cooldown_w > 0:
            cooldown_w -= 1
            continue
        row = wf.iloc[wi]
        if WA.check_weekly_buy(row, use_pocket_pivot=use_pocket_pivot):
            # Actual last daily session on or before this completed Friday
            pos = int(daily_idx.searchsorted(wk_ts, side="right")) - 1
            if pos < 0:
                continue
            sig_iso = daily_idx[pos].strftime("%Y-%m-%d")
            if sig_iso >= start_iso:
                floor_px = WA._num(row.get("lo4w_prev")) or (float(row["Close"]) * 0.90)
                signals.append({
                    "signal_idx": pos,
                    "signal_date": sig_iso,
                    "week_idx": wi,
                    "week_ending": wk_iso,
                    "support_floor": float(floor_px),
                })
                cooldown_w = WA.WEEKLY_COOLDOWN_WEEKS
    return wf, signals


# --------------------------------------------------------------------------- #
# Next-Session Open Execution + Trading Costs + Exit Rules
# --------------------------------------------------------------------------- #

def _next_session_idx(daily_idx: pd.DatetimeIndex, after_pos: int) -> Optional[int]:
    nxt = after_pos + 1
    return nxt if nxt < len(daily_idx) else None


def _intra_trade_max_dd(closes: np.ndarray, lows: np.ndarray, entry_px: float, i0: int, i1: int) -> float:
    """Worst peak-to-trough drawdown (%) experienced from entry_px through exit bar i1."""
    if i1 < i0 or entry_px <= 0:
        return 0.0
    peak = entry_px
    max_dd = 0.0
    for k in range(i0, i1 + 1):
        c_k = float(closes[k])
        l_k = float(lows[k])
        dd_k = (l_k / peak - 1.0) * 100.0
        if dd_k < max_dd:
            max_dd = dd_k
        if c_k > peak:
            peak = c_k
    return round(max_dd, 2)


def execute_trades(
    *,
    symbol: str,
    bucket: str,
    engine: str,
    exit_mode: str,
    df: pd.DataFrame,
    wf: Optional[pd.DataFrame],
    signals: list[dict],
    cost_bps: float,
    fixed_weeks: int = 18,
    max_e2_weeks: int = 26,
) -> list[Trade]:
    """Simulate strict next-session Open fills + round-trip cost for a signal list.

    exit_mode:
      - 'fixed_18w'    : Fixed 4-month (~126 calendar days) hold; exits at next-session Open.
      - 'e2_cap_18w'   : 4m target with early RED E2 weekly exit (whichever comes first).
      - 'e2_trail_26w' : Hold until RED E2 weekly exit (or max 26w / dataset end).
    """
    daily_idx = df.index
    opens = df["Open"].to_numpy(dtype=float)
    closes = df["Close"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    last_bar = len(df) - 1
    end_ts = daily_idx[-1]
    cost_mult = 1.0 - (cost_bps / 10000.0)

    # Precompute weekly feature frame if needed for E2 exits on daily entries too
    if wf is None and exit_mode != "fixed_18w":
        w, _ = WA.to_completed_weeks(df, end_ts.strftime("%Y-%m-%d"))
        wf = WA.compute_weekly_features(w) if (w is not None and len(w) >= 35) else None

    trades: list[Trade] = []
    busy_until_idx = -1  # no overlapping positions in the same symbol

    for sig in signals:
        sig_pos = int(sig["signal_idx"])
        entry_pos = _next_session_idx(daily_idx, sig_pos)
        if entry_pos is None or entry_pos <= busy_until_idx:
            continue
        entry_px = float(opens[entry_pos])
        if not np.isfinite(entry_px) or entry_px <= 0:
            continue
        entry_ts = daily_idx[entry_pos]
        target_18w_ts = entry_ts + pd.Timedelta(days=fixed_weeks * 7)
        matured_18w = bool(end_ts >= target_18w_ts)

        # Default target exit bar for fixed horizon
        target_pos = int(daily_idx.searchsorted(target_18w_ts, side="left"))
        if target_pos > last_bar:
            target_pos = last_bar
            target_reason = "mark_to_end"
        else:
            target_reason = f"fixed_{fixed_weeks}w"

        exit_sig_pos = max(entry_pos, target_pos - 1)
        exit_pos = target_pos
        exit_reason = target_reason

        if exit_mode in ("e2_cap_18w", "e2_trail_26w") and wf is not None:
            horizon_wks = fixed_weeks if exit_mode == "e2_cap_18w" else max_e2_weeks
            cap_ts = entry_ts + pd.Timedelta(days=horizon_wks * 7)
            cap_pos = int(daily_idx.searchsorted(cap_ts, side="left"))
            if cap_pos > last_bar:
                cap_pos = last_bar
                cap_reason = "mark_to_end"
            else:
                cap_reason = f"cap_{horizon_wks}w"

            # Find first completed week strictly AFTER entry_ts
            start_wi = int(wf.index.searchsorted(entry_ts, side="right"))
            floor_px = sig.get("support_floor")
            e2_hit = False
            for wi in range(start_wi, len(wf)):
                wk_ts = wf.index[wi]
                if wk_ts > cap_ts:
                    break
                alert = WA.evaluate_weekly_exit_alert(wf.iloc[: wi + 1], floor_px=floor_px)
                if alert["tier"] == "exit_alert":
                    wk_last_daily = int(daily_idx.searchsorted(wk_ts, side="right")) - 1
                    nxt = _next_session_idx(daily_idx, wk_last_daily)
                    if nxt is not None and nxt <= cap_pos:
                        exit_sig_pos = wk_last_daily
                        exit_pos = nxt
                        exit_reason = f"E2:{alert['reason']}"
                        e2_hit = True
                    break
            if not e2_hit:
                exit_sig_pos = max(entry_pos, cap_pos - 1)
                exit_pos = cap_pos
                exit_reason = cap_reason

        if exit_pos <= entry_pos:
            continue
        exit_px = float(opens[exit_pos])
        if not np.isfinite(exit_px) or exit_px <= 0:
            continue

        gross = (exit_px / entry_px - 1.0) * 100.0
        net = ((exit_px / entry_px) * cost_mult - 1.0) * 100.0
        hold_wks = max(0.2, (daily_idx[exit_pos] - entry_ts).days / 7.0)
        dd = _intra_trade_max_dd(closes, lows, entry_px, entry_pos, exit_pos)

        trades.append(Trade(
            symbol=symbol,
            bucket=bucket,
            engine=engine,
            exit_mode=exit_mode,
            signal_date=sig["signal_date"],
            entry_date=entry_ts.strftime("%Y-%m-%d"),
            exit_signal_date=daily_idx[exit_sig_pos].strftime("%Y-%m-%d"),
            exit_date=daily_idx[exit_pos].strftime("%Y-%m-%d"),
            entry_price=round(entry_px, 2),
            exit_price=round(exit_px, 2),
            gross_ret_pct=round(gross, 2),
            net_ret_pct=round(net, 2),
            hold_weeks=round(hold_wks, 1),
            intra_max_dd_pct=dd,
            exit_reason=exit_reason,
            matured_18w=matured_18w,
            cap_category=cap_category(symbol),
            mcap_rank=market_cap_rank(symbol),
        ))
        busy_until_idx = exit_pos

    return trades


# --------------------------------------------------------------------------- #
# Portfolio-Level Daily-Marked Max Drawdown (10 Equal Slots, Net of Costs)
# --------------------------------------------------------------------------- #

def portfolio_equity_stats(
    trades: list[Trade],
    stocks: dict[str, tuple[pd.DataFrame, str]],
    cost_bps: float,
    *,
    max_slots: int = 10,
) -> tuple[float, float]:
    """Simulate a realistic 10-slot equal-weight daily-marked portfolio (cash=0%).

    Returns `(total_return_pct, max_drawdown_pct)`.
    """
    if not trades:
        return 0.0, 0.0

    # Union of all trading dates spanned by trades
    min_d = min(t.entry_date for t in trades)
    max_d = max(t.exit_date for t in trades)
    all_dates_set: set[pd.Timestamp] = set()
    close_maps: dict[str, dict[pd.Timestamp, float]] = {}
    for sym in {t.symbol for t in trades}:
        df = stocks[sym][0]
        sub = df.loc[(df.index >= min_d) & (df.index <= max_d)]
        all_dates_set.update(sub.index)
        close_maps[sym] = dict(zip(sub.index, sub["Close"].astype(float)))
    all_dates = sorted(all_dates_set)
    if not all_dates:
        return 0.0, 0.0

    by_entry: dict[str, list[Trade]] = {}
    for t in sorted(trades, key=lambda x: (x.entry_date, x.symbol)):
        by_entry.setdefault(t.entry_date, []).append(t)

    cash = 1.0
    # active positions: list of {trade, shares, cost_half}
    active: list[dict] = []
    half_cost = (cost_bps / 2.0) / 10000.0
    peak_eq = 1.0
    max_dd = 0.0
    last_eq = 1.0

    for dt in all_dates:
        iso = dt.strftime("%Y-%m-%d")
        # 1. Process exits at today's Open
        still_open: list[dict] = []
        for pos in active:
            t: Trade = pos["trade"]
            if t.exit_date <= iso:
                cash += pos["shares"] * t.exit_price * (1.0 - half_cost)
            else:
                still_open.append(pos)
        active = still_open

        # 2. Process entries at today's Open (up to max_slots concurrent)
        for t in by_entry.get(iso, []):
            if len(active) >= max_slots:
                break
            # Compute current equity estimate for equal slot sizing
            mark_val = cash + sum(
                p["shares"] * close_maps[p["trade"].symbol].get(dt, p["trade"].entry_price)
                for p in active
            )
            alloc = min(cash, mark_val / max_slots)
            if alloc <= 1e-6 or t.entry_price <= 0:
                continue
            shares = (alloc * (1.0 - half_cost)) / t.entry_price
            cash -= alloc
            active.append({"trade": t, "shares": shares})

        # 3. Daily mark-to-market close
        eq = cash + sum(
            p["shares"] * close_maps[p["trade"].symbol].get(dt, p["trade"].entry_price)
            for p in active
        )
        last_eq = eq
        if eq > peak_eq:
            peak_eq = eq
        dd = (eq / peak_eq - 1.0) * 100.0
        if dd < max_dd:
            max_dd = dd

    return round((last_eq - 1.0) * 100.0, 1), round(max_dd, 1)


def summarize(
    label: str,
    trades: list[Trade],
    stocks: dict[str, tuple[pd.DataFrame, str]],
    cost_bps: float,
) -> dict:
    n = len(trades)
    if n == 0:
        return {
            "label": label, "n": 0, "win_pct": 0.0, "med": 0.0, "mean": 0.0,
            "ge20": 0.0, "le_m15": 0.0, "hold_w": 0.0, "worst": 0.0,
            "med_dd": 0.0, "port_ret": 0.0, "port_dd": 0.0,
        }
    rets = [t.net_ret_pct for t in trades]
    port_ret, port_dd = portfolio_equity_stats(trades, stocks, cost_bps)
    return {
        "label": label,
        "n": n,
        "win_pct": round(100.0 * sum(1 for r in rets if r > 0) / n, 1),
        "med": round(st.median(rets), 1),
        "mean": round(st.mean(rets), 1),
        "ge20": round(100.0 * sum(1 for r in rets if r >= 20.0) / n, 1),
        "le_m15": round(100.0 * sum(1 for r in rets if r <= -15.0) / n, 1),
        "hold_w": round(st.mean(t.hold_weeks for t in trades), 1),
        "worst": round(min(rets), 1),
        "med_dd": round(st.median(t.intra_max_dd_pct for t in trades), 1),
        "port_ret": port_ret,
        "port_dd": port_dd,
    }


def _print_table(title: str, rows: list[dict]) -> None:
    print(f"\n=== {title} ===")
    hdr = (
        f"{'Strategy':<30} {'n':>4} {'Win%':>6} {'Med%':>7} {'Mean%':>7} "
        f"{'>=20%':>6} {'<=-15%':>7} {'HoldW':>6} {'Worst%':>8} {'TrdDD%':>7} {'Port%':>7} {'PortDD%':>8}"
    )
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(
            f"{r['label']:<30} {r['n']:>4} {r['win_pct']:>5.1f}% "
            f"{r['med']:>+6.1f}% {r['mean']:>+6.1f}% "
            f"{r['ge20']:>5.1f}% {r['le_m15']:>6.1f}% {r['hold_w']:>5.1f}w "
            f"{r['worst']:>+7.1f}% {r['med_dd']:>+6.1f}% {r['port_ret']:>+6.1f}% {r['port_dd']:>+7.1f}%"
        )


def main() -> int:
    ap = argparse.ArgumentParser(description="Apples-to-apples Daily vs Weekly & E2 Exit benchmark")
    ap.add_argument(
        "--data-dirs",
        nargs="+",
        default=[str(_ROOT / "test_data" / "18months")],
        help="One or more local OHLCV directories (CSV / Yahoo JSON)",
    )
    ap.add_argument("--start", default="2025-01-01", help="Earliest signal date (YYYY-MM-DD)")
    ap.add_argument("--end", default="2026-12-18", help="Latest EOD date (YYYY-MM-DD)")
    ap.add_argument("--split-date", default="2026-01-01", help="Out-of-time split date (YYYY-MM-DD)")
    ap.add_argument("--cost-bps", type=float, default=30.0, help="Round-trip NSE cost in bps (default 30)")
    ap.add_argument("--top400-only", action="store_true", help="Restrict to config/universe_custom.txt Top-400 (by market cap)")
    ap.add_argument("--top350-only", action="store_true", help="Restrict to config/universe_custom.txt Top-350 (legacy)")
    ap.add_argument(
        "--ablate-shield",
        action="store_true",
        help="Run Rules 1-3 Strict Shield ablation (Baseline vs R1 / R2 / R3 / R1+R2 / Full) with [-top1] & blocked-trade audit",
    )
    ap.add_argument("--save-json", default="", help="Optional path to save structured JSON report")
    args = ap.parse_args()

    t0 = time.time()
    dirs = [Path(d) for d in args.data_dirs]
    top_n = 400 if args.top400_only else (350 if args.top350_only else 0)
    stocks = load_multi_dirs(dirs, args.end, top_n_only=top_n)
    if not stocks:
        print("No eligible OHLCV files found (>= 200 bars).", file=sys.stderr)
        return 1

    bucket_counts: dict[str, int] = {}
    cap_counts: dict[str, int] = {}
    for sym, (_, b) in stocks.items():
        bucket_counts[b] = bucket_counts.get(b, 0) + 1
        cat = cap_category(sym)
        cap_counts[cat] = cap_counts.get(cat, 0) + 1

    print(
        f"Loaded {len(stocks)} unique real NSE stocks | window {args.start} -> {args.end} "
        f"| next-session OPEN fills | cost={args.cost_bps:.0f} bps RT | buckets={bucket_counts} | caps={cap_counts}"
    )

    if args.ablate_shield:
        report = run_shield_ablation(
            stocks=stocks,
            start_iso=args.start,
            end_iso=args.end,
            split_date=args.split_date,
            cost_bps=args.cost_bps,
        )
        if args.save_json:
            Path(args.save_json).write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(f"\nSaved shield ablation JSON -> {args.save_json}")
        print(f"\nCompleted in {time.time() - t0:.1f}s")
        return 0

    # Precompute signals per engine across the exact same universe & date range
    daily_fixed: list[Trade] = []
    daily_e2cap: list[Trade] = []
    wa_nopp_fixed: list[Trade] = []
    wa_nopp_e2cap: list[Trade] = []
    wa_nopp_e2trail: list[Trade] = []
    wa_pp_fixed: list[Trade] = []
    wa_pp_e2cap: list[Trade] = []
    wa_pp_e2trail: list[Trade] = []

    for sym, (df, bucket) in sorted(stocks.items()):
        # 1. Daily Watchlist v1
        d_sigs = generate_daily_signals(df, args.start, args.end)
        # 2. Weekly W-A (no PP)
        wf, w_nopp_sigs = generate_weekly_signals(df, args.start, args.end, use_pocket_pivot=False)
        # 3. Weekly W-A + Weekly PP
        _, w_pp_sigs = generate_weekly_signals(df, args.start, args.end, use_pocket_pivot=True)

        daily_fixed.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="daily_v1", exit_mode="fixed_18w",
            df=df, wf=wf, signals=d_sigs, cost_bps=args.cost_bps,
        ))
        daily_e2cap.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="daily_v1", exit_mode="e2_cap_18w",
            df=df, wf=wf, signals=d_sigs, cost_bps=args.cost_bps,
        ))
        wa_nopp_fixed.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_nopp", exit_mode="fixed_18w",
            df=df, wf=wf, signals=w_nopp_sigs, cost_bps=args.cost_bps,
        ))
        wa_nopp_e2cap.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_nopp", exit_mode="e2_cap_18w",
            df=df, wf=wf, signals=w_nopp_sigs, cost_bps=args.cost_bps,
        ))
        wa_nopp_e2trail.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_nopp", exit_mode="e2_trail_26w",
            df=df, wf=wf, signals=w_nopp_sigs, cost_bps=args.cost_bps,
        ))
        wa_pp_fixed.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_pp", exit_mode="fixed_18w",
            df=df, wf=wf, signals=w_pp_sigs, cost_bps=args.cost_bps,
        ))
        wa_pp_e2cap.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_pp", exit_mode="e2_cap_18w",
            df=df, wf=wf, signals=w_pp_sigs, cost_bps=args.cost_bps,
        ))
        wa_pp_e2trail.extend(execute_trades(
            symbol=sym, bucket=bucket, engine="weekly_pp", exit_mode="e2_trail_26w",
            df=df, wf=wf, signals=w_pp_sigs, cost_bps=args.cost_bps,
        ))

    # Table 1: Entry Quality (Identical Fixed 18w ~4m Hold, Next-Session Open, Net of Costs)
    t1_all = [
        summarize("Daily Watchlist v1 (4m Hold)", daily_fixed, stocks, args.cost_bps),
        summarize("Weekly W-A no PP (4m Hold)", wa_nopp_fixed, stocks, args.cost_bps),
        summarize("Weekly W-A + PP (4m Hold)", wa_pp_fixed, stocks, args.cost_bps),
    ]
    _print_table("TABLE 1: ENTRY COMPARISON (Identical Fixed 18w ~4m Hold, All Trades)", t1_all)

    # Strictly mature >=18w forward tape (zero right-censoring)
    t1_mat = [
        summarize("Daily Watchlist v1 (mature)", [t for t in daily_fixed if t.matured_18w], stocks, args.cost_bps),
        summarize("Weekly W-A no PP (mature)", [t for t in wa_nopp_fixed if t.matured_18w], stocks, args.cost_bps),
        summarize("Weekly W-A + PP (mature)", [t for t in wa_pp_fixed if t.matured_18w], stocks, args.cost_bps),
    ]
    _print_table("TABLE 1B: ENTRY COMPARISON (Strictly Mature >=18w Forward Tape Only)", t1_mat)

    # Table 2: Exit Quality on IDENTICAL Entries
    t2_rows = [
        summarize("Daily v1 -> Fixed 18w Hold", daily_fixed, stocks, args.cost_bps),
        summarize("Daily v1 -> 4m + E2 Early", daily_e2cap, stocks, args.cost_bps),
        summarize("W-A no PP -> Fixed 18w Hold", wa_nopp_fixed, stocks, args.cost_bps),
        summarize("W-A no PP -> 4m + E2 Early", wa_nopp_e2cap, stocks, args.cost_bps),
        summarize("W-A no PP -> E2 Trail (26w)", wa_nopp_e2trail, stocks, args.cost_bps),
        summarize("W-A + PP -> Fixed 18w Hold", wa_pp_fixed, stocks, args.cost_bps),
        summarize("W-A + PP -> 4m + E2 Early", wa_pp_e2cap, stocks, args.cost_bps),
        summarize("W-A + PP -> E2 Trail (26w)", wa_pp_e2trail, stocks, args.cost_bps),
    ]
    _print_table("TABLE 2: EXIT COMPARISON (Identical Entries, Next-Session Open, Net of Costs)", t2_rows)

    # Table 3: Out-of-Time Split (Pre-Split vs Post-Split, e.g. 2025 vs 2026)
    split = args.split_date
    t3_pre = [
        summarize(f"Daily v1 (< {split}) 4m", [t for t in daily_fixed if t.signal_date < split], stocks, args.cost_bps),
        summarize(f"W-A no PP (< {split}) 4m", [t for t in wa_nopp_fixed if t.signal_date < split], stocks, args.cost_bps),
        summarize(f"W-A + PP (< {split}) 4m", [t for t in wa_pp_fixed if t.signal_date < split], stocks, args.cost_bps),
        summarize(f"W-A + PP (< {split}) 4m+E2", [t for t in wa_pp_e2cap if t.signal_date < split], stocks, args.cost_bps),
        summarize(f"W-A + PP (< {split}) E2-26w", [t for t in wa_pp_e2trail if t.signal_date < split], stocks, args.cost_bps),
    ]
    _print_table(f"TABLE 3A: PERIOD 1 (Signals < {split})", t3_pre)

    t3_post = [
        summarize(f"Daily v1 (>= {split}) 4m", [t for t in daily_fixed if t.signal_date >= split], stocks, args.cost_bps),
        summarize(f"W-A no PP (>= {split}) 4m", [t for t in wa_nopp_fixed if t.signal_date >= split], stocks, args.cost_bps),
        summarize(f"W-A + PP (>= {split}) 4m", [t for t in wa_pp_fixed if t.signal_date >= split], stocks, args.cost_bps),
        summarize(f"W-A + PP (>= {split}) 4m+E2", [t for t in wa_pp_e2cap if t.signal_date >= split], stocks, args.cost_bps),
        summarize(f"W-A + PP (>= {split}) E2-26w", [t for t in wa_pp_e2trail if t.signal_date >= split], stocks, args.cost_bps),
    ]
    _print_table(f"TABLE 3B: PERIOD 2 (Signals >= {split})", t3_post)

    # Table 4: Per-Bucket Breakdown (shows exact loser avoidance & winner capture!)
    if len(bucket_counts) > 1:
        b_rows: list[dict] = []
        for b in sorted(bucket_counts.keys()):
            b_rows.append(summarize(f"{b} | Daily v1 (4m)", [t for t in daily_fixed if t.bucket == b], stocks, args.cost_bps))
            b_rows.append(summarize(f"{b} | W-A no PP (4m)", [t for t in wa_nopp_fixed if t.bucket == b], stocks, args.cost_bps))
            b_rows.append(summarize(f"{b} | W-A + PP (4m)", [t for t in wa_pp_fixed if t.bucket == b], stocks, args.cost_bps))
            b_rows.append(summarize(f"{b} | W-A + PP (4m+E2)", [t for t in wa_pp_e2cap if t.bucket == b], stocks, args.cost_bps))
            b_rows.append(summarize(f"{b} | W-A + PP (E2-26w)", [t for t in wa_pp_e2trail if t.bucket == b], stocks, args.cost_bps))
        _print_table("TABLE 4: BUCKET ATTRIBUTION (Winner Capture vs Loser Avoidance)", b_rows)

        # Unique stocks triggered per bucket
        print("\n=== UNIQUE STOCKS TRIGGERED PER BUCKET ===")
        print(f"{'Bucket':<14} {'Stocks':>6} {'Daily v1':>10} {'W-A no PP':>10} {'W-A + PP':>10}")
        for b in sorted(bucket_counts.keys()):
            d_u = len({t.symbol for t in daily_fixed if t.bucket == b})
            n_u = len({t.symbol for t in wa_nopp_fixed if t.bucket == b})
            p_u = len({t.symbol for t in wa_pp_fixed if t.bucket == b})
            print(f"{b:<14} {bucket_counts[b]:>6} {d_u:>10} {n_u:>10} {p_u:>10}")

    # Table 5: Market-Cap Category Attribution (LARGE 1-100 / MID 101-250 / SMALL 251-400)
    cap_rows = _cap_category_table(
        [("Daily StrongBase (4m)", daily_fixed), ("W-A + PP (4m)", wa_pp_fixed), ("W-A + PP (E3-26w)", wa_pp_e2trail)],
        stocks, args.cost_bps,
    )
    if cap_rows:
        _print_table("TABLE 5: MARKET-CAP CATEGORY ATTRIBUTION (LARGE 1-100 / MID 101-250 / SMALL 251+)", cap_rows)
    _print_per_stock_by_category("PER-STOCK ANALYSIS ORDERED BY CATEGORY & RANK (Daily 4m + Weekly W-A+PP 4m)", daily_fixed, wa_pp_fixed)

    if args.save_json:
        report = {
            "stocks": len(stocks),
            "buckets": bucket_counts,
            "caps": cap_counts,
            "start": args.start,
            "end": args.end,
            "split_date": args.split_date,
            "cost_bps": args.cost_bps,
            "entry_comparison": t1_all,
            "entry_comparison_mature": t1_mat,
            "exit_comparison": t2_rows,
            "period_1": t3_pre,
            "period_2": t3_post,
            "cap_category_attribution": cap_rows,
        }
        Path(args.save_json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nSaved JSON report -> {args.save_json}")

    print(f"\nCompleted in {time.time() - t0:.1f}s")
    return 0


# --------------------------------------------------------------------------- #
# Opt-in Strict Shield Ablation Mode (--ablate-shield)
# --------------------------------------------------------------------------- #

_SHIELD_ENV_KEYS = (
    "STOCKYA_STRICT_DIST_SHIELD",
    "STOCKYA_SHIELD_INTRADAY",
    "STOCKYA_SHIELD_DUMP_MEMORY",
    "STOCKYA_SHIELD_UNUSUAL_VOL",
)


@contextlib.contextmanager
def _scoped_shield_env(r1: bool, r2: bool, r3: bool) -> Iterator[None]:
    saved = {k: os.environ.get(k) for k in _SHIELD_ENV_KEYS}
    try:
        os.environ["STOCKYA_STRICT_DIST_SHIELD"] = "0"
        os.environ["STOCKYA_SHIELD_INTRADAY"] = "1" if r1 else "0"
        os.environ["STOCKYA_SHIELD_DUMP_MEMORY"] = "1" if r2 else "0"
        os.environ["STOCKYA_SHIELD_UNUSUAL_VOL"] = "1" if r3 else "0"
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _excl_top1(trades: list[Trade]) -> list[Trade]:
    if len(trades) <= 1:
        return list(trades)
    best_idx = max(range(len(trades)), key=lambda i: trades[i].net_ret_pct)
    return [t for i, t in enumerate(trades) if i != best_idx]


def _blocked_trade_audit(label: str, base_trades: list[Trade], var_trades: list[Trade]) -> dict:
    """Compare a shield variant against Baseline OFF: which baseline entries were
    kept vs blocked, and how many blocked entries were losers vs winners."""
    var_keys = {(t.symbol, t.signal_date) for t in var_trades}
    kept = [t for t in base_trades if (t.symbol, t.signal_date) in var_keys]
    blocked = [t for t in base_trades if (t.symbol, t.signal_date) not in var_keys]
    added = [t for t in var_trades if (t.symbol, t.signal_date) not in {(b.symbol, b.signal_date) for b in base_trades}]

    b_losers = [t for t in blocked if t.net_ret_pct < 0.0]
    b_crashes = [t for t in blocked if t.net_ret_pct <= -15.0]
    b_winners = [t for t in blocked if t.net_ret_pct > 0.0]
    return {
        "label": label,
        "base_n": len(base_trades),
        "var_n": len(var_trades),
        "kept_n": len(kept),
        "blocked_n": len(blocked),
        "added_n": len(added),
        "blocked_losers": len(b_losers),
        "blocked_crashes": len(b_crashes),
        "blocked_winners": len(b_winners),
        "blocked_mean": round(st.mean(t.net_ret_pct for t in blocked), 1) if blocked else 0.0,
        "kept_mean": round(st.mean(t.net_ret_pct for t in kept), 1) if kept else 0.0,
    }


def _cap_category_table(
    series_list: list[tuple[str, list[Trade]]],
    stocks: dict[str, tuple[pd.DataFrame, str]],
    cost_bps: float,
) -> list[dict]:
    """Build per-cap-category summary rows ordered LARGE -> MID -> SMALL -> OTHER."""
    rows: list[dict] = []
    present_cats = [
        cat for cat in (*CAP_CATEGORIES, "OTHER")
        if any(t.cap_category == cat for _, trs in series_list for t in trs)
    ]
    for cat in present_cats:
        for label, trs in series_list:
            sub = [t for t in trs if t.cap_category == cat]
            if sub:
                rows.append(summarize(f"{cat:<5} | {label}", sub, stocks, cost_bps))
    return rows


def _print_per_stock_by_category(
    title: str,
    daily_trades: list[Trade],
    weekly_trades: list[Trade],
) -> None:
    """Print per-stock trade results strictly ordered by Category -> Market-Cap Rank -> Stock."""
    syms = sorted({t.symbol for t in daily_trades} | {t.symbol for t in weekly_trades}, key=cap_sort_key)
    if not syms:
        return
    print(f"\n=== {title} ===")
    hdr = f"{'Cat':<6} {'Rank':>5} {'Stock':<14} {'Daily n':>7} {'Daily Mean%':>12} {'Weekly n':>8} {'Weekly Mean%':>13}"
    print(hdr)
    print("-" * len(hdr))
    for sym in syms:
        cat = cap_category(sym)
        rk = market_cap_rank(sym)
        rk_s = f"#{rk}" if rk is not None else "—"
        dt = [t for t in daily_trades if t.symbol == sym]
        wt = [t for t in weekly_trades if t.symbol == sym]
        d_mean = f"{st.mean(t.net_ret_pct for t in dt):+.1f}%" if dt else "—"
        w_mean = f"{st.mean(t.net_ret_pct for t in wt):+.1f}%" if wt else "—"
        print(f"{cat:<6} {rk_s:>5} {sym.replace('.NS', ''):<14} {len(dt):>7} {d_mean:>12} {len(wt):>8} {w_mean:>13}")


def _print_blocked_audit(title: str, rows: list[dict]) -> None:
    print(f"\n=== {title} ===")
    hdr = (
        f"{'Variant':<26} {'BaseN':>5} {'VarN':>5} {'Blkd':>5} "
        f"{'BlkLoss':>7} {'Blk<=-15':>8} {'BlkWin':>7} {'BlkMean%':>9} {'KeptMean%':>10}"
    )
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(
            f"{r['label']:<26} {r['base_n']:>5} {r['var_n']:>5} {r['blocked_n']:>5} "
            f"{r['blocked_losers']:>7} {r['blocked_crashes']:>8} {r['blocked_winners']:>7} "
            f"{r['blocked_mean']:>+8.1f}% {r['kept_mean']:>+9.1f}%"
        )


def run_shield_ablation(
    *,
    stocks: dict[str, tuple[pd.DataFrame, str]],
    start_iso: str,
    end_iso: str,
    split_date: str,
    cost_bps: float,
) -> dict:
    """Apples-to-apples ablation of Strict Shield Rules 1, 2, 3 individually & combined."""
    daily_variants = [
        ("Daily Base (OFF)", False, False, False),
        ("Daily + R1 Intraday", True, False, False),
        ("Daily + R2 DumpMem", False, True, False),
        ("Daily + R3 UnusualVol", False, False, True),
        ("Daily + R1+R2 AntiDist", True, True, False),
        ("Daily + Full Shield", True, True, True),
    ]
    weekly_variants = [
        ("Weekly Base (OFF)", False, False, False),
        ("Weekly + R1 Intraday", True, False, False),
        ("Weekly + R2 DistWks<=1", False, True, False),
        ("Weekly + Full Shield", True, True, False),
    ]

    # Precompute weekly feature frames once per symbol (reused for both Weekly entries & E3 exits)
    wf_cache: dict[str, Optional[pd.DataFrame]] = {}
    for sym, (df, _) in sorted(stocks.items()):
        w, _ = WA.to_completed_weeks(df, end_iso)
        wf_cache[sym] = WA.compute_weekly_features(w) if (w is not None and len(w) >= 35) else None

    daily_6m: dict[str, list[Trade]] = {}
    daily_e3: dict[str, list[Trade]] = {}
    for label, r1, r2, r3 in daily_variants:
        t_6m: list[Trade] = []
        t_e3: list[Trade] = []
        with _scoped_shield_env(r1, r2, r3):
            for sym, (df, bucket) in sorted(stocks.items()):
                sigs = generate_daily_signals(df, start_iso, end_iso)
                wf = wf_cache[sym]
                t_6m.extend(execute_trades(
                    symbol=sym, bucket=bucket, engine=label, exit_mode="fixed_18w",
                    df=df, wf=wf, signals=sigs, cost_bps=cost_bps, fixed_weeks=26,
                ))
                t_e3.extend(execute_trades(
                    symbol=sym, bucket=bucket, engine=label, exit_mode="e2_trail_26w",
                    df=df, wf=wf, signals=sigs, cost_bps=cost_bps, max_e2_weeks=52,
                ))
        daily_6m[label] = t_6m
        daily_e3[label] = t_e3

    weekly_6m: dict[str, list[Trade]] = {}
    weekly_e3: dict[str, list[Trade]] = {}
    for label, r1, r2, r3 in weekly_variants:
        t_6m = []
        t_e3 = []
        with _scoped_shield_env(r1, r2, r3):
            for sym, (df, bucket) in sorted(stocks.items()):
                wf = wf_cache[sym]
                if wf is None:
                    continue
                _, sigs = generate_weekly_signals(df, start_iso, end_iso, use_pocket_pivot=True)
                t_6m.extend(execute_trades(
                    symbol=sym, bucket=bucket, engine=label, exit_mode="fixed_18w",
                    df=df, wf=wf, signals=sigs, cost_bps=cost_bps, fixed_weeks=26,
                ))
                t_e3.extend(execute_trades(
                    symbol=sym, bucket=bucket, engine=label, exit_mode="e2_trail_26w",
                    df=df, wf=wf, signals=sigs, cost_bps=cost_bps, max_e2_weeks=52,
                ))
        weekly_6m[label] = t_6m
        weekly_e3[label] = t_e3

    d6_rows = [summarize(lbl, daily_6m[lbl], stocks, cost_bps) for lbl, *_ in daily_variants]
    d6_notop1 = [summarize(f"{lbl} [-top1]", _excl_top1(daily_6m[lbl]), stocks, cost_bps) for lbl, *_ in daily_variants]
    de3_rows = [summarize(lbl, daily_e3[lbl], stocks, cost_bps) for lbl, *_ in daily_variants]
    w6_rows = [summarize(lbl, weekly_6m[lbl], stocks, cost_bps) for lbl, *_ in weekly_variants]
    we3_rows = [summarize(lbl, weekly_e3[lbl], stocks, cost_bps) for lbl, *_ in weekly_variants]

    _print_table("SHIELD ABLATION — DAILY STRONG-BASE v2 (Fixed 26w ~6m Hold)", d6_rows)
    _print_table("SHIELD ABLATION — DAILY 6m ANTI-OUTLIER (Excl. Top-1 Trade)", d6_notop1)
    _print_table("SHIELD ABLATION — DAILY STRONG-BASE v2 (Stage-4 E3 Trail 52w)", de3_rows)
    _print_table("SHIELD ABLATION — WEEKLY W-A + PP (Fixed 26w ~6m Hold)", w6_rows)
    _print_table("SHIELD ABLATION — WEEKLY W-A + PP (Stage-4 E3 Trail 52w)", we3_rows)

    # Out-of-time split (Pre-split vs Post-split OOS)
    d_pre = [summarize(f"{lbl} (<{split_date})", [t for t in daily_6m[lbl] if t.signal_date < split_date], stocks, cost_bps) for lbl, *_ in daily_variants]
    d_post = [summarize(f"{lbl} (>={split_date})", [t for t in daily_6m[lbl] if t.signal_date >= split_date], stocks, cost_bps) for lbl, *_ in daily_variants]
    w_post = [summarize(f"{lbl} (>={split_date})", [t for t in weekly_6m[lbl] if t.signal_date >= split_date], stocks, cost_bps) for lbl, *_ in weekly_variants]
    _print_table(f"OUT-OF-TIME PRE-SPLIT (< {split_date}) — DAILY 6m", d_pre)
    _print_table(f"OUT-OF-TIME POST-SPLIT (>= {split_date}) — DAILY 6m", d_post)
    _print_table(f"OUT-OF-TIME POST-SPLIT (>= {split_date}) — WEEKLY 6m", w_post)

    # Blocked-trade audit (did it prevent enough bad entries to justify blocked good ones?)
    d_base_6m = daily_6m[daily_variants[0][0]]
    w_base_6m = weekly_6m[weekly_variants[0][0]]
    d_audit = [_blocked_trade_audit(lbl, d_base_6m, daily_6m[lbl]) for lbl, *_ in daily_variants[1:]]
    w_audit = [_blocked_trade_audit(lbl, w_base_6m, weekly_6m[lbl]) for lbl, *_ in weekly_variants[1:]]
    _print_blocked_audit("BLOCKED-TRADE AUDIT — DAILY 6m (vs Baseline OFF)", d_audit)
    _print_blocked_audit("BLOCKED-TRADE AUDIT — WEEKLY 6m (vs Baseline OFF)", w_audit)

    # Cap-category attribution (LARGE 1-100 / MID 101-250 / SMALL 251-400) for Base vs Full Shield
    cap_ablation_rows = _cap_category_table(
        [
            ("Daily Base (6m)", d_base_6m),
            ("Daily R1+R2 (6m)", daily_6m["Daily + R1+R2 AntiDist"]),
            ("Daily Full (6m)", daily_6m["Daily + Full Shield"]),
            ("Weekly Base (6m)", w_base_6m),
            ("Weekly Full (6m)", weekly_6m["Weekly + Full Shield"]),
        ],
        stocks,
        cost_bps,
    )
    if cap_ablation_rows:
        _print_table("CAP-CATEGORY ATTRIBUTION (LARGE 1-100 / MID 101-250 / SMALL 251+)", cap_ablation_rows)
    _print_per_stock_by_category("PER-STOCK ANALYSIS ORDERED BY CATEGORY & RANK (Baseline 6m)", d_base_6m, w_base_6m)

    return {
        "stocks": len(stocks),
        "start": start_iso,
        "end": end_iso,
        "split_date": split_date,
        "cost_bps": cost_bps,
        "daily_6m": d6_rows,
        "daily_6m_excl_top1": d6_notop1,
        "daily_e3_52w": de3_rows,
        "weekly_6m": w6_rows,
        "weekly_e3_52w": we3_rows,
        "daily_pre_split": d_pre,
        "daily_post_split": d_post,
        "weekly_post_split": w_post,
        "blocked_audit_daily_6m": d_audit,
        "blocked_audit_weekly_6m": w_audit,
        "cap_category_attribution": cap_ablation_rows,
    }


if __name__ == "__main__":
    raise SystemExit(main())
