"""Thin picks server — reads the day's precomputed picks file, or runs the
pipeline on demand if it's missing.

The intelligence lives in `backend/orchestrator.py` + `backend/stages/*`.
This module's only job is to map an HTTP request to the JSON the UI needs.

Non-trading-day behavior (per backend/trading_day.py):
  - On Sat/Sun and days when no fresh OHLCV is available, the pipeline
    returns the previous active trading day's pick set without touching
    picks_<today>.json. This module honors that: on a non-trading day
    we serve the previous file and do NOT write it under today's key.
"""

from __future__ import annotations

import logging
import os
import time

from backend.day_freshness import should_serve_cache
from backend.orchestrator import PIPELINE_RUN_LOCK, run_universe
from backend.stages.render import PICKS_SCHEMA_VERSION
from backend.trading_day import (
    classify_pre_pipeline,
    latest_completed_trading_day_iso,
    load_previous_picks,
)

from .picks_cache import _picks_path, delete_picks, ist_today_iso, read_picks, write_picks
from .schemas import PicksResponse

log = logging.getLogger("picks")

# Single-flight lock shared with `backend/catchup.py`: prevents concurrent
# `/api/picks` requests AND background startup catch-up from stacking
# overlapping full-universe scans or overwriting watchlist state out of order.
_GEN_LOCK = PIPELINE_RUN_LOCK
_LAST_GEN_MONO: float = 0.0
_LAST_GEN_DATE: str = ""
_MIN_REGEN_COOLDOWN_S: float = 600.0  # 10 min pre-16:00 reuse window


def _offline_bhavcopy_auto() -> bool:
    """True => wrap the run in an offline bhavcopy download/erase cycle.

    Gated on DATA_SOURCE=bhavcopy (the offline source) and not DEMO_MODE. Opt
    out with STOCKYA_BHAVCOPY_AUTO=0 to manage the OHLCV cache yourself.
    """
    if os.environ.get("DEMO_MODE", "0") == "1":
        return False
    if os.environ.get("DATA_SOURCE", "bhavcopy").lower() != "bhavcopy":
        return False
    v = os.environ.get("STOCKYA_BHAVCOPY_AUTO")
    if v is None:
        return True
    return v.strip().lower() not in ("0", "false", "no", "off", "")


def _refresh_nse_flow_best_effort() -> None:
    """Best-effort refresh of NSE Delivery % (MTO) + Bulk/Block Deals on manual refresh.

    Gracefully no-ops behind corporate firewalls or in DEMO_MODE so OHLCV scans
    never fail when NSE endpoints are unreachable.
    """
    if os.environ.get("DEMO_MODE", "0") == "1":
        return
    try:
        from backend.delivery import fetch_and_cache_delivery
        fetch_and_cache_delivery(days=5)
    except Exception:
        log.debug("NSE delivery refresh skipped/failed (continuing with cached/OHLCV)")
    try:
        from backend.block_deals import fetch_and_cache_nse_deals
        fetch_and_cache_nse_deals()
    except Exception:
        log.debug("NSE bulk/block deals refresh skipped/failed (continuing with cached/OHLCV)")


def _sync_cached_my_holdings(cached: dict, effective_day: str) -> dict:
    """Keep cached ``picks_<date>.json`` aligned with ``config/my_holdings.txt``
    without re-running the 350-stock universe.

    Fast-path (0 ms): when the cached rows already match the config list in
    order, returns ``cached`` untouched. Otherwise reuses already-evaluated rows
    for unchanged holdings, evaluates ONLY newly-added/missing holdings, drops
    removed holdings, and persists the updated list back to disk.
    """
    try:
        from backend.my_holdings import evaluate_single_holding, load_my_holdings
    except Exception:
        return cached

    desired = load_my_holdings()
    existing_raw = cached.get("my_holdings")
    if isinstance(existing_raw, list):
        existing_syms = [r.get("symbol") for r in existing_raw if isinstance(r, dict)]
        if existing_syms == desired:
            return cached
        by_sym = {
            r["symbol"]: r
            for r in existing_raw
            if isinstance(r, dict) and r.get("symbol")
        }
    else:
        by_sym = {}

    target_date = str(cached.get("date") or effective_day)
    synced_rows: list[dict] = []
    for sym in desired:
        if sym in by_sym:
            synced_rows.append(by_sym[sym])
        else:
            synced_rows.append(
                evaluate_single_holding(sym, target_date, picks_payload=cached)
            )

    updated = dict(cached)
    updated["my_holdings"] = synced_rows
    try:
        if updated.get("date"):
            write_picks(str(updated["date"]), updated)
    except Exception:
        log.debug("my_holdings cache sync write skipped", exc_info=True)
    return updated


def generate_picks(force: bool = False) -> PicksResponse:
    """Run the pipeline and persist results. Returns the validated DTO.

    Works on ANY day of the week (weekday or weekend): on Sat/Sun targets the
    most recent completed trading day (Friday) and replays all missed EOD
    sessions inside `accumulation_watchlist.py` so zero Watchlist or BUY
    transitions are ever lost.
    """
    global _LAST_GEN_MONO, _LAST_GEN_DATE
    raw_today = ist_today_iso()
    today = latest_completed_trading_day_iso(raw_today)
    with _GEN_LOCK:
        # If another request OR background startup catch-up JUST completed a
        # run for effective trading day while we waited on the lock, reuse its
        # persisted file instead of running a duplicate 350-stock scan.
        if not force:
            p_path = _picks_path(today)
            recently_written = (
                p_path.exists()
                and (time.time() - p_path.stat().st_mtime) < _MIN_REGEN_COOLDOWN_S
            )
            in_mem_fresh = (
                _LAST_GEN_DATE == today
                and (time.monotonic() - _LAST_GEN_MONO) < _MIN_REGEN_COOLDOWN_S
            )
            if in_mem_fresh or recently_written or (p_path.exists() and (should_serve_cache() or not classify_pre_pipeline(raw_today).is_trading_day)):
                fresh = read_picks(today)
                if fresh and int(fresh.get("schema_version") or 0) >= PICKS_SCHEMA_VERSION:
                    log.info("Reusing just-generated picks for %s (within %.0fs cooldown / post-lock hit)", today, _MIN_REGEN_COOLDOWN_S)
                    _LAST_GEN_DATE = today
                    _LAST_GEN_MONO = time.monotonic()
                    return PicksResponse(**_sync_cached_my_holdings(fresh, today))

        if force:
            _refresh_nse_flow_best_effort()
            if delete_picks(today):
                log.info("Refresh: deleted existing picks file for %s", today)
        from backend.run_logger import daily_run_log
        with daily_run_log(today, fresh=True) as log_path:
            log.info("Running orchestrator for %s (opened on %s; daily log -> %s)", today, raw_today, log_path)
            if _offline_bhavcopy_auto():
                from backend.bhavcopy_fetch import offline_session
                with offline_session(today):
                    response = run_universe(today_iso=today)
            else:
                response = run_universe(today_iso=today)
            if response.get("date") == today:
                write_picks(today, response)
                _LAST_GEN_DATE = today
                _LAST_GEN_MONO = time.monotonic()
            else:
                log.info(
                    "Non-trading day: preserving previous picks file (%s); "
                    "not writing under %s.",
                    response.get("date"), today,
                )
        return PicksResponse(**response)


def get_or_generate_picks() -> PicksResponse:
    """Read cached picks for latest completed trading day, or generate on demand.

    Any-day policy:
      * Weekends (Sat/Sun) target Friday's completed EOD file; if missing (e.g.
        server was off on Friday), generate it on demand (replaying missed days).
      * Weekdays before 16:00 IST regenerate on load; 16:00 IST onward freeze.
      * Manual refresh (POST /api/picks/refresh) always forces a fresh scan +
        missed-session EOD replay via `generate_picks(force=True)`.
    """
    raw_today = ist_today_iso()
    effective_day = latest_completed_trading_day_iso(raw_today)
    cached = read_picks(effective_day)
    cache_valid = bool(
        cached and int(cached.get("schema_version") or 0) >= PICKS_SCHEMA_VERSION
    )
    pre = classify_pre_pipeline(raw_today)
    if not pre.is_trading_day:
        if cache_valid:
            return PicksResponse(**_sync_cached_my_holdings(cached, effective_day))
        # Weekend and Friday's picks file doesn't exist yet -> run once for Friday!
        log.info(
            "Weekend (%s %s) with no cached picks for %s — running catch-up scan.",
            pre.weekday, raw_today, effective_day,
        )
        return generate_picks(force=False)

    if cache_valid and should_serve_cache():
        return PicksResponse(**_sync_cached_my_holdings(cached, effective_day))

    return generate_picks()
