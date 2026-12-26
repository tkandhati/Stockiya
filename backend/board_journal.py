"""Durable append-only signal, fill & exit journal for BOTH Daily and Weekly BUY boards.

Why this exists
---------------
- `data/portfolio.csv` only records Daily picks that survive the legacy
  `entry_readiness` filter and never records mid-week replayed Daily promotions
  or Weekly Active BUYs.
- `data/weekly_accumulation.json` caps `recent_exits` at 15 rows and
  `data/accumulation_watchlist.json` caps `recent_failed_buys` at 20 rows, so
  older exits eventually roll off.

Key invariants
--------------
1. **Entry-locked cohorts (`trade_id = f"{board}:{symbol}:{signal_date}"`):**
   Every trade's cohort (`daily_only`, `weekly_only`, or `overlap`) is
   determined ONCE at promotion/entry time and inherited by its `fill` and
   `exit` records. A Daily-only entry whose symbol later appears on Weekly will
   NEVER have its exit misattributed to `overlap`.
2. **Simulated next-session OPEN fills + 30 bps round-trip cost:**
   Matches Stockiya's institutional benchmark convention (`learnings.md`).
   When the next session's OHLCV bar is present, records `sim_entry_date` /
   `sim_entry_price` (on `promote` or via an idempotent `fill` event the next
   day) and `sim_exit_date` / `sim_exit_price` + `sim_net_return_pct` on `exit`.
3. **Strictly idempotent:** deduplicated by
   `(board, event_type, symbol, signal_date, event_date)` so repeated same-day
   refreshes never append duplicate rows.

CLI:
    python -m backend.board_journal
"""
from __future__ import annotations

import json
import logging
import math
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

log = logging.getLogger("board_journal")
IST = ZoneInfo("Asia/Kolkata")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
JOURNAL_PATH = _PROJECT_ROOT / "data" / "board_journal.jsonl"
SIM_ROUND_TRIP_COST_BPS: float = 30.0  # 0.30% round-trip NSE brokerage + STT + slippage


def make_trade_id(board: str, symbol: str, signal_date: str) -> str:
    return f"{board}:{symbol}:{signal_date}"


def _event_key(rec: dict) -> tuple[str, str, str, str, str]:
    return (
        str(rec.get("board") or ""),
        str(rec.get("event_type") or ""),
        str(rec.get("symbol") or ""),
        str(rec.get("signal_date") or ""),
        str(rec.get("event_date") or ""),
    )


def _num(x: Any) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rd(x: Any, digits: int = 2) -> Optional[float]:
    v = _num(x)
    return round(v, digits) if v is not None else None


def _next_session_open(df: Any, after_date_iso: str) -> tuple[Optional[str], Optional[float]]:
    """Return `(next_bar_iso, Open)` for the first OHLCV bar strictly AFTER `after_date_iso`."""
    if df is None or getattr(df, "empty", True) or not after_date_iso:
        return None, None
    try:
        if "Open" not in df.columns:
            return None, None
        idx = df.index
        for pos in range(len(idx)):
            ts = idx[pos]
            iso = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
            if iso > after_date_iso:
                op = _num(df["Open"].iloc[pos])
                if op is not None and op > 0.0:
                    return iso, round(op, 2)
                return None, None
    except Exception:
        return None, None
    return None, None


def read_journal(path: Optional[Path] = None) -> list[dict]:
    """Read all persisted journal events in file order."""
    p = path or JOURNAL_PATH
    if not p.exists():
        return []
    rows: list[dict] = []
    try:
        with p.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict) and rec.get("symbol"):
                    rows.append(rec)
    except OSError:
        log.debug("board_journal: failed reading %s", p, exc_info=True)
    return rows


def _bar_open_on(df: Any, date_iso: str) -> Optional[float]:
    """Return exact `Open` for the bar dated `date_iso` if present in `df`."""
    if df is None or getattr(df, "empty", True) or not date_iso:
        return None
    try:
        if "Open" not in df.columns:
            return None
        idx = df.index
        for pos in range(len(idx)):
            ts = idx[pos]
            iso = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
            if iso == date_iso:
                op = _num(df["Open"].iloc[pos])
                return round(op, 2) if (op is not None and op > 0.0) else None
    except Exception:
        return None
    return None


def _bar_close_on(df: Any, date_iso: str) -> Optional[float]:
    """Return exact `Close` for the bar dated `date_iso` if present in `df`."""
    if df is None or getattr(df, "empty", True) or not date_iso:
        return None
    try:
        if "Close" not in df.columns:
            return None
        idx = df.index
        for pos in range(len(idx)):
            ts = idx[pos]
            iso = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
            if iso == date_iso:
                cl = _num(df["Close"].iloc[pos])
                return round(cl, 2) if (cl is not None and cl > 0.0) else None
    except Exception:
        return None
    return None


def _resolve_normalized_sim_entry(
    symbol: str,
    signal_date: str,
    stored_sim_entry: Optional[tuple[str, float]],
    trigger_price: Optional[float],
    ref_out_date: str,
    df: Any,
    applied_actions: dict[str, dict],
) -> tuple[str, Optional[float], str]:
    """Resolve simulated entry `(date, price, basis)` on the EXACT same
    split-adjusted basis as `ref_out_date`.

    Priority:
      1. If a next-open entry fill was recorded on `sim_in_dt`:
         - Prefer `df`'s split-adjusted Open on `sim_in_dt` when `df` covers
           that date (guarantees identical basis with `df`'s exit open).
         - Otherwise scale the recorded `sim_in_px` by any applied corporate
           actions in `(sim_in_dt, ref_out_date]`.
      2. Else look up `_next_session_open(df, signal_date)` directly on `df`.
      3. Else fall back to `signal_close` (preferring `df`'s split-adjusted
         Close on `signal_date`, else `trigger_price`).
    """
    from . import corporate_actions as _ca

    if stored_sim_entry is not None:
        sim_in_dt, stored_px = stored_sim_entry
        adj_open = _bar_open_on(df, sim_in_dt)
        if adj_open is not None:
            return sim_in_dt, adj_open, "next_open"
        factor = _ca.cumulative_price_factor(
            symbol, sim_in_dt, ref_out_date, applied=applied_actions,
        )
        return sim_in_dt, round(stored_px * factor, 2), "next_open"

    nxt_dt, nxt_px = _next_session_open(df, signal_date)
    if nxt_dt and nxt_px is not None:
        return nxt_dt, nxt_px, "next_open"

    adj_close = _bar_close_on(df, signal_date)
    if adj_close is not None:
        return signal_date, adj_close, "signal_close"
    return signal_date, trigger_price, "signal_close"


def record_boards_from_run(
    *,
    today_iso: str,
    daily_snapshot: Optional[dict] = None,
    weekly_snapshot: Optional[dict] = None,
    results: Optional[list] = None,
    path: Optional[Path] = None,
    applied_actions_path: Optional[Path] = None,
) -> int:
    """Append any newly observed Daily or Weekly promotions, fills & exits.

    Entry-locked cohorts: every trade's `cohort` (`daily_only`, `weekly_only`,
    or `overlap`) is assigned ONCE at `promote` time and inherited by its
    `fill`, `exit`, and `exit_fill` events via `trade_id`.

    Simulated exit fills stay `pending` until the next session's OPEN bar
    actually arrives, and entry/exit prices are normalized onto the same
    split-adjusted basis before computing `sim_net_return_pct`.
    """
    from . import corporate_actions as _ca

    p = path or JOURNAL_PATH
    existing = read_journal(p)
    seen_keys = {_event_key(r) for r in existing}
    applied_actions = _ca.load_applied_actions(applied_actions_path)

    ohlcv_by_sym: dict[str, Any] = {}
    for res in (results or []):
        sym = getattr(res, "symbol", None)
        df = getattr(res, "ohlcv", None)
        if sym and df is not None and not getattr(df, "empty", True):
            ohlcv_by_sym[str(sym)] = df

    # Reconstruct prior entry-locked cohorts, open trades, recorded fills, and pending exit fills
    trade_cohort: dict[str, tuple[str, bool]] = {}      # trade_id -> (cohort, overlap)
    trade_sim_entry: dict[str, tuple[str, float]] = {}  # trade_id -> (sim_entry_date, sim_entry_price)
    trade_meta: dict[str, dict] = {}                    # trade_id -> promote record
    promoted_open: dict[str, tuple[str, str]] = {}      # trade_id -> (board, symbol)
    exits_pending_fill: dict[str, dict] = {}            # trade_id -> exit record awaiting next-open fill

    for r in existing:
        b = str(r.get("board") or "")
        s = str(r.get("symbol") or "")
        sd = str(r.get("signal_date") or "")
        tid = str(r.get("trade_id") or make_trade_id(b, s, sd))
        et = str(r.get("event_type") or "")
        if et == "promote":
            ov = bool(r.get("overlap"))
            coh = str(r.get("cohort") or ("overlap" if ov else f"{b}_only"))
            trade_cohort[tid] = (coh, ov)
            trade_meta[tid] = r
            promoted_open[tid] = (b, s)
            se_px = _num(r.get("sim_entry_price"))
            se_dt = r.get("sim_entry_date")
            if se_px is not None and se_px > 0 and se_dt:
                trade_sim_entry[tid] = (str(se_dt), se_px)
        elif et == "fill":
            se_px = _num(r.get("sim_entry_price"))
            se_dt = r.get("sim_entry_date") or r.get("event_date")
            if se_px is not None and se_px > 0 and se_dt:
                trade_sim_entry[tid] = (str(se_dt), se_px)
        elif et == "exit":
            promoted_open.pop(tid, None)
            if tid not in trade_cohort:
                ov = bool(r.get("overlap"))
                coh = str(r.get("cohort") or ("overlap" if ov else f"{b}_only"))
                trade_cohort[tid] = (coh, ov)
            if r.get("sim_exit_basis") != "next_open":
                exits_pending_fill[tid] = r
        elif et == "exit_fill":
            exits_pending_fill.pop(tid, None)

    # Currently open symbols per board (used ONLY when assigning cohort to NEW promotions)
    open_by_board: dict[str, set[str]] = {"daily": set(), "weekly": set()}
    for b, s in promoted_open.values():
        if b in open_by_board:
            open_by_board[b].add(s)
    if isinstance(daily_snapshot, dict):
        for item in (daily_snapshot.get("active_buys") or []) + (daily_snapshot.get("promoted_today") or []):
            if item.get("symbol"):
                open_by_board["daily"].add(str(item["symbol"]))
    if isinstance(weekly_snapshot, dict):
        for item in (weekly_snapshot.get("active_buys") or []):
            if item.get("symbol"):
                open_by_board["weekly"].add(str(item["symbol"]))

    now_iso = datetime.now(IST).isoformat(timespec="seconds")
    new_rows: list[dict] = []

    def _add(rec: dict) -> bool:
        k = _event_key(rec)
        if not k[2] or not k[3] or not k[4] or k in seen_keys:
            return False
        seen_keys.add(k)
        new_rows.append(rec)
        return True

    def _register_promote(
        *,
        board: str,
        symbol: str,
        company: str,
        sector: str,
        signal_date: str,
        trigger_price: Optional[float],
        trigger_kind: str,
        support_floor: Optional[float],
        watch_score: Optional[float],
    ) -> None:
        tid = make_trade_id(board, symbol, signal_date)
        other = "weekly" if board == "daily" else "daily"
        if tid in trade_cohort:
            cohort, ov = trade_cohort[tid]
        else:
            ov = symbol in open_by_board[other]
            cohort = "overlap" if ov else f"{board}_only"
            trade_cohort[tid] = (cohort, ov)

        fill_dt, fill_px = _next_session_open(ohlcv_by_sym.get(symbol), signal_date)
        rec = {
            "trade_id": tid,
            "board": board,
            "event_type": "promote",
            "symbol": symbol,
            "company": company,
            "sector": sector,
            "signal_date": signal_date,
            "event_date": signal_date,
            "trigger_price": trigger_price,
            "trigger_kind": trigger_kind,
            "support_floor": support_floor,
            "watch_score": watch_score,
            "sim_entry_date": fill_dt,
            "sim_entry_price": fill_px,
            "cost_bps": SIM_ROUND_TRIP_COST_BPS,
            "cohort": cohort,
            "overlap": ov,
            "run_date": today_iso,
            "recorded_at": now_iso,
        }
        if _add(rec):
            trade_meta[tid] = rec
            if fill_dt and fill_px is not None:
                trade_sim_entry[tid] = (fill_dt, fill_px)

    def _register_exit(
        *,
        board: str,
        symbol: str,
        company: str,
        sector: str,
        signal_date: str,
        exit_date: str,
        trigger_price: Optional[float],
        exit_price: Optional[float],
        return_pct: Optional[float],
        hold_units: int,
        hold_unit_kind: str,
        exit_reason: str,
        exit_reason_label: str,
    ) -> None:
        tid = make_trade_id(board, symbol, signal_date)
        # CRITICAL: inherit cohort strictly from the originating promote event
        # (never recompute overlap at exit time!).
        if tid in trade_cohort:
            cohort, ov = trade_cohort[tid]
        else:
            cohort, ov = f"{board}_only", False

        df = ohlcv_by_sym.get(symbol)
        # Resolve simulated exit price strictly from next-session OPEN.
        # If the next session's open hasn't arrived yet, keep exit fill PENDING
        # (never lock it to `signal_close` — an `exit_fill` event will settle it
        # as soon as the next session opens).
        sim_out_dt, sim_out_px = _next_session_open(df, exit_date)
        ref_basis_date = sim_out_dt or exit_date

        # Resolve simulated entry price on the EXACT same split-adjusted basis
        # as `ref_basis_date` (prevents fake -50% returns across stock splits).
        sim_in_dt, sim_in_px, sim_in_basis = _resolve_normalized_sim_entry(
            symbol=symbol,
            signal_date=signal_date,
            stored_sim_entry=trade_sim_entry.get(tid),
            trigger_price=trigger_price,
            ref_out_date=ref_basis_date,
            df=df,
            applied_actions=applied_actions,
        )
        if sim_in_basis == "next_open" and sim_in_px is not None and tid not in trade_sim_entry:
            trade_sim_entry[tid] = (sim_in_dt, sim_in_px)

        sim_gross: Optional[float] = None
        sim_net: Optional[float] = None
        if sim_out_px is not None:
            sim_out_basis = "next_open"
            if sim_in_px is not None and sim_in_px > 0:
                sim_gross = round((sim_out_px / sim_in_px - 1.0) * 100.0, 2)
                sim_net = round(sim_gross - (SIM_ROUND_TRIP_COST_BPS / 100.0), 2)
        else:
            sim_out_dt = None
            sim_out_basis = "pending"

        exit_rec = {
            "trade_id": tid,
            "board": board,
            "event_type": "exit",
            "symbol": symbol,
            "company": company,
            "sector": sector,
            "signal_date": signal_date,
            "event_date": exit_date,
            "trigger_price": trigger_price,
            "exit_price": exit_price,
            "return_pct": return_pct,
            "sim_entry_date": sim_in_dt,
            "sim_entry_price": sim_in_px,
            "sim_entry_basis": sim_in_basis,
            "sim_exit_date": sim_out_dt,
            "sim_exit_price": sim_out_px,
            "sim_exit_basis": sim_out_basis,
            "sim_gross_return_pct": sim_gross,
            "sim_net_return_pct": sim_net,
            "cost_bps": SIM_ROUND_TRIP_COST_BPS,
            "hold_units": hold_units,
            "hold_unit_kind": hold_unit_kind,
            "exit_reason": exit_reason,
            "exit_reason_label": exit_reason_label,
            "cohort": cohort,
            "overlap": ov,
            "run_date": today_iso,
            "recorded_at": now_iso,
        }
        if _add(exit_rec) and sim_out_basis == "pending":
            exits_pending_fill[tid] = exit_rec

    # ---- Daily Board events ----
    if isinstance(daily_snapshot, dict):
        for src in (
            daily_snapshot.get("active_buys") or [],
            daily_snapshot.get("promoted_today") or [],
            daily_snapshot.get("recent_promotions") or [],
        ):
            for item in src:
                sym = str(item.get("symbol") or "")
                sig_d = str(item.get("promoted_date") or "")
                if not sym or not sig_d:
                    continue
                trig_px = _rd(
                    item.get("trigger_price")
                    if item.get("trigger_price") is not None
                    else item.get("entry_price"),
                    2,
                )
                _register_promote(
                    board="daily",
                    symbol=sym,
                    company=item.get("company") or sym,
                    sector=item.get("sector") or "",
                    signal_date=sig_d,
                    trigger_price=trig_px,
                    trigger_kind=item.get("trigger_kind") or "breakout",
                    support_floor=_rd(item.get("support_floor"), 2),
                    watch_score=_rd(item.get("watch_score"), 1),
                )

        for src in (
            daily_snapshot.get("failed_buys_today") or [],
            daily_snapshot.get("recent_failed_buys") or [],
        ):
            for item in src:
                sym = str(item.get("symbol") or "")
                sig_d = str(item.get("promoted_date") or item.get("added_date") or "")
                ex_d = str(item.get("dropped_date") or "")
                if not sym or not sig_d or not ex_d:
                    continue
                _register_exit(
                    board="daily",
                    symbol=sym,
                    company=item.get("company") or sym,
                    sector=item.get("sector") or "",
                    signal_date=sig_d,
                    exit_date=ex_d,
                    trigger_price=_rd(item.get("added_price"), 2),
                    exit_price=_rd(item.get("drop_price"), 2),
                    return_pct=_rd(item.get("change_pct"), 1),
                    hold_units=int(item.get("days_watched") or 0),
                    hold_unit_kind="days",
                    exit_reason=item.get("reason") or "",
                    exit_reason_label=item.get("reason_label") or "",
                )

    # ---- Weekly Board events ----
    if isinstance(weekly_snapshot, dict):
        for item in weekly_snapshot.get("active_buys") or []:
            sym = str(item.get("symbol") or "")
            sig_w = str(item.get("promoted_week") or "")
            if not sym or not sig_w:
                continue
            _register_promote(
                board="weekly",
                symbol=sym,
                company=item.get("company") or sym,
                sector=item.get("sector") or "",
                signal_date=sig_w,
                trigger_price=_rd(item.get("trigger_price"), 2),
                trigger_kind=(
                    "weekly_wa_pp"
                    if weekly_snapshot.get("pocket_pivot_enabled", True)
                    else "weekly_wa"
                ),
                support_floor=_rd(item.get("support_floor"), 2),
                watch_score=_rd(item.get("score"), 1),
            )

        for item in weekly_snapshot.get("recent_exits") or []:
            sym = str(item.get("symbol") or "")
            sig_w = str(item.get("promoted_week") or "")
            ex_w = str(item.get("exit_week") or "")
            if not sym or not sig_w or not ex_w:
                continue
            _register_exit(
                board="weekly",
                symbol=sym,
                company=item.get("company") or sym,
                sector=item.get("sector") or "",
                signal_date=sig_w,
                exit_date=ex_w,
                trigger_price=_rd(item.get("trigger_price"), 2),
                exit_price=_rd(item.get("exit_price"), 2),
                return_pct=_rd(item.get("return_pct"), 1),
                hold_units=int(item.get("weeks_held") or 0),
                hold_unit_kind="weeks",
                exit_reason=item.get("reason") or "",
                exit_reason_label=item.get("reason_label") or "",
            )

    # ---- Backfill next-session OPEN `fill` events for open trades promoted earlier ----
    for tid, (b, sym) in promoted_open.items():
        if tid in trade_sim_entry:
            continue
        meta = trade_meta.get(tid) or {}
        sig_d = str(meta.get("signal_date") or "")
        if not sig_d:
            continue
        fill_dt, fill_px = _next_session_open(ohlcv_by_sym.get(sym), sig_d)
        if fill_dt and fill_px is not None:
            cohort, ov = trade_cohort.get(tid, (f"{b}_only", False))
            if _add({
                "trade_id": tid,
                "board": b,
                "event_type": "fill",
                "symbol": sym,
                "signal_date": sig_d,
                "event_date": fill_dt,
                "sim_entry_date": fill_dt,
                "sim_entry_price": fill_px,
                "cost_bps": SIM_ROUND_TRIP_COST_BPS,
                "cohort": cohort,
                "overlap": ov,
                "run_date": today_iso,
                "recorded_at": now_iso,
            }):
                trade_sim_entry[tid] = (fill_dt, fill_px)

    # ---- Backfill next-session OPEN `exit_fill` events for pending exits ----
    for tid, ex_rec in list(exits_pending_fill.items()):
        b = str(ex_rec.get("board") or "")
        sym = str(ex_rec.get("symbol") or "")
        sig_d = str(ex_rec.get("signal_date") or "")
        ex_d = str(ex_rec.get("event_date") or "")
        if not sym or not sig_d or not ex_d:
            continue
        df = ohlcv_by_sym.get(sym)
        out_dt, out_px = _next_session_open(df, ex_d)
        if not out_dt or out_px is None:
            continue

        stored_in = trade_sim_entry.get(tid)
        if stored_in is None and ex_rec.get("sim_entry_basis") == "next_open":
            e_dt = ex_rec.get("sim_entry_date")
            e_px = _num(ex_rec.get("sim_entry_price"))
            if e_dt and e_px is not None and e_px > 0:
                stored_in = (str(e_dt), e_px)

        sim_in_dt, sim_in_px, sim_in_basis = _resolve_normalized_sim_entry(
            symbol=sym,
            signal_date=sig_d,
            stored_sim_entry=stored_in,
            trigger_price=_num(ex_rec.get("trigger_price")),
            ref_out_date=out_dt,
            df=df,
            applied_actions=applied_actions,
        )
        sim_gross: Optional[float] = None
        sim_net: Optional[float] = None
        if sim_in_px is not None and sim_in_px > 0:
            sim_gross = round((out_px / sim_in_px - 1.0) * 100.0, 2)
            sim_net = round(sim_gross - (SIM_ROUND_TRIP_COST_BPS / 100.0), 2)

        cohort, ov = trade_cohort.get(
            tid,
            (str(ex_rec.get("cohort") or f"{b}_only"), bool(ex_rec.get("overlap"))),
        )
        _add({
            "trade_id": tid,
            "board": b,
            "event_type": "exit_fill",
            "symbol": sym,
            "signal_date": sig_d,
            "exit_date": ex_d,
            "event_date": out_dt,
            "sim_entry_date": sim_in_dt,
            "sim_entry_price": sim_in_px,
            "sim_entry_basis": sim_in_basis,
            "sim_exit_date": out_dt,
            "sim_exit_price": out_px,
            "sim_exit_basis": "next_open",
            "sim_gross_return_pct": sim_gross,
            "sim_net_return_pct": sim_net,
            "cost_bps": SIM_ROUND_TRIP_COST_BPS,
            "cohort": cohort,
            "overlap": ov,
            "run_date": today_iso,
            "recorded_at": now_iso,
        })

    if not new_rows:
        return 0

    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for r in new_rows:
                fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        log.info("board_journal: appended %d event(s) to %s", len(new_rows), p.name)
        return len(new_rows)
    except OSError:
        log.exception("board_journal: failed appending to %s", p)
        return 0


def summarize_journal(path: Optional[Path] = None) -> dict:
    """Compare Daily-only, Weekly-only, and Overlap signals & realized exits.

    Groups events by `trade_id` so every trade's promotion, simulated fill, and
    exit are ALWAYS attributed to the exact same entry-locked cohort.
    """
    rows = read_journal(path)
    trades: dict[str, dict[str, Any]] = {}
    for r in rows:
        board = str(r.get("board") or "")
        sym = str(r.get("symbol") or "")
        sig_d = str(r.get("signal_date") or "")
        tid = str(r.get("trade_id") or make_trade_id(board, sym, sig_d))
        et = str(r.get("event_type") or "")

        t = trades.setdefault(tid, {
            "board": board,
            "cohort": None,
            "promoted": False,
            "filled": False,
            "exited": False,
            "sim_exit_filled": False,
            "return_pct": None,
            "sim_net_return_pct": None,
        })
        if et == "promote":
            t["promoted"] = True
            ov = bool(r.get("overlap"))
            t["cohort"] = str(r.get("cohort") or ("overlap" if ov else f"{board}_only"))
            if _num(r.get("sim_entry_price")) is not None:
                t["filled"] = True
        elif et == "fill":
            if _num(r.get("sim_entry_price")) is not None:
                t["filled"] = True
            if t["cohort"] is None:
                ov = bool(r.get("overlap"))
                t["cohort"] = str(r.get("cohort") or ("overlap" if ov else f"{board}_only"))
        elif et == "exit":
            t["exited"] = True
            if t["cohort"] is None:
                ov = bool(r.get("overlap"))
                t["cohort"] = str(r.get("cohort") or ("overlap" if ov else f"{board}_only"))
            ret = _num(r.get("return_pct"))
            if ret is not None:
                t["return_pct"] = ret
            if r.get("sim_exit_basis") == "next_open":
                sret = _num(r.get("sim_net_return_pct"))
                if sret is not None:
                    t["sim_net_return_pct"] = sret
                    t["sim_exit_filled"] = True
                    if r.get("sim_entry_basis") == "next_open":
                        t["filled"] = True
        elif et == "exit_fill":
            t["exited"] = True
            if t["cohort"] is None:
                ov = bool(r.get("overlap"))
                t["cohort"] = str(r.get("cohort") or ("overlap" if ov else f"{board}_only"))
            sret = _num(r.get("sim_net_return_pct"))
            if sret is not None:
                t["sim_net_return_pct"] = sret
                t["sim_exit_filled"] = True
                if r.get("sim_entry_basis") == "next_open":
                    t["filled"] = True

    buckets: dict[str, dict[str, Any]] = {
        k: {
            "promotions": 0, "filled": 0, "exits": 0,
            "sim_exits_filled": 0, "sim_exits_pending": 0,
            "returns": [], "sim_returns": [],
        }
        for k in ("daily_only", "weekly_only", "overlap", "daily_all", "weekly_all")
    }
    for t in trades.values():
        board = t["board"]
        coh = t["cohort"] or f"{board}_only"
        targets: list[str] = []
        if board == "daily":
            targets.append("daily_all")
        elif board == "weekly":
            targets.append("weekly_all")
        if coh in buckets:
            targets.append(coh)

        for k in targets:
            if t["promoted"]:
                buckets[k]["promotions"] += 1
            if t["filled"]:
                buckets[k]["filled"] += 1
            if t["exited"]:
                buckets[k]["exits"] += 1
                if t["return_pct"] is not None:
                    buckets[k]["returns"].append(t["return_pct"])
                if t["sim_exit_filled"] and t["sim_net_return_pct"] is not None:
                    buckets[k]["sim_exits_filled"] += 1
                    buckets[k]["sim_returns"].append(t["sim_net_return_pct"])
                else:
                    buckets[k]["sim_exits_pending"] += 1

    out: dict[str, dict[str, Any]] = {}
    for k, b in buckets.items():
        rets: list[float] = b["returns"]
        srets: list[float] = b["sim_returns"]
        n = len(rets)
        sn = len(srets)
        out[k] = {
            "promotions": b["promotions"],
            "filled": b["filled"],
            "exits": b["exits"],
            "sim_exits_filled": b["sim_exits_filled"],
            "sim_exits_pending": b["sim_exits_pending"],
            "win_rate_pct": round(100.0 * sum(1 for x in rets if x > 0) / n, 1) if n else None,
            "mean_return_pct": round(sum(rets) / n, 2) if n else None,
            "median_return_pct": round(statistics.median(rets), 2) if n else None,
            "sim_win_rate_pct": round(100.0 * sum(1 for x in srets if x > 0) / sn, 1) if sn else None,
            "sim_mean_net_return_pct": round(sum(srets) / sn, 2) if sn else None,
            "sim_median_net_return_pct": round(statistics.median(srets), 2) if sn else None,
        }
    return {"total_events": len(rows), "total_trades": len(trades), "cohorts": out}


if __name__ == "__main__":
    print(json.dumps(summarize_journal(), indent=2))
