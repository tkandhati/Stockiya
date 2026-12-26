"""Universe-level orchestrator — the one entry point for "run the picker."

Gates-based flow (PRINCIPLES Section 2):

    Phase 0  [RG]  Market regime read (one shot, NIFTY 100 index proxy).
                   OFF -> WARNING only; the run continues normally (owner ask
                   2026-08-31). Opt-in STOCKYA_REGIME_HALT=1 suppresses buys.
    Phase 1  per-ticker pipeline (parallel) over the scan universe.
    Phase 2  [RK]  Confirmation-strength ranking; select top N.
    Phase 3  [PS] + [H]  Build pick payloads for the selected.
    Phase 4  [R]   Render to disk + append final trace rows.
    Phase 5  Portfolio ledger update.

Called by:
  - `backend/nightly.py`              — cron entry, runs after market close
  - `middleware/picks.py`             — on-demand from the API
"""

from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from collections import defaultdict

from .pipeline import (
    COMPOSITE_TAU,
    COMPOSITE_WEIGHTS,
    PipelineResult,
    append_final_trace,
    hard_gates_passed,
    run_pipeline,
)
from .stages import PER_TICKER_CHAIN
from .stages.hypothesis import build_pick_payload
from .stages.rank import rank_lead_fallback, rank_survivors
from .stages.regime import check_regime
from .stages.render import render_picks_response, write_picks_file
from .picks_reconcile import (
    reconcile_picks_against_portfolio,
    split_visible_from_suppressed,
)
from .picks_diff import attach_change_diffs, attach_pick_history
from .horizon import estimated_horizon_days
from .trading_day import (
    classify_post_ingest,
    classify_pre_pipeline,
    load_previous_picks,
    log_no_fire,
)
from .universe import VOLUME_UNIVERSE, VOLUME_UNIVERSE_SET

# Stages in canonical order — used for the per-gate breakdown log.
_GATE_ORDER = ["U", "I", "HR", "ACS", "AC", "LTV", "LT", "CS", "VD", "BR"]
_GATE_LABEL = {
    "U": "Universe", "I": "Ingest", "HR": "Hard rejects",
    "LTV": "LT-distribution veto",
    "ACS": "Accum-Screen", "AC": "Accumulation",
    "LT": "Long-term flow", "CS": "Consolidation",
    "VD": "Volume/Divergence", "BR": "Breakout",
}

# Strategy grouping for the "Closest to Firing" empty-state panel.
# Each tab shows tickers ranked by the sum of that strategy's weighted margins.
_ACCUM_STAGES: tuple[str, ...] = ("ACS", "AC")
_BREAKOUT_STAGES: tuple[str, ...] = ("LT", "CS", "VD", "BR")


def _weighted_margin(r: PipelineResult, stage_ids: tuple[str, ...]) -> float:
    """Σ wᵢ · mᵢ  over a subset of stages (a strategy). 0 for non-passing stages.

    Used to rank tickers within a strategy tab (accumulation vs breakout).
    """
    total = 0.0
    for sid in stage_ids:
        w = COMPOSITE_WEIGHTS.get(sid, 0.0)
        if w == 0.0:
            continue
        sr = r.stage_results.get(sid)
        if sr is None or not sr.passed:
            continue
        total += w * float(sr.score or 0.0)
    return total


def _pulled_down_by(r: PipelineResult) -> dict:
    """The one stage that, if it fully fired, would move S the most.

    Formally: argmax over scored stages of  wᵢ · (1 − mᵢ)  where mᵢ = 0 for
    non-passing stages. Returns {stage_id, label, current_margin, weight,
    reason}. This is the "one thing to fix" hint the trader uses to decide
    whether the ticker is close enough to watch tomorrow.
    """
    best_sid = None
    best_deficit = -1.0
    for sid, w in COMPOSITE_WEIGHTS.items():
        if w == 0.0 or sid in {"U", "I", "HR"}:
            continue
        sr = r.stage_results.get(sid)
        margin = float(sr.score or 0.0) if (sr is not None and sr.passed) else 0.0
        deficit = w * (1.0 - margin)
        if deficit > best_deficit:
            best_deficit = deficit
            best_sid = sid
    if best_sid is None:
        return {"stage_id": None, "label": "", "current_margin": 0.0,
                "weight": 0.0, "reason": ""}
    sr = r.stage_results.get(best_sid)
    return {
        "stage_id": best_sid,
        "label": _GATE_LABEL.get(best_sid, best_sid),
        "current_margin": round(float(sr.score or 0.0) if sr and sr.passed else 0.0, 4),
        "weight": round(float(COMPOSITE_WEIGHTS.get(best_sid, 0.0)), 4),
        "reason": (sr.reason or "") if sr is not None else "no result",
    }


def _closest_row(
    r: PipelineResult, tau: float, market_pcts: Optional[list] = None
) -> dict:
    """One compact row for the closest-to-firing panel.

    Enriched (2026-07-27) with the SCORING-NEUTRAL institutional-flow strength
    for this dropped candidate: `flow_interest` shows how strong bulk-deal +
    delivery accumulation is (and how it ranks vs the normal), while
    `pulled_down_by` already says which gate dropped it — together answering
    'what strength does it carry and why was it dropped'.
    """
    # Fetch the delivery advisory ONCE and reuse it for flow (avoids a 2nd read),
    # and attach it so the closest-to-firing panel can show the same delivery
    # ladder (today / week / 15 / 30) the pick cards show.
    try:
        from .delivery import delivery_advisory
        adv = delivery_advisory(r.symbol)
    except Exception:
        adv = None
    try:
        from .flow_interest import flow_interest
        fi = flow_interest(r.symbol, delivery=adv, market_pcts=market_pcts)
    except Exception:
        fi = None
    return {
        "symbol": r.symbol,
        "company": (r.snapshot or {}).get("company") or r.symbol,
        "composite_score": round(float(r.composite_score or 0.0), 4),
        "gap_to_tau": round(float(tau - (r.composite_score or 0.0)), 4),
        "pulled_down_by": _pulled_down_by(r),
        "flow_interest": fi,
        "delivery": adv,
    }


def _collect_closest_to_firing(
    results: list[PipelineResult],
    tau: float,
    n_per_tab: int = 5,
) -> dict:
    """Top-N tickers that DID NOT fire, grouped by strategy leader.

    Three tabs, each independently ranked; a ticker may appear in more than
    one tab if strong in both strategies.

      - accumulation: rank by Σ wᵢ · mᵢ over {ACS, AC}
      - breakout:     rank by Σ wᵢ · mᵢ over {LT, CS, VD, BR}
      - overall:      rank by composite S

    Only tickers that (a) passed hard gates AND (b) failed the S ≥ τ cut are
    eligible. Every row has the same 4-field shape — trader-UI rule: minimal
    columns, every one earns its place.
    """
    eligible = [
        r for r in results
        if hard_gates_passed(r.stage_results) and not r.selected
        and (r.composite_score or 0.0) < tau
    ]
    if not eligible:
        return {"accumulation": [], "breakout": [], "overall": []}

    acc_ranked = sorted(
        eligible, key=lambda r: -_weighted_margin(r, _ACCUM_STAGES)
    )
    br_ranked = sorted(
        eligible, key=lambda r: -_weighted_margin(r, _BREAKOUT_STAGES)
    )
    all_ranked = sorted(
        eligible, key=lambda r: -(r.composite_score or 0.0)
    )

    # Market delivery cross-section loaded ONCE for the 'strength vs normal'
    # percentile on every flow-enriched row below.
    try:
        from .delivery import latest_market_pcts
        market_pcts = latest_market_pcts()
    except Exception:
        market_pcts = []

    return {
        "accumulation": [_closest_row(r, tau, market_pcts) for r in acc_ranked[:n_per_tab]
                         if _weighted_margin(r, _ACCUM_STAGES) > 0],
        "breakout":     [_closest_row(r, tau, market_pcts) for r in br_ranked[:n_per_tab]
                         if _weighted_margin(r, _BREAKOUT_STAGES) > 0],
        "overall":      [_closest_row(r, tau, market_pcts) for r in all_ranked[:n_per_tab]
                         if (r.composite_score or 0.0) > 0],
    }


def _log_gate_breakdown(results: list[PipelineResult]) -> None:
    """Print the live story: how many tickers cleared each gate, with the
    top failure reason. The middleware terminal shows this in real time so
    the user can confirm the chain is doing real work, not silently failing.
    """
    evaluated: dict[str, int] = defaultdict(int)
    passed: dict[str, int] = defaultdict(int)
    fail_reasons: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for r in results:
        for sid, sr in r.stage_results.items():
            if sid not in _GATE_ORDER:
                continue
            evaluated[sid] += 1
            if sr.passed:
                passed[sid] += 1
            else:
                key = (sr.reason or "").split(";")[0].strip()[:50] or "(no reason)"
                fail_reasons[sid][key] += 1

    log.info("  Per-gate breakdown:")
    log.info("    Gate                eval  pass  fail   top failure reason")
    log.info("    ------------------  ----  ----  ----   -------------------------------")
    for sid in _GATE_ORDER:
        if evaluated[sid] == 0:
            log.info("    %-18s  %4d  %4d  %4d   (not reached)",
                     _GATE_LABEL[sid], 0, 0, 0)
            continue
        f = evaluated[sid] - passed[sid]
        top = sorted(fail_reasons[sid].items(), key=lambda x: -x[1])
        top_txt = f"{top[0][1]}x {top[0][0][:30]}" if top else ""
        log.info(
            "    %-18s  %4d  %4d  %4d   %s",
            _GATE_LABEL[sid], evaluated[sid], passed[sid], f, top_txt,
        )

IST = ZoneInfo("Asia/Kolkata")
log = logging.getLogger("orchestrator")

# Single-flight lock shared by `middleware/picks.py` and `backend/catchup.py`
# so startup catch-up and browser `/api/picks` never stack two concurrent
# 350-stock scans or overwrite stateful watchlist/weekly JSON out of order.
PIPELINE_RUN_LOCK = threading.Lock()

# Raised 3 -> 5 on 2026-08-03 so the extra genuine pre-breakout bases that the
# BR-relief reweight now lifts over tau (see pipeline.TRIGGER_BR_SHRINK_FRAC)
# actually surface. A cap, not a floor: thin days still show fewer.
DEFAULT_TOP_N = 5
DEFAULT_ACCOUNT_VALUE = float(os.environ.get("STOCKYA_ACCOUNT_VALUE", "100000"))


def _default_workers() -> int:
    """Thread-pool width for the per-ticker fan-out.

    Live Yahoo runs get a DELIBERATELY SMALL pool (default 2): fewer concurrent
    dispatches is the single biggest 429 defence, and the owner explicitly
    accepts a slower run in exchange for actually analysing every stock. Bhavcopy
    and demo read local files, so they keep the fast default (10). Override with
    STOCKYA_MAX_WORKERS.
    """
    env = os.environ.get("STOCKYA_MAX_WORKERS")
    if env:
        try:
            return max(1, int(float(env)))
        except (TypeError, ValueError):
            pass
    demo = os.environ.get("DEMO_MODE", "0") == "1"
    src = os.environ.get("DATA_SOURCE", "bhavcopy").lower()
    if src == "yahoo" and not demo:
        return 2
    return 10


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _ingest_dropped(res: Optional[PipelineResult]) -> bool:
    """True only when a symbol never got usable OHLCV — a recoverable FETCH drop.

    A stock that PASSED [I] Ingest but was later rejected by a gate was genuinely
    analysed and must NOT be re-swept. A stock that failed [I] for a data VERDICT
    a retry can't change (too few bars, no price) is also skipped — re-fetching
    won't add history. Only the "no frame at all" case (empty fetch / fetch
    exception, i.e. ``has_ohlcv is False``) or a total absence of a result
    (pipeline crashed before producing one) is a rate-limit casualty worth
    re-attempting.
    """
    if res is None:
        return True  # no result at all -> crashed before/at ingest
    st = (getattr(res, "stage_results", None) or {}).get("I")
    if st is None:
        return True
    if st.passed:
        return False
    feats = getattr(st, "features", None) or {}
    return feats.get("has_ohlcv") is False


def _resweep_dropped_fetches(
    results: list[PipelineResult],
    today_iso: str,
) -> list[PipelineResult]:
    """Give Yahoo rate-limit casualties a second (bounded) chance — completeness.

    Under sustained Yahoo 429s a symbol can exhaust its in-call retries and come
    back as an empty frame, which is memoized empty for the rest of the run and
    dropped at [I] Ingest — the "it isn't reading all the stocks" symptom. This
    runs AFTER the main fan-out and re-fetches ONLY those dropped symbols:
      * a cooldown sleep first, so Yahoo's per-IP rolling window actually drains
        (the single most effective recovery lever — you can't out-retry a window
        you keep refilling);
      * a WIDER dispatch interval for the duration (yf_session reads the env per
        call), on top of the adaptive penalty the first pass already learned;
      * SINGLE-THREADED, so the stubborn tail trickles instead of bursting;
      * up to N passes, stopping early the moment a pass recovers nothing (Yahoo
        isn't budging — no point hammering a dead IP window).
    Symbols that already succeeded are never touched, so the happy path keeps its
    speed. Fully reversible: STOCKYA_YF_RESWEEP=0 disables it (byte-identical to
    the old single-pass behaviour). Tunables: STOCKYA_YF_RESWEEP_MAX_PASSES (2),
    STOCKYA_YF_RESWEEP_COOLDOWN (30s), STOCKYA_YF_RESWEEP_MIN_INTERVAL (4.0s).
    """
    if os.environ.get("STOCKYA_YF_RESWEEP", "1") == "0":
        return results
    try:
        max_passes = max(0, int(_env_float("STOCKYA_YF_RESWEEP_MAX_PASSES", 2)))
    except (TypeError, ValueError):
        max_passes = 2
    if max_passes == 0:
        return results

    by_sym: dict[str, PipelineResult] = {r.symbol: r for r in results}
    dropped = [
        sym for sym in VOLUME_UNIVERSE
        if _ingest_dropped(by_sym.get(sym))
    ]
    if not dropped:
        log.info("  [Phase 1.5] Re-sweep: 0 dropped symbols — universe fully read.")
        return results

    try:
        from . import yahoo
    except Exception:
        return results

    cooldown = max(0.0, _env_float("STOCKYA_YF_RESWEEP_COOLDOWN", 30.0))
    sweep_interval = max(0.0, _env_float("STOCKYA_YF_RESWEEP_MIN_INTERVAL", 4.0))
    prev_interval = os.environ.get("STOCKYA_YF_MIN_INTERVAL")
    try:
        widened = max(_env_float("STOCKYA_YF_MIN_INTERVAL", 2.0), sweep_interval)
        os.environ["STOCKYA_YF_MIN_INTERVAL"] = str(widened)
        for pass_no in range(1, max_passes + 1):
            if not dropped:
                break
            log.info(
                "  [Phase 1.5] Re-sweep pass %d/%d — %d dropped symbol(s); "
                "cooldown %.0fs, interval %.1fs, 1 worker ...",
                pass_no, max_passes, len(dropped), cooldown, widened,
            )
            if cooldown > 0:
                time.sleep(cooldown)
            yahoo.forget(dropped)  # so the memoized empties don't shadow the retry
            recovered = 0
            still: list[str] = []
            for sym in dropped:
                try:
                    res = run_pipeline(sym, PER_TICKER_CHAIN, today_iso)
                except Exception:
                    log.exception("re-sweep pipeline crashed for %s", sym)
                    still.append(sym)
                    continue
                by_sym[sym] = res
                if _ingest_dropped(res):
                    still.append(sym)
                else:
                    recovered += 1
            log.info(
                "  [Phase 1.5] Pass %d: recovered %d/%d, %d still dropped.",
                pass_no, recovered, len(dropped), len(still),
            )
            if recovered == 0:
                log.info("  [Phase 1.5] No recovery this pass — stopping re-sweep.")
                break
            dropped = still
    finally:
        if prev_interval is None:
            os.environ.pop("STOCKYA_YF_MIN_INTERVAL", None)
        else:
            os.environ["STOCKYA_YF_MIN_INTERVAL"] = prev_interval

    return list(by_sym.values())


def _regime_halt_enabled() -> bool:
    """Whether a regime-OFF day should still HARD-halt buys.

    Owner ask (2026-08-31): "Regime halted to be removed — pick the stocks it
    can, warning only, function normally." So regime-off is now a WARNING by
    default: the picker runs the full chain and selects as usual, and the regime
    banner just shows a caution. The old master switch (suppress every BUY when
    the index closes below its 50d MA — former PRINCIPLES §7) is OFF by default
    and only restored by setting STOCKYA_REGIME_HALT=1, for anyone who wants the
    strict behaviour back without a code change.
    """
    return os.environ.get("STOCKYA_REGIME_HALT", "0") == "1"


def _distribution_tier_guard_enabled() -> bool:
    """Whether an honest distribution warning demotes a CONFIRMED pick to watch.

    Owner ask (2026-09-07): the picker mostly surfaces coils inside consolidation,
    and the trap is a base that is quietly *distributing* rather than accumulating.
    The system already computes that honest warning (backend/smart_money.py) but
    quarantines it in the monitoring layer. This guard promotes the SAME warning
    to the one place it changes what the user sees: a `selection_tier == confirmed`
    pick carrying a distribution warning is held to `lead_watch` — it stays fully
    visible and ranked (never blank), the UI just never badges it "enter today".

    On by default; STOCKYA_DISTRIBUTION_TIER_GUARD=0 fully restores the prior
    behaviour (warning stays monitoring-only, tier untouched). Nothing here changes
    the composite score, the rank order, sizing, or exits — only the confidence
    LABEL, and only ever downward (confirmed -> lead_watch, never the reverse).
    """
    return os.environ.get("STOCKYA_DISTRIBUTION_TIER_GUARD", "1") != "0"


def _moneyflow_distribution_enabled() -> bool:
    """Whether the Chaikin money-flow read (CMF / A/D-line) participates in the
    distribution machinery for a SELECTED pick.

    The picks spine is OBV-based; OBV can rise on range-bound high-volume days
    whose CLOSES are weak, so a base can read "accumulation" on OBV while CMF /
    the A/D-line say the closes are being sold (the exact "OBV says accumulate,
    CMF says distribute" contradiction). The ranker already computes CMF and the
    A/D slope on each survivor's frame (`stages/rank.py`) but discarded them; this
    switch lets that read (a) surface as a contradiction on the pick — which also
    strips the pre-breakout badge via `pre_breakout_tag` self-veto — and (b) feed
    the distribution tier guard, so a confirmed coil that is distributing at the
    close is held to `lead_watch`.

    On by default; STOCKYA_MONEYFLOW_DISTRIBUTION=0 fully restores the prior
    behaviour (money flow stays display-only). Label-only, downward-only, and it
    never touches the composite score, rank order, sizing, or exits — same firewall
    as the distribution tier guard it extends. Thresholds live in
    backend/smart_money.py (CMF_DISTRIBUTION_MAX, AD_SLOPE_DISTRIBUTION_MAX).
    """
    return os.environ.get("STOCKYA_MONEYFLOW_DISTRIBUTION", "1") != "0"


def _pick_distribution_warning(res: PipelineResult, delivery) -> dict:
    """Consult the shared VPA distribution warning for a SELECTED pick.

    Assembles only the warning's inputs from the pick's own stage features
    (VD: OBV-flow inflection; DV: 15-session distribution-day count) plus the
    delivery advisory just attached in Phase 3, then defers to the single source
    of truth `smart_money.distribution_warning`. Fail-open: any missing stage or
    feature simply omits that trigger. (OBV-90d<0 is already an [LTV] hard gate,
    so it can't reach here — the load-bearing triggers are the distribution-day
    cluster, OBV hemorrhaging, and weak/churn delivery.)
    """
    from .smart_money import distribution_warning

    stages = getattr(res, "stage_results", None) or {}

    def _feat(stage_id: str, key: str):
        st = stages.get(stage_id)
        return (getattr(st, "features", None) or {}).get(key) if st else None

    feat = {
        "dist_day_count_15": _feat("DV", "dist_day_count_15"),
        "obv_flow_inflection": _feat("VD", "obv_flow_inflection"),
    }
    # Money-flow legs (CMF-21d, A/D-line 30d slope) from the ranker's already-
    # computed volume signature — the OBV-based spine's blind spot. Reversible via
    # STOCKYA_MONEYFLOW_DISTRIBUTION=0 (then omitted -> byte-identical to before).
    if _moneyflow_distribution_enabled():
        mf = (getattr(res, "confirmation_components", None) or {}).get("money_flow") or {}
        feat["cmf_21d"] = mf.get("cmf_21d")
        feat["ad_line_slope_pct"] = mf.get("ad_line_slope_pct")
    return distribution_warning(feat, delivery)


def run_universe(
    today_iso: Optional[str] = None,
    top_n: int = DEFAULT_TOP_N,
    account_value: float = DEFAULT_ACCOUNT_VALUE,
    max_workers: Optional[int] = None,
    **_kwargs,   # absorb legacy `min_composite` arg silently
) -> dict:
    """Run the gates-based pipeline over the scan universe. Returns the
    PicksResponse-shaped dict that's also written to disk.
    """
    today_iso = today_iso or datetime.now(IST).date().isoformat()
    demo_mode = os.environ.get("DEMO_MODE", "0") == "1"
    if max_workers is None:
        max_workers = _default_workers()

    # Fresh per-run history memo so a symbol that failed on a PRIOR run (or a
    # manual "Refresh picks") is re-attempted, while within THIS run each symbol
    # is fetched at most once. Guarded import: bhavcopy/demo don't touch yahoo.
    try:
        from . import yahoo
        yahoo.clear_run_memo()
    except Exception:
        pass
    log.info("=" * 76)
    log.info("  PIPELINE RUN  %s   (universe=%d, top_n=%d, account=%.0f, demo=%s)",
             today_iso, len(VOLUME_UNIVERSE), top_n, account_value, demo_mode)
    log.info("=" * 76)

    # ---- Non-trading-day guard (weekend) ----
    # On Sat/Sun the pipeline does NOT write a new picks file and does NOT
    # touch the portfolio ledger. The middleware serves the previous active
    # trading day's picks; if none exist, returns an empty response.
    pre = classify_pre_pipeline(today_iso)
    if not pre.is_trading_day:
        log.info("  NON-TRADING DAY (%s %s): skipping pipeline. reason=%s",
                 pre.weekday, today_iso, pre.reason)
        log_no_fire(pre)
        prev = load_previous_picks(today_iso)
        if prev is not None:
            log.info("  Serving previous picks from %s (unchanged on disk).",
                     prev.get("date"))
            log.info("=" * 76)
            return prev
        log.info("  No prior picks file found; returning empty response.")
        log.info("=" * 76)
        return {
            "date": today_iso,
            "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
            "source": "pipeline",
            "demo_mode": demo_mode,
            "picks": [],
            "message": (
                f"{pre.weekday} — non-trading day. "
                "No prior picks file available yet."
            ),
        }

    # ---- Clear step-by-step progress tracker (writes to data/logs/run_<date>.log) ----
    from .run_logger import RunProgress
    _src_label = "demo" if demo_mode else os.environ.get("DATA_SOURCE", "bhavcopy")
    prog = RunProgress(
        total_steps=7,
        today_iso=today_iso,
        header_info=f"source={_src_label}, universe={len(VOLUME_UNIVERSE)}, workers={max_workers}",
    )

    # ---- Phase 0: Market regime gate ----
    prog.start(1, "Market regime check", "^CNX100 vs 50d MA")
    log.info("  [Phase 0/4] Market regime gate ...")
    regime = check_regime()
    log.info("  [Phase 0/4] %s", regime.summary)
    prog.done(regime.summary)
    # Regime OFF is a WARNING, not a halt (owner ask, 2026-08-31: "Regime halted
    # to be removed — pick the stocks it can, warning only, function normally").
    # The full pipeline runs and Phase 2 selects as usual; the regime dict is
    # threaded into the response so the banner shows a caution. The old hard rule
    # "never issue a BUY when the index is below its 50d MA" (former PRINCIPLES
    # §7) is OFF by default and only restored via STOCKYA_REGIME_HALT=1 — in that
    # opt-in case Phase 2 selection is suppressed below and the buy list stays
    # empty (no portfolio rows recorded), while the monitoring panels still build.
    regime_halted = (not regime.passed) and _regime_halt_enabled()
    if not regime.passed:
        if regime_halted:
            log.info(
                "  [Phase 0/4] Regime OFF — STOCKYA_REGIME_HALT=1: buys suppressed; "
                "monitoring panels still built."
            )
        else:
            log.info(
                "  [Phase 0/4] Regime OFF — WARNING only; picks generated as usual."
            )

    # ---- Phase 1: per-ticker pipeline (parallel) ----
    # Also load the user's invested holdings list (config/my_holdings.txt) so any
    # out-of-universe holding (e.g. SARDAEN.NS) is fetched ONCE inside this SAME
    # thread pool — zero second runs and zero pollution of Top-350 BUY selection.
    from .my_holdings import (
        evaluate_my_holdings,
        fetch_extra_holding_data,
        load_my_holdings,
    )
    my_holding_syms = load_my_holdings()
    extra_holding_syms = [s for s in my_holding_syms if s not in VOLUME_UNIVERSE_SET]
    extra_holdings_data: dict[str, dict] = {}

    prog.start(
        2,
        "Scan universe (volume-only stages)",
        f"{len(VOLUME_UNIVERSE)} tickers"
        + (f" + {len(extra_holding_syms)} extra holding(s)" if extra_holding_syms else "")
        + f", {max_workers} workers",
    )
    log.info(
        "  [Phase 1/4] Running per-ticker chain over %d tickers%s (%d workers) ...",
        len(VOLUME_UNIVERSE),
        f" (+ {len(extra_holding_syms)} out-of-universe holding(s))" if extra_holding_syms else "",
        max_workers,
    )
    results: list[PipelineResult] = []
    _total_syms = len(VOLUME_UNIVERSE)
    _done_syms = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(run_pipeline, sym, PER_TICKER_CHAIN, today_iso): sym
            for sym in VOLUME_UNIVERSE
        }
        extra_futures = {
            pool.submit(fetch_extra_holding_data, sym, today_iso): sym
            for sym in extra_holding_syms
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception:
                log.exception("pipeline crashed for %s", futures[fut])
            _done_syms += 1
            if _done_syms % 50 == 0 or _done_syms == _total_syms:
                prog.progress(_done_syms, _total_syms, "stocks")
        for fut in as_completed(extra_futures):
            sym = extra_futures[fut]
            try:
                extra_holdings_data[sym] = fut.result()
            except Exception:
                log.exception("extra holding fetch crashed for %s", sym)
                extra_holdings_data[sym] = {
                    "symbol": sym, "ohlcv": None, "snapshot": None,
                    "error": "fetch_failed", "error_detail": "Unexpected fetch crash",
                }

    # ---- Phase 1.5: dropped-stock re-sweep (live Yahoo only) ----
    # Recover symbols dropped at [I] Ingest because Yahoo rate-limited the first
    # pass into an empty frame ("it isn't reading all the stocks"). Local sources
    # (bhavcopy/demo) never 429, so this is scoped to the live Yahoo path.
    if not demo_mode and os.environ.get("DATA_SOURCE", "bhavcopy").lower() == "yahoo":
        results = _resweep_dropped_fetches(results, today_iso)
        for sym in extra_holding_syms:
            ex = extra_holdings_data.get(sym) or {}
            if ex.get("ohlcv") is None:
                extra_holdings_data[sym] = fetch_extra_holding_data(sym, today_iso)
    prog.done(f"{len(results)}/{_total_syms} tickers processed")

    # ---- Data-availability diagnostic ----
    # If >=90% of tickers failed at [I] Ingest, the composite score is
    # meaningless and the user is looking at a data-source misconfiguration,
    # not a market-regime problem. Surface that both loudly in the log AND
    # via the response.message so the UI shows the fix instead of a
    # misleading "nothing actionable today".
    ingest_failed = sum(
        1 for r in results
        if (r.stage_results.get("I") is not None
            and not r.stage_results["I"].passed)
    )
    data_misconfigured = bool(results) and ingest_failed / len(results) >= 0.90

    # ---- Non-trading-day guard (holiday_no_data) ----
    # 100% ingest failure = no fresh OHLCV for anyone = treat as a holiday
    # ("holidays (when no data found)"). Skip file write + portfolio update
    # and serve the previous active trading day's picks. The 90-99% path
    # below is preserved for real misconfigurations (writes a diagnostic
    # file so the operator sees the fix).
    if bool(results) and ingest_failed == len(results):
        post = classify_post_ingest(today_iso, len(results), ingest_failed)
        log.info("  HOLIDAY (no fresh OHLCV for any of %d tickers): skipping.",
                 len(results))
        log_no_fire(post, extra={
            "ingest_total": len(results),
            "ingest_failed": ingest_failed,
        })
        prev = load_previous_picks(today_iso)
        if prev is not None:
            log.info("  Serving previous picks from %s (unchanged on disk).",
                     prev.get("date"))
            log.info("=" * 76)
            return prev
        log.info("  No prior picks file found; returning empty response.")
        log.info("=" * 76)
        return {
            "date": today_iso,
            "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
            "source": "pipeline",
            "demo_mode": demo_mode,
            "picks": [],
            "message": (
                "No fresh OHLCV available today (likely a market holiday). "
                "No prior picks file available yet."
            ),
        }
    if data_misconfigured:
        log.error("=" * 76)
        log.error("  DATA SOURCE MISCONFIGURED  --  %d of %d tickers failed [I] Ingest.",
                  ingest_failed, len(results))
        log.error("  Root cause: DATA_SOURCE points at a cache that does not exist.")
        log.error("")
        log.error("  Quick fix (edit backend/.env):")
        log.error("    DEMO_MODE=1                # first-run: synthetic OHLCV, no network")
        log.error("    DATA_SOURCE=yahoo          # or: live Yahoo (needs internet)")
        log.error("    STOCKYA_OHLCV_DIR=...      # or: point at your own bhavcopy cache")
        log.error("")
        log.error("  Then restart start.bat. No strategy can produce picks without data.")
        log.error("=" * 76)

    # ---- Per-run data-health snapshot (read-only observability) ----
    # Turns the per-ticker [I] Ingest outcomes into a durable record of how many
    # of the universe actually produced a complete indicator set, and where the
    # rest went (network / empty / short-history / crashed). Answers "how many of
    # the N I scanned succeeded?" — a number previously computed only for the
    # >=90% alarm and then discarded. Never touches selection (data_health.py).
    from .ingest_health import summarize_data_health
    data_health = summarize_data_health(results, len(VOLUME_UNIVERSE))
    if data_health["silent_failures"]:
        log.warning(
            "  [Phase 1/4] Data health: %d/%d ingested OK (%.1f%%); "
            "%d silent failure(s): %s",
            data_health["ingested_ok"], data_health["attempted"],
            data_health["coverage_pct"] or 0.0,
            data_health["silent_failures"], data_health["failed_by_reason"],
        )
    else:
        log.info(
            "  [Phase 1/4] Data health: %d/%d ingested OK (%.1f%%).",
            data_health["ingested_ok"], data_health["attempted"],
            data_health["coverage_pct"] or 0.0,
        )

    # ---- Explicit "NOT ANALYZED" roll-up (owner ask, 2026-10-15) ----
    # "Try once; if it errors, log it and continue — and write in the log which
    # stocks were not analyzed." The data-health line above is a one-liner; this
    # names EVERY stock that was not scored today and WHY, bucketed, so a dropped
    # name is never invisible. Pure logging: reads the same `data_health` dict,
    # touches nothing in selection/scoring. Answers "how many, what kind of error,
    # summarized" at a glance.
    _REASON_DESC = {
        "network":        "fetch error (data source raised)",
        "empty":          "data source returned no rows",
        "missing_source": "not in the data-source file / no cached OHLCV",
        "no_price":       "no current price in snapshot",
        "no_bars_asof":   "no bars at/before the as-of date",
        "short_history":  "too new — fewer bars than the min lookback (benign)",
        "crashed":        "pipeline error (exception during analysis)",
        "other":          "other / unclassified",
    }
    _failed_by_reason = data_health.get("failed_by_reason") or {}
    _failed_symbols = data_health.get("failed_symbols") or {}
    _not_analyzed_total = data_health.get("failed_total") or 0
    if _not_analyzed_total:
        _benign = _failed_by_reason.get("short_history", 0)
        log.warning(
            "  [Phase 1/4] NOT ANALYZED: %d of %d stock(s) not scored today "
            "(%d genuinely lost, %d benign short-history). Breakdown:",
            _not_analyzed_total, len(VOLUME_UNIVERSE),
            data_health.get("silent_failures") or 0, _benign,
        )
        for bucket, count in sorted(_failed_by_reason.items(), key=lambda kv: -kv[1]):
            syms = _failed_symbols.get(bucket) or []
            shown = ", ".join(syms) if syms else "(symbols not captured)"
            more = count - len(syms)
            if more > 0 and syms:
                shown += f", +{more} more"
            log.warning("      %-14s %3d  (%s)  ->  %s",
                        bucket, count, _REASON_DESC.get(bucket, "?"), shown)
    else:
        log.info("  [Phase 1/4] NOT ANALYZED: none — all %d stocks scored.",
                 len(VOLUME_UNIVERSE))

    # ---- Soft-gate composite selection (v3 spine) ----
    # A survivor must: (a) clear all hard gates that ran, and (b) score
    # composite S = Σ wᵢ·mᵢ  >=  τ. That's it. The old "all-AND-gates"
    # requirement is replaced by a weighted linear detector — the LLR-optimal
    # thing to do with multiple noisy measurements of one latent (Wyckoff
    # accumulation). Setting τ=0 admits everything; the config controls it.
    hard_survivors = [r for r in results if hard_gates_passed(r.stage_results)]
    survivors = [r for r in hard_survivors if r.composite_score >= COMPOSITE_TAU]

    log.info(
        "  [Phase 1/4] Done. %d processed | %d cleared hard gates | "
        "%d passed composite S>=%.2f",
        len(results), len(hard_survivors), len(survivors), COMPOSITE_TAU,
    )
    if hard_survivors:
        composites = sorted(
            (r.composite_score for r in hard_survivors), reverse=True
        )
        top5 = ", ".join(f"{c:.3f}" for c in composites[:5])
        log.info("  [Phase 1/4] Composite S — top 5: %s  (median %.3f, threshold %.2f)",
                 top5, composites[len(composites) // 2], COMPOSITE_TAU)
    _log_gate_breakdown(results)

    # ---- Phase 2: rank + select (Watchlist-First or legacy daily scan) ----
    prog.start(3, "Update Accumulation Watchlist & promote BUYs", f"{len(results)} scanned")
    lead_fallback_fired = False
    watchlist_snapshot: Optional[dict] = None
    watchlist_origins: dict[str, dict] = {}
    from . import accumulation_watchlist as _wl_mod
    from .stages.rank import score_promoted_survivors

    watchlist_mode = _wl_mod.enabled()
    _idx_close = None
    try:
        from .fetch import fetch_ohlcv as _fetch_idx
        _idx_df = _fetch_idx("^CNX100")
        if _idx_df is not None and not _idx_df.empty and "Close" in _idx_df.columns:
            _idx_close = _idx_df["Close"].astype(float)
    except Exception:
        _idx_close = None

    if watchlist_mode:
        try:
            promoted_pairs, watchlist_snapshot = _wl_mod.update_watchlist_from_run(
                today_iso=today_iso,
                results=results,
                index_close=_idx_close,
                persist=not demo_mode,
            )
            watchlist_origins = {r.symbol: orig for r, orig in promoted_pairs}
            _ws = (watchlist_snapshot or {}).get("stats") or {}
            log.info(
                "  [Phase 2/4] Accumulation Watchlist: active_buys=%d (safe=%d) | "
                "watch=%d (armed=%d) | added=%d | dropped=%d | promoted=%d | replayed=%d",
                _ws.get("active_buys_total", 0), _ws.get("safe_entry_count", 0),
                _ws.get("active_total", 0), _ws.get("armed_for_breakout", 0),
                _ws.get("added_today", 0), _ws.get("dropped_today", 0),
                _ws.get("promoted_today", 0), _ws.get("replayed_sessions", 0),
            )
        except Exception:
            log.exception("  [Phase 2/4] accumulation_watchlist failed — falling back to daily scan")
            watchlist_mode = False
            promoted_pairs = []

    # Parallel Weekly Self-Normalized Engine + Weinstein Stage-4 E3 Exit Monitor.
    # Runs alongside the daily engine without touching live daily BUY selection.
    weekly_snapshot: Optional[dict] = None
    try:
        from . import weekly_accumulation as _wk_mod
        if _wk_mod.enabled():
            weekly_snapshot = _wk_mod.update_weekly_from_run(
                today_iso=today_iso,
                results=results,
                index_close=_idx_close,
                persist=not demo_mode,
            )
            # Also attach advisory Stage-4 / E2 weekly exit alert onto each Daily Persistent Active BUY
            if watchlist_snapshot and isinstance(watchlist_snapshot.get("active_buys"), list):
                _res_by_sym = {r.symbol: r for r in results}
                for _ab in watchlist_snapshot["active_buys"]:
                    _r = _res_by_sym.get(_ab.get("symbol"))
                    if _r is not None and getattr(_r, "ohlcv", None) is not None:
                        _e2 = _wk_mod.evaluate_e2_for_ohlcv(
                            _r.ohlcv,
                            today_iso,
                            floor_px=_ab.get("support_floor"),
                        )
                        if _e2 is not None:
                            _ab["weekly_exit_alert"] = _e2
                _wl_mod.refresh_daily_active_buys_summary(watchlist_snapshot)
            _wks = (weekly_snapshot or {}).get("stats") or {}
            log.info(
                "  [Phase 2/4] Weekly Pilot (wk %s%s): buys=%d (intact=%d, weak=%d, exit=%d) | watch=%d",
                weekly_snapshot.get("completed_week_ending"),
                " [in-progress]" if weekly_snapshot.get("current_week_in_progress") else "",
                _wks.get("active_buys_total", 0),
                _wks.get("intact_count", 0),
                _wks.get("weakening_count", 0),
                _wks.get("exit_alert_count", 0),
                _wks.get("watch_total", 0),
            )
    except Exception:
        log.exception("  [Phase 2/4] weekly_accumulation pilot failed (continuing cleanly)")
        weekly_snapshot = None

    # Durable append-only board journal (tracks EVERY Daily & Weekly BUY
    # promotion, simulated next-open fill, and exit with entry-locked cohorts).
    if not demo_mode and (watchlist_snapshot is not None or weekly_snapshot is not None):
        try:
            from .board_journal import record_boards_from_run
            record_boards_from_run(
                today_iso=today_iso,
                daily_snapshot=watchlist_snapshot,
                weekly_snapshot=weekly_snapshot,
                results=results,
            )
        except Exception:
            log.exception("  [Phase 2/4] board_journal recording failed (non-fatal)")

    # My Invested Holdings (config/my_holdings.txt) — single-pass evaluation
    # reusing Phase 1 OHLCV/snapshots + Phase 2 daily/weekly snapshots & index.
    my_holdings_rows: list[dict] = []
    try:
        my_holdings_rows = evaluate_my_holdings(
            today_iso=today_iso,
            results=results,
            extra_holdings_data=extra_holdings_data,
            daily_snapshot=watchlist_snapshot,
            weekly_snapshot=weekly_snapshot,
            index_close=_idx_close,
            holdings_symbols=my_holding_syms,
        )
        if my_holdings_rows:
            _mh_in = sum(1 for h in my_holdings_rows if h.get("in_universe"))
            _mh_ext = len(my_holdings_rows) - _mh_in
            _mh_exit = sum(
                1 for h in my_holdings_rows
                if (h.get("weekly_alert") or {}).get("tier") == "exit_alert"
            )
            _mh_weak = sum(
                1 for h in my_holdings_rows
                if (h.get("weekly_alert") or {}).get("tier") == "weakening"
            )
            log.info(
                "  [Phase 2/4] My Invested Holdings: %d checked (in_universe=%d, extra=%d | weak=%d, exit=%d)",
                len(my_holdings_rows), _mh_in, _mh_ext, _mh_weak, _mh_exit,
            )
    except Exception:
        log.exception("  [Phase 2/4] evaluate_my_holdings failed (continuing cleanly)")
        my_holdings_rows = []

    if regime_halted:
        # STOCKYA_REGIME_HALT=1 only: opt-in strict mode -> never issue a BUY
        # alert when the index is below its 50d MA. Watchlist still updates above
        # so bases keep qualifying/dropping during corrections; only BUY selection
        # is suppressed.
        selected = []
        log.info("  [Phase 2/4] Regime OFF (STOCKYA_REGIME_HALT=1) — "
                 "selection skipped (0 buy picks today).")
    elif watchlist_mode:
        # Option-1 Watchlist-First mode: ONLY stocks vetted on the Early
        # Accumulation Watchlist (>= MIN_WATCH_DAYS holding base support) that
        # fire a confirmed Breakout or Early Pocket-Pivot today enter Today's
        # Picks. Zero unconfirmed coils or lead_watch fallbacks in main picks.
        promoted_results = [r for r, _ in promoted_pairs]
        selected = score_promoted_survivors(promoted_results, top_n=top_n)
    else:
        log.info("  [Phase 2/4] Confirmation ranking over %d survivors ...", len(survivors))
        selected = rank_survivors(survivors, top_n=top_n)
        # Guaranteed daily pre-breakout LEAD (legacy mode only)
        if not selected:
            lead = rank_lead_fallback(hard_survivors)
            if lead is not None:
                selected = [lead]
                lead_fallback_fired = True
    if selected:
        if lead_fallback_fired:
            log.info(
                "  [Phase 2/4] No confirmed picks — surfaced 1 pre-breakout LEAD "
                "(watch, S=%.3f < τ=%.2f): %s",
                selected[0].composite_score, COMPOSITE_TAU, selected[0].symbol,
            )
        else:
            log.info("  [Phase 2/4] Selected %d:", len(selected))
        for pick in selected:
            bonuses = (pick.confirmation_components or {}).get("bonuses_fired") or []
            log.info("    #%d  %-15s  confirmation=%.3f  bonuses=%s",
                     pick.rank, pick.symbol, pick.confirmation_score,
                     ", ".join(bonuses) or "-")
    else:
        log.info("  [Phase 2/4] No survivors — 0 picks today.")
        log.info("             (Run: python -m backend.trace_audit  for the near-miss list.)")

    prog.done(f"{len(selected)} selected")

    # ---- Phase 3: build pick payloads for selected ----
    prog.start(4, "Build pick payloads, sizing & Section 2 dashboard", f"{len(selected)} pick(s)")
    log.info("  [Phase 3/4] Building pick payloads + position sizing ...")
    pick_payloads: list[dict] = []
    for res in selected:
        try:
            payload = build_pick_payload(
                res, res.snapshot or {},
                account_value=account_value,
                today_iso=today_iso,
                regime_passed=regime.passed,
                watchlist_origin=watchlist_origins.get(res.symbol),
            )
            # Advisory NSE delivery-% (accumulation vs churn). File-only, no
            # fetch; None-safe when no delivery files are on disk. Attached here
            # (orchestrator I/O layer) so the pure stages stay I/O-free.
            try:
                from .delivery import delivery_advisory
                payload["delivery"] = delivery_advisory(res.symbol)
            except Exception:
                payload["delivery"] = None
            # Distribution-risk tier guard — the ONE place the honest VPA
            # distribution warning is allowed to change what the user acts on
            # (see _distribution_tier_guard_enabled). A confirmed coil that is
            # actually distributing is demoted to a watch-grade lead: it keeps
            # its rank and stays visible, but the UI never stamps it enter-today.
            # Runs here, after delivery is attached, so the weak/churn-delivery
            # trigger participates. Label-only, downward-only, and reversible.
            try:
                if (
                    _distribution_tier_guard_enabled()
                    and payload.get("selection_tier") == "confirmed"
                ):
                    _dw = _pick_distribution_warning(res, payload.get("delivery"))
                    if _dw.get("warning"):
                        reasons = _dw.get("reasons") or []
                        note = (
                            "Held to watch-grade — distribution risk while coiling: "
                            + "; ".join(reasons)
                            + ". Kept visible for monitoring; not an enter-today "
                            "confirmation."
                        )
                        payload["selection_tier"] = "lead_watch"
                        payload["lead_note"] = note
                        if isinstance(payload.get("confirmation"), dict):
                            payload["confirmation"]["selection_tier"] = "lead_watch"
                        comps = res.confirmation_components or {}
                        comps["selection_tier"] = "lead_watch"
                        comps["tier_downgrade"] = "distribution_warning"
                        comps["tier_downgrade_reason"] = reasons
                        comps.setdefault("lead_note", note)
                        res.confirmation_components = comps
                        log.info(
                            "    tier-guard: %s confirmed -> lead_watch (%s)",
                            res.symbol, "; ".join(reasons),
                        )
            except Exception:
                log.exception("distribution tier guard failed for %s", res.symbol)
            # Institutional-flow INTEREST — bulk deals + delivery %, SCORING-NEUTRAL.
            # A display-only indicator (does NOT touch selection or any score):
            # flags picks worth a closer look and drives presentation_rank below.
            # Reuses the delivery advisory just attached (no second disk read).
            try:
                from .flow_interest import flow_interest, why_picked
                fi = flow_interest(res.symbol, payload.get("delivery"))
                # Always record WHY the pick was chosen (price/volume basis) so a
                # flow-suppressed pick at the bottom of the list still explains
                # itself. Cheap; reads fields already on the payload.
                fi["picked_reason"] = why_picked(payload)
                payload["flow_interest"] = fi
            except Exception:
                payload["flow_interest"] = None
            # OBV-vs-delivery divergence — SCORING-NEUTRAL advisory. When the
            # tape reads accumulation but delivery is weak & falling, record it
            # on the assessment envelope so "distribution-into-strength" is
            # visible. Annotation only: never gates selection, never scores.
            try:
                from .flow_interest import obv_delivery_divergence
                _div = obv_delivery_divergence(
                    payload.get("early_accumulation"), payload.get("delivery")
                )
                if _div:
                    assess = payload.get("accumulation_assessment")
                    if isinstance(assess, dict):
                        contras = assess.setdefault("contradictions", [])
                        if _div not in contras:
                            contras.append(_div)
            except Exception:
                log.exception("obv_delivery_divergence failed for %s", res.symbol)
            # Money-flow (Chaikin CMF / A/D-line) distribution — SCORING-NEUTRAL
            # advisory. The picks spine reads OBV; a base whose OBV rises on
            # range-bound churn while the CLOSES are weak surfaces here as negative
            # CMF / a falling A/D-line even when OBV looks fine ("OBV says
            # accumulate, CMF says distribute"). Recorded as a contradiction so it
            # (a) is visible in the UI contradiction list and (b) strips the
            # pre-breakout badge below via the pre_breakout_tag self-veto. The tier
            # guard above already handled the confirmed->lead_watch demotion off the
            # SAME warning. Runs for every pick (not just confirmed) and never gates
            # selection or touches any score. Reversible via
            # STOCKYA_MONEYFLOW_DISTRIBUTION=0.
            try:
                if _moneyflow_distribution_enabled():
                    from .smart_money import distribution_warning as _dw_fn
                    mf = (res.confirmation_components or {}).get("money_flow") or {}
                    _mf = _dw_fn(
                        {
                            "cmf_21d": mf.get("cmf_21d"),
                            "ad_line_slope_pct": mf.get("ad_line_slope_pct"),
                        },
                        None,
                    )
                    if _mf.get("warning"):
                        assess = payload.get("accumulation_assessment")
                        if isinstance(assess, dict):
                            contras = assess.setdefault("contradictions", [])
                            for _reason in _mf.get("reasons") or []:
                                c = f"money-flow distribution: {_reason}"
                                if c not in contras:
                                    contras.append(c)
            except Exception:
                log.exception("money-flow contradiction failed for %s", res.symbol)
            # Pre-breakout TAG eligibility — the coherence guard on the
            # pre-breakout label (backend/pre_breakout_tag.py). Computed HERE,
            # after every advisory contradiction is attached, so the self-veto
            # (Instruction 1) sees the complete contradiction list. Also enforces
            # coherent multi-timeframe flow with the healing carve-out
            # (Instruction 2) and right-edge stealth demand (Instruction 3).
            # Presentation/labeling only: never changes selection or any score —
            # a failing pick keeps its place, it just loses the pre-breakout badge.
            try:
                from .pre_breakout_tag import assess_pre_breakout_tag
                payload["pre_breakout_eligibility"] = assess_pre_breakout_tag(payload)
            except Exception:
                log.exception("assess_pre_breakout_tag failed for %s", res.symbol)
                payload["pre_breakout_eligibility"] = None
            # Reasoning checklist "steps" — built AFTER delivery is attached so
            # the delivery-load-status step reflects the same advisory. Purely
            # additive: activates the (previously dormant) frontend checklist
            # and never gates selection.
            try:
                from .reasoning_points import build_reasoning
                payload["reasoning"] = build_reasoning(payload)
            except Exception:
                log.exception("build_reasoning failed for %s", res.symbol)
                payload["reasoning"] = []
            # Sequential BUY-readiness verdict (5-filter fortress) — assembled
            # LAST so it sees the demoted selection_tier + every distribution
            # contradiction attached above. Turns the parallel-scored legs into an
            # ordered Structure -> Money-flow -> Trigger gate: only an all-green
            # pick is `state="buy"`; a clean coil is `watch`; a distributing or
            # extended one is `avoid`. Drives the entry-readiness router below
            # (and the card's buy/no-buy presentation). Reversible via
            # STOCKYA_BUY_READINESS=0. See backend/buy_readiness.py.
            try:
                from .buy_readiness import assess_buy_readiness
                verdict = assess_buy_readiness(payload)
                if verdict is not None:
                    payload["buy_readiness"] = verdict
            except Exception:
                log.exception("assess_buy_readiness failed for %s", res.symbol)
            pick_payloads.append(payload)
        except Exception:
            log.exception("build_pick_payload failed for %s", res.symbol)

    # Presentation ordering — attaches `presentation_rank` to the ALREADY-SELECTED
    # picks. As of 2026-07-31 the display follows the confirmation `rank` (which
    # already prefers genuine-early setups); bulk deals + delivery % only break an
    # exact tie, so a mature high-delivery name can't jump ahead of an earlier
    # pick. Scoring-neutral: never changes selection or the canonical `rank`.
    try:
        from .flow_interest import assign_presentation_ranks
        assign_presentation_ranks(pick_payloads)
    except Exception:
        log.exception("assign_presentation_ranks failed")

    # Append FINAL trace rows for every ticker so the RL replay buffer
    # captures the ranking decision (selected and not).
    for r in results:
        try:
            append_final_trace(r, today_iso)
        except Exception:
            log.exception("append_final_trace failed for %s", r.symbol)

    # ---- Phase 4: render to disk ----
    log.info("  [Phase 4/4] Rendering picks_%s.json ...", today_iso)
    message: Optional[str] = None
    if lead_fallback_fired and pick_payloads:
        _lead_sym = pick_payloads[0].get("symbol", selected[0].symbol)
        message = (
            f"No setup cleared confirmation (S ≥ {COMPOSITE_TAU:.2f}) today. "
            f"Showing the strongest pre-breakout lead — {_lead_sym} — as a "
            "WATCH-grade indication: accumulation-confirmed and inside the "
            "volatility ceiling, but still approaching the confirmation line. "
            "Wait for the trigger or size cautiously; this is not a confirmed buy."
        )
    # DISABLED: 2-section mode (reversible). Closest-to-firing panel removed from
    # the UI per owner ask (only Top picks + Pullback Re-Entry Setups). Left as an
    # empty structure so downstream references stay valid and render_picks_response
    # omits it (it only attaches when non-empty). Restore by uncommenting the
    # _collect_closest_to_firing(...) call below.
    closest_to_firing: dict = {"accumulation": [], "breakout": [], "overall": []}
    # closest_to_firing = _collect_closest_to_firing(
    #     results, tau=COMPOSITE_TAU, n_per_tab=5
    # )
    if not pick_payloads:
        if regime_halted:
            # Regime OFF: buys are suppressed by design. Say so as a warning —
            # the monitoring panels below still populate.
            message = regime.summary
        elif data_misconfigured:
            # Don't lie to the user with "nothing actionable" when the real
            # issue is upstream. Tell them exactly what to fix.
            message = (
                f"Data source misconfigured — {ingest_failed}/{len(results)} "
                "tickers failed at [I] Ingest. Set DEMO_MODE=1 in backend/.env "
                "(fastest), or provide a valid STOCKYA_OHLCV_DIR, then restart."
            )
        elif watchlist_mode and watchlist_snapshot is not None:
            _ws = watchlist_snapshot.get("stats") or {}
            _ab = _ws.get("active_buys_total", 0)
            _se = _ws.get("safe_entry_count", 0)
            _act = _ws.get("active_total", 0)
            _arm = _ws.get("armed_for_breakout", 0)
            _drp = _ws.get("dropped_today", 0)
            _cl = _ws.get("closest_to_pivot") or {}
            _cl_txt = (
                f" Closest to pivot: {_cl['symbol'].replace('.NS', '')} "
                f"({_cl['distance_to_pivot_pct']:+.1f}% vs ₹{_cl['pivot_high']})."
                if _cl.get("symbol") and _cl.get("distance_to_pivot_pct") is not None
                else ""
            )
            _ab_txt = f"{_ab} active BUY(s) ({_se} safe entry) · " if _ab else ""
            message = (
                f"{_ab_txt}0 new BUY promotions today · {_act} on Watchlist "
                f"({_arm} armed >= {_wl_mod.MIN_WATCH_DAYS}d"
                + (f", {_drp} dropped" if _drp else "")
                + ")."
                + _cl_txt
            )
        else:
            message = (
                f"Nothing cleared composite S ≥ {COMPOSITE_TAU:.2f} today. "
                "Quality over quantity — capital preserved is capital available "
                "for the next real signal."
            )
    n_close = (
        len(closest_to_firing["accumulation"])
        + len(closest_to_firing["breakout"])
        + len(closest_to_firing["overall"])
    )
    if n_close:
        log.info(
            "  [Phase 4/4] Closest-to-firing: %d accum, %d breakout, %d overall",
            len(closest_to_firing["accumulation"]),
            len(closest_to_firing["breakout"]),
            len(closest_to_firing["overall"]),
        )
    # Attach volume-based holding horizon to every pick BEFORE reconcile,
    # so record_picks (and the UI) sees the same value.
    for _p in pick_payloads:
        try:
            _days, _basis = estimated_horizon_days(_p)
            _p["holding_horizon"] = {
                "days": _days,
                "basis": _basis,
                "source": "entry_estimate",
            }
        except Exception:
            log.exception("horizon estimation failed for %s", _p.get("symbol"))

    # Reconcile picks against currently-held portfolio positions. Picks
    # whose symbol has a taken (paper/live) row with an active exit_*
    # action get `suppressed_from_ui` and are hidden from the UI, but
    # they remain in the list so record_picks can persist them as a
    # fresh suggested row alongside the taken one.
    pick_payloads = reconcile_picks_against_portfolio(pick_payloads, today_iso)

    # Attach `change_since_prev_pick` diffs on every pick (including
    # UI-suppressed ones — the audit trail should reflect the fresh
    # signal even when we're not surfacing it in the buy list).
    attach_change_diffs(pick_payloads, today_iso)

    # Attach multi-day `pick_history` trail — one snapshot per prior day
    # this symbol was picked, newest first, with day-over-day direction
    # tag (positive/negative/neutral). Complements the single-day diff.
    attach_pick_history(pick_payloads, today_iso)

    # Split: only visible picks go into picks_<date>.json; the portfolio
    # ledger records the full set so suppressed picks still land as fresh
    # suggested rows alongside the taken position with the exit signal.
    visible_picks, suppressed_picks = split_visible_from_suppressed(pick_payloads)

    # Entry-readiness router — the main BUY list keeps only setups enterable
    # TODAY (entry_timing early/mid); late / extended / distribution / unclear
    # picks move to `not_actionable` (a for-awareness section, still visible, the
    # human decides). Reversible via STOCKYA_ENTERABLE_ONLY=0. See
    # backend/entry_readiness.py.
    from .entry_readiness import split_enterable
    visible_picks, not_actionable = split_enterable(visible_picks)
    if not_actionable:
        _moved_ids = {id(p) for p in not_actionable}
        # Keep non-enterable picks out of the portfolio recommendation journal
        # too — they are awareness items, not buys. Every ticker's FINAL trace
        # row was already written (append_final_trace above), so outcome
        # evaluation is unaffected.
        pick_payloads = [p for p in pick_payloads if id(p) not in _moved_ids]
        log.info(
            "  [Phase 4/4] Entry-readiness: %d pick(s) not enterable today -> "
            "awareness section: %s",
            len(not_actionable),
            ", ".join(
                f"{p.get('symbol', '?')}({(p.get('not_actionable') or {}).get('category')})"
                for p in not_actionable
            ),
        )

    # DISABLED: 2-section mode (reversible). The Coiled Accumulators, persistent
    # pick-follow-up, and accumulation-watchlist panels are removed from the UI so
    # the page shows only Top picks + Pullback Re-Entry Setups. Their builders are
    # left commented (not deleted); the variables stay defined-empty so downstream
    # attach/render code is a no-op. Restore any panel by uncommenting its block.
    coiled_accumulators = []
    watchlist = []
    pick_followup = []
    # from .coiled_accumulators import build_coiled_accumulators
    # coiled_accumulators = build_coiled_accumulators(visible_picks + not_actionable)
    # from .pick_followup import build_pick_followup
    # pick_followup = build_pick_followup(today_iso)   # superseded by pullback_setups below
    # from .flow_interest import build_watchlist
    # watchlist = build_watchlist()

    # Section 2 — legacy Pullback Re-Entry Setups & tiled dashboard.
    # Skipped in default watchlist_mode (legacy UI panels were pruned 2026-12-21);
    # still runs unchanged if STOCKYA_ACCUM_WATCHLIST=0 restores legacy mode.
    pullback_setups = []
    section2_dashboard = None
    if not watchlist_mode:
        try:
            from .pullback_setups import build_pullback_setups
            pullback_setups = build_pullback_setups(today_iso)
            if pullback_setups:
                log.info(
                    "  [Phase 4/4] Pullback re-entry setups: %d previous pick(s) with "
                    "persisted interest evaluated",
                    len(pullback_setups),
                )
        except Exception:
            log.exception("build_pullback_setups failed")
            pullback_setups = []

        try:
            from .section2_dashboard import build_section2
            section2_dashboard = build_section2(today_iso)
            if section2_dashboard:
                log.info(
                    "  [Phase 4/4] Section-2 dashboard: cohort=%d, %d tiles, %d learning(s)",
                    section2_dashboard.get("cohort_size", 0),
                    len(section2_dashboard.get("tiles", [])),
                    len(section2_dashboard.get("learnings", [])),
                )
        except Exception:
            log.exception("build_section2 failed")
            section2_dashboard = None

    # Readiness badges + "show all 5" main list (owner ask, 2026-08-25). The
    # router above already classified every pick; here we STAMP that verdict onto
    # each payload as a `readiness` badge and — when STOCKYA_MAIN_SHOW_ALL is on
    # (default) — render the FULL selected set in the main grid instead of hiding
    # the non-enterable ones below. The classification is preserved as a visible
    # tag, never discarded, and non-enterable picks were already dropped from the
    # portfolio journal (`pick_payloads`) above, so nothing here recommends a buy.
    # Reversible: STOCKYA_MAIN_SHOW_ALL=0 restores the enterable-only split view.
    from .entry_readiness import stamp_readiness, main_show_all
    for _p in visible_picks:
        stamp_readiness(_p)
    for _p in not_actionable:
        stamp_readiness(_p)
    show_all = main_show_all() and not watchlist_mode
    if show_all and not_actionable:
        main_for_render = sorted(
            visible_picks + not_actionable,
            key=lambda p: (p.get("rank") if isinstance(p.get("rank"), int) else 999),
        )
    else:
        main_for_render = visible_picks

    response = render_picks_response(
        main_for_render, today_iso,
        demo_mode=demo_mode,
        regime=regime.as_dict(),
        message=message,
        closest_to_firing=closest_to_firing,
        watchlist=watchlist,
    )
    if watchlist_snapshot is not None:
        response["accumulation_watchlist"] = watchlist_snapshot
    if weekly_snapshot is not None:
        response["weekly_accumulation"] = weekly_snapshot
    response["my_holdings"] = my_holdings_rows

    # Section 2 — Pullback Re-Entry Setups on previous picks with persisted
    # interest (see the Phase-4 note above). Additive/optional; absent when empty
    # or disabled. Persisted into picks_<date>.json.
    if pullback_setups:
        response["pullback_setups"] = pullback_setups
    if section2_dashboard is not None:
        response["section2_dashboard"] = section2_dashboard

    # DISABLED: 2-section mode (reversible). The blocks below emitted the
    # data_health pill, not_actionable / coiled_accumulators / pick_followup
    # panels, and the delivery-weighted analysis. They are commented out so the
    # payload carries only `picks` + `pullback_setups`. `data_health` is still
    # computed and logged above (Phase 1) for observability — only the response
    # key is dropped. Restore any panel by uncommenting its block.
    # response["data_health"] = data_health
    # if not_actionable and not show_all:
    #     response["not_actionable"] = [
    #         {"symbol": p.get("symbol"), "company": p.get("company"),
    #          "rank": p.get("rank"), "reason": p.get("not_actionable")}
    #         for p in not_actionable
    #     ]
    # if coiled_accumulators:
    #     response["coiled_accumulators"] = coiled_accumulators
    # if pick_followup:
    #     response["pick_followup"] = pick_followup
    # try:
    #     from .delivery import all_advisories
    #     from .delivery_weighted import build_delivery_analysis
    #     _advs = all_advisories()
    #     _cands = [
    #         {"symbol": r.symbol,
    #          "company": (r.snapshot or {}).get("company") or r.symbol,
    #          "composite_score": r.composite_score,
    #          "delivery": _advs.get(r.symbol)}
    #         for r in hard_survivors
    #     ]
    #     _picked = {p.get("symbol") for p in visible_picks}
    #     response["delivery_analysis"] = build_delivery_analysis(_cands, _picked)
    # except Exception:
    #     log.exception("build_delivery_analysis failed")
    #     response["delivery_analysis"] = []

    path = write_picks_file(response)
    log.info(
        "  [Phase 4/4] Wrote %s  (visible=%d suppressed=%d)",
        path.name, len(visible_picks), len(suppressed_picks),
    )
    log.info("=" * 76)
    prog.done(f"wrote {path.name} ({len(visible_picks)} visible)")

    # ---- Phase 5: portfolio ledger ----
    # Feed record_picks the FULL reconciled list, not just the visible
    # ones. Suppressed picks are recorded so the fresh signal is tracked
    # as a duplicate suggested row (different entry_date) alongside the
    # user's taken position, without contradicting the exit signal in
    # today's UI.
    run_errors: list[str] = []
    try:
        from .portfolio import record_picks
        record_payload = dict(response)
        record_payload["picks"] = pick_payloads
        added = record_picks(record_payload)
        if added:
            log.info("portfolio.csv: appended %d new picks", added)
    except Exception as e:
        log.exception("portfolio recording failed (non-fatal)")
        run_errors.append(f"record_picks: {type(e).__name__}: {e}")

    # ---- Phase 6: daily diagnostic snapshot ----
    # Overwrites data/daily_diagnostic.md. Self-contained: uploading this
    # single file gives full context (code fingerprints, pipeline results,
    # portfolio state, picks state, reconcile events).
    try:
        from .daily_diagnostic import write_daily_diagnostic
        orchestrator_summary = {
            "universe_count": len(results),
            "ingested_ok": data_health["ingested_ok"],
            "silent_failures": data_health["silent_failures"],
            "survivors_passed_gates": sum(1 for r in results if r.passed_gates),
            "visible_picks": len(visible_picks),
            "suppressed_picks": len(suppressed_picks),
            "regime_passed": regime.passed,
            "regime_summary": regime.summary,
            "top_pick_symbols": [p.get("symbol") for p in visible_picks[:5]],
        }
        write_daily_diagnostic(today_iso, orchestrator_summary, run_errors)
    except Exception:
        log.exception("daily_diagnostic write failed (non-fatal)")

    # ---- Phase 6.5: per-stock rolling volume profiles (1 file per ticker, 90d cap) ----
    # Replaces the per-day-per-ticker trace explosion with one compact rolling
    # profile per stock under data/profiles/<SYMBOL>.jsonl and computes the
    # multi-day 30-day forward-demand watch rankings. Non-fatal.
    prog.start(5, "Update per-stock rolling volume profiles", f"up to {len(results)} profiles (90d cap)")
    top_demand_rows: list[dict] = []
    try:
        from .stock_profile import update_profiles_from_run
        top_demand_rows = update_profiles_from_run(
            today_iso=today_iso,
            results=results,
            pick_payloads=pick_payloads,
        )
    except Exception:
        log.exception("stock_profile update failed (non-fatal)")
    prog.done(f"{len(top_demand_rows)} profiles updated")

    # ---- Phase 7: per-day selection summary (very-high-level, ~1-3 KB) ----
    # A human-readable story of how the universe narrowed to the picks + top
    # 30-day high-demand accumulation profiles. Purely additive and READ-ONLY.
    prog.start(6, "Write daily summary", f"data/summaries/summary_{today_iso}.md")
    try:
        from .run_summary import summarize_live
        summary_path = summarize_live(
            today_iso=today_iso,
            generated_at=response.get("generated_at"),
            regime=regime.as_dict(),
            results=results,
            hard_survivors=hard_survivors,
            survivors=survivors,
            visible_picks=visible_picks,
            tau=COMPOSITE_TAU,
            closest=closest_to_firing,
            data_health=data_health,
            top_demand_30d=top_demand_rows[:10],
            accumulation_watchlist=watchlist_snapshot,
        )
        log.info("  [Phase 7] Wrote selection summary %s", summary_path.name)
    except Exception:
        log.exception("run_summary write failed (non-fatal)")
    prog.done("summary written")

    # ---- Phase 8: bounded-disk retention sweep ----
    # Keeps summaries, picks, legacy traces, and delivery files bounded even on
    # non-bhavcopy runs (idempotent & cheap).
    prog.start(7, "Archive & disk cleanup", "enforcing retention policies")
    try:
        from . import data_archive
        data_archive.apply(today_iso)
    except Exception:
        log.exception("data_archive.apply failed (non-fatal)")
    prog.done("retention policies applied")
    prog.finish(f"{len(visible_picks)} pick(s) surfaced")

    return response


def diagnostics(today_iso: Optional[str] = None) -> dict:
    """Run the pipeline and return per-stage pass/fail counts.

    Useful in dev: shows where in the chain the universe is dropping out.
    """
    today_iso = today_iso or datetime.now(IST).date().isoformat()

    regime = check_regime()
    if not regime.passed and _regime_halt_enabled():
        return {
            "date": today_iso,
            "regime": regime.as_dict(),
            "stage_counts": {},
            "note": "regime halted (STOCKYA_REGIME_HALT=1); per-ticker chain not run",
        }

    results: list[PipelineResult] = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {
            pool.submit(run_pipeline, sym, PER_TICKER_CHAIN, today_iso): sym
            for sym in VOLUME_UNIVERSE
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception:
                log.exception("pipeline crashed for %s", futures[fut])

    counts: dict[str, dict] = {}
    for r in results:
        for sid, sr in r.stage_results.items():
            counts.setdefault(sid, {"passed": 0, "failed": 0, "scores": []})
            counts[sid]["passed" if sr.passed else "failed"] += 1
            if sr.score:
                counts[sid]["scores"].append(sr.score)
    for sid, c in counts.items():
        scores = c.pop("scores", [])
        c["avg_score"] = round(sum(scores) / len(scores), 3) if scores else None
    return {
        "date": today_iso,
        "regime": regime.as_dict(),
        "stage_counts": counts,
        "survivors": sum(1 for r in results if r.passed_gates),
    }
