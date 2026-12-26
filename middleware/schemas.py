"""API DTOs (Pydantic models) used by the middleware HTTP layer.

Gates-based spine (PRINCIPLES Section 2). The Pick shape mirrors
`backend/stages/hypothesis.py:build_pick_payload`.

The stock-detail panel still uses the legacy AccumulationDTO so the rich
Wyckoff/Weinstein view continues to render — that view is independent of
the picker and reads from `backend/signals/__init__.py`.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Pick payload — matches backend/stages/hypothesis.py
# --------------------------------------------------------------------------- #

class PricePlanDTO(BaseModel):
    account_value: float
    entry: float
    stop: float
    t1: float
    t2: float
    shares_total: int
    shares_at_t1: int
    shares_at_t2: int
    shares_runner: int = 0
    runner_trail_rule: Optional[str] = None
    risk_amount: float
    risk_pct_of_account: float
    notes: list[str] = []


class ExitStepDTO(BaseModel):
    milestone_days: int
    action: str
    trigger: str
    new_stop: Optional[float] = None
    note: str = ""


class ExitScheduleDTO(BaseModel):
    day_45: ExitStepDTO
    day_90: ExitStepDTO
    day_180: ExitStepDTO
    runner: Optional[ExitStepDTO] = None


class ConfirmationDTO(BaseModel):
    score: float
    gate_margin_sum: Optional[float] = None
    bonus_count: Optional[int] = None
    bonus_weight: Optional[float] = None
    bonuses_fired: list[str] = []


class GatesEvidenceDTO(BaseModel):
    CS: list[str] = []
    VD: list[str] = []
    BR: list[str] = []


class VolumeEventDTO(BaseModel):
    kind: str = "neutral"
    direction: Literal["bullish", "bearish", "neutral"] = "neutral"
    score: float = 0.0
    label: str = ""
    detail: str = ""
    is_spike: bool = False
    vol_ratio_50: Optional[float] = None
    quiet_ratio_5_50: Optional[float] = None
    close_location: Optional[float] = None
    price_change_pct: Optional[float] = None
    break_pct: Optional[float] = None
    breakdown_pct: Optional[float] = None
    close_vs_ma50_pct: Optional[float] = None
    ret_30d_pct: Optional[float] = None
    obv_20d_slope_pct: Optional[float] = None
    base_days: int = 0


class Pick(BaseModel):
    symbol: str
    rank: Optional[int] = None
    # Selection confidence tier (2026-08-13): "confirmed" = cleared every strict
    # guard; "lead_watch" = guaranteed daily pre-breakout lead surfaced just under
    # the confirmation threshold. `lead_note` carries the watch-grade explanation.
    selection_tier: Optional[str] = None
    lead_note: Optional[str] = None
    volatility_lane: Optional[str] = None
    high_vol_note: Optional[str] = None
    regime_caution_note: Optional[str] = None
    watchlist_origin: Optional[dict] = None
    trace_id: Optional[str] = None
    company: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    current_price: Optional[float] = None
    headline: str = ""
    confirmation: ConfirmationDTO
    price_plan: PricePlanDTO
    exit_schedule: ExitScheduleDTO
    distribution_flip_exit: str = ""
    gates_evidence: GatesEvidenceDTO
    volume_event: Optional[VolumeEventDTO] = None

    # ---- Schema v6 additions (2026-07-15) — pass-through to frontend.
    # Kept as Optional[dict] rather than strict nested models so the API
    # doesn't reject a payload if the backend adds sub-fields later. The
    # frontend has TypeScript types that describe the shape.
    #
    # holding_horizon        — {days, basis, source} volume-based bucket
    # already_held           — annotation when symbol has a taken open row
    # change_since_prev_pick — delta struct vs. the last time the symbol
    #                          was picked (score, bonuses, timing, plan)
    # suppressed_from_ui     — normally NOT in picks_<date>.json (filtered
    #                          before write); declared here so it round-trips
    #                          if a caller sends the full reconciled list.
    holding_horizon: Optional[dict] = None
    already_held: Optional[dict] = None
    change_since_prev_pick: Optional[dict] = None
    suppressed_from_ui: Optional[dict] = None
    # pick_history: list of prior-day snapshots (newest first) with
    # direction=positive|negative|neutral|first_appearance per entry
    pick_history: Optional[list] = None

    # Schema v7 (2026-07-17). Advisory envelope from
    # backend/stages/render.py:build_accumulation_assessment. Never gates
    # selection — {level, participant_evidence, score_0_100, data_confidence,
    # contradictions, would_veto_shadow, as_of_session}. Kept as Optional[dict]
    # so a picks_<date>.json written by an older binary still validates.
    accumulation_assessment: Optional[dict] = None

    # Advisory NSE delivery-% block (accumulation vs churn). Optional dict so a
    # picks file written without it (or with no delivery data on disk) still
    # validates. Frontend has the DeliveryInfo TypeScript type.
    delivery: Optional[dict] = None

    # ---- Schema v8 additions (2026-07-28) — advisory pass-through metadata.
    # These are all produced by build_pick_payload / the orchestrator but were
    # NOT declared here, so response_model=PicksResponse (Pydantic v2 drops
    # unknown fields) was silently stripping them from /api/picks — most
    # visibly `reasoning`, which left the PickCard ReasoningChecklist empty even
    # though the frontend type (types.ts) already expected it. Declared as loose
    # Optional so older picks_<date>.json files still validate.
    #
    # reasoning            — the staged reasoning checklist (backend/reasoning_points.py)
    # early_accumulation   — "genuine early breakout, slowly accumulating" label
    #                        {is_match, tier, score, reasons, features}
    #                        (backend/early_accumulation.py)
    # entry_stage(+_features) — pre/at/post-breakout ladder (advisory)
    # date_labels          — next_review / expected_breakout / hard_time_stop
    reasoning: Optional[list] = None
    early_accumulation: Optional[dict] = None
    entry_stage: Optional[str] = None
    entry_stage_features: Optional[dict] = None
    date_labels: Optional[dict] = None

    # Entry-readiness badge (2026-08-25). {enterable, category, timing, label,
    # tone, why} from backend/entry_readiness.py:stamp_readiness. With
    # STOCKYA_MAIN_SHOW_ALL on, the main list shows every selected pick and this
    # badge tells enter-today apart from watch/avoid. Loose dict → older picks
    # files (no readiness) still validate. Frontend has the Readiness type.
    readiness: Optional[dict] = None

    # Legacy aliases — populated by build_pick_payload for transition-period
    # frontends that still expect the old field names.
    best_buy_at: Optional[float] = None
    sell_target: Optional[float] = None
    stop_loss: Optional[float] = None
    upside_pct: Optional[float] = None
    downside_pct: Optional[float] = None
    shares_to_buy: Optional[int] = None


# --------------------------------------------------------------------------- #
# Regime + envelope
# --------------------------------------------------------------------------- #

class RegimeCheckDTO(BaseModel):
    symbol: str
    close: Optional[float] = None
    ma50: Optional[float] = None
    gap_pct: Optional[float] = None
    passed: bool
    reason: str


class RegimeDTO(BaseModel):
    passed: bool
    summary: str
    checks: list[RegimeCheckDTO] = []


class PulledDownBy(BaseModel):
    """The single stage that most held a ticker back from firing.

    argmax over scored stages of  wᵢ · (1 − mᵢ). Actionable "one thing to
    fix" pointer surfaced in the empty-state tabbed panel.
    """
    stage_id: Optional[str] = None
    label: str = ""
    current_margin: float = 0.0
    weight: float = 0.0
    reason: str = ""


class ClosestRow(BaseModel):
    """One row in the Closest-to-Firing panel.

    `flow_interest` is the scoring-neutral institutional-flow strength (bulk
    deals + delivery %) for this dropped candidate — strength vs the normal plus
    the reason it was dropped is already in `pulled_down_by`. Untyped dict so its
    inner keys pass through untouched; None when no flow data is on disk.
    """
    symbol: str
    company: str
    composite_score: float
    gap_to_tau: float
    pulled_down_by: PulledDownBy
    flow_interest: Optional[dict] = None
    # Full delivery advisory (today + week/15d/30d ladder) so the panel shows the
    # same delivery pill the pick cards do. Untyped dict → passes through.
    delivery: Optional[dict] = None


class ClosestToFiring(BaseModel):
    """Three tabs on the empty-state page. Each is at most 5 rows."""
    accumulation: list[ClosestRow] = []
    breakout: list[ClosestRow] = []
    overall: list[ClosestRow] = []


class PicksResponse(BaseModel):
    date: str
    generated_at: str
    source: Literal["pipeline"] = "pipeline"
    demo_mode: bool = False
    regime: Optional[RegimeDTO] = None
    message: Optional[str] = None
    picks: list[Pick] = []
    closest_to_firing: Optional[ClosestToFiring] = None
    # Scoring-neutral institutional-accumulation watchlist (Use 1 — guidance on
    # which stocks to analyze). Each row: {symbol, flow_interest}. Untyped dicts
    # so inner keys pass through; None/absent when no flow data is on disk.
    watchlist: Optional[list[dict]] = None
    # Fresh, delivery-LED analysis over the day's eligible field (SCORING-NEUTRAL,
    # additive — its own ranking, independent of `picks`). Untyped dicts so inner
    # keys pass through untouched; None/absent on older payloads.
    delivery_analysis: Optional[list[dict]] = None
    # Coiled Accumulators watch cohort (loaded springs — coiling bases still
    # absorbing volume, no breakout yet). PRESENTATION/MONITORING ONLY, additive.
    # Untyped dicts so inner keys pass through; None/absent when empty/disabled.
    coiled_accumulators: Optional[list[dict]] = None
    # Persistent pick FOLLOW-UP tracker — a continuous eye on PREVIOUS picks (the
    # open portfolio cohort), ranked by accumulation strength, each with a
    # day-by-day strength trajectory from the day it was suggested to today.
    # PRESENTATION/MONITORING ONLY, additive. Untyped dicts so inner keys pass
    # through; None/absent when empty or disabled (STOCKYA_FOLLOWUP_WATCH=0).
    pick_followup: Optional[list[dict]] = None
    # Section 2 — Pullback Re-Entry Setups: the impulse -> volume-dry-up pullback
    # -> breakout strategy evaluated on PREVIOUS picks that still show persisted
    # interest. PRESENTATION/MONITORING ONLY, additive. Untyped dicts so inner
    # keys pass through; None/absent when empty or disabled (STOCKYA_PULLBACK_SETUPS=0).
    pullback_setups: Optional[list[dict]] = None
    # Section 2 — tiled monitoring DASHBOARD over the recent-picks cohort (owner
    # ask, 2026-10-02): top-5 leaderboards (volume 15/30/45/60d, delivery,
    # accumulation, most-recommended) + past-learnings tiles. PRESENTATION ONLY,
    # additive. Untyped dict so inner keys pass through; None/absent when disabled.
    section2_dashboard: Optional[dict] = None
    # Stateful Early-Accumulation Watchlist snapshot (2026-12-13):
    # {date, min_watch_days, max_watch_days, active[], promoted_today[],
    #  dropped_today[], recent_drops[], stats{}}. Untyped dict -> passes through.
    accumulation_watchlist: Optional[dict] = None
    # Parallel Weekly Self-Normalized Accumulation Engine + 2-Tier E2 Alert Pilot (2026-12-21):
    # {completed_week_ending, current_week_in_progress, active_buys[], watch[],
    #  recent_exits[], replayed_weeks[], stats{}}. Display/pilot only; never gates daily BUY.
    weekly_accumulation: Optional[dict] = None
    # User's invested holdings always monitored in the same single pipeline run
    # (configured in config/my_holdings.txt). Untyped dicts pass through cleanly.
    my_holdings: Optional[list[dict]] = None


class HoldingAddRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=30)


# --------------------------------------------------------------------------- #
# Stock-detail panel — still renders the legacy rich-volume narrative.
# Untouched by the gates-based rebuild.
# --------------------------------------------------------------------------- #

class StrategySignalDTO(BaseModel):
    name: str
    state: Literal["bullish", "neutral", "bearish"]
    value: Optional[float] = None
    label: str
    description: str


class AccumulationDTO(BaseModel):
    days_used: int
    verdict: Literal["accumulating", "neutral", "distributing", "unknown"]
    wyckoff_phase: Literal[
        "accumulation", "markup", "distribution", "markdown", "indeterminate"
    ]
    entry_timing: Literal["early", "mid", "late", "missed", "unknown"]
    entry_timing_note: str
    accum_score: float
    one_liner: str

    # Medium-term
    vol_recent_10d: Optional[float] = None
    vol_avg_30d: Optional[float] = None
    vol_avg_90d: Optional[float] = None
    vol_trend_pct: Optional[float] = None
    up_down_vol_ratio: Optional[float] = None
    obv_slope_pct: Optional[float] = None
    ad_line_slope_pct: Optional[float] = None
    cmf_21d: Optional[float] = None
    mfi_14d: Optional[float] = None
    price_tightness_pct: Optional[float] = None
    price_change_30d_pct: Optional[float] = None
    vwap_60d: Optional[float] = None
    price_vs_vwap_pct: Optional[float] = None

    # Long-term
    weinstein_stage: Literal[
        "stage_1_base", "stage_1_to_2", "stage_2_advance",
        "stage_3_top", "stage_4_decline", "undefined",
    ] = "undefined"
    weinstein_note: str = ""
    ma_30w: Optional[float] = None
    ma_30w_slope_pct: Optional[float] = None
    ma_50d: Optional[float] = None
    ma_150d: Optional[float] = None
    ma_200d: Optional[float] = None
    minervini_template: bool = False
    obv_slope_90d_pct: Optional[float] = None
    obv_slope_180d_pct: Optional[float] = None
    cmf_60d: Optional[float] = None
    up_down_vol_ratio_90d: Optional[float] = None
    base_length_days: int = 0
    vol_qoq_growth_pct: Optional[float] = None
    price_change_180d_pct: Optional[float] = None

    # Patterns
    pocket_pivot_count_30d: int = 0
    volume_dry_up: bool = False
    canslim_breakout: bool = False
    volume_event: Optional[VolumeEventDTO] = None

    # Block + Bulk deals (NSE institutional trade records)
    block_deal_buy_count_30d: int = 0
    block_deal_sell_count_30d: int = 0
    block_deal_net_qty_ratio: float = 0.0

    signals: list[StrategySignalDTO] = []


class TimeStopsDTO(BaseModel):
    day_45: str
    day_90: str
    day_180: str


class IndicatorDeltaDTO(BaseModel):
    name: str
    label: str
    entry_value: Optional[float] = None
    current_value: Optional[float] = None
    state: Literal["strong", "stable", "weakening", "flipped", "unknown"]
    description: str = ""


class TrajectoryDTO(BaseModel):
    overall: Literal["strong", "stable", "weakening", "flipped", "unknown"]
    indicators: list[IndicatorDeltaDTO] = []
    headline: str = ""
    exit_recommendation: bool = False


class Position(BaseModel):
    pick_id: str
    trace_id: str
    symbol: str
    company: str
    entry_date: str
    days_held: int
    entry_price: float
    stop_price: float
    t1_price: float
    t2_price: float
    current_price: Optional[float] = None
    pnl_pct: Optional[float] = None
    status: str
    hit_t1: bool
    hit_t1_date: str = ""
    shares_total: int
    shares_at_t1: int
    shares_at_t2: int
    confirmation_score: float = 0.0
    headline: str = ""
    action: str
    action_note: str
    new_stop: Optional[float] = None
    time_stops: TimeStopsDTO
    # Q1 -- expected break-even / T1 day
    expected_t1_date: Optional[str] = None
    expected_t1_trading_days: Optional[int] = None
    t1_status: Optional[Literal["on_track", "overdue", "hit"]] = None
    days_to_expected_t1: Optional[int] = None
    # Q2 -- signal trajectory since entry
    trajectory: Optional[TrajectoryDTO] = None
    # 5-color accumulation gauge (advisory, additive). Optional dict so an
    # older payload without it still validates; the frontend has the
    # AccumulationGauge TypeScript type describing the shape.
    accumulation_gauge: Optional[dict] = None
    # Advisory NSE delivery-% block (accumulation vs churn). Optional dict.
    delivery: Optional[dict] = None
    # V1 -- ownership + user-actual fill.
    # `ownership` = suggested | paper | live | declined (`declined` never
    # returned by /api/positions). `entry_date`, `entry_price`, `shares_total`
    # above are the *effective* values (user's if given, scanner's otherwise);
    # the raw scanner values are also carried so the UI can show both.
    ownership: Literal["suggested", "paper", "live"] = "suggested"
    scanner_entry_date: str = ""
    scanner_entry_price: float = 0.0
    scanner_shares: int = 0
    user_entry_date: str = ""
    user_entry_price: Optional[float] = None
    user_shares: Optional[int] = None
    user_notes: str = ""


class PositionsResponse(BaseModel):
    date_ist: str
    count: int
    positions: list[Position] = []
    # 2026-07-18 — surface DEMO_MODE on the positions payload so the UI can
    # render a "synthetic data, do not trade" banner on every card. Matches
    # the flag already present on PicksResponse and StockDetail.
    demo_mode: bool = False


class PositionDatesResponse(BaseModel):
    """Dates a symbol has an on-disk trace for — feeds the positions
    date-picker. Newest first. Empty if the symbol has never been scanned."""
    symbol: str
    dates: list[str] = []


class PositionAsOf(BaseModel):
    """"If I'd entered on date D, is it safe or risky as of today?" — computed
    from persisted trace files only (no live fetch). `available` is False when
    no trace exists for the selected day (market holiday / never scanned)."""
    available: bool
    symbol: str
    date: str                                    # selected hypothetical entry day
    as_of_date: Optional[str] = None             # "today" = latest data on file
    entry_price: Optional[float] = None          # that day's close
    current_price: Optional[float] = None        # latest close on file
    stop_price: Optional[float] = None           # entry - STOP_PCT
    pnl_pct: Optional[float] = None              # since the selected day
    verdict: Optional[str] = None                # safe | caution | risky
    safe: Optional[bool] = None
    headline: Optional[str] = None
    trajectory_overall: Optional[str] = None
    accumulation_gauge: Optional[dict] = None


class TakePositionRequest(BaseModel):
    """Body for POST /api/positions/{pick_id}/take.

    All user_* fields are optional — blanks fall back to the scanner's
    numbers. `ownership` must be either "paper" or "live"; use the
    /decline endpoint for "declined" so the two lifecycles don't share
    input validation.
    """
    ownership: Literal["paper", "live"]
    user_entry_date: str = ""
    user_entry_price: Optional[float] = None
    user_shares: Optional[int] = None
    user_notes: str = ""


class StockDetail(BaseModel):
    symbol: str
    company: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    current: Optional[float] = None
    day_change_pct: Optional[float] = None
    fifty_two_w_high: Optional[float] = None
    fifty_two_w_low: Optional[float] = None
    ma200: Optional[float] = None
    return_3m_pct: Optional[float] = None
    return_1y_pct: Optional[float] = None
    accumulation: AccumulationDTO
    history_6m: list[dict]
    pick_today: Optional[Pick] = None
    demo_mode: bool = False
