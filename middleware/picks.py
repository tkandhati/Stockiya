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
import threading
import time

from backend.day_freshness import should_serve_cache
from backend.orchestrator import run_universe
from backend.stages.render import PICKS_SCHEMA_VERSION
from backend.trading_day import (
    classify_pre_pipeline,
    load_previous_picks,
)

from .picks_cache import delete_picks, ist_today_iso, read_picks, write_picks
from .schemas import PicksResponse

log = logging.getLogger("picks")

# Single-flight lock: prevents concurrent /api/picks requests (e.g., page
# reloads or React Query retries before 16:00 IST) from stacking overlapping
# full-universe scans on top of each other.
_GEN_LOCK = threading.Lock()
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


def generate_picks(force: bool = False) -> PicksResponse:
    """Run the pipeline and persist results. Returns the validated DTO.

    Serialized via ``_GEN_LOCK`` so overlapping HTTP requests share one run
    instead of stacking duplicate 350-stock scans.
    """
    global _LAST_GEN_MONO, _LAST_GEN_DATE
    today = ist_today_iso()
    with _GEN_LOCK:
        # If another request JUST completed a run for today while we waited on
        # the lock, reuse its persisted file instead of re-running immediately.
        if not force and _LAST_GEN_DATE == today and (time.monotonic() - _LAST_GEN_MONO) < _MIN_REGEN_COOLDOWN_S:
            fresh = read_picks(today)
            if fresh and int(fresh.get("schema_version") or 0) >= PICKS_SCHEMA_VERSION:
                log.info("Reusing just-generated picks for %s (within %.0fs cooldown)", today, _MIN_REGEN_COOLDOWN_S)
                return PicksResponse(**fresh)

        if force and delete_picks(today):
            log.info("Refresh: deleted existing picks file for %s", today)
        from backend.run_logger import daily_run_log
        with daily_run_log(today, fresh=True) as log_path:
            log.info("Running orchestrator for %s (daily log -> %s)", today, log_path)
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
                    "not writing under today's key (%s).",
                    response.get("date"), today,
                )
        return PicksResponse(**response)


def get_or_generate_picks() -> PicksResponse:
    """Read the cached picks for today, or run the pipeline if missing/stale.

    Freshness policy (backend/day_freshness.py):
      * Before 16:00 IST — always regenerate on load so intraday data shows.
      * 16:00 IST onward — if the day's file exists it is FROZEN and served
        as-is (no recompute).
      * No data for the day (holiday) — fall through to the previous working
        day's file (below), never fabricating a snapshot.
      * Manual refresh (POST /api/picks/refresh) bypasses this entirely via
        generate_picks(force=True) — a full delete & recreate.
    """
    today = ist_today_iso()
    cached = read_picks(today)
    cache_valid = bool(
        cached and int(cached.get("schema_version") or 0) >= PICKS_SCHEMA_VERSION
    )
    if cache_valid and should_serve_cache():
        return PicksResponse(**cached)

    pre = classify_pre_pipeline(today)
    if not pre.is_trading_day:
        prev = load_previous_picks(today)
        if prev is not None:
            log.info(
                "Non-trading day (%s %s) — serving previous picks from %s.",
                pre.weekday, today, prev.get("date"),
            )
            return PicksResponse(**prev)
        log.info(
            "Non-trading day (%s %s) with no prior picks; running pipeline "
            "to render an empty response.", pre.weekday, today,
        )

    return generate_picks()
