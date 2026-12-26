"""Startup self-healing — detect missing artifacts and trigger backfill.

When the middleware boots (or you run `python -m backend.catchup` manually),
this module checks:

  1. `data/picks_<TODAY>.json` missing  → run the nightly orchestrator.
  2. Open picks have no weekly close for the most recent Friday → run weekly.

Run manually:
    python -m backend.catchup
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

load_dotenv(_PROJECT_ROOT / "backend" / ".env")

IST = ZoneInfo("Asia/Kolkata")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] catchup: %(message)s",
)
log = logging.getLogger("catchup")

_DATA_DIR = _PROJECT_ROOT / "data"
_PORTFOLIO_CSV = _DATA_DIR / "portfolio.csv"
_WEEKLY_CSV = _DATA_DIR / "portfolio_weekly.csv"


def _ist_today() -> date:
    return datetime.now(IST).date()


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5


def most_recent_friday(today: Optional[date] = None) -> date:
    today = today or _ist_today()
    while today.weekday() != 4:
        today -= timedelta(days=1)
    return today


def needs_nightly() -> bool:
    """True if the latest completed trading day's picks file is missing (works on weekends too)."""
    from backend.trading_day import latest_completed_trading_day_iso
    eff = latest_completed_trading_day_iso(_ist_today().isoformat())
    today_file = _DATA_DIR / f"picks_{eff}.json"
    return not today_file.exists()


def _file_schema_version(path: Path) -> int:
    """Read just the top-level schema_version from a picks JSON file.
    Returns 0 for legacy files that pre-date the field."""
    try:
        with path.open("r", encoding="utf-8") as f:
            doc = json.load(f)
        return int(doc.get("schema_version") or 0)
    except Exception:
        return 0


def _default_catchup_max_days() -> int:
    """Cap startup backfill days (default 1 = latest completed trading day only).

    Both `accumulation_watchlist.py` (up to 15 missed sessions) and
    `weekly_accumulation.py` (up to 12 missed weeks) already replay missed EOD
    bars causally in-memory inside ONE scan — running multi-day startup loops
    is redundant and slows first load. Override via STOCKYA_CATCHUP_MAX_DAYS.
    """
    import os as _os
    try:
        return max(1, int(float(_os.environ.get("STOCKYA_CATCHUP_MAX_DAYS", "1"))))
    except (TypeError, ValueError):
        return 1


def list_missing_trading_days(today: Optional[date] = None, max_lookback: Optional[int] = None) -> list[date]:
    """All trading days between the last picks file on disk and `today`
    that have no corresponding `picks_<date>.json` — OR whose file is from a
    superseded schema version (forces regeneration after code upgrades).

    `max_lookback` caps how far back we'll backfill (default from
    ``STOCKYA_CATCHUP_MAX_DAYS``, 1 = today only so startup is fast).
    """
    if max_lookback is None:
        max_lookback = _default_catchup_max_days()
    from backend.stages.render import PICKS_SCHEMA_VERSION
    from backend.trading_day import latest_completed_trading_day_iso

    today = today or _ist_today()
    eff_today = date.fromisoformat(latest_completed_trading_day_iso(today.isoformat()))
    files = sorted(_DATA_DIR.glob("picks_*.json"))

    # Find the most recent picks file date that ALSO matches current schema
    last_date: Optional[date] = None
    for f in reversed(files):
        try:
            d = date.fromisoformat(f.stem.replace("picks_", ""))
        except ValueError:
            continue
        if _file_schema_version(f) < PICKS_SCHEMA_VERSION:
            # Stale-schema files don't count as "current" — they need re-running.
            continue
        last_date = d
        break

    if last_date is None:
        return [eff_today]

    missing: list[date] = []
    cur = last_date + timedelta(days=1)
    while cur <= eff_today:
        if is_trading_day(cur):
            missing.append(cur)
        cur += timedelta(days=1)

    # Also re-run effective trading day's file if it exists but is stale-schema
    todays_file = _DATA_DIR / f"picks_{eff_today.isoformat()}.json"
    if (
        todays_file.exists()
        and _file_schema_version(todays_file) < PICKS_SCHEMA_VERSION
        and eff_today not in missing
    ):
        log.info(
            "Catchup: picks_%s.json is schema-v%d, current is v%d -- forcing re-run",
            eff_today.isoformat(),
            _file_schema_version(todays_file),
            PICKS_SCHEMA_VERSION,
        )
        missing.append(eff_today)

    if len(missing) > max_lookback:
        missing = missing[-max_lookback:]
        log.warning(
            "Catchup: capping backfill at the most recent %d trading days "
            "(full gap was %d days)", max_lookback, len(missing),
        )
    return missing


def needs_weekly_update() -> bool:
    """True if there are open picks AND the most recent Friday hasn't been
    recorded in portfolio_weekly.csv yet."""
    if not _PORTFOLIO_CSV.exists():
        return False
    import csv
    open_pick_ids: set[str] = set()
    with _PORTFOLIO_CSV.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("status") == "open":
                open_pick_ids.add(row["pick_id"])
    if not open_pick_ids:
        return False

    last_friday = most_recent_friday()
    today = _ist_today()
    if today == last_friday and datetime.now(IST).hour < 16:
        last_friday -= timedelta(days=7)

    if not _WEEKLY_CSV.exists():
        return True

    last_friday_iso = last_friday.isoformat()
    seen: set[str] = set()
    with _WEEKLY_CSV.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("week_ending") == last_friday_iso:
                seen.add(row["pick_id"])
    return bool(open_pick_ids - seen)


def _run_nightly() -> dict:
    log.info("Running nightly orchestrator (today)...")
    from backend.nightly import run_nightly
    return run_nightly()


def _run_nightly_for(d: date) -> dict:
    """Run the orchestrator for a specific date (backfill or today).

    Serialized via `PIPELINE_RUN_LOCK` so startup catch-up never overlaps with
    a browser `/api/picks` request (avoids duplicate 350-stock scans and
    out-of-order writes to `accumulation_watchlist.json`). If the target date's
    picks file already landed while waiting on the lock, reuses it cleanly.
    """
    import os as _os
    from backend.orchestrator import PIPELINE_RUN_LOCK, run_universe
    from backend.run_logger import daily_run_log
    from backend.stages.render import PICKS_SCHEMA_VERSION

    target_iso = d.isoformat()
    target_file = _DATA_DIR / f"picks_{target_iso}.json"

    with PIPELINE_RUN_LOCK:
        if target_file.exists() and _file_schema_version(target_file) >= PICKS_SCHEMA_VERSION:
            log.info(
                "Catchup: picks_%s.json already generated while waiting on lock — skipping duplicate run.",
                target_iso,
            )
            try:
                return json.loads(target_file.read_text(encoding="utf-8"))
            except Exception:
                pass

        log.info("Backfilling pipeline for %s...", target_iso)
        use_bhavcopy = (
            _os.environ.get("DEMO_MODE", "0") != "1"
            and _os.environ.get("DATA_SOURCE", "bhavcopy").lower() == "bhavcopy"
            and _os.environ.get("STOCKYA_BHAVCOPY_AUTO", "1").strip().lower() not in ("0", "false", "no", "off", "")
        )
        with daily_run_log(target_iso, fresh=True):
            if use_bhavcopy:
                from backend.bhavcopy_fetch import offline_session
                with offline_session(target_iso):
                    return run_universe(today_iso=target_iso)
            return run_universe(today_iso=target_iso)


def _run_weekly() -> dict:
    log.info("Running weekly close orchestrator...")
    from backend.weekly import run_weekly
    return run_weekly()


def run_catchup() -> dict:
    """Top-level self-healing. Returns a summary dict of what was done.

    Emits structured INFO logs so the middleware terminal tells a clear
    story while the user is opening the app (the user can read along and
    see exactly what's being loaded and why).

    Persists the outcome to `data/.last_run.json` so the data-health probe
    can surface failures in the UI instead of leaving them buried in logs.
    """
    started = datetime.now(IST).isoformat(timespec="seconds")
    summary: dict = {"started_at": started}
    errors: list[str] = []

    log.info("#" * 76)
    log.info("#   STOCKYA STARTUP — data refresh")
    log.info("#" * 76)

    # ---- Step 1/3: NSE deal refresh ----
    import os as _os
    log.info("[Step 1/3] NSE block + bulk deal refresh")
    if _os.environ.get("DEMO_MODE", "0") != "1":
        try:
            from backend.block_deals import fetch_and_cache_nse_deals
            block_path, bulk_path = fetch_and_cache_nse_deals()
            block_sz = block_path.stat().st_size if block_path.exists() else 0
            bulk_sz = bulk_path.stat().st_size if bulk_path.exists() else 0
            log.info("[Step 1/3]   OK -- block.csv (%d bytes), bulk.csv (%d bytes)",
                     block_sz, bulk_sz)
            summary["nse_deals"] = "ok"
        except Exception as e:
            log.exception("[Step 1/3]   FAILED (continuing with cached data if present)")
            summary["nse_deals_error"] = str(e)
            errors.append(f"nse_deals: {e}")
    else:
        log.info("[Step 1/3]   skipped (DEMO_MODE=1)")
        summary["nse_deals"] = "skipped (DEMO_MODE)"

    # ---- Step 1/3 (cont.): NSE delivery (MTO) refresh ----
    # Mirrors the block/bulk refresh above so delivery % is fetched the SAME way
    # on startup (previously it ran only in nightly.py — that asymmetry is why
    # data/delivery/ stayed empty on start.bat launches). Behind a firewall this
    # quietly no-ops; run where NSE is reachable and copy data/delivery/ across
    # (same workflow as OHLCV/deals).
    log.info("[Step 1/3] NSE delivery (MTO) refresh")
    if _os.environ.get("DEMO_MODE", "0") != "1":
        try:
            from backend.delivery import fetch_and_cache_delivery, delivery_corpus_status
            fetched = fetch_and_cache_delivery()
            st = delivery_corpus_status()
            if st.get("available"):
                log.info(
                    "[Step 1/3]   OK -- delivery %d day(s) on disk (latest %s, "
                    "%d symbols); %d new file(s) this run.",
                    st["days"], st["latest_date"], st["symbols_latest"], len(fetched),
                )
                summary["nse_delivery"] = "ok"
            else:
                log.warning(
                    "[Step 1/3]   delivery: NO files on disk (data/delivery/ is "
                    "empty). Fetch where NSE is reachable "
                    "(python -m backend.delivery) and copy data/delivery/ across."
                )
                summary["nse_delivery"] = "empty"
        except Exception as e:
            log.exception("[Step 1/3]   delivery FAILED (continuing with cached data if present)")
            summary["nse_delivery_error"] = str(e)
            errors.append(f"nse_delivery: {e}")
    else:
        log.info("[Step 1/3]   delivery skipped (DEMO_MODE=1)")
        summary["nse_delivery"] = "skipped (DEMO_MODE)"

    # ---- Step 2/3: Backfill missing trading days ----
    log.info("[Step 2/3] Backfill missing trading days")
    missing_days = list_missing_trading_days()
    if missing_days:
        log.info("[Step 2/3]   %d day(s) to fill: %s",
                 len(missing_days),
                 ", ".join(d.isoformat() for d in missing_days))
        summary["missing_days"] = [d.isoformat() for d in missing_days]
        nightly_results: dict[str, dict] = {}
        for i, d in enumerate(missing_days, start=1):
            log.info("[Step 2/3]   (%d/%d) running pipeline for %s ...",
                     i, len(missing_days), d.isoformat())
            try:
                resp = _run_nightly_for(d)
                n_picks = len(resp.get("picks", []))
                regime_ok = resp.get("regime", {}).get("passed")
                nightly_results[d.isoformat()] = {
                    "picks": n_picks,
                    "regime_passed": regime_ok,
                }
                log.info("[Step 2/3]   (%d/%d) %s -> %d pick(s), regime=%s",
                         i, len(missing_days), d.isoformat(), n_picks,
                         "ON" if regime_ok else "CAUTION")
            except Exception as e:
                log.exception("[Step 2/3]   (%d/%d) backfill for %s failed",
                              i, len(missing_days), d.isoformat())
                nightly_results[d.isoformat()] = {"error": str(e)}
                errors.append(f"nightly {d.isoformat()}: {e}")
        summary["nightly"] = nightly_results
    else:
        log.info("[Step 2/3]   no missing days; picks file is current")
        summary["nightly"] = "skipped (current)"

    # ---- Step 3/3: Weekly close updater ----
    log.info("[Step 3/3] Weekly close updater (open positions)")
    if needs_weekly_update():
        log.info("[Step 3/3]   stale -- running weekly close updater")
        try:
            wk_summary = _run_weekly()
            summary["weekly"] = wk_summary
            log.info("[Step 3/3]   OK -- %s", wk_summary)
        except Exception as e:
            log.exception("[Step 3/3]   FAILED")
            summary["weekly_error"] = str(e)
            errors.append(f"weekly: {e}")
    else:
        log.info("[Step 3/3]   current; no update needed")
        summary["weekly"] = "skipped (current)"

    finished = datetime.now(IST).isoformat(timespec="seconds")
    summary["finished_at"] = finished

    log.info("#" * 76)
    if errors:
        log.info("#   STARTUP COMPLETE -- with %d warning(s)", len(errors))
        for e in errors:
            log.info("#     - %s", e)
    else:
        log.info("#   STARTUP COMPLETE -- all systems go")
    log.info("#   For per-gate detail:  python -m backend.trace_audit")
    log.info("#" * 76)

    # Surface to /api/health/data — replaces previous silent-swallow behavior.
    try:
        from backend.data_health import record_run
        record_run(
            kind="catchup",
            ok=not errors,
            error="; ".join(errors),
            started_at=started,
            finished_at=finished,
        )
    except Exception:
        log.exception("data_health.record_run failed (non-fatal)")

    return summary


if __name__ == "__main__":
    run_catchup()
