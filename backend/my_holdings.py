"""User's invested holdings monitor — always checked in the SAME single run.

Reads the user-editable ticker list from ``config/my_holdings.txt`` (one NSE
symbol per line, ``.NS`` optional, ``#`` comments ignored). Override the file
path with ``STOCKYA_MY_HOLDINGS_FILE`` or supply an explicit comma-separated
list via ``STOCKYA_MY_HOLDINGS`` (useful in tests / CI).

Design invariants:
  * **Single pipeline pass (NO multiple runs):** In-universe holdings reuse the
    OHLCV, snapshot, and stage results already computed during Phase 1 of
    ``backend/orchestrator.py``. Out-of-universe holdings (such as ``SARDAEN``)
    are fetched ONCE inside that same Phase 1 worker pool and pivoted inside
    the same ``bhavcopy_fetch`` pass — without entering ``VOLUME_UNIVERSE`` or
    distorting Top-350 gate counts / BUY selection.
  * **Zero-rerun UI add/remove:** Adding or removing a ticker updates
    ``config/my_holdings.txt`` atomically and evaluates ONLY that single symbol
    (or removes its row) in the cached ``picks_<date>.json`` without kicking
    off a 350-stock re-scan.
  * **Pure numeric metrics:** Reuses ``accumulation_watchlist`` daily flow +
    technical metrics and ``weekly_accumulation`` Weinstein Stage-4 E3 exit
    alerts so invested holdings get the exact same structural health checks as
    promoted BUYs.
"""

from __future__ import annotations

import logging
import math
import os
import re
from datetime import date as _date
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

log = logging.getLogger("my_holdings")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HOLDINGS_PATH = _PROJECT_ROOT / "config" / "my_holdings.txt"

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&-]{0,23}$")


def holdings_file() -> Path:
    """Resolve the active holdings config path (default ``config/my_holdings.txt``)."""
    raw = os.environ.get("STOCKYA_MY_HOLDINGS_FILE", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_HOLDINGS_PATH


def normalize_symbol(raw: str) -> str:
    """Validate and normalize a ticker string to canonical ``<BASE>.NS`` form.

    Raises ``ValueError`` for empty or malformed inputs.
    """
    if raw is None:
        raise ValueError("Ticker symbol cannot be empty.")
    s = str(raw).strip().upper().lstrip("$").rstrip(",")
    if not s:
        raise ValueError("Ticker symbol cannot be empty.")
    if s.endswith(".NS"):
        base = s[:-3]
    else:
        base = s
    if not _SYMBOL_RE.match(base):
        raise ValueError(
            f"Invalid NSE symbol {raw!r}. Use letters, digits, '&', or '-' (e.g. POLYCAB or M&M)."
        )
    return f"{base}.NS"


def _dedupe_normalized(items: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        s = raw.strip()
        if not s:
            continue
        try:
            norm = normalize_symbol(s)
        except ValueError:
            log.warning("my_holdings: skipping invalid symbol %r", raw)
            continue
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def load_my_holdings(path: Optional[Path] = None) -> list[str]:
    """Read the configured invested holdings list (order-preserving, ``.NS`` suffixed).

    Reads dynamically on every call so editing ``config/my_holdings.txt`` takes
    effect without restarting the server.
    """
    if path is None and "STOCKYA_MY_HOLDINGS" in os.environ:
        raw_env = os.environ.get("STOCKYA_MY_HOLDINGS", "")
        parts = re.split(r"[\s,;]+", raw_env)
        return _dedupe_normalized(parts)

    p = path or holdings_file()
    if not p.exists():
        return []
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        log.exception("my_holdings: failed reading %s", p)
        return []

    raw_syms: list[str] = []
    for line in lines:
        cleaned = line.split("#", 1)[0].strip()
        if cleaned:
            raw_syms.append(cleaned)
    return _dedupe_normalized(raw_syms)


def merge_universe_with_holdings(
    universe: Iterable[str],
    holdings: Optional[Iterable[str]] = None,
) -> list[str]:
    """Return deduplicated union ``universe + holdings`` preserving order.

    Used by ``bhavcopy_fetch`` and ``data_archive`` so out-of-universe holdings
    (e.g. ``SARDAEN.NS``) share the exact same single download/pivot pass and
    retention policy without modifying ``VOLUME_UNIVERSE``.
    """
    out: list[str] = []
    seen: set[str] = set()
    for sym in universe:
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    extra = load_my_holdings() if holdings is None else list(holdings)
    for sym in extra:
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _atomic_write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines).rstrip("\n") + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def add_holding(symbol: str, path: Optional[Path] = None) -> tuple[str, list[str]]:
    """Add ``symbol`` to ``config/my_holdings.txt`` (idempotent, preserves comments).

    Returns ``(normalized_symbol, updated_holdings_list)``.
    """
    norm = normalize_symbol(symbol)
    base = norm[:-3]
    p = path or holdings_file()

    existing_lines: list[str] = []
    if p.exists():
        existing_lines = p.read_text(encoding="utf-8").splitlines()
    else:
        existing_lines = [
            "# Stockiya — My Invested Holdings (Always Monitored)",
            "# One NSE symbol per line (`.NS` suffix optional).",
            "",
        ]

    current = load_my_holdings(p)
    if norm not in current:
        existing_lines.append(base)
        _atomic_write_lines(p, existing_lines)

    return norm, load_my_holdings(p)


def remove_holding(symbol: str, path: Optional[Path] = None) -> tuple[str, bool, list[str]]:
    """Remove ``symbol`` from ``config/my_holdings.txt`` (preserves comments).

    Returns ``(normalized_symbol, was_removed, updated_holdings_list)``.
    """
    norm = normalize_symbol(symbol)
    p = path or holdings_file()
    if not p.exists():
        return norm, False, []

    existing_lines = p.read_text(encoding="utf-8").splitlines()
    kept_lines: list[str] = []
    removed = False
    for line in existing_lines:
        code_part = line.split("#", 1)[0].strip()
        if code_part:
            try:
                if normalize_symbol(code_part) == norm:
                    removed = True
                    continue
            except ValueError:
                pass
        kept_lines.append(line)

    if removed:
        _atomic_write_lines(p, kept_lines)

    return norm, removed, load_my_holdings(p)


# --------------------------------------------------------------------------- #
# Single-symbol OHLCV fetch for out-of-universe holdings (same hygiene as [I])
# --------------------------------------------------------------------------- #

def fetch_extra_holding_data(symbol: str, today_iso: Optional[str] = None) -> dict:
    """Fetch + sanitize OHLCV and snapshot for one out-of-universe holding.

    Applies the exact same bar hygiene as ``backend/stages/ingest.py`` (as-of
    slice, malformed-row drop, partial-session bar drop, point-in-time snapshot)
    without running Top-350 pipeline gates or writing RL traces. Never raises.
    """
    from .fetch import fetch_ohlcv, fetch_snapshot
    from .stages.ingest import (
        _clean_malformed_rows,
        _drop_partial_session_bar,
        _recompute_snapshot_from_ohlcv,
        _slice_to_as_of,
    )

    as_of: Optional[_date] = None
    if today_iso:
        try:
            as_of = _date.fromisoformat(today_iso)
        except ValueError:
            as_of = None
    as_of_iso = as_of.isoformat() if as_of else None
    is_backtest = as_of is not None

    try:
        ohlcv = fetch_ohlcv(symbol, end=as_of_iso) if is_backtest else fetch_ohlcv(symbol)
    except FileNotFoundError as e:
        return {
            "symbol": symbol,
            "ohlcv": None,
            "snapshot": None,
            "error": "pending_refresh",
            "error_detail": str(e),
        }
    except Exception as e:  # noqa: BLE001
        return {
            "symbol": symbol,
            "ohlcv": None,
            "snapshot": None,
            "error": "fetch_failed",
            "error_detail": f"{type(e).__name__}: {e}",
        }

    if ohlcv is None or ohlcv.empty:
        return {
            "symbol": symbol,
            "ohlcv": None,
            "snapshot": None,
            "error": "no_data",
            "error_detail": "No OHLCV rows returned by data source.",
        }

    if as_of is not None:
        ohlcv = _slice_to_as_of(ohlcv, as_of)
    ohlcv, _ = _clean_malformed_rows(ohlcv)
    ohlcv, _ = _drop_partial_session_bar(ohlcv, is_backtest)

    if ohlcv.empty:
        return {
            "symbol": symbol,
            "ohlcv": None,
            "snapshot": None,
            "error": "no_bars_asof",
            "error_detail": f"No bars on or before {as_of_iso}.",
        }

    try:
        snap = fetch_snapshot(symbol)
    except Exception:  # noqa: BLE001
        snap = {"symbol": symbol, "company": symbol}
    if is_backtest:
        snap = _recompute_snapshot_from_ohlcv(snap, ohlcv)

    return {
        "symbol": symbol,
        "ohlcv": ohlcv,
        "snapshot": snap,
        "error": None,
        "error_detail": None,
    }


# --------------------------------------------------------------------------- #
# Single-pass holdings evaluation (reuses Phase 1 + Phase 2 artifacts)
# --------------------------------------------------------------------------- #

def _rd(x: Optional[float], digits: int = 2) -> Optional[float]:
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return round(f, digits) if math.isfinite(f) else None


def _bar_date_iso(df: Optional[pd.DataFrame]) -> Optional[str]:
    if df is None or df.empty:
        return None
    try:
        ts = df.index[-1]
        return ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
    except Exception:
        return None


def _infer_board_status(
    symbol: str,
    daily_snapshot: Optional[dict],
    weekly_snapshot: Optional[dict],
) -> tuple[str, Optional[str], Optional[str]]:
    """Return ``(board_status, daily_entry_status, weekly_entry_status)``."""
    d_buys = {
        b.get("symbol"): b
        for b in ((daily_snapshot or {}).get("active_buys") or [])
        if isinstance(b, dict) and b.get("symbol")
    }
    w_buys = {
        b.get("symbol"): b
        for b in ((weekly_snapshot or {}).get("active_buys") or [])
        if isinstance(b, dict) and b.get("symbol")
    }
    d_watch = {
        w.get("symbol"): w
        for w in ((daily_snapshot or {}).get("active") or [])
        if isinstance(w, dict) and w.get("symbol")
    }
    w_watch = {
        w.get("symbol"): w
        for w in ((weekly_snapshot or {}).get("watch") or [])
        if isinstance(w, dict) and w.get("symbol")
    }

    in_d_buy = symbol in d_buys
    in_w_buy = symbol in w_buys
    d_entry = d_buys[symbol].get("entry_status") if in_d_buy else None
    w_entry = w_buys[symbol].get("entry_status") if in_w_buy else None

    if in_d_buy and in_w_buy:
        return "both_buys", d_entry, w_entry
    if in_d_buy:
        return "daily_buy", d_entry, None
    if in_w_buy:
        return "weekly_buy", None, w_entry
    if symbol in d_watch:
        armed = bool(d_watch[symbol].get("armed"))
        return ("watchlist_armed" if armed else "watchlist_building"), None, None
    if symbol in w_watch:
        return "weekly_watch", None, None
    return "none", None, None


def _evaluate_one_holding(
    symbol: str,
    *,
    today_iso: str,
    in_universe: bool,
    ohlcv: Optional[pd.DataFrame],
    meta_snap: Optional[dict],
    stage_results: Optional[dict],
    error_code: Optional[str],
    error_detail: Optional[str],
    latest_universe_bar: Optional[str],
    daily_snapshot: Optional[dict],
    weekly_snapshot: Optional[dict],
    index_close: Optional[pd.Series],
    delivery_adv: Optional[dict],
    weekly_delivery_adv: Optional[dict],
) -> dict:
    from . import accumulation_watchlist as _wl
    from . import weekly_accumulation as _wk
    from .universe import cap_category, market_cap_rank

    board_status, d_entry, w_entry = _infer_board_status(
        symbol, daily_snapshot, weekly_snapshot
    )
    meta = meta_snap or {}
    company = meta.get("company") or symbol
    sector = meta.get("sector")

    base_row: dict = {
        "symbol": symbol,
        "cap_category": cap_category(symbol),
        "mcap_rank": market_cap_rank(symbol),
        "company": company,
        "sector": sector,
        "in_universe": in_universe,
        "bar_date": None,
        "data_status": "no_data",
        "stale": True,
        "status_note": None,
        "board_status": board_status,
        "daily_entry_status": d_entry,
        "weekly_entry_status": w_entry,
        "current_price": None,
        "day_change_pct": None,
        "ret_30d_pct": None,
        "ret_180d_pct": None,
        "vs_ma50_pct": None,
        "vs_ma150_pct": None,
        "pos_52w_pct": None,
        "support_20d": None,
        "base60_floor": None,
        "base60_depth_pct": None,
        "flow_status": None,
        "weekly_alert": None,
        "obv_20d": None,
        "obv_90d": None,
        "cmf_21d": None,
        "delivery_pct": None,
        "delivery_trend": None,
        "rs_60d": None,
        "rs_120d": None,
        "metrics": None,
        "weekly_metrics": None,
    }

    if ohlcv is None or ohlcv.empty:
        if error_code == "pending_refresh":
            base_row["data_status"] = "pending_refresh"
            base_row["status_note"] = (
                "Saved to config/my_holdings.txt — click Refresh (or next EOD run) "
                "to download NSE bhavcopy history."
            )
        else:
            base_row["data_status"] = "no_data"
            base_row["status_note"] = error_detail or "No OHLCV available for this symbol."
        return base_row

    bar_date = _bar_date_iso(ohlcv)
    base_row["bar_date"] = bar_date
    is_stale = bool(latest_universe_bar and bar_date and bar_date < latest_universe_bar)
    base_row["stale"] = is_stale

    try:
        closes = ohlcv["Close"].astype(float)
        cur_px = float(closes.iloc[-1])
        prev_px = float(closes.iloc[-2]) if len(closes) >= 2 else cur_px
        day_chg = ((cur_px / prev_px - 1.0) * 100.0) if prev_px > 0 else 0.0
    except Exception:
        cur_px = None
        day_chg = None

    base_row["current_price"] = _rd(cur_px, 2)
    base_row["day_change_pct"] = _rd(day_chg, 2)

    if len(ohlcv) < 200:
        base_row["data_status"] = "short_history"
        base_row["status_note"] = (
            f"Only {len(ohlcv)} trading bars available (need >= 200 for full daily/weekly indicators)."
        )
        return base_row

    snap = _wl.compute_bar_snapshot(
        ohlcv,
        stage_results=stage_results,
        delivery=delivery_adv,
        index_close=index_close,
    )
    if snap is None:
        base_row["data_status"] = "short_history"
        base_row["status_note"] = "Insufficient clean OHLCV bars for indicator calculation."
        return base_row

    flow_status = _wl.assess_active_buy_flow(snap)
    metrics = _wl.build_technical_metrics(snap)

    weekly_alert: Optional[dict] = None
    weekly_metrics: Optional[dict] = None
    try:
        w, _in_prog = _wk.to_completed_weeks(ohlcv, today_iso)
        if w is not None and len(w) >= 35:
            wf = _wk.compute_weekly_features(w, index_close=index_close)
            floor_px = snap.get("lo60") or snap.get("lo20")
            weekly_alert = _wk.evaluate_weekly_exit_alert(wf, floor_px=floor_px)
            weekly_metrics = _wk.build_weekly_metrics(
                wf.iloc[-1],
                delivery_weekly=weekly_delivery_adv,
            )
    except Exception:
        log.exception("my_holdings: weekly evaluation failed for %s", symbol)

    base_row.update({
        "data_status": "stale" if is_stale else "ok",
        "status_note": (
            f"Latest bar {bar_date} lags universe EOD {latest_universe_bar}."
            if is_stale
            else None
        ),
        "current_price": _rd(snap.get("close"), 2),
        "ret_30d_pct": _rd(snap.get("ret30"), 1),
        "ret_180d_pct": _rd(snap.get("ret180"), 1),
        "vs_ma50_pct": _rd(snap.get("vs_ma50"), 1),
        "vs_ma150_pct": _rd(snap.get("vs_ma150"), 1),
        "pos_52w_pct": _rd(snap.get("pos52"), 1),
        "support_20d": _rd(snap.get("lo20"), 2),
        "base60_floor": _rd(snap.get("lo60"), 2),
        "base60_depth_pct": _rd(snap.get("base60_depth_pct"), 1),
        "flow_status": flow_status,
        "weekly_alert": weekly_alert,
        "obv_20d": _rd(snap.get("obv20"), 1),
        "obv_90d": _rd(snap.get("obv90"), 1),
        "cmf_21d": _rd(snap.get("cmf21"), 3),
        "delivery_pct": _rd(snap.get("delivery_pct"), 1),
        "delivery_trend": snap.get("delivery_trend"),
        "rs_60d": _rd(snap.get("rs_60d"), 1),
        "rs_120d": _rd(snap.get("rs_120d"), 1),
        "metrics": metrics,
        "weekly_metrics": weekly_metrics,
    })
    return base_row


def evaluate_my_holdings(
    *,
    today_iso: str,
    results: list,
    extra_holdings_data: Optional[dict[str, dict]] = None,
    daily_snapshot: Optional[dict] = None,
    weekly_snapshot: Optional[dict] = None,
    index_close: Optional[pd.Series] = None,
    delivery_lookup: Optional[dict[str, dict]] = None,
    weekly_delivery_lookup: Optional[dict[str, dict]] = None,
    holdings_symbols: Optional[list[str]] = None,
) -> list[dict]:
    """Evaluate all configured holdings in a single pass, reusing Phase 1/2 data."""
    symbols = load_my_holdings() if holdings_symbols is None else list(holdings_symbols)
    if not symbols:
        return []

    from .universe import VOLUME_UNIVERSE_SET

    res_by_sym = {r.symbol: r for r in results}
    extra_map = extra_holdings_data or {}

    # Establish the universe's freshest bar date for consistent stale detection
    latest_universe_bar: Optional[str] = None
    for r in results:
        bd = _bar_date_iso(getattr(r, "ohlcv", None))
        if bd and (latest_universe_bar is None or bd > latest_universe_bar):
            latest_universe_bar = bd

    if delivery_lookup is None:
        try:
            from .delivery import all_advisories
            delivery_lookup = all_advisories(as_of_iso=today_iso)
        except Exception:
            delivery_lookup = {}

    if weekly_delivery_lookup is None:
        try:
            from .delivery import all_weekly_delivery_ratios
            wk_end = (weekly_snapshot or {}).get("completed_week_ending")
            weekly_delivery_lookup = all_weekly_delivery_ratios(as_of_week_ending=wk_end)
        except Exception:
            weekly_delivery_lookup = {}

    rows: list[dict] = []
    for sym in symbols:
        in_univ = sym in VOLUME_UNIVERSE_SET
        r = res_by_sym.get(sym)
        if r is not None:
            ohlcv = getattr(r, "ohlcv", None)
            meta_snap = getattr(r, "snapshot", None)
            sr = getattr(r, "stage_results", None)
            err_code = None
            err_detail = None
            if ohlcv is None or (isinstance(ohlcv, pd.DataFrame) and ohlcv.empty):
                i_sr = (sr or {}).get("I")
                err_code = "no_data"
                err_detail = getattr(i_sr, "reason", None) if i_sr is not None else None
        else:
            ex = extra_map.get(sym) or {}
            ohlcv = ex.get("ohlcv")
            meta_snap = ex.get("snapshot")
            sr = None
            err_code = ex.get("error")
            err_detail = ex.get("error_detail")

        rows.append(
            _evaluate_one_holding(
                sym,
                today_iso=today_iso,
                in_universe=in_univ,
                ohlcv=ohlcv,
                meta_snap=meta_snap,
                stage_results=sr,
                error_code=err_code,
                error_detail=err_detail,
                latest_universe_bar=latest_universe_bar,
                daily_snapshot=daily_snapshot,
                weekly_snapshot=weekly_snapshot,
                index_close=index_close,
                delivery_adv=delivery_lookup.get(sym),
                weekly_delivery_adv=weekly_delivery_lookup.get(sym),
            )
        )
    return rows


def evaluate_single_holding(
    symbol: str,
    today_iso: str,
    *,
    picks_payload: Optional[dict] = None,
) -> dict:
    """Lightweight single-symbol evaluation for UI '+ Add' / config sync.

    Fetches/reads ONLY ``symbol`` — NEVER triggers a full-universe scan.
    """
    norm = normalize_symbol(symbol)
    from .universe import VOLUME_UNIVERSE_SET

    extra = fetch_extra_holding_data(norm, today_iso=today_iso)

    index_close: Optional[pd.Series] = None
    try:
        from .fetch import fetch_ohlcv
        idx_df = fetch_ohlcv("^CNX100", end=today_iso)
        if idx_df is not None and not idx_df.empty and "Close" in idx_df.columns:
            index_close = idx_df["Close"].astype(float)
    except Exception:
        index_close = None

    delivery_adv: Optional[dict] = None
    weekly_delivery_adv: Optional[dict] = None
    try:
        from .delivery import all_advisories, all_weekly_delivery_ratios
        delivery_adv = all_advisories(as_of_iso=today_iso).get(norm)
        wk_end = ((picks_payload or {}).get("weekly_accumulation") or {}).get("completed_week_ending")
        weekly_delivery_adv = all_weekly_delivery_ratios(as_of_week_ending=wk_end).get(norm)
    except Exception:
        pass

    daily_snapshot = (picks_payload or {}).get("accumulation_watchlist")
    weekly_snapshot = (picks_payload or {}).get("weekly_accumulation")

    # Infer freshest known bar date from existing holdings rows (if any) so
    # holiday Fridays (where everyone's latest bar is Thu) never falsely show Stale.
    latest_known_bar: Optional[str] = None
    for row in (picks_payload or {}).get("my_holdings") or []:
        if isinstance(row, dict) and row.get("bar_date"):
            bd = str(row["bar_date"])
            if latest_known_bar is None or bd > latest_known_bar:
                latest_known_bar = bd

    return _evaluate_one_holding(
        norm,
        today_iso=today_iso,
        in_universe=norm in VOLUME_UNIVERSE_SET,
        ohlcv=extra.get("ohlcv"),
        meta_snap=extra.get("snapshot"),
        stage_results=None,
        error_code=extra.get("error"),
        error_detail=extra.get("error_detail"),
        latest_universe_bar=latest_known_bar,
        daily_snapshot=daily_snapshot,
        weekly_snapshot=weekly_snapshot,
        index_close=index_close,
        delivery_adv=delivery_adv,
        weekly_delivery_adv=weekly_delivery_adv,
    )
