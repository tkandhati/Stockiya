"""[H] Hypothesis + Exit Plan — new gates-based spine.

Builds the user-facing pick payload for one selected ticker. Consumes:
  - the PipelineResult (with CS/VD/BR stage results, confirmation score, ohlcv)
  - the snapshot dict (company / sector / current price)
  - the account value (for position sizing)

Produces a dict that the render stage writes to picks_<date>.json.

Per PRINCIPLES:
  - Entry = breakout close (today's bar)
  - Stop  = -8 %
  - T1    = +8 %  (sell 50 %, raise stop to break-even on the rest)
  - T2    = +16 % (sell remaining 50 %)
  - Day-45: if T1 not hit, tighten stop to entry - 4 %
  - Day-90: if T1 not hit, exit at market
  - Day-180: unconditional final exit

Lives alongside the legacy hypothesis.py until Task #10 cutover swaps them.
"""

from __future__ import annotations

import os
from typing import Optional

from ..early_accumulation import assess_early_accumulation
from ..entry_stage_label import entry_stage_label
from ..indicators import sma, stealth_demand_ratio, volume_spike_event
from ..pipeline import PipelineResult, classify_trigger
from ..position_sizer import (
    ACCOUNT_RISK_PCT,
    HIGH_VOL_ACCOUNT_RISK_PCT,
    RUNNER_FRACTION,
    RUNNER_TRAIL_RULE,
    size_position,
)
from ..signal_trajectory import (
    FAILED_BR_VOLUME_MULT,
    FAILED_BR_WINDOW_TRADING_DAYS,
    HEALING_GRACE_TRADING_DAYS,
)
from .render import build_accumulation_assessment


# --------------------------------------------------------------------------- #
# Tunable constants — milestones in trading days
# --------------------------------------------------------------------------- #

DAY_45_TIGHTEN_STOP_PCT: float = 0.04   # tunable — entry - 4 % on day 45 if no T1
DAY_45_MILESTONE: int = 45               # tunable
DAY_90_HARD_EXIT_MILESTONE: int = 90     # tunable
DAY_180_FINAL_EXIT_MILESTONE: int = 180  # tunable
# Regime-caution risk scaling (PRINCIPLES §7 alignment, 2026-12-11): when the
# regime index (^CNX100) is at/below its 50d MA and STOCKYA_REGIME_HALT=0, the
# picker still surfaces picks (owner ask 2026-08-31) but enforces its own
# "trade smaller" banner by scaling account risk down by REGIME_OFF_RISK_MULT.
REGIME_OFF_RISK_MULT: float = 0.5        # tunable — halve risk when regime OFF


def _trailing_runner_enabled() -> bool:
    """Keep a post-T2 trailing runner leg (default ON; STOCKYA_TRAILING_RUNNER=0 disables)."""
    return os.environ.get("STOCKYA_TRAILING_RUNNER", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def _regime_half_risk_enabled() -> bool:
    """Halve position risk on regime-OFF caution days (default ON; STOCKYA_REGIME_HALF_RISK=0 disables)."""
    return os.environ.get("STOCKYA_REGIME_HALF_RISK", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def _build_headline(result: PipelineResult) -> str:
    """One-liner thesis derived from the strongest gate evidence."""
    stages = result.stage_results
    cs = stages.get("CS")
    vd = stages.get("VD")
    br = stages.get("BR")

    days_band = cs.features.get("days_in_band") if cs else None
    atr_pct = cs.features.get("atr_pct") if cs else None
    vol_ratio = br.features.get("vol_ratio_today_50d") if br else None
    break_pct = br.features.get("break_pct") if br else None
    div_form = (vd.features.get("divergence") or {}).get("form") if vd else None

    parts: list[str] = []
    if days_band is not None and atr_pct is not None:
        parts.append(f"{days_band}-day base, ATR {atr_pct:.1f}%")
    if div_form and div_form != "none":
        parts.append(f"{div_form.replace('-', ' ')} OBV divergence")
    if vol_ratio is not None and break_pct is not None:
        # Bug fix: a *negative* break_pct means today closed BELOW the 20d high —
        # the trigger bar did not confirm. Templating "broke -6.4% above ..."
        # produced a self-contradictory sentence. Branch on sign.
        if break_pct >= 0:
            parts.append(
                f"broke {break_pct:+.1f}% above 20d high on {vol_ratio:.1f}x vol"
            )
        else:
            parts.append(
                f"closed {abs(break_pct):.1f}% below 20d high on {vol_ratio:.1f}x vol "
                f"— no confirmed breakout yet"
            )
    return "; ".join(parts) or "All four gates cleared"


def _gate_evidence(result: PipelineResult) -> dict:
    """Pull per-gate evidence lists for the UI."""
    out: dict = {}
    for gid in ("CS", "VD", "BR"):
        sr = result.stage_results.get(gid)
        out[gid] = list(sr.evidence) if sr and sr.evidence else []
    return out


def _gate_confirmation_status(result: PipelineResult) -> dict:
    """Report whether every listed soft gate literally passed on its own terms.

    Bug fix: the UI previously hardcoded "Why all four gates passed" whenever a
    ticker was surfaced. Under the v3 soft-gate composite spine a pick can
    clear the composite `S ≥ τ` while an individual soft leg (e.g. BR) failed
    its own bool check. Reporting "all four passed" in that case is a lie.

    Returns:
        {
          "status":  "hard_confirmed" | "composite_qualified",
          "passed":  ["CS", "VD"],
          "failed":  ["BR"],
          "counts":  {"passed": 2, "total": 3},
        }

    UI should branch its heading text on `status`:
      - hard_confirmed      →  "Why all N gates passed"
      - composite_qualified →  "Composite-qualified — {p}/{t} legs confirmed"
    """
    gate_ids = ("CS", "VD", "BR")
    passed: list[str] = []
    failed: list[str] = []
    for gid in gate_ids:
        sr = result.stage_results.get(gid)
        if sr is None:
            continue
        (passed if sr.passed else failed).append(gid)
    total = len(passed) + len(failed)
    return {
        "status": "hard_confirmed" if not failed and total > 0 else "composite_qualified",
        "passed": passed,
        "failed": failed,
        "counts": {"passed": len(passed), "total": total},
    }


def build_pick_payload(
    result: PipelineResult,
    snapshot: dict,
    *,
    account_value: float = 100000.0,
    today_iso: Optional[str] = None,
    regime_passed: Optional[bool] = None,
    watchlist_origin: Optional[dict] = None,
) -> dict:
    """Assemble the pick payload for one selected ticker.

    Returns a dict ready to be written by the render stage.
    Includes both new-shape fields (price_plan, exit_schedule, gates_evidence)
    and legacy aliases (best_buy_at, sell_target, stop_loss) so existing UI
    code can render without modification during the spine cutover.
    """
    br = result.stage_results.get("BR")
    if br is None or not br.passed:
        # Defensive: ranker should never select a non-breakout. Use snapshot's
        # current price as fallback so we don't crash.
        entry = float(snapshot.get("current") or 0.0)
    else:
        entry = float(br.features.get("close") or snapshot.get("current") or 0.0)

    # Volatility-adaptive stop (PRINCIPLES §3): feed the [CS] stage's ATR20 (a
    # percent, e.g. 2.5) as a fraction so a volatile name gets a wider stop and an
    # R-scaled target ladder instead of a flat 8/16%. None -> fixed-8% model.
    cs = result.stage_results.get("CS")
    atr_pct_frac: Optional[float] = None
    _cs_atr = (cs.features or {}).get("atr_pct") if cs else None
    if _cs_atr is not None:
        try:
            atr_pct_frac = float(_cs_atr) / 100.0
        except (TypeError, ValueError):
            atr_pct_frac = None
    _comps_pre = result.confirmation_components or {}
    volatility_lane = _comps_pre.get("volatility_lane") or "core"
    high_vol_note = _comps_pre.get("high_vol_note")
    eff_risk_pct = (
        HIGH_VOL_ACCOUNT_RISK_PCT if volatility_lane == "high_vol" else ACCOUNT_RISK_PCT
    )
    regime_caution_note: Optional[str] = None
    if regime_passed is False and _regime_half_risk_enabled():
        eff_risk_pct = eff_risk_pct * REGIME_OFF_RISK_MULT
        regime_caution_note = (
            f"Regime CAUTION (index <= 50d MA): position risk scaled to "
            f"{eff_risk_pct * 100:.2f}% of account (half-size while broad market is below trend)."
        )
    eff_runner_frac = RUNNER_FRACTION if _trailing_runner_enabled() else 0.0
    plan = size_position(
        account_value=account_value,
        entry=entry,
        risk_pct=eff_risk_pct,
        atr_pct=atr_pct_frac,
        runner_fraction=eff_runner_frac,
    )
    if regime_caution_note:
        plan.notes.append(regime_caution_note)

    headline = _build_headline(result)
    vol_event = volume_spike_event(result.ohlcv).as_dict() if result.ohlcv is not None else None

    upside_pct = (plan.t2 / entry - 1) * 100 if entry > 0 else 0.0
    downside_pct = (plan.stop / entry - 1) * 100 if entry > 0 else 0.0

    exit_schedule = {
        "day_45": {
            "milestone_days": DAY_45_MILESTONE,
            "action": "tighten_stop",
            "trigger": "T1 not hit",
            # entry - 0.5R (midpoint of entry and the stop) — matches the
            # positions_view enforcement and scales with the ATR-adaptive stop.
            "new_stop": (
                round((entry + plan.stop) / 2, 2)
                if 0 < plan.stop < entry
                else round(entry * (1 - DAY_45_TIGHTEN_STOP_PCT), 2)
            ),
            "note": (
                f"If T1 not hit by day {DAY_45_MILESTONE}, raise stop to "
                "entry - 0.5R (bank half the initial risk)."
            ),
        },
        "day_90": {
            "milestone_days": DAY_90_HARD_EXIT_MILESTONE,
            "action": "exit_market",
            "trigger": "T1 not hit",
            "note": (
                f"If T1 not hit by day {DAY_90_HARD_EXIT_MILESTONE}, exit at "
                "market. Capital frozen in a non-moving trade is opportunity cost."
            ),
        },
        "day_180": {
            "milestone_days": DAY_180_FINAL_EXIT_MILESTONE,
            "action": "exit_market",
            "trigger": "any leg still open",
            "note": (
                f"Unconditional final exit on day {DAY_180_FINAL_EXIT_MILESTONE}."
            ),
        },
    }
    if plan.shares_runner > 0:
        exit_schedule["runner"] = {
            "milestone_days": DAY_180_FINAL_EXIT_MILESTONE,
            "action": "trail_runner",
            "trigger": f"T2 ({plan.t2:.2f}) hit — keep {plan.shares_runner} runner share(s)",
            "new_stop": round(plan.t1, 2),
            "note": RUNNER_TRAIL_RULE,
        }

    # Trigger-aware exit language. Divergent (pre-breakout) entries can't use
    # the standard "OBV-30d turns down" rule because their 30d OBV was already
    # weak at entry; instead the runtime signal_trajectory watches the 10d/30d
    # inflection for a "healing -> hemorrhaging" flip inside a bounded grace.
    # SOS-breakout entries additionally arm the failed-breakout micro-stop for
    # the first FAILED_BR_WINDOW_TRADING_DAYS sessions.
    regime = classify_trigger(result.stage_results)
    vd = result.stage_results.get("VD")
    entry_inflection = (
        (vd.features or {}).get("obv_flow_inflection") if vd else None
    )
    br = result.stage_results.get("BR")
    resistance_20d = (br.features or {}).get("resistance_20d") if br else None

    if entry_inflection == "healing":
        distribution_flip_note = (
            "Divergent entry (10d OBV up, 30d weak — 'healing'). Standard "
            "OBV-30d exit rule is suspended for the first "
            f"{HEALING_GRACE_TRADING_DAYS} sessions. Exit at next open only if "
            "the 10d OBV rolls negative (inflection -> hemorrhaging) inside "
            "that grace, or the 150d MA slope turns down."
        )
    else:
        distribution_flip_note = (
            "Exit immediately if any of the volume signals invert: OBV-90d "
            "rolls into a downslope, up/down vol 90d falls below 1.0x, or "
            "close < 150d MA on two consecutive sessions."
        )

    if regime == "sos_breakout" and resistance_20d:
        exit_schedule["day_5_failed_breakout"] = {
            "milestone_days": FAILED_BR_WINDOW_TRADING_DAYS,
            "action": "exit_market",
            "trigger": (
                f"close < 20d high ({resistance_20d:.2f}) "
                f"AND volume >= {FAILED_BR_VOLUME_MULT:.2f}x ADV50"
            ),
            "resistance_20d": resistance_20d,
            "note": (
                f"Micro-stop (B1.5) armed for the first "
                f"{FAILED_BR_WINDOW_TRADING_DAYS} sessions. A breakout that "
                "falls back below its own resistance on heavy volume is "
                "institutional distribution — exit before the -8% B2 stop."
            ),
        }

    # Accumulation-assessment envelope — advisory metadata. Reads the deal
    # aggregate lazily and tolerates missing/empty deals cache: unknown-
    # classified deals yield participant_evidence="inferred" (the honest
    # default). Never gates the pick; the composite already did.
    deal_features: dict = {}
    try:
        from ..block_deals import aggregate_30d as _agg_deals
        _agg = _agg_deals(result.symbol)
        deal_features = {
            "has_disclosed_large_client": bool(
                getattr(_agg, "has_disclosed_large_client", False)
            ),
            "institutional_net_qty": int(
                getattr(_agg, "institutional_net_qty", 0)
            ),
            "institutional_client_count": int(
                getattr(_agg, "institutional_client_count", 0)
            ),
        }
    except Exception:  # noqa: BLE001
        # Deal cache missing or unreadable → fall back to inferred evidence.
        deal_features = {}

    assessment = build_accumulation_assessment(
        composite_score=float(getattr(result, "composite_score", 0.0) or 0.0),
        stage_results=result.stage_results,
        deal_features=deal_features,
        as_of_iso=today_iso,
    )

    # ---- Entry-stage label — advisory metadata that answers "is this pick
    # pre-breakout, at the pivot, freshly confirmed, or extended?". Never
    # gates selection; the composite/BR gates still own that decision. Lives
    # alongside `action_label` (holding lifecycle) and `accumulation_assessment`
    # (participant evidence). Fix points in backend/entry_stage_label.py.
    br_features = (br.features or {}) if br else {}
    br_passed_today_flag = bool(br and br.passed)
    break_pct_val = br_features.get("break_pct")

    close_vs_sma20_val: Optional[float] = None
    vol_ratio_10_50_val: Optional[float] = None
    tightness_25bar_val: Optional[float] = None
    # Coil geometry (25-bar base floor / ceiling). Persisted so presentation-only
    # readers (e.g. coiled_accumulators.py) can show a *support point to enter on
    # or before* without re-touching the OHLCV frame. Both None when unavailable.
    base_low_25_val: Optional[float] = None
    base_high_25_val: Optional[float] = None
    df = result.ohlcv
    if df is not None and not df.empty:
        try:
            sma20 = sma(df["Close"], 20)
            last_close = float(df["Close"].iloc[-1])
            if sma20 and sma20 > 0:
                close_vs_sma20_val = round((last_close / sma20 - 1) * 100, 2)
        except Exception:  # noqa: BLE001
            close_vs_sma20_val = None
        try:
            vol_last10 = float(df["Volume"].iloc[-10:].mean())
            vol_last50 = float(df["Volume"].iloc[-50:].mean())
            if vol_last50 > 0:
                vol_ratio_10_50_val = round(vol_last10 / vol_last50, 3)
        except Exception:  # noqa: BLE001
            vol_ratio_10_50_val = None
        try:
            hi_25 = float(df["High"].iloc[-25:].max())
            lo_25 = float(df["Low"].iloc[-25:].min())
            base_high_25_val = round(hi_25, 2)
            base_low_25_val = round(lo_25, 2)
            if lo_25 > 0:
                tightness_25bar_val = round((hi_25 / lo_25 - 1) * 100, 2)
        except Exception:  # noqa: BLE001
            tightness_25bar_val = None

    entry_stage = entry_stage_label(
        br_passed_today=br_passed_today_flag,
        break_pct=float(break_pct_val) if break_pct_val is not None else None,
        close_vs_sma20_pct=close_vs_sma20_val,
        vol_ratio_10d_50d=vol_ratio_10_50_val,
        tightness_25bar_pct=tightness_25bar_val,
        days_since_breakout=0 if br_passed_today_flag else None,
        pct_gain_since_breakout=0.0 if br_passed_today_flag else None,
    )
    entry_stage_features = {
        "break_pct": float(break_pct_val) if break_pct_val is not None else None,
        "close_vs_sma20_pct": close_vs_sma20_val,
        "vol_ratio_10d_50d": vol_ratio_10_50_val,
        "tightness_25bar_pct": tightness_25bar_val,
        "br_passed_today": br_passed_today_flag,
        # 25-bar coil floor/ceiling — the support the pullback should hold and the
        # pivot it must clear. Read by the Coiled Accumulators watch section.
        "base_low_25": base_low_25_val,
        "base_high_25": base_high_25_val,
    }

    # ---- Early-accumulation label — advisory metadata for "genuine early
    # breakout, slowly accumulating". Reuse the ranker's computation when
    # present (identical inputs), else recompute so the label is available even
    # when the payload is built outside the ranking path. Never gates; the
    # ranker already floated it. See backend/early_accumulation.py.
    early_accum = (result.confirmation_components or {}).get("early_accumulation")
    if not early_accum:
        early_accum = assess_early_accumulation(result.ohlcv, result.stage_results)

    # ---- Multi-timeframe flow snapshot + stealth-demand — the inputs the
    # pre-breakout TAG guard (backend/pre_breakout_tag.py) reads to enforce
    # Instruction 2 (coherent flow across timeframes, with the healing carve-out)
    # and Instruction 3 (active right-edge buying, not just seller exhaustion).
    # Gathered here where the OHLCV frame and VD features live; the guard itself
    # is a pure function of the payload, computed in the orchestrator once every
    # advisory contradiction is attached. Presentation-only — never gates picks.
    _ea_feats = (early_accum or {}).get("features") or {}
    _vd_feats = (vd.features or {}) if vd else {}
    flow_timeframes = {
        "obv_10d_norm_slope_pct": _vd_feats.get("obv_slope_short_pct"),
        "obv_30d_norm_slope_pct": _vd_feats.get("obv_slope_long_pct"),
        "obv_flow_inflection": _vd_feats.get("obv_flow_inflection"),
        "obv_90d_norm_slope_pct": _ea_feats.get("obv_90d_norm_slope_pct"),
        "obv_180d_norm_slope_pct": _ea_feats.get("obv_180d_norm_slope_pct"),
        "up_down_vol_ratio_90d": _ea_feats.get("up_down_vol_ratio_90d"),
    }
    stealth_demand = None
    if df is not None and not df.empty:
        try:
            stealth_demand = stealth_demand_ratio(df["Close"], df["Volume"])
        except Exception:  # noqa: BLE001 — degrade to None (guard treats as missing)
            stealth_demand = None

    # ---- Split-date labels (2026-07-17) — advisory metadata that separates
    # the three orthogonal clocks the user reads. Enforcement still lives in
    # positions_view._action_for; these are honest labels for the human/UI.
    #
    #   next_review       — operational checkpoint (5 sessions default).
    #   expected_breakout — setup clock from entry (10–20 sessions).
    #   hard_time_stop    — capital cap from entry (DAY_180 today).
    #
    # Actual enforcement of "next review" (soft, not exit) and a two-session
    # hysteresis on review decisions is parked in ideas.md — this metadata
    # is the honest label the UI can show now.
    date_labels = {
        "next_review": {
            "trading_sessions": 5,
            "meaning": "Operational checkpoint — reassess with fresh tape.",
        },
        "expected_breakout_window": {
            "trading_sessions_low": 10,
            "trading_sessions_high": 20,
            "meaning": "Setup clock from original signal — when the thesis "
                       "should have started paying if the setup is real.",
        },
        "hard_time_stop": {
            "trading_days": DAY_180_FINAL_EXIT_MILESTONE,
            "meaning": "Capital cap from actual fill date — enforced in "
                       "positions_view._action_for (priority #6).",
        },
    }

    _comps = result.confirmation_components or {}
    return {
        # ---- New shape (primary) ----
        "symbol": result.symbol,
        "rank": result.rank,
        # Selection confidence tier: "confirmed" (cleared every strict guard) or
        # "lead_watch" (guaranteed daily pre-breakout lead, coiling just under τ —
        # see rank.rank_lead_fallback). `lead_note` explains a watch-grade lead.
        "selection_tier": _comps.get("selection_tier"),
        "lead_note": _comps.get("lead_note"),
        "volatility_lane": volatility_lane,
        "high_vol_note": high_vol_note,
        "regime_caution_note": regime_caution_note,
        "watchlist_origin": watchlist_origin,
        "trace_id": result.trace_id,
        "company": snapshot.get("company"),
        "sector": snapshot.get("sector"),
        "industry": snapshot.get("industry"),
        "current_price": entry,
        "headline": headline,
        "confirmation": {
            "score": result.confirmation_score,
            **(result.confirmation_components or {}),
        },
        "price_plan": plan.as_dict(),
        "exit_schedule": exit_schedule,
        "distribution_flip_exit": distribution_flip_note,
        "gates_evidence": _gate_evidence(result),
        "gate_confirmation_status": _gate_confirmation_status(result),
        "volume_event": vol_event,
        "accumulation_assessment": assessment,
        "entry_stage": entry_stage,
        "entry_stage_features": entry_stage_features,
        "early_accumulation": early_accum,
        "flow_timeframes": flow_timeframes,
        "stealth_demand": stealth_demand,
        "date_labels": date_labels,

        # ---- Legacy aliases (so existing frontend keeps rendering) ----
        "best_buy_at": round(entry, 2),
        "sell_target": round(plan.t2, 2),
        "stop_loss": round(plan.stop, 2),
        "upside_pct": round(upside_pct, 2),
        "downside_pct": round(downside_pct, 2),
        "shares_to_buy": plan.shares_total,
    }
